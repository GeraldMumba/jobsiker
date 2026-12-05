from django.db.models import Q
from django.utils import timezone
from rest_framework import viewsets
from rest_framework.permissions import AllowAny
from .models import Opportunity
from .serializers import OpportunitySerializer


class OpportunityReadOnlyViewSet(viewsets.ReadOnlyModelViewSet):
    """Public read-only opportunity directory API."""
    serializer_class = OpportunitySerializer
    permission_classes = [AllowAny]

    def get_queryset(self):
        queryset = Opportunity.objects.filter(status=Opportunity.Status.PUBLISHED).filter(
            Q(deadline__isnull=True) | Q(deadline__gt=timezone.now())
        ).select_related("category")
        params = self.request.query_params
        query = params.get("q", "").strip()
        kind = params.get("kind", "").strip()
        country = params.get("country", "").strip()
        category = params.get("category", "").strip()
        if query:
            queryset = queryset.filter(
                Q(title__icontains=query) | Q(organisation__icontains=query) |
                Q(summary__icontains=query) | Q(description__icontains=query)
            )
        if kind in Opportunity.Kind.values:
            queryset = queryset.filter(kind=kind)
        if country:
            queryset = queryset.filter(country__icontains=country)
        if category:
            queryset = queryset.filter(category__slug=category)
        return queryset
