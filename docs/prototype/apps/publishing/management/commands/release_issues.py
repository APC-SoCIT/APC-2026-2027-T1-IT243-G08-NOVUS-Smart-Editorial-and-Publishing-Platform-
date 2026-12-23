"""
Publishes scheduled issues whose time has come:

    python manage.py release_issues

Normally run by POST /api/scheduler/release-issues/ every few minutes.
"""
from django.core.management.base import BaseCommand

from apps.publishing.services import release_due_issues


class Command(BaseCommand):
    help = "Publish scheduled issues whose release time has passed."

    def handle(self, *args, **options):
        released = release_due_issues()
        self.stdout.write(
            f"Released: {', '.join(f'#{n}' for n in released)}" if released
            else "No issue is due.")
