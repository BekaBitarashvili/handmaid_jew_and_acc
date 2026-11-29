"""Admin hardening (SPEC §10): two-step sign-in, lockout, session timeout."""

import time

import pytest
from axes.models import AccessAttempt
from django.contrib import admin
from django.contrib.auth.models import User
from django.core import mail
from django.core.management import CommandError, call_command
from django.test import Client
from django_otp.oath import totp
from django_otp.plugins.otp_static.models import StaticDevice, StaticToken
from django_otp.plugins.otp_totp.models import TOTPDevice

from apps.core.admin_security import LAST_SEEN_KEY, LOGIN_AT_KEY
from apps.core.models import SiteSettings
from tests.conftest import verified_login

pytestmark = pytest.mark.django_db
LOGIN = "/manage/login/"
INDEX = "/manage/"
SETUP = "/manage/2fa/setup/"
BACKUP = "/manage/2fa/backup-codes/"
PASSWORD = "a-long-test-password"


@pytest.fixture(autouse=True)
def owner_email():
    site = SiteSettings.load()
    site.owner_notification_email = "owner@example.com"
    site.save()


@pytest.fixture
def staff():
    return User.objects.create_superuser("nino", "nino@example.com", PASSWORD)


@pytest.fixture
def device(staff):
    return TOTPDevice.objects.create(user=staff, name="phone", confirmed=True)


def code_for(device) -> str:
    return f"{totp(device.bin_key, step=device.step, t0=device.t0, digits=device.digits):06d}"


def login(client, username="nino", password=PASSWORD, otp_token=""):
    return client.post(
        LOGIN, {"username": username, "password": password, "otp_token": otp_token, "next": INDEX}
    )


@pytest.fixture
def run_on_commit(django_capture_on_commit_callbacks):
    def run(fn, *args, **kwargs):
        with django_capture_on_commit_callbacks(execute=True):
            return fn(*args, **kwargs)

    return run


class TestFirstSignIn:
    def test_password_alone_leads_to_setup_and_nothing_else_opens(self, client, staff):
        assert login(client).status_code == 302
        assert client.get(INDEX).url == SETUP
        assert client.get("/manage/orders/order/").url == SETUP
        assert client.get(SETUP).status_code == 200

    def test_setup_page_shows_qr_and_key(self, client, staff):
        login(client)
        html = client.get(SETUP).content.decode()
        assert "<svg" in html and 'name="otp_token"' in html
        device = TOTPDevice.objects.get(user=staff, confirmed=False)
        assert device.config_url.startswith("otpauth://totp/")
        from base64 import b32encode

        key = b32encode(device.bin_key).decode().rstrip("=")
        assert key[:4] in html

    def test_setup_page_is_georgian_by_default(self, client, staff):
        login(client)
        assert '<html lang="ka"' in client.get(SETUP).content.decode()

    def test_wrong_code_is_refused(self, client, staff):
        login(client)
        client.get(SETUP)
        response = client.post(SETUP, {"otp_token": "000000"})
        assert response.status_code == 200
        assert not TOTPDevice.objects.filter(user=staff, confirmed=True).exists()

    def test_right_code_confirms_shows_backup_codes_once_and_tells_the_owner(
        self, client, staff, run_on_commit
    ):
        login(client)
        client.get(SETUP)
        device = TOTPDevice.objects.get(user=staff)
        response = run_on_commit(client.post, SETUP, {"otp_token": code_for(device)})
        assert response.url == BACKUP
        device.refresh_from_db()
        assert device.confirmed
        html = client.get(BACKUP).content.decode()
        tokens = StaticToken.objects.filter(device__user=staff)
        assert tokens.count() == 10 and all(t.token in html for t in tokens)
        assert client.get(BACKUP).url == INDEX  # shown only once
        assert client.get(INDEX).status_code == 200  # this session is verified
        (notice,) = mail.outbox
        assert notice.to == ["owner@example.com"] and "nino" in notice.subject

    def test_setup_is_not_offered_again_once_done(self, client, staff, device):
        verified_login(client, staff)
        assert client.get(SETUP).url == INDEX

    def test_anonymous_setup_goes_to_login(self, client):
        assert client.get(SETUP).url.startswith(LOGIN)


