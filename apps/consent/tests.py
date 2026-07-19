import uuid
from datetime import timedelta

from django.core.exceptions import ValidationError as DjangoValidationError
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.models import Family, FamilyMember, User

from .models import ConsentAuditLog, ConsentRecord


def make_family_with_admin(admin_username="admin_u"):
    admin = User.objects.create_user(username=admin_username, password="testpass123", email=f"{admin_username}@example.com")
    family = Family.objects.create(name="Test Family", created_by=admin)
    admin_membership = FamilyMember.objects.create(family=family, user=admin, role=FamilyMember.Role.ADMIN)
    return admin, family, admin_membership


class ConsentStateMachineTests(APITestCase):
    """Tests the transition_to() state machine directly on the model."""

    def setUp(self):
        self.admin, self.family, self.admin_membership = make_family_with_admin()
        self.consent = ConsentRecord.objects.create(
            family=self.family,
            subject_member=self.admin_membership,
            consent_type=ConsentRecord.ConsentType.LIVING_SUBJECT,
            requested_by=self.admin,
        )

    def test_pending_to_granted_is_allowed(self):
        self.consent.transition_to(ConsentRecord.Status.GRANTED, actor=self.admin)
        self.consent.refresh_from_db()
        self.assertEqual(self.consent.status, ConsentRecord.Status.GRANTED)

    def test_pending_to_revoked_is_not_allowed(self):
        with self.assertRaises(DjangoValidationError):
            self.consent.transition_to(ConsentRecord.Status.REVOKED)

    def test_granted_to_revoked_is_allowed(self):
        self.consent.transition_to(ConsentRecord.Status.GRANTED)
        self.consent.transition_to(ConsentRecord.Status.REVOKED)
        self.consent.refresh_from_db()
        self.assertEqual(self.consent.status, ConsentRecord.Status.REVOKED)

    def test_revoked_is_terminal(self):
        self.consent.transition_to(ConsentRecord.Status.GRANTED)
        self.consent.transition_to(ConsentRecord.Status.REVOKED)
        with self.assertRaises(DjangoValidationError):
            self.consent.transition_to(ConsentRecord.Status.GRANTED)

    def test_objected_is_terminal(self):
        self.consent.transition_to(ConsentRecord.Status.OBJECTED)
        with self.assertRaises(DjangoValidationError):
            self.consent.transition_to(ConsentRecord.Status.GRANTED)

    def test_transition_creates_audit_log_entry(self):
        self.consent.transition_to(ConsentRecord.Status.GRANTED, actor=self.admin, ip_address="127.0.0.1", user_agent="pytest")
        log = ConsentAuditLog.objects.filter(consent_record=self.consent).latest("timestamp")
        self.assertEqual(log.previous_status, ConsentRecord.Status.PENDING)
        self.assertEqual(log.new_status, ConsentRecord.Status.GRANTED)
        self.assertEqual(log.actor, self.admin)
        self.assertEqual(log.ip_address, "127.0.0.1")


class ConsentAuditLogImmutabilityTests(APITestCase):
    def setUp(self):
        self.admin, self.family, self.admin_membership = make_family_with_admin()
        self.consent = ConsentRecord.objects.create(
            family=self.family,
            subject_member=self.admin_membership,
            consent_type=ConsentRecord.ConsentType.LIVING_SUBJECT,
        )
        self.log = ConsentAuditLog.objects.create(
            consent_record=self.consent,
            action=ConsentAuditLog.Action.CREATED,
            new_status=ConsentRecord.Status.PENDING,
        )

    def test_audit_log_cannot_be_updated(self):
        self.log.detail = "trying to edit history"
        with self.assertRaises(DjangoValidationError):
            self.log.save()

    def test_audit_log_cannot_be_deleted(self):
        with self.assertRaises(DjangoValidationError):
            self.log.delete()


