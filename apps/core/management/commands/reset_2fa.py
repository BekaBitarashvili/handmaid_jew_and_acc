"""Remove a staff member's two-step sign-in (lost phone and no backup codes left).

    uv run python manage.py reset_2fa <username>

Their next sign-in with the password leads straight to the setup page again. The owner is
emailed about every reset.
"""

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django_otp.plugins.otp_static.models import StaticDevice
from django_otp.plugins.otp_totp.models import TOTPDevice

from apps.core.admin_security import notify_owner


class Command(BaseCommand):
    help = "Remove a user's authenticator and backup codes, so they set them up again."

    def add_arguments(self, parser):
        parser.add_argument("username")

    def handle(self, *args, username: str, **options):
        user = get_user_model().objects.filter(username=username).first()
        if user is None:
            raise CommandError(f"No user called {username!r}.")
        with transaction.atomic():
            totp, _ = TOTPDevice.objects.filter(user=user).delete()
            static, _ = StaticDevice.objects.filter(user=user).delete()
            notify_owner("reset", username=username)
        self.stdout.write(
            self.style.SUCCESS(
                f"Two-step sign-in removed for {username} ({totp} authenticator, "
                f"{static} backup set). They set it up again at the next sign-in."
            )
        )
