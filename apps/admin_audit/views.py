from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import TemplateView
import redis
from django.conf import settings
from django.db import connection
from django.utils import timezone
from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView
from django.db import transaction
from config.celery import app as celery_app
import json

from django.http import HttpResponse
from django.core.serializers.json import DjangoJSONEncoder
from rest_framework.exceptions import PermissionDenied

from apps.accounts.models import Family, FamilyMember, FamilyRelationship, Invite
from apps.consent.models import ConsentAuditLog, ConsentRecord


class ConsentDashboardView(LoginRequiredMixin, TemplateView):
    """
    Day 21: Admin dashboard for viewing a family's consent records.
    Server-rendered shell; the table itself is populated client-side via
    Ajax against the existing /api/consent/family/<id>/ endpoint (FR-8.1).
    """
    template_name = "admin_audit/consent_dashboard.html"
    login_url = "/admin/login/"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["family_id"] = self.kwargs["family_id"]
        return context
    
class AuditLogDashboardView(LoginRequiredMixin, TemplateView):
    """Day 22: Filterable audit log viewer for a family (FR-8.1)."""
    template_name = "admin_audit/audit_log_dashboard.html"
    login_url = "/admin/login/"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["family_id"] = self.kwargs["family_id"]
        return context
class SystemHealthView(APIView):
    """
    FR-8.2: Monitoring for the transcription queue (Celery/Redis) and
    general system performance. Staff-only — exposes infra internals.
    """
    permission_classes = [permissions.IsAdminUser]

    def get(self, request):
        return Response({
            "checked_at": timezone.now().isoformat(),
            "database": self._check_database(),
            "redis": self._check_redis(),
            "celery": self._check_celery(),
        })

    def _check_database(self):
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
            return {"status": "ok"}
        except Exception as e:
            return {"status": "error", "detail": str(e)}

    def _check_redis(self):
        try:
            r = redis.Redis.from_url(getattr(settings, "REDIS_URL", "redis://redis:6379/2"))
            r.ping()
            return {"status": "ok"}
        except Exception as e:
            return {"status": "error", "detail": str(e)}

    def _check_celery(self):
        try:
            inspect = celery_app.control.inspect(timeout=2)
            active = inspect.active() or {}
            reserved = inspect.reserved() or {}
            stats = inspect.stats() or {}

            worker_names = list(stats.keys())
            active_count = sum(len(v) for v in active.values())
            reserved_count = sum(len(v) for v in reserved.values())

            queue_length = None
            try:
                r = redis.Redis.from_url(getattr(settings, "CELERY_BROKER_URL", "redis://redis:6379/0"))
                queue_length = r.llen("celery")
            except Exception:
                queue_length = None

            return {
                "status": "ok" if worker_names else "no_workers",
                "workers_online": len(worker_names),
                "worker_names": worker_names,
                "active_tasks": active_count,
                "reserved_tasks": reserved_count,
                "queue_backlog": queue_length,
            }
        except Exception as e:
            return {"status": "error", "detail": str(e)}


class SystemHealthDashboardView(LoginRequiredMixin, TemplateView):
    """Day 24: Live dashboard for the health check above."""
    template_name = "admin_audit/system_health_dashboard.html"
    login_url = "/admin/login/"

