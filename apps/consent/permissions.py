from rest_framework import permissions

from apps.accounts.models import FamilyMember

from .services import get_feature_gates


class BaseConsentGatePermission(permissions.BasePermission):
    """
    FR-2.6/FR-2.7/Day-18: base class for enforcing consent at the API
    layer. Any view that touches a specific subject_member's memories,
    voice, or video should add one of the concrete subclasses below to
    its permission_classes — the request is rejected with 403 before
    the view body ever runs if the required consent isn't granted.

    Looks for the subject in this order: URL kwarg `subject_member_id`,
    then the request body's `subject_member` field.
    """
    gate_key = None
    message = "Required consent has not been granted for this subject."

    def has_permission(self, request, view):
        subject_member_id = view.kwargs.get("subject_member_id") or request.data.get("subject_member")
        if not subject_member_id:
            return False

        subject_member = FamilyMember.objects.filter(id=subject_member_id).first()
        if subject_member is None:
            return False

        # Only family members may even ask about this subject's consent status.
        if not FamilyMember.objects.filter(family=subject_member.family, user=request.user).exists():
            return False

        gates = get_feature_gates(subject_member)
        return gates.get(self.gate_key, False)


class HasMemoryUseConsent(BaseConsentGatePermission):
    gate_key = "memory_use_enabled"
    message = "This subject's memories cannot be used yet — consent has not been granted."


class HasVoiceChatConsent(BaseConsentGatePermission):
    gate_key = "voice_chat_enabled"
    message = "Voice Chat is not enabled for this subject — Voice Consent has not been granted."


class HasVideoChatConsent(BaseConsentGatePermission):
    gate_key = "video_chat_enabled"
    message = "Video Chat is not enabled for this subject — Video Consent has not been granted."