class TestSignIn:
    def test_code_is_required_once_set_up(self, client, staff, device):
        response = login(client)
        assert response.status_code == 200
        assert "_auth_user_id" not in client.session

    def test_direct_visit_to_the_login_page_ends_in_the_admin(self, client, staff, device):
        html = client.get(LOGIN).content.decode()
        assert '<input type="hidden" name="next" value="/manage/">' in html
        response = client.post(
            LOGIN,
            {
                "username": "nino",
                "password": PASSWORD,
                "otp_token": code_for(device),
                "next": "/manage/",
            },
        )
        assert response.url == INDEX

    def test_right_code_signs_in_verified(self, client, staff, device):
        assert login(client, otp_token=code_for(device)).status_code == 302
        assert client.get(INDEX).status_code == 200

    def test_backup_code_works_once(self, client, staff, device):
        backup = StaticDevice.objects.create(user=staff, name="backup", confirmed=True)
        backup.token_set.create(token="abcd1234")
        assert login(client, otp_token="abcd1234").status_code == 302
        assert client.get(INDEX).status_code == 200
        other = Client()
        assert login(other, otp_token="abcd1234").status_code == 200  # used up

    def test_wrong_code_counts_as_a_failed_sign_in(self, client, staff, device):
        login(client, otp_token="000000")
        assert AccessAttempt.objects.get(username="nino").failures_since_start == 1

    def test_unverified_session_with_a_device_is_signed_out(self, client, staff, device):
        client.force_login(staff)  # e.g. signed in before the device existed
        response = client.get("/manage/orders/order/")
        assert response.url.startswith(LOGIN)
        assert "_auth_user_id" not in client.session

    def test_storefront_is_not_affected(self, client, staff):
        client.force_login(staff)
        assert client.get("/en/").status_code == 200

    def test_the_admin_uses_the_styled_code_form(self, client):
        from apps.core.admin_security import AdminLoginForm

        assert admin.site.login_form is AdminLoginForm
        html = client.get(LOGIN).content.decode()
        assert 'name="otp_token"' in html and 'autocomplete="one-time-code"' in html
        assert "{#" not in html

    def test_device_admin_pages_are_gone(self):
        assert not admin.site.is_registered(TOTPDevice)
        assert not admin.site.is_registered(StaticDevice)


class TestLockout:
    def test_fifth_failure_locks_for_an_hour_and_emails_the_owner(
        self, client, staff, run_on_commit
    ):
        for _ in range(4):
            assert login(client, password="wrong").status_code == 200
        response = run_on_commit(login, client, password="wrong")
        assert response.status_code == 429
        html = response.content.decode()
        assert "1" in html and '<html lang="ka"' in html
        # Locked: even the right password is refused now.
        assert login(client).status_code == 429
        (notice,) = mail.outbox
        assert notice.to == ["owner@example.com"]
        assert "nino" in notice.body and "127.0.0.1" in notice.body

    def test_lock_is_per_username_and_ip(self, client, staff):
        for _ in range(5):
            login(client, password="wrong")
        other_ip = Client(REMOTE_ADDR="10.9.8.7")
        assert login(other_ip).status_code == 302

    def test_success_resets_the_count(self, client, staff):
        for _ in range(4):
            login(client, password="wrong")
        assert login(client).status_code == 302
        assert not AccessAttempt.objects.filter(username="nino").exists()


class TestSessionTimeout:
    def age(self, client, **seconds_ago):
        session = client.session
        now = time.time()
        if "idle" in seconds_ago:
            session[LAST_SEEN_KEY] = now - seconds_ago["idle"]
        if "since_login" in seconds_ago:
            session[LOGIN_AT_KEY] = now - seconds_ago["since_login"]
        session.save()

    def test_active_session_continues(self, admin_client):
        self.age(admin_client, idle=59 * 60, since_login=11 * 3600)
        assert admin_client.get(INDEX).status_code == 200

    @pytest.mark.parametrize("ages", [{"idle": 61 * 60}, {"since_login": 12 * 3600 + 60}])
    def test_idle_or_too_long_signs_out_but_keeps_the_cart(self, admin_client, ages):
        session = admin_client.session
        session["cart"] = {"lines": {"7": {"qty": 1}}, "gift_wrap": False}
        session.save()
        self.age(admin_client, **ages)
        response = admin_client.get("/manage/orders/order/")
        assert response.url.startswith(LOGIN)
        assert "_auth_user_id" not in admin_client.session
        assert admin_client.session["cart"]["lines"] == {"7": {"qty": 1}}
        page = admin_client.get(response.url).content.decode()
        assert "signed out for safety" in page or "უსაფრთხოებ" in page

    def test_the_storefront_does_not_time_out_the_customer_session(self, client):
        session = client.session
        session[LAST_SEEN_KEY] = time.time() - 99999
        session.save()
        assert client.get("/en/").status_code == 200


class TestReset2fa:
    def test_removes_devices_and_tells_the_owner(self, staff, device, run_on_commit):
        StaticDevice.objects.create(user=staff, name="backup")
        run_on_commit(call_command, "reset_2fa", "nino")
        assert not TOTPDevice.objects.filter(user=staff).exists()
        assert not StaticDevice.objects.filter(user=staff).exists()
        assert "nino" in mail.outbox[0].subject

    def test_unknown_user(self):
        with pytest.raises(CommandError):
            call_command("reset_2fa", "nobody")

    def test_next_sign_in_asks_for_setup_again(self, client, staff, device):
        call_command("reset_2fa", "nino")
        login(client)
        assert client.get(INDEX).url == SETUP
