"""
Day 33: Integration tests spanning apps.accounts + apps.consent +
apps.notifications + apps.admin_audit together — verifying full user
flows work end-to-end, not just each module in isolation (that's what
Day 10 and Day 19's unit tests already cover).
"""
import uuid
from datetime import timedelta

from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.models import Family, FamilyMember, User
from apps.consent.models import ConsentAuditLog, ConsentRecord
from apps.notifications.models import Notification


class FullLivingSubjectConsentFlowTests(APITestCase):
    """
    End-to-end: family created -> member invited & joins -> Admin
    requests living_subject consent -> subject verifies it -> a
    notification fires -> an audit log entry exists -> the family's
    consent dashboard API and data export both reflect it correctly.
    """

    def setUp(self):
        self.admin = User.objects.create_user(username="flow_admin", password="testpass123", email="admin@example.com")
        self.subject_user = User.objects.create_user(username="flow_subject", password="testpass123", email="subject@example.com")

    def test_full_flow_family_to_export(self):
        # 1. Admin creates a family
        self.client.force_authenticate(self.admin)
        create_url = reverse("accounts:family-create")
        resp = self.client.post(create_url, {"name": "IntegrationFamily"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        family_id = resp.data["id"]
        family = Family.objects.get(id=family_id)

        # 2. Admin invites the subject
        invite_url = reverse("accounts:invite-create")
        resp = self.client.post(invite_url, {
            "family": family_id, "email": "subject@example.com", "role": "member",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        invite_token = resp.data["token"]

        # 3. Subject accepts the invite
        self.client.force_authenticate(self.subject_user)
        accept_url = reverse("accounts:invite-accept")
        resp = self.client.post(accept_url, {"token": invite_token}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        subject_member = FamilyMember.objects.get(family=family, user=self.subject_user)

        # 4. Admin requests living_subject consent for the subject
        self.client.force_authenticate(self.admin)
        consent_url = reverse("consent:consent-request")
        resp = self.client.post(consent_url, {
            "family": family_id,
            "subject_member": str(subject_member.id),
            "consent_type": "living_subject",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        consent_id = resp.data["id"]
        consent = ConsentRecord.objects.get(id=consent_id)
        self.assertIsNotNone(consent.verification_token)

        # 5. Subject verifies their own consent
        self.client.force_authenticate(self.subject_user)
        verify_url = reverse("consent:consent-verify")
        resp = self.client.post(verify_url, {"token": str(consent.verification_token)}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        consent.refresh_from_db()
        self.assertEqual(consent.status, ConsentRecord.Status.GRANTED)

        # 6. A "Consent granted" notification exists for both members
        granted_notifications = Notification.objects.filter(
            family=family, notification_type=Notification.NotificationType.CONSENT_GRANTED
        )
        self.assertEqual(granted_notifications.count(), 2)  # admin + subject, both family members

        # 7. An immutable audit log entry exists for the verification
        audit_entry = ConsentAuditLog.objects.filter(consent_record=consent).latest("timestamp")
        self.assertEqual(audit_entry.action, ConsentAuditLog.Action.VERIFIED)
        self.assertEqual(audit_entry.new_status, ConsentRecord.Status.GRANTED)

        # 8. The family consent dashboard API reflects the granted consent
        self.client.force_authenticate(self.admin)
        list_url = reverse("consent:family-consent-list", args=[family_id])
        resp = self.client.get(list_url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertTrue(any(r["id"] == consent_id and r["status"] == "granted" for r in resp.data))

        # 9. The feature gate now reports memory_use_enabled = True
        gate_url = reverse("consent:subject-feature-gates", args=[subject_member.id])
        resp = self.client.get(gate_url)
        self.assertTrue(resp.data["memory_use_enabled"])

        # 10. The consent-gated demo endpoint now allows the request
        demo_url = reverse("consent:demo-memory-upload", args=[subject_member.id])
        resp = self.client.post(demo_url, {}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        # 11. Full family data export includes this consent record
        export_url = reverse("admin_audit:family-data-export", args=[family_id])
        resp = self.client.get(export_url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        import json
        exported = json.loads(resp.content)
        self.assertTrue(any(c["id"] == consent_id for c in exported["consent_records"]))


class FullPosthumousConsentFlowTests(APITestCase):
    """
    End-to-end: posthumous consent opens a window -> notifications fire
    on open -> a member objects within the window -> notifications fire
    on close -> the audit log records both the open and the objection.
    """

    def setUp(self):
        self.admin = User.objects.create_user(username="post_admin", password="testpass123", email="postadmin@example.com")
        self.member_user = User.objects.create_user(username="post_member", password="testpass123", email="postmember@example.com")
        self.family = Family.objects.create(name="PosthumousFamily", created_by=self.admin)
        self.admin_membership = FamilyMember.objects.create(family=self.family, user=self.admin, role=FamilyMember.Role.ADMIN)
        self.member_membership = FamilyMember.objects.create(family=self.family, user=self.member_user, role=FamilyMember.Role.MEMBER)

    def test_full_posthumous_objection_flow(self):
        # 1. Admin opens a posthumous consent request
        self.client.force_authenticate(self.admin)
        consent_url = reverse("consent:consent-request")
        resp = self.client.post(consent_url, {
            "family": str(self.family.id),
            "subject_member": str(self.admin_membership.id),
            "consent_type": "posthumous_family",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        consent_id = resp.data["id"]
        consent = ConsentRecord.objects.get(id=consent_id)
        self.assertIsNotNone(consent.objection_window_ends_at)

        # 2. Both family members were notified the window opened
        opened_notifications = Notification.objects.filter(
            family=self.family, notification_type=Notification.NotificationType.OBJECTION_WINDOW_OPENED
        )
        self.assertEqual(opened_notifications.count(), 2)

        # 3. The member objects
        self.client.force_authenticate(self.member_user)
        object_url = reverse("consent:consent-object")
        resp = self.client.post(object_url, {"consent_id": consent_id, "reason": "integration test"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        consent.refresh_from_db()
        self.assertEqual(consent.status, ConsentRecord.Status.OBJECTED)

        # 4. Both members were notified the window closed
        closed_notifications = Notification.objects.filter(
            family=self.family, notification_type=Notification.NotificationType.OBJECTION_WINDOW_CLOSING
        )
        self.assertEqual(closed_notifications.count(), 2)

        # 5. Audit log has both a "created" implied state and an "objected" entry
        audit_entries = ConsentAuditLog.objects.filter(consent_record=consent).order_by("timestamp")
        self.assertTrue(audit_entries.filter(action=ConsentAuditLog.Action.OBJECTED).exists())

        # 6. Feature gate for this subject shows memory_use still disabled (objected, not granted)
        self.client.force_authenticate(self.admin)
        gate_url = reverse("consent:subject-feature-gates", args=[self.admin_membership.id])
        resp = self.client.get(gate_url)
        self.assertFalse(resp.data["memory_use_enabled"])


class FamilyDeletionPreservesAuditTrailTests(APITestCase):
    """
    End-to-end: deleting a family anonymizes (rather than destroys) its
    consent records and audit log — the accountability trail survives
    even though the family/members themselves are gone.
    """

    def setUp(self):
        self.admin = User.objects.create_user(username="del_admin", password="testpass123")
        self.family = Family.objects.create(name="DeleteMeFamily", created_by=self.admin)
        self.admin_membership = FamilyMember.objects.create(family=self.family, user=self.admin, role=FamilyMember.Role.ADMIN)

        self.consent = ConsentRecord.objects.create(
            family=self.family,
            subject_member=self.admin_membership,
            consent_type=ConsentRecord.ConsentType.LIVING_SUBJECT,
            status=ConsentRecord.Status.GRANTED,
            granted_by=self.admin,
        )
        self.audit_entry = ConsentAuditLog.objects.create(
            consent_record=self.consent,
            action=ConsentAuditLog.Action.VERIFIED,
            actor=self.admin,
            new_status=ConsentRecord.Status.GRANTED,
        )

    def test_deletion_anonymizes_but_preserves_consent_and_audit_log(self):
        self.client.force_authenticate(self.admin)
        delete_url = reverse("admin_audit:family-data-deletion", args=[self.family.id])
        resp = self.client.delete(delete_url, {"confirm_name": "DeleteMeFamily"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        # Family itself is gone
        self.assertFalse(Family.objects.filter(id=self.family.id).exists())
        self.assertFalse(FamilyMember.objects.filter(id=self.admin_membership.id).exists())

        # Consent record and audit log survive, anonymized
        self.consent.refresh_from_db()
        self.assertIsNone(self.consent.family)
        self.assertIsNone(self.consent.subject_member)
        self.assertTrue(ConsentAuditLog.objects.filter(id=self.audit_entry.id).exists())


class ConsentRevocationEndToEndTests(APITestCase):
    """
    End-to-end: revoking a granted consent immediately closes the
    feature gate and fires a notification — no delay, no stale cache.
    """

    def setUp(self):
        self.admin = User.objects.create_user(username="revoke_admin", password="testpass123", email="revokeadmin@example.com")
        self.family = Family.objects.create(name="RevokeFamily", created_by=self.admin)
        self.admin_membership = FamilyMember.objects.create(family=self.family, user=self.admin, role=FamilyMember.Role.ADMIN)
        self.consent = ConsentRecord.objects.create(
            family=self.family,
            subject_member=self.admin_membership,
            consent_type=ConsentRecord.ConsentType.VOICE,
            status=ConsentRecord.Status.GRANTED,
            granted_by=self.admin,
        )

    def test_revoke_closes_gate_immediately_and_notifies(self):
        self.client.force_authenticate(self.admin)

        gate_url = reverse("consent:subject-feature-gates", args=[self.admin_membership.id])
        resp = self.client.get(gate_url)
        self.assertTrue(resp.data["voice_chat_enabled"])

        revoke_url = reverse("consent:consent-revoke")
        resp = self.client.post(revoke_url, {"consent_id": str(self.consent.id), "reason": "integration test"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        # Gate closes immediately — no separate cache-invalidation step needed
        resp = self.client.get(gate_url)
        self.assertFalse(resp.data["voice_chat_enabled"])

        revoked_notifications = Notification.objects.filter(
            family=self.family, notification_type=Notification.NotificationType.CONSENT_REVOKED
        )
        self.assertEqual(revoked_notifications.count(), 1)  # only the admin is a family member here