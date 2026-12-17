from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from guidance.services.model_registry import train_and_register


class Command(BaseCommand):
    help = "Train the quiz pass predictor for active users (users without enough quiz history are skipped)."

    def add_arguments(self, parser):
        parser.add_argument("--user", help="Email of a single user to train for.")

    def handle(self, *args, **options):
        User = get_user_model()
        users = User.objects.filter(is_active=True)
        email = options.get("user")
        if email:
            users = users.filter(email__iexact=email.strip())
            if not users.exists():
                raise CommandError(f"No active user with email {email!r}.")
        for user in users.iterator():
            report = train_and_register(user)
            detail = f" (v{report.version.version})" if report.version else ""
            self.stdout.write(f"{user.email}: {report.status}{detail}")
        self.stdout.write(self.style.SUCCESS("Done."))