from datetime import timedelta
from .tasks import check_expiring_consent_verifications
from django.conf import settings
from django.core.mail import send_mail
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, permissions, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import FamilyMember

from .models import ConsentRecord
from .permissions import HasMemoryUseConsent
from .serializers import (
    ConsentAuditLogSerializer,
    ConsentObjectionSerializer,
    ConsentRecordCreateSerializer,
    ConsentRecordSerializer,
    ConsentRevokeSerializer,
    ConsentVerifySerializer,
)
from .services import get_feature_gates


def _get_client_meta(request):
    """FR-2.5: extracts IP + device (user agent) from the request for audit logging."""
    x_forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR")
    ip_address = x_forwarded_for.split(",")[0].strip() if x_forwarded_for else request.META.get("REMOTE_ADDR")
    user_agent = request.META.get("HTTP_USER_AGENT", "")
    return ip_address, user_agent


def _finalize_expired_objection_windows(queryset):
    """
    FR-2.3: Lazily auto-grants any PENDING posthumous_family record whose
    7-day objection window has passed without an objection. Runs on read
    so no separate scheduler is required for local dev; a Celery beat
    task can call the same logic periodically in production.
    """
    expired = queryset.filter(
        consent_type=ConsentRecord.ConsentType.POSTHUMOUS_FAMILY,
        status=ConsentRecord.Status.PENDING,
        objection_window_ends_at__lte=timezone.now(),
    )
    for record in expired:
        record.transition_to(ConsentRecord.Status.GRANTED)


class ConsentRequestCreateView(generics.CreateAPIView):
    """
    FR-2.1: Captures a consent form (creates a PENDING ConsentRecord).
    FR-2.2: living_subject / voice / video -> sends a verification email immediately.
    FR-2.3: posthumous_family -> opens a 7-day objection window; if no
    objection is raised before it closes, the record auto-grants.
    FR-7.2 (enter): posthumous_family also notifies family members that
    the objection window has opened.
    """
    serializer_class = ConsentRecordCreateSerializer
    permission_classes = [permissions.IsAuthenticated]

    def perform_create(self, serializer):
        family = serializer.validated_data["family"]
        subject_member = serializer.validated_data["subject_member"]

        is_admin = FamilyMember.objects.filter(
            family=family, user=self.request.user, role=FamilyMember.Role.ADMIN
        ).exists()
        if not is_admin:
            raise PermissionDenied("Only a Family Admin can request consent.")

        if subject_member.family_id != family.id:
            raise PermissionDenied("subject_member must belong to the given family.")

        consent = serializer.save(requested_by=self.request.user)

        if consent.consent_type in (
            ConsentRecord.ConsentType.LIVING_SUBJECT,
            ConsentRecord.ConsentType.VOICE,
            ConsentRecord.ConsentType.VIDEO,
        ):
            self._send_verification(consent)
        elif consent.consent_type == ConsentRecord.ConsentType.POSTHUMOUS_FAMILY:
            self._open_objection_window(consent)

    def _send_verification(self, consent):
        consent.verification_sent_at = timezone.now()
        consent.verification_expires_at = timezone.now() + timedelta(hours=48)
        consent.save()

        subject_user = consent.subject_member.user
        verify_link = (
            f"{getattr(settings, 'FRONTEND_BASE_URL', 'http://localhost:8000')}"
            f"/consent/verify/{consent.verification_token}/"
        )
        send_mail(
            subject="Please confirm: your memories are being added to Family Legacy Vault",
            message=(
                f"Someone in your family wants to record your memories for Family Legacy Vault.\n"
                f"Consent type requested: {consent.get_consent_type_display()}\n"
                f"Confirm you consent to this by visiting: {verify_link}\n"
                f"This link expires in 48 hours. If this wasn't expected, you can ignore this email."
            ),
            from_email=getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@familylegacyvault.local"),
            recipient_list=[subject_user.email] if subject_user.email else [],
            fail_silently=True,
        )

    def _open_objection_window(self, consent):
        consent.objection_window_ends_at = timezone.now() + timedelta(days=7)
        consent.save()

        family_emails = list(
            FamilyMember.objects.filter(family=consent.family)
            .exclude(user__email="")
            .values_list("user__email", flat=True)
        )
        send_mail(
            subject=f"Objection window open: posthumous persona for {consent.subject_member}",
            message=(
                f"A posthumous persona consent request was opened for {consent.subject_member} "
                f"in the '{consent.family.name}' family.\n"
                f"Any family member can object within 7 days "
                f"(by {consent.objection_window_ends_at:%d %b %Y, %H:%M UTC}). "
                f"If no one objects, consent will be automatically granted."
            ),
            from_email=getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@familylegacyvault.local"),
            recipient_list=family_emails,
            fail_silently=True,
        )

        from apps.notifications.services import notify_objection_window_opened
        notify_objection_window_opened(consent)


