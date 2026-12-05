from django.contrib import admin
from django.urls import include, path
from rest_framework.routers import DefaultRouter
from opportunities.api import OpportunityReadOnlyViewSet

api_router = DefaultRouter()
api_router.register("opportunities", OpportunityReadOnlyViewSet, basename="api-opportunity")

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/", include("django.contrib.auth.urls")),
    path("api/", include(api_router.urls)),
    path("", include("opportunities.urls")),
]
