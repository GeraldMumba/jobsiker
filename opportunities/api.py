from django.db.models import F, Q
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
        queryset = (
            Opportunity.objects.filter(status=Opportunity.Status.PUBLISHED)
            .filter(Q(deadline__isnull=True) | Q(deadline__gt=timezone.now()))
            .select_related("category")
        )
        params = self.request.query_params
        query = params.get("q", "").strip()
        kind = params.get("kind", "").strip()
        country = params.get("country", "").strip()
        category = params.get("category", "").strip()
        mode = params.get("mode", "").strip()
        paid = params.get("paid", "").strip()
        sort = params.get("sort", "").strip()

        if query:
            queryset = queryset.filter(
                Q(title__icontains=query)
                | Q(organisation__icontains=query)
                | Q(summary__icontains=query)
                | Q(description__icontains=query)
                | Q(location__icontains=query)
            )
        if kind in Opportunity.Kind.values:
            queryset = queryset.filter(kind=kind)
        if country:
            queryset = queryset.filter(Q(country__icontains=country) | Q(location__icontains=country))
        if category:
            queryset = queryset.filter(category__slug=category)
        if mode == "remote":
            queryset = queryset.filter(Q(is_remote=True) | Q(work_mode=Opportunity.WorkMode.REMOTE))
        elif mode in {Opportunity.WorkMode.ONSITE, Opportunity.WorkMode.HYBRID}:
            queryset = queryset.filter(work_mode=mode)
        if paid == "true":
            queryset = queryset.filter(is_paid=True)
        elif paid == "false":
            queryset = queryset.filter(is_paid=False)

        if sort == "newest":
            queryset = queryset.order_by("-published_at", "-created_at")
        elif sort == "deadline_soon":
            queryset = queryset.order_by(F("deadline").asc(nulls_last=True), "-published_at")
        return queryset
