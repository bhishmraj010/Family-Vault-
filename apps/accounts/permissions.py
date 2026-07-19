from rest_framework import permissions

from .models import FamilyMember


class IsFamilyAdmin(permissions.BasePermission):
    """
    Object-level permission: request.user must be an Admin of the
    object's family (SRS 3.1, FR-1.3).
    """
    message = "Only a Family Admin can perform this action."

    def has_object_permission(self, request, view, obj):
        family = obj if hasattr(obj, "members") else getattr(obj, "family", None)
        if family is None:
            return False
        return FamilyMember.objects.filter(
            family=family, user=request.user, role=FamilyMember.Role.ADMIN
        ).exists()