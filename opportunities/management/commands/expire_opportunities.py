from django.core.management.base import BaseCommand
from django.utils import timezone
from opportunities.models import Opportunity


class Command(BaseCommand):
    help = "Mark published opportunities with past deadlines as expired."

    def handle(self, *args, **options):
        count = Opportunity.objects.filter(
            status=Opportunity.Status.PUBLISHED,
            deadline__isnull=False,
            deadline__lte=timezone.now(),
        ).update(status=Opportunity.Status.EXPIRED, updated_at=timezone.now())
        self.stdout.write(self.style.SUCCESS(f"Expired {count} opportunity listing(s)."))