class FamilyDataExportView(APIView):
    """
    FR-8.3: Full family-data export — everything this family has stored,
    as a single downloadable JSON file. Family Admin-only.
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, family_id):
        family = Family.objects.filter(id=family_id).first()
        if family is None:
            return Response({"detail": "Family not found."}, status=404)

        is_admin = FamilyMember.objects.filter(
            family=family, user=request.user, role=FamilyMember.Role.ADMIN
        ).exists()
        if not is_admin:
            raise PermissionDenied("Only a Family Admin can export this family's data.")

        data = {
            "export_generated_at": timezone.now().isoformat(),
            "family": {
                "id": str(family.id),
                "name": family.name,
                "created_by": family.created_by_id,
                "created_at": family.created_at,
                "updated_at": family.updated_at,
            },
            "members": list(
                FamilyMember.objects.filter(family=family).values(
                    "id", "user_id", "user__username", "user__email", "role", "joined_at"
                )
            ),
            "relationships": list(
                FamilyRelationship.objects.filter(family=family).values(
                    "id", "from_member_id", "to_member_id", "relation_type", "created_at"
                )
            ),
            "invites": list(
                Invite.objects.filter(family=family).values(
                    "id", "email", "role", "status", "invited_by_id", "created_at", "expires_at"
                )
            ),
            "consent_records": list(
                ConsentRecord.objects.filter(family=family).values(
                    "id", "subject_member_id", "consent_type", "status",
                    "requested_by_id", "granted_by_id", "created_at", "updated_at",
                    "responded_at", "objection_window_ends_at", "notes",
                )
            ),
            "consent_audit_log": list(
                ConsentAuditLog.objects.filter(consent_record__family=family).values(
                    "id", "consent_record_id", "action", "actor_id", "timestamp",
                    "ip_address", "user_agent", "previous_status", "new_status", "detail",
                )
            ),
            # NOTE: memories / persona_chat data (Sujal's track) will be added
            # here as "memories": [...] and "chat_sessions": [...] once those
            # apps have real models — this export structure is built to
            # extend with new top-level keys, not to be redesigned.
        }

        payload = json.dumps(data, cls=DjangoJSONEncoder, indent=2)
        filename = f"family-export-{family.name.lower().replace(' ', '-')}-{timezone.now():%Y%m%d-%H%M%S}.json"

        response = HttpResponse(payload, content_type="application/json")
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        return response
    
class FamilyDataDeletionView(APIView):
    """
    FR-8.3: Full family-data deletion — Family Admin-only, requires the
    exact family name as confirmation (to prevent accidental deletion).

    Design decision: this permanently deletes Family, FamilyMember,
    FamilyRelationship, and Invite records. It deliberately does NOT
    delete ConsentRecord or ConsentAuditLog rows — those become
    anonymized (family/subject links set to NULL) rather than erased,
    because destroying the very audit trail that proves consent was
    properly requested, granted, objected to, or revoked would defeat
    the purpose of having consent tracking at all. This mirrors how a
    bank keeps transaction records after an account is closed.
    """
    permission_classes = [permissions.IsAuthenticated]

    def delete(self, request, family_id):
        family = Family.objects.filter(id=family_id).first()
        if family is None:
            return Response({"detail": "Family not found."}, status=404)

        is_admin = FamilyMember.objects.filter(
            family=family, user=request.user, role=FamilyMember.Role.ADMIN
        ).exists()
        if not is_admin:
            raise PermissionDenied("Only a Family Admin can delete this family's data.")

        confirm_name = request.data.get("confirm_name", "")
        if confirm_name != family.name:
            return Response(
                {"detail": f"Confirmation failed. Send confirm_name exactly matching the family name ('{family.name}') to proceed."},
                status=400,
            )

        with transaction.atomic():
            # Revoke every currently-granted consent before anything is deleted,
            # so the audit trail reflects that this data was formally withdrawn,
            # not just silently orphaned.
            active_consents = ConsentRecord.objects.filter(
                family=family, status=ConsentRecord.Status.GRANTED
            )
            for consent in active_consents:
                consent.transition_to(
                    ConsentRecord.Status.REVOKED,
                    detail=f"Auto-revoked: family '{family.name}' data deletion requested by user {request.user.id}.",
                )

            member_count = FamilyMember.objects.filter(family=family).count()
            family_name = family.name
            family.delete()  # cascades FamilyMember, FamilyRelationship, Invite;
                              # ConsentRecord/ConsentAuditLog survive via SET_NULL

        return Response({
            "detail": f"Family '{family_name}' and its {member_count} member record(s) have been permanently deleted.",
            "consent_audit_trail": "Preserved (anonymized) for accountability — see FR-2.5.",
        }, status=200)