class ConsentVerifyView(APIView):
    """FR-2.2/FR-2.6/FR-2.7: The subject confirms consent themself via the emailed token."""
    permission_classes = [permissions.IsAuthenticated]
    throttle_scope = "token_verify"

    def post(self, request):
        serializer = ConsentVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        token = serializer.validated_data["token"]

        consent = get_object_or_404(ConsentRecord, verification_token=token)

        if consent.consent_type not in (
            ConsentRecord.ConsentType.LIVING_SUBJECT,
            ConsentRecord.ConsentType.VOICE,
            ConsentRecord.ConsentType.VIDEO,
        ):
            return Response({"detail": "This consent record does not use email verification."}, status=status.HTTP_400_BAD_REQUEST)
        if consent.subject_member.user_id != request.user.id:
            raise PermissionDenied("Only the subject themself can verify this consent.")
        if consent.status != ConsentRecord.Status.PENDING:
            return Response({"detail": f"Consent is already '{consent.status}'."}, status=status.HTTP_400_BAD_REQUEST)
        if consent.verification_expires_at and consent.verification_expires_at < timezone.now():
            consent.transition_to(ConsentRecord.Status.EXPIRED)
            return Response({"detail": "Verification link has expired."}, status=status.HTTP_400_BAD_REQUEST)

        ip_address, user_agent = _get_client_meta(request)
        consent.transition_to(
            ConsentRecord.Status.GRANTED, actor=request.user, ip_address=ip_address, user_agent=user_agent
        )
        return Response({"detail": "Consent verified and granted."}, status=status.HTTP_200_OK)


