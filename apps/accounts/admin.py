from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User, Family, FamilyMember, Invite
from .models import User, Family, FamilyMember, Invite, FamilyRelationship

admin.site.register(User, UserAdmin)
admin.site.register(Family)
admin.site.register(FamilyMember)
admin.site.register(Invite)
admin.site.register(FamilyRelationship)