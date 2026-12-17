from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from guidance.services.recommendations import refresh_recommendations


class Command(BaseCommand):
    help = "Regenerate guidance (weak areas and revision recommendations) for all active users, or one user."

    def add_arguments(self, parser):
        parser.add_argument("--user", help="Email of a single user to refresh.")

    def handle(self, *args, **options):
        User = get_user_model()
        users = User.objects.filter(is_active=True)
        email = options.get("user")
        if email:
            users = users.filter(email__iexact=email.strip())
            if not users.exists():
                raise CommandError(f"No active user with email {email!r}.")
        count = 0
        for user in users.iterator():
            result = refresh_recommendations(user)
            self.stdout.write(f"{user.email}: {result.weak} weak, {result.revise} to revise")
            count += 1
        self.stdout.write(self.style.SUCCESS(f"Refreshed guidance for {count} user(s)."))