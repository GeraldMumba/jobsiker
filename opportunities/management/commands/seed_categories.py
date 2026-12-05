from django.core.management.base import BaseCommand
from opportunities.models import Category


CATEGORIES = [
    ("Computer Science & IT", "Software, data, cybersecurity, AI and technology roles.", "⌘", 1),
    ("Engineering", "Engineering roles, placements and technical programmes.", "⚙", 2),
    ("Healthcare & Nursing", "Healthcare, nursing, clinical and public health opportunities.", "✚", 3),
    ("Business & Finance", "Business, accounting, economics and finance opportunities.", "◈", 4),
    ("Education & Research", "Teaching, academic, research and learning opportunities.", "✎", 5),
    ("Internships & Graduate", "Student placements, attachments and graduate programmes.", "↗", 6),
    ("Scholarships & Grants", "Study funding, fellowships, grants and bursaries.", "✧", 7),
    ("Hackathons & Competitions", "Buildathons, innovation challenges and competitions.", "⚡", 8),
    ("Events & Conferences", "Workshops, conferences, meetups and networking.", "◎", 9),
    ("Other Opportunities", "Useful opportunities across every other field.", "✦", 10),
]


class Command(BaseCommand):
    help = "Create or update JobSiker's starter opportunity categories."

    def handle(self, *args, **options):
        for name, description, icon, order in CATEGORIES:
            Category.objects.update_or_create(
                name=name,
                defaults={"description": description, "icon": icon, "sort_order": order, "is_active": True},
            )
        self.stdout.write(self.style.SUCCESS(f"Ready: {len(CATEGORIES)} categories."))
