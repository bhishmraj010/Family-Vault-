import uuid
from datetime import timedelta

from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from .models import Family, FamilyMember, Invite, User


class FamilyCreationTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="alice", password="testpass123")
        self.client.force_authenticate(self.user)

    def test_creating_family_makes_creator_admin(self):
        """FR-1.1 + FR-1.3: creator is auto-assigned the Admin role."""
        url = reverse("accounts:family-create")
        response = self.client.post(url, {"name": "Sharma Family"}, format="json")

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        family = Family.objects.get(id=response.data["id"])
        membership = FamilyMember.objects.get(family=family, user=self.user)
        self.assertEqual(membership.role, FamilyMember.Role.ADMIN)

    def test_unauthenticated_user_cannot_create_family(self):
        self.client.force_authenticate(None)
        url = reverse("accounts:family-create")
        response = self.client.post(url, {"name": "No Auth Family"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)


class FamilyMemberListTests(APITestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="owner", password="testpass123")
        self.outsider = User.objects.create_user(username="outsider", password="testpass123")
        self.family = Family.objects.create(name="Verma Family", created_by=self.owner)
        FamilyMember.objects.create(family=self.family, user=self.owner, role=FamilyMember.Role.ADMIN)

    def test_member_can_view_family_members(self):
        self.client.force_authenticate(self.owner)
        url = reverse("accounts:family-members", args=[self.family.id])
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)

    def test_non_member_cannot_view_family_members(self):
        """FR-1.3: only that family's own members can see the member list."""
        self.client.force_authenticate(self.outsider)
        url = reverse("accounts:family-members", args=[self.family.id])
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)


class InviteFlowTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user(username="admin_user", password="testpass123")
        self.non_admin = User.objects.create_user(username="member_user", password="testpass123")
        self.recipient = User.objects.create_user(username="recipient", password="testpass123")

        self.family = Family.objects.create(name="Kapoor Family", created_by=self.admin)
        FamilyMember.objects.create(family=self.family, user=self.admin, role=FamilyMember.Role.ADMIN)
        FamilyMember.objects.create(family=self.family, user=self.non_admin, role=FamilyMember.Role.MEMBER)

    def test_admin_can_create_invite(self):
        """FR-1.2: only a Family Admin may create an invite."""
        self.client.force_authenticate(self.admin)
        url = reverse("accounts:invite-create")
        response = self.client.post(
            url,
            {"family": str(self.family.id), "email": "new@example.com", "role": "member"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Invite.objects.count(), 1)
        self.assertEqual(Invite.objects.first().status, Invite.Status.PENDING)

    def test_non_admin_cannot_create_invite(self):
        self.client.force_authenticate(self.non_admin)
        url = reverse("accounts:invite-create")
        response = self.client.post(
            url,
            {"family": str(self.family.id), "email": "new@example.com", "role": "member"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_accepting_invite_joins_family(self):
        invite = Invite.objects.create(
            family=self.family,
            email="recipient@example.com",
            role=FamilyMember.Role.MEMBER,
            invited_by=self.admin,
            expires_at=timezone.now() + timedelta(days=7),
        )
        self.client.force_authenticate(self.recipient)
        url = reverse("accounts:invite-accept")
        response = self.client.post(url, {"token": str(invite.token)}, format="json")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(
            FamilyMember.objects.filter(family=self.family, user=self.recipient).exists()
        )
        invite.refresh_from_db()
        self.assertEqual(invite.status, Invite.Status.ACCEPTED)

    def test_expired_invite_cannot_be_accepted(self):
        invite = Invite.objects.create(
            family=self.family,
            email="recipient@example.com",
            role=FamilyMember.Role.MEMBER,
            invited_by=self.admin,
            expires_at=timezone.now() - timedelta(days=1),
        )
        self.client.force_authenticate(self.recipient)
        url = reverse("accounts:invite-accept")
        response = self.client.post(url, {"token": str(invite.token)}, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        invite.refresh_from_db()
        self.assertEqual(invite.status, Invite.Status.EXPIRED)

    def test_already_accepted_invite_cannot_be_reused(self):
        invite = Invite.objects.create(
            family=self.family,
            email="recipient@example.com",
            role=FamilyMember.Role.MEMBER,
            invited_by=self.admin,
            status=Invite.Status.ACCEPTED,
            expires_at=timezone.now() + timedelta(days=7),
        )
        self.client.force_authenticate(self.recipient)
        url = reverse("accounts:invite-accept")
        response = self.client.post(url, {"token": str(invite.token)}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_invalid_token_returns_404(self):
        self.client.force_authenticate(self.recipient)
        url = reverse("accounts:invite-accept")
        response = self.client.post(url, {"token": str(uuid.uuid4())}, format="json")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)


class MemberManagementTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user(username="admin2", password="testpass123")
        self.member = User.objects.create_user(username="member2", password="testpass123")
        self.family = Family.objects.create(name="Rao Family", created_by=self.admin)
        self.admin_membership = FamilyMember.objects.create(
            family=self.family, user=self.admin, role=FamilyMember.Role.ADMIN
        )
        self.member_membership = FamilyMember.objects.create(
            family=self.family, user=self.member, role=FamilyMember.Role.MEMBER
        )

    def test_admin_can_remove_a_member(self):
        self.client.force_authenticate(self.admin)
        url = reverse("accounts:member-detail", args=[self.member_membership.id])
        response = self.client.delete(url)
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(FamilyMember.objects.filter(id=self.member_membership.id).exists())

    def test_non_admin_cannot_remove_a_member(self):
        self.client.force_authenticate(self.member)
        url = reverse("accounts:member-detail", args=[self.admin_membership.id])
        response = self.client.delete(url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_last_remaining_admin_cannot_be_removed(self):
        """Safety rule: a family must always keep at least one Admin."""
        self.client.force_authenticate(self.admin)
        url = reverse("accounts:member-detail", args=[self.admin_membership.id])
        response = self.client.delete(url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(FamilyMember.objects.filter(id=self.admin_membership.id).exists())


class FamilyTreeTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user(username="admin3", password="testpass123")
        self.outsider = User.objects.create_user(username="outsider3", password="testpass123")
        self.family = Family.objects.create(name="Nair Family", created_by=self.admin)
        FamilyMember.objects.create(family=self.family, user=self.admin, role=FamilyMember.Role.ADMIN)

    def test_member_can_view_family_tree(self):
        self.client.force_authenticate(self.admin)
        url = reverse("accounts:family-tree", args=[self.family.id])
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("members", response.data)
        self.assertIn("relationships", response.data)

    def test_non_member_cannot_view_family_tree(self):
        self.client.force_authenticate(self.outsider)
        url = reverse("accounts:family-tree", args=[self.family.id])
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)