"""Admin hardening (SPEC §10): two-factor sign-in for every staff account, the login
lockout (django-axes) and the admin session timeout.

- Login: username + password + the 6-digit code from the authenticator app (or one of the
  backup codes). A wrong code counts as a failed login for the lockout.
- A staff account without an authenticator signs in with the password once and is sent
  straight to the setup page; nothing else in the admin opens until it is done.
- Lockout: 5 failures for the same username from the same IP lock that pair for 1 hour;
  the owner gets an email each time.
- Session: signed out of the admin after 60 minutes without admin activity and 12 hours
  after signing in, whatever happens. Only the sign-in is removed: the session (a cart in
  the same browser) stays.
"""

import logging
import time

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import BACKEND_SESSION_KEY, HASH_SESSION_KEY, SESSION_KEY
from django.contrib.auth.models import AnonymousUser
from django.contrib.auth.signals import user_logged_in, user_login_failed
from django.core.cache import cache
from django.db import transaction
from django.dispatch import receiver
from django.http import HttpRequest
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from django_otp import DEVICE_ID_SESSION_KEY, devices_for_user, match_token
from unfold.forms import AuthenticationForm as UnfoldAuthenticationForm
from unfold.widgets import BASE_INPUT_CLASSES

from .security import is_admin

logger = logging.getLogger(__name__)

LOGIN_AT_KEY = "admin_login_at"
LAST_SEEN_KEY = "admin_last_seen"


# --------------------------------------------------------------------------- sign-in form
class AdminLoginForm(UnfoldAuthenticationForm):
    """Password + code. The code is checked only after the password was right, and a wrong
    code is reported as a failed login (django-axes counts it)."""

    otp_token = forms.CharField(
        label=gettext_lazy("Code from the authenticator app"),
        required=False,
        max_length=16,
        widget=forms.TextInput(
            attrs={
                "autocomplete": "one-time-code",
                "inputmode": "numeric",
                "spellcheck": "false",
                "class": " ".join(BASE_INPUT_CLASSES),
            }
        ),
        help_text=gettext_lazy(
            "6 digits from the app (a backup code works too). Leave it empty only for the "
            "very first sign-in, before two-step sign-in is set up."
        ),
    )

    error_messages = {
        **UnfoldAuthenticationForm.error_messages,
        "otp_invalid": gettext_lazy(
            "The code is wrong or has expired. Enter the current code from the app."
        ),
    }

    def clean(self):
        cleaned = super().clean()  # password check (and the lockout) happen here
        user = self.get_user()
        if user is None or not list(devices_for_user(user, confirmed=True)):
            return cleaned  # no authenticator yet: the setup page comes next
        token = (cleaned.get("otp_token") or "").replace(" ", "")
        device = match_token(user, token) if token else None
        if device is None:
            user_login_failed.send(
                sender=__name__,
                credentials={"username": cleaned.get("username")},
                request=self.request,
            )
            raise forms.ValidationError(self.error_messages["otp_invalid"], code="otp_invalid")
        user.otp_device = device  # django_otp marks the session verified at login
        return cleaned


# ---------------------------------------------------------------------- 2FA enforcement
def needs_setup(user) -> bool:
    return not list(devices_for_user(user, confirmed=True))


class AdminTwoFactorMiddleware:
    """No admin page for a signed-in staff member whose session isn't verified with a code:
    without an authenticator they go to the setup page, otherwise back to the login."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request: HttpRequest):
        user = getattr(request, "user", None)
        if (
            user is not None
            and user.is_authenticated
            and user.is_staff
            and is_admin(request)
            and not user.is_verified()
            and not self._open(request)
        ):
            if needs_setup(user):
                return redirect("admin_2fa:setup")
            sign_out(request)
            return redirect(f"{reverse('admin:login')}?next={request.path}")
        return self.get_response(request)

    @staticmethod
    def _open(request: HttpRequest) -> bool:
        open_paths = (
            reverse("admin:login"),
            reverse("admin:logout"),
            reverse("admin:jsi18n"),
            reverse("admin_2fa:setup"),
            reverse("admin_2fa:backup_codes"),
        )
        return request.path_info in open_paths


# ------------------------------------------------------------------------ session timeout
def sign_out(request: HttpRequest) -> None:
    """Remove only the sign-in (and its 2FA mark) from the session; the rest stays."""
    for key in (SESSION_KEY, BACKEND_SESSION_KEY, HASH_SESSION_KEY, DEVICE_ID_SESSION_KEY):
        request.session.pop(key, None)
    for key in (LOGIN_AT_KEY, LAST_SEEN_KEY):
        request.session.pop(key, None)
    request.session.cycle_key()
    request.user = AnonymousUser()


class AdminSessionTimeoutMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request: HttpRequest):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and user.is_staff and is_admin(request):
            now = time.time()
            login_at = request.session.get(LOGIN_AT_KEY, now)
            last_seen = request.session.get(LAST_SEEN_KEY, now)
            if (
                now - last_seen > settings.ADMIN_IDLE_TIMEOUT
                or now - login_at > settings.ADMIN_MAX_SESSION
            ):
                sign_out(request)
                messages.info(request, _("You were signed out for safety. Please sign in again."))
                return redirect(f"{reverse('admin:login')}?next={request.path}")
            request.session[LOGIN_AT_KEY] = login_at
            request.session[LAST_SEEN_KEY] = now
        return self.get_response(request)


@receiver(user_logged_in)
def _start_admin_session(sender, request, user, **kwargs):
    if request is not None and hasattr(request, "session") and user.is_staff:
        now = time.time()
        request.session[LOGIN_AT_KEY] = now
        request.session[LAST_SEEN_KEY] = now


# ------------------------------------------------------------------- owner notifications
def notify_owner(kind: str, **context) -> None:
    """Security emails to the owner notification address (sent after commit, by huey)."""
    from .tasks import send_security_email

    context.setdefault("when", timezone.localtime().strftime("%d.%m.%Y %H:%M"))
    transaction.on_commit(lambda: send_security_email(kind, context))


def _lockout(sender, request, username, ip_address, **kwargs):
    """One email per lockout (axes also signals attempts made while locked)."""
    key = f"lockout-mail:{username}:{ip_address}"
    if cache.add(key, 1, int(settings.AXES_COOLOFF_TIME.total_seconds())):
        notify_owner("lockout", username=username or "—", ip=ip_address or "—")


def connect_signals() -> None:
    from axes.signals import user_locked_out

    user_locked_out.connect(_lockout, dispatch_uid="core.admin_lockout_email")


def lockout_response(request: HttpRequest, credentials=None, *args, **kwargs):
    """django-axes' lockout page, in the admin's look and language (HTTP 429)."""
    from django.contrib import admin
    from django.shortcuts import render

    hours = int(settings.AXES_COOLOFF_TIME.total_seconds() // 3600)
    return render(
        request,
        "admin/lockout.html",
        {**admin.site.each_context(request), "title": _("Sign-in locked"), "hours": hours},
        status=429,
    )
