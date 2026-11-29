"""Two-step sign-in setup for staff (SPEC §10), in the admin's language (Georgian).

1. The page shows a QR code (made here as SVG; nothing is fetched from outside) and the
   key as text, for typing in by hand.
2. The 6-digit code from the app confirms the device; the session counts as verified.
3. Ten one-time backup codes are shown once, to print or keep in a password manager.
"""

import io

import qrcode
import qrcode.image.svg
from django.contrib import admin
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.utils.safestring import mark_safe
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from django_otp import login as otp_login
from django_otp.plugins.otp_static.models import StaticDevice, StaticToken
from django_otp.plugins.otp_totp.models import TOTPDevice

from .admin_security import needs_setup, notify_owner

BACKUP_CODES = 10
SESSION_CODES = "admin_2fa_backup_codes"


def _qr_svg(data: str) -> str:
    image = qrcode.make(data, image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=2)
    buffer = io.BytesIO()
    image.save(buffer)
    svg = buffer.getvalue().decode()
    return svg[svg.index("<svg") :]  # drop the XML declaration


def _secret(device: TOTPDevice) -> str:
    from base64 import b32encode

    key = b32encode(device.bin_key).decode().rstrip("=")
    return " ".join(key[i : i + 4] for i in range(0, len(key), 4))


def _context(request: HttpRequest, **extra) -> dict:
    return {**admin.site.each_context(request), **extra}


@never_cache
@login_required(login_url="admin:login")
@require_http_methods(["GET", "POST"])
def setup(request: HttpRequest) -> HttpResponse:
    user = request.user
    if not user.is_staff:
        return redirect("admin:login")
    if not needs_setup(user):
        return redirect("admin:index")
    device = TOTPDevice.objects.filter(user=user, confirmed=False).first()
    if device is None:
        device = TOTPDevice.objects.create(user=user, name=_("Authenticator app"), confirmed=False)
    error = ""
    if request.method == "POST":
        token = request.POST.get("otp_token", "").replace(" ", "")
        if token.isdigit() and device.verify_token(token):
            with transaction.atomic():
                device.confirmed = True
                device.save(update_fields=["confirmed"])
                codes = _new_backup_codes(user)
            otp_login(request, device)
            request.session[SESSION_CODES] = codes
            notify_owner("new_device", username=user.get_username())
            return redirect("admin_2fa:backup_codes")
        error = _(
            "That code didn't match. Check the phone's time is set automatically and "
            "enter the newest code."
        )
    return render(
        request,
        "admin/2fa/setup.html",
        _context(
            request,
            title=_("Set up two-step sign-in"),
            qr=mark_safe(_qr_svg(device.config_url)),  # noqa: S308  (our own SVG)
            secret=_secret(device),
            error=error,
        ),
    )


def _new_backup_codes(user) -> list[str]:
    device, _created = StaticDevice.objects.get_or_create(
        user=user, name="backup", defaults={"confirmed": True}
    )
    device.token_set.all().delete()
    codes = [StaticToken.random_token() for _ in range(BACKUP_CODES)]
    StaticToken.objects.bulk_create(StaticToken(device=device, token=code) for code in codes)
    return codes


@never_cache
@login_required(login_url="admin:login")
def backup_codes(request: HttpRequest) -> HttpResponse:
    """The backup codes, once: leaving the page forgets them."""
    codes = request.session.pop(SESSION_CODES, None)
    if not codes:
        return redirect("admin:index")
    return render(
        request,
        "admin/2fa/backup_codes.html",
        _context(request, title=_("Your backup codes"), codes=codes),
    )
