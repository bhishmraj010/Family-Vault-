from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("", views.FamilyCreateView.as_view(), name="family-create"),
    path("mine/", views.MyFamiliesListView.as_view(), name="my-families"),
    path("invite/", views.InviteCreateView.as_view(), name="invite-create"),
    path("invite/accept/", views.InviteAcceptView.as_view(), name="invite-accept"),
    path("<uuid:family_id>/members/", views.FamilyMemberListView.as_view(), name="family-members"),
    path("members/<uuid:pk>/", views.FamilyMemberDetailView.as_view(), name="member-detail"),
    path("relationships/", views.FamilyRelationshipCreateView.as_view(), name="relationship-create"),
    path("<uuid:family_id>/tree/", views.FamilyTreeView.as_view(), name="family-tree"),
]