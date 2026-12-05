from rest_framework import serializers
from .models import Opportunity


class OpportunitySerializer(serializers.ModelSerializer):
    category = serializers.CharField(source="category.name", read_only=True)
    kind_label = serializers.CharField(source="get_kind_display", read_only=True)
    verification_label = serializers.CharField(source="get_verification_display", read_only=True)

    class Meta:
        model = Opportunity
        fields = [
            "id", "title", "slug", "organisation", "summary", "description",
            "category", "kind", "kind_label", "location", "country", "is_remote",
            "work_mode", "is_paid", "salary_or_benefit", "experience_level",
            "source_name", "source_url", "application_url", "published_at",
            "deadline", "last_checked_at", "verification", "verification_label",
        ]
