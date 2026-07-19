from django.contrib import admin

from .models import ConsentAuditLog, ConsentRecord


@admin.register(ConsentAuditLog)
class ConsentAuditLogAdmin(admin.ModelAdmin):
    list_display = ["timestamp", "consent_record", "action", "actor", "ip_address", "previous_status", "new_status"]
    readonly_fields = [f.name for f in ConsentAuditLog._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


admin.site.register(ConsentRecord)