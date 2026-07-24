from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, mixins, permissions, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Family, FamilyMember, FamilyRelationship, Invite
from .permissions import IsFamilyAdmin
from .serializers import (
    FamilyMemberSerializer,
    FamilyRelationshipSerializer,
    FamilySerializer,
    FamilyTreeSerializer,
    InviteAcceptSerializer,
    InviteCreateSerializer,
)


class FamilyCreateView(generics.CreateAPIView):
    """FR-1.1: Family workspace creation. Creator auto-becomes Admin (FR-1.3)."""
    queryset = Family.objects.all()
    serializer_class = FamilySerializer
    permission_classes = [permissions.IsAuthenticated]

    def perform_create(self, serializer):
        family = serializer.save(created_by=self.request.user)
        FamilyMember.objects.create(
            family=family, user=self.request.user, role=FamilyMember.Role.ADMIN
        )


class MyFamiliesListView(generics.ListAPIView):
    """Lists the families the logged-in user belongs to."""
    serializer_class = FamilySerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return Family.objects.filter(members__user=self.request.user)


class InviteCreateView(generics.CreateAPIView):
    """FR-1.2: Invite-member flow. Only that family's Admin may invite."""
    serializer_class = InviteCreateSerializer
    permission_classes = [permissions.IsAuthenticated]

    def perform_create(self, serializer):
        family = serializer.validated_data["family"]
        is_admin = FamilyMember.objects.filter(
            family=family, user=self.request.user, role=FamilyMember.Role.ADMIN
        ).exists()
        if not is_admin:
            raise PermissionDenied("Only a Family Admin can invite members.")

        invite = serializer.save(
            invited_by=self.request.user,
            expires_at=timezone.now() + timedelta(days=7),
        )
        invite_link = f"{getattr(settings, 'FRONTEND_BASE_URL', 'http://localhost:8000')}/invite/{invite.token}/"
        send_mail(
            subject=f"You're invited to join {family.name} on Family Legacy Vault",
            message=f"Click the link to join: {invite_link}\nThis link expires in 7 days.",
            from_email=getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@familylegacyvault.local"),
            recipient_list=[invite.email],
            fail_silently=True,
        )


class InviteAcceptView(APIView):
    """
    FR-1.2: Recipient accepts an invite via its token, joining the family.
    Day 35: throttled — this accepts a bearer-token-like value (the
    invite token), so it's rate-limited as defense-in-depth even though
    the token's entropy already makes brute-forcing impractical.
    """
    permission_classes = [permissions.IsAuthenticated]
    throttle_scope = "token_verify"

    def post(self, request):
        serializer = InviteAcceptSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        token = serializer.validated_data["token"]

        invite = get_object_or_404(Invite, token=token)

        if invite.status != Invite.Status.PENDING:
            return Response({"detail": f"Invite is {invite.status}, not pending."}, status=status.HTTP_400_BAD_REQUEST)
        if invite.expires_at < timezone.now():
            invite.status = Invite.Status.EXPIRED
            invite.save()
            return Response({"detail": "Invite has expired."}, status=status.HTTP_400_BAD_REQUEST)

        FamilyMember.objects.get_or_create(
            family=invite.family, user=request.user, defaults={"role": invite.role}
        )
        invite.status = Invite.Status.ACCEPTED
        invite.save()
        return Response({"detail": f"Joined {invite.family.name} as {invite.role}."}, status=status.HTTP_200_OK)


class FamilyMemberListView(generics.ListAPIView):
    """FR-1.3: Lists a family's members — visible only to that family's own members."""
    serializer_class = FamilyMemberSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        family_id = self.kwargs["family_id"]
        is_member = FamilyMember.objects.filter(family_id=family_id, user=self.request.user).exists()
        if not is_member:
            raise PermissionDenied("You are not a member of this family.")
        return FamilyMember.objects.filter(family_id=family_id)


class FamilyMemberDetailView(mixins.UpdateModelMixin, mixins.DestroyModelMixin, generics.GenericAPIView):
    """
    FR-1.3: Only a Family Admin may change a member's role (PATCH) or
    remove a member (DELETE). The last remaining Admin cannot be removed.
    """
    queryset = FamilyMember.objects.all()
    serializer_class = FamilyMemberSerializer
    permission_classes = [permissions.IsAuthenticated, IsFamilyAdmin]

    def patch(self, request, *args, **kwargs):
        return self.partial_update(request, *args, **kwargs)

    def delete(self, request, *args, **kwargs):
        return self.destroy(request, *args, **kwargs)

    def perform_destroy(self, instance):
        if instance.role == FamilyMember.Role.ADMIN:
            other_admins = FamilyMember.objects.filter(
                family=instance.family, role=FamilyMember.Role.ADMIN
            ).exclude(pk=instance.pk)
            if not other_admins.exists():
                raise PermissionDenied("Cannot remove the last remaining Admin of a family.")
        instance.delete()


class FamilyRelationshipCreateView(generics.CreateAPIView):
    """FR-1.4: Only a Family Admin may add relationships to the tree."""
    serializer_class = FamilyRelationshipSerializer
    permission_classes = [permissions.IsAuthenticated]

    def perform_create(self, serializer):
        family = serializer.validated_data["family"]
        is_admin = FamilyMember.objects.filter(
            family=family, user=self.request.user, role=FamilyMember.Role.ADMIN
        ).exists()
        if not is_admin:
            raise PermissionDenied("Only a Family Admin can edit the family tree.")
        serializer.save()


class FamilyTreeView(generics.GenericAPIView):
    """FR-1.4: Visual tree data — members (nodes) + relationships (edges)."""
    serializer_class = FamilyTreeSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, family_id):
        is_member = FamilyMember.objects.filter(family_id=family_id, user=request.user).exists()
        if not is_member:
            raise PermissionDenied("You are not a member of this family.")

        data = {
            "members": FamilyMember.objects.filter(family_id=family_id),
            "relationships": FamilyRelationship.objects.filter(family_id=family_id),
        }
        serializer = self.get_serializer(data)
        return Response(serializer.data)