class ConsentObjectionView(APIView):
    """
    FR-2.3: Any member of the family may object to a posthumous_family
    consent request while its 7-day objection window is still open.
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = ConsentObjectionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        consent_id = serializer.validated_data["consent_id"]
        reason = serializer.validated_data.get("reason", "")

        consent = get_object_or_404(ConsentRecord, id=consent_id)

        if consent.consent_type != ConsentRecord.ConsentType.POSTHUMOUS_FAMILY:
            return Response({"detail": "Objections only apply to posthumous_family consent."}, status=status.HTTP_400_BAD_REQUEST)

        is_member = FamilyMember.objects.filter(family=consent.family, user=request.user).exists()
        if not is_member:
            raise PermissionDenied("Only members of this family can object.")

        if consent.status != ConsentRecord.Status.PENDING:
            return Response({"detail": f"Consent is already '{consent.status}'; cannot object."}, status=status.HTTP_400_BAD_REQUEST)

        if consent.objection_window_ends_at and consent.objection_window_ends_at < timezone.now():
            consent.transition_to(ConsentRecord.Status.GRANTED)
            return Response({"detail": "Objection window has already closed; consent was auto-granted."}, status=status.HTTP_400_BAD_REQUEST)

        if reason:
            consent.notes = (consent.notes + "\n" if consent.notes else "") + f"Objection by user {request.user.id}: {reason}"

        ip_address, user_agent = _get_client_meta(request)
        consent.transition_to(
            ConsentRecord.Status.OBJECTED, actor=request.user, ip_address=ip_address, user_agent=user_agent
        )
        return Response({"detail": "Objection recorded. This consent request has been stopped."}, status=status.HTTP_200_OK)


class ConsentRevokeView(APIView):
    """
    FR-2.4: Revokes a GRANTED consent record with immediate effect —
    no caching, no delay. Only the person who granted it (the living
    subject themself) or that family's Admin may revoke.
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = ConsentRevokeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        consent_id = serializer.validated_data["consent_id"]
        reason = serializer.validated_data.get("reason", "")

        consent = get_object_or_404(ConsentRecord, id=consent_id)

        is_granter = consent.granted_by_id == request.user.id
        is_admin = FamilyMember.objects.filter(
            family=consent.family, user=request.user, role=FamilyMember.Role.ADMIN
        ).exists()
        if not (is_granter or is_admin):
            raise PermissionDenied("Only the person who granted this consent, or a Family Admin, can revoke it.")

        if consent.status != ConsentRecord.Status.GRANTED:
            return Response(
                {"detail": f"Consent is '{consent.status}', not 'granted'; nothing to revoke."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if reason:
            consent.notes = (consent.notes + "\n" if consent.notes else "") + f"Revoked by user {request.user.id}: {reason}"

        ip_address, user_agent = _get_client_meta(request)
        consent.transition_to(ConsentRecord.Status.REVOKED, ip_address=ip_address, user_agent=user_agent)

        # FR-2.4: immediate effect — no cache to invalidate yet (no caching
        # layer sits in front of consent checks), so the change is already
        # live for every subsequent request the instant this save() commits.

        return Response({"detail": "Consent revoked. This takes effect immediately."}, status=status.HTTP_200_OK)


class FamilyConsentListView(generics.ListAPIView):
    """Lists all consent records for a family — visible only to that family's own members."""
    serializer_class = ConsentRecordSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        family_id = self.kwargs["family_id"]
        is_member = FamilyMember.objects.filter(family_id=family_id, user=self.request.user).exists()
        if not is_member:
            raise PermissionDenied("You are not a member of this family.")
        qs = ConsentRecord.objects.filter(family_id=family_id)
        _finalize_expired_objection_windows(qs)
        return qs.order_by("-created_at")


class SubjectConsentStatusView(generics.ListAPIView):
    """Lists consent records for a single subject_member (used by other modules to check gating)."""
    serializer_class = ConsentRecordSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        subject_member_id = self.kwargs["subject_member_id"]
        subject_member = FamilyMember.objects.filter(id=subject_member_id).first()
        if subject_member is None:
            return ConsentRecord.objects.none()

        is_member = FamilyMember.objects.filter(
            family=subject_member.family, user=self.request.user
        ).exists()
        if not is_member:
            raise PermissionDenied("You are not a member of this family.")

        qs = ConsentRecord.objects.filter(subject_member_id=subject_member_id)
        _finalize_expired_objection_windows(qs)
        return qs.order_by("-created_at")


class SubjectFeatureGateView(APIView):
    """
    FR-2.6/FR-2.7: Tells other modules (e.g. persona_chat) whether Voice
    Chat / Video Chat may be enabled for a subject. Both must be
    individually granted and currently active (not revoked/expired) —
    granting one never implies the other, and neither implies memory
    use is allowed if that consent was separately revoked.
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, subject_member_id):
        subject_member = get_object_or_404(FamilyMember, id=subject_member_id)

        is_member = FamilyMember.objects.filter(
            family=subject_member.family, user=request.user
        ).exists()
        if not is_member:
            raise PermissionDenied("You are not a member of this family.")

        gates = get_feature_gates(subject_member)
        return Response({"subject_member": str(subject_member.id), **gates})


class MemoryUploadGateCheckView(APIView):
    """
    Day 18 demo: proves the consent-gating permission actually blocks a
    request. Sujal's real Memory Upload view (apps/memories) will add
    `HasMemoryUseConsent` to its own permission_classes the same way —
    this endpoint exists purely to verify the enforcement mechanism
    itself works, ahead of that module being built.
    """
    permission_classes = [permissions.IsAuthenticated, HasMemoryUseConsent]

    def post(self, request, subject_member_id):
        return Response({"detail": "Consent check passed — memory upload would proceed here."})


class FamilyAuditLogListView(generics.ListAPIView):
    """
    FR-8.1: Filterable audit log viewer for a family — Admin-only, since
    this is a sensitive who/what/when trail. Supports query params:
    ?action=objected&actor=3&date_from=2026-07-01&date_to=2026-07-31
    """
    serializer_class = ConsentAuditLogSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        from .models import ConsentAuditLog

        family_id = self.kwargs["family_id"]
        is_admin = FamilyMember.objects.filter(
            family_id=family_id, user=self.request.user, role=FamilyMember.Role.ADMIN
        ).exists()
        if not is_admin:
            raise PermissionDenied("Only a Family Admin can view the audit log.")

        qs = ConsentAuditLog.objects.filter(consent_record__family_id=family_id)

        action = self.request.query_params.get("action")
        if action:
            qs = qs.filter(action=action)

        actor = self.request.query_params.get("actor")
        if actor:
            qs = qs.filter(actor_id=actor)

        date_from = self.request.query_params.get("date_from")
        if date_from:
            qs = qs.filter(timestamp__date__gte=date_from)

        date_to = self.request.query_params.get("date_to")
        if date_to:
            qs = qs.filter(timestamp__date__lte=date_to)

        return qs.order_by("-timestamp")
    
class TriggerExpiryCheckView(APIView):
    """
    Day 29 manual trigger: runs the expiring-consent check on demand
    (staff-only), since no Celery Beat schedule exists yet to run it
    automatically. Kept until periodic scheduling is set up alongside
    the Kubernetes deployment work.
    """
    permission_classes = [permissions.IsAdminUser]

    def post(self, request):
        result = check_expiring_consent_verifications()
        return Response({"detail": result})