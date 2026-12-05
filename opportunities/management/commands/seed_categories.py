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
    ("Public Service & Administration", "Administration, human resources and public-sector operations.", "▤", 10),
    ("Law & Governance", "Legal affairs, governance and policy-related opportunities.", "⚖", 11),
    ("Humanitarian & Development", "Humanitarian response, peacebuilding and development programmes.", "◇", 12),
    ("Logistics & Transport", "Supply chain, logistics, aviation operations and transport roles.", "⇄", 13),
    ("Environment & Sustainability", "Environmental affairs, climate and sustainability opportunities.", "♧", 14),
    ("Security & Safety", "Security, safety, protection and related roles.", "⬡", 15),
    ("Other Opportunities", "Useful opportunities across every other field.", "✦", 16),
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