class ConsentRequestCreateTests(APITestCase):
    def setUp(self):
        self.admin, self.family, self.admin_membership = make_family_with_admin()
        self.non_admin = User.objects.create_user(username="member_u", password="testpass123")
        FamilyMember.objects.create(family=self.family, user=self.non_admin, role=FamilyMember.Role.MEMBER)

    def test_admin_can_create_consent_request(self):
        self.client.force_authenticate(self.admin)
        url = reverse("consent:consent-request")
        response = self.client.post(url, {
            "family": str(self.family.id),
            "subject_member": str(self.admin_membership.id),
            "consent_type": "living_subject",
        }, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(ConsentRecord.objects.count(), 1)

    def test_non_admin_cannot_create_consent_request(self):
        self.client.force_authenticate(self.non_admin)
        url = reverse("consent:consent-request")
        response = self.client.post(url, {
            "family": str(self.family.id),
            "subject_member": str(self.admin_membership.id),
            "consent_type": "living_subject",
        }, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_living_subject_request_sets_verification_fields(self):
        self.client.force_authenticate(self.admin)
        url = reverse("consent:consent-request")
        self.client.post(url, {
            "family": str(self.family.id),
            "subject_member": str(self.admin_membership.id),
            "consent_type": "living_subject",
        }, format="json")
        consent = ConsentRecord.objects.get()
        self.assertIsNotNone(consent.verification_token)
        self.assertIsNotNone(consent.verification_expires_at)

    def test_posthumous_request_opens_objection_window(self):
        self.client.force_authenticate(self.admin)
        url = reverse("consent:consent-request")
        self.client.post(url, {
            "family": str(self.family.id),
            "subject_member": str(self.admin_membership.id),
            "consent_type": "posthumous_family",
        }, format="json")
        consent = ConsentRecord.objects.get()
        self.assertIsNotNone(consent.objection_window_ends_at)
        expected = timezone.now() + timedelta(days=7)
        self.assertAlmostEqual(consent.objection_window_ends_at, expected, delta=timedelta(minutes=1))


class ConsentVerifyTests(APITestCase):
    def setUp(self):
        self.admin, self.family, self.admin_membership = make_family_with_admin()
        self.outsider = User.objects.create_user(username="outsider_u", password="testpass123")
        self.consent = ConsentRecord.objects.create(
            family=self.family,
            subject_member=self.admin_membership,
            consent_type=ConsentRecord.ConsentType.LIVING_SUBJECT,
            verification_token=uuid.uuid4(),
            verification_expires_at=timezone.now() + timedelta(hours=48),
        )

    def test_subject_can_verify_own_consent(self):
        self.client.force_authenticate(self.admin)
        url = reverse("consent:consent-verify")
        response = self.client.post(url, {"token": str(self.consent.verification_token)}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.consent.refresh_from_db()
        self.assertEqual(self.consent.status, ConsentRecord.Status.GRANTED)

    def test_other_user_cannot_verify(self):
        self.client.force_authenticate(self.outsider)
        url = reverse("consent:consent-verify")
        response = self.client.post(url, {"token": str(self.consent.verification_token)}, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_expired_token_marks_expired(self):
        self.consent.verification_expires_at = timezone.now() - timedelta(hours=1)
        self.consent.save()
        self.client.force_authenticate(self.admin)
        url = reverse("consent:consent-verify")
        response = self.client.post(url, {"token": str(self.consent.verification_token)}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.consent.refresh_from_db()
        self.assertEqual(self.consent.status, ConsentRecord.Status.EXPIRED)

    def test_posthumous_type_rejects_verification(self):
        posthumous = ConsentRecord.objects.create(
            family=self.family,
            subject_member=self.admin_membership,
            consent_type=ConsentRecord.ConsentType.POSTHUMOUS_FAMILY,
            verification_token=uuid.uuid4(),
        )
        self.client.force_authenticate(self.admin)
        url = reverse("consent:consent-verify")
        response = self.client.post(url, {"token": str(posthumous.verification_token)}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)


class ConsentObjectionTests(APITestCase):
    def setUp(self):
        self.admin, self.family, self.admin_membership = make_family_with_admin()
        self.member_user = User.objects.create_user(username="member_u2", password="testpass123")
        self.member_membership = FamilyMember.objects.create(family=self.family, user=self.member_user, role=FamilyMember.Role.MEMBER)
        self.outsider = User.objects.create_user(username="outsider_u2", password="testpass123")

        self.consent = ConsentRecord.objects.create(
            family=self.family,
            subject_member=self.admin_membership,
            consent_type=ConsentRecord.ConsentType.POSTHUMOUS_FAMILY,
            objection_window_ends_at=timezone.now() + timedelta(days=7),
        )

    def test_member_can_object_within_window(self):
        self.client.force_authenticate(self.member_user)
        url = reverse("consent:consent-object")
        response = self.client.post(url, {"consent_id": str(self.consent.id), "reason": "not comfortable"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.consent.refresh_from_db()
        self.assertEqual(self.consent.status, ConsentRecord.Status.OBJECTED)

    def test_non_member_cannot_object(self):
        self.client.force_authenticate(self.outsider)
        url = reverse("consent:consent-object")
        response = self.client.post(url, {"consent_id": str(self.consent.id)}, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_objecting_to_non_posthumous_type_rejected(self):
        living = ConsentRecord.objects.create(
            family=self.family, subject_member=self.admin_membership,
            consent_type=ConsentRecord.ConsentType.LIVING_SUBJECT,
        )
        self.client.force_authenticate(self.member_user)
        url = reverse("consent:consent-object")
        response = self.client.post(url, {"consent_id": str(living.id)}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_objection_after_window_closed_auto_grants_instead(self):
        self.consent.objection_window_ends_at = timezone.now() - timedelta(hours=1)
        self.consent.save()
        self.client.force_authenticate(self.member_user)
        url = reverse("consent:consent-object")
        response = self.client.post(url, {"consent_id": str(self.consent.id)}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.consent.refresh_from_db()
        self.assertEqual(self.consent.status, ConsentRecord.Status.GRANTED)


class ConsentRevokeTests(APITestCase):
    def setUp(self):
        self.admin, self.family, self.admin_membership = make_family_with_admin()
        self.granter = User.objects.create_user(username="granter_u", password="testpass123")
        FamilyMember.objects.create(family=self.family, user=self.granter, role=FamilyMember.Role.MEMBER)
        self.outsider = User.objects.create_user(username="outsider_u3", password="testpass123")

        self.consent = ConsentRecord.objects.create(
            family=self.family,
            subject_member=self.admin_membership,
            consent_type=ConsentRecord.ConsentType.LIVING_SUBJECT,
            status=ConsentRecord.Status.GRANTED,
            granted_by=self.granter,
        )

    def test_granter_can_revoke(self):
        self.client.force_authenticate(self.granter)
        url = reverse("consent:consent-revoke")
        response = self.client.post(url, {"consent_id": str(self.consent.id), "reason": "changed my mind"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.consent.refresh_from_db()
        self.assertEqual(self.consent.status, ConsentRecord.Status.REVOKED)

    def test_family_admin_can_revoke(self):
        self.client.force_authenticate(self.admin)
        url = reverse("consent:consent-revoke")
        response = self.client.post(url, {"consent_id": str(self.consent.id)}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_unrelated_user_cannot_revoke(self):
        self.client.force_authenticate(self.outsider)
        url = reverse("consent:consent-revoke")
        response = self.client.post(url, {"consent_id": str(self.consent.id)}, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_cannot_revoke_non_granted_consent(self):
        self.consent.status = ConsentRecord.Status.PENDING
        self.consent.save()
        self.client.force_authenticate(self.admin)
        url = reverse("consent:consent-revoke")
        response = self.client.post(url, {"consent_id": str(self.consent.id)}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)


class SubjectFeatureGateTests(APITestCase):
    def setUp(self):
        self.admin, self.family, self.admin_membership = make_family_with_admin()

    def test_no_consent_means_all_gates_closed(self):
        self.client.force_authenticate(self.admin)
        url = reverse("consent:subject-feature-gates", args=[self.admin_membership.id])
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(response.data["memory_use_enabled"])
        self.assertFalse(response.data["voice_chat_enabled"])
        self.assertFalse(response.data["video_chat_enabled"])

    def test_granted_living_subject_opens_memory_gate_only(self):
        ConsentRecord.objects.create(
            family=self.family, subject_member=self.admin_membership,
            consent_type=ConsentRecord.ConsentType.LIVING_SUBJECT, status=ConsentRecord.Status.GRANTED,
        )
        self.client.force_authenticate(self.admin)
        url = reverse("consent:subject-feature-gates", args=[self.admin_membership.id])
        response = self.client.get(url)
        self.assertTrue(response.data["memory_use_enabled"])
        self.assertFalse(response.data["voice_chat_enabled"])

    def test_granted_voice_opens_voice_gate_only(self):
        ConsentRecord.objects.create(
            family=self.family, subject_member=self.admin_membership,
            consent_type=ConsentRecord.ConsentType.VOICE, status=ConsentRecord.Status.GRANTED,
        )
        self.client.force_authenticate(self.admin)
        url = reverse("consent:subject-feature-gates", args=[self.admin_membership.id])
        response = self.client.get(url)
        self.assertTrue(response.data["voice_chat_enabled"])
        self.assertFalse(response.data["memory_use_enabled"])


class ConsentGatingPermissionTests(APITestCase):
    """Proves the reusable permission classes actually block requests (Day 18)."""

    def setUp(self):
        self.admin, self.family, self.admin_membership = make_family_with_admin()

    def test_demo_endpoint_blocks_without_consent(self):
        self.client.force_authenticate(self.admin)
        url = reverse("consent:demo-memory-upload", args=[self.admin_membership.id])
        response = self.client.post(url, {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_demo_endpoint_allows_with_granted_consent(self):
        ConsentRecord.objects.create(
            family=self.family, subject_member=self.admin_membership,
            consent_type=ConsentRecord.ConsentType.LIVING_SUBJECT, status=ConsentRecord.Status.GRANTED,
        )
        self.client.force_authenticate(self.admin)
        url = reverse("consent:demo-memory-upload", args=[self.admin_membership.id])
        response = self.client.post(url, {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)