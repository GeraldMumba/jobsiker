from django.urls import path
from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("signup/", views.signup, name="signup"),
    path("opportunities/", views.opportunity_list, name="opportunity_list"),
    path("opportunities/<slug:slug>/", views.opportunity_detail, name="opportunity_detail"),
    path("categories/<slug:slug>/", views.category_detail, name="category_detail"),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("saved/", views.saved_opportunities, name="saved_opportunities"),
    path("applications/", views.application_list, name="application_list"),
    path("opportunities/<slug:slug>/save/", views.toggle_bookmark, name="toggle_bookmark"),
    path("opportunities/<slug:slug>/track/", views.track_application, name="track_application"),
    path("applications/<int:pk>/update/", views.update_application, name="update_application"),
    path("applications/<int:pk>/delete/", views.delete_application, name="delete_application"),
    path("profile/", views.profile, name="profile"),
]
