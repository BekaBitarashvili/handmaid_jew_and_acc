import time

import pytest
from django.contrib.auth.models import User
from django.core import mail, signing
from django.core.cache import cache

from apps.core.models import SiteSettings
from apps.pages.forms import STAMP_SALT
from apps.pages.models import ContactMessage
from tests.conftest import verified_login

pytestmark = pytest.mark.django_db
HTMX = {"HTTP_HX_REQUEST": "true"}


@pytest.fixture(autouse=True)
def site():
    site = SiteSettings.load()
    site.contact_email = "shop@example.com"
    site.owner_notification_email = "owner@example.com"
    site.save()
    return site


def stamp(seconds_ago=10):
    return signing.dumps(time.time() - seconds_ago, salt=STAMP_SALT)


def form(**extra):
    return {
        "name": "Nino",
        "email": "nino@example.com",
        "phone": "",
        "order_number": "",
        "message": "Is the amber necklace still available?",
        "website": "",
        "started": stamp(),
        **extra,
    }


@pytest.fixture
def capture(django_capture_on_commit_callbacks):
    def post(client, url, data, **headers):
        with django_capture_on_commit_callbacks(execute=True):
            return client.post(url, data, **headers)

    return post


class TestPage:
    def test_details_and_form(self, client, en, site):
        html = client.get("/en/contact/").content.decode()
        assert "shop@example.com" in html and 'name="message"' in html
        assert 'name="website"' in html and 'name="started"' in html
        assert "Write to us" in html

    def test_privacy_link(self, client, en):
        assert 'href="/en/privacy/"' in client.get("/en/contact/").content.decode()


class TestSend:
    def test_without_js_stores_mails_and_redirects(self, client, en, capture):
        response = capture(client, "/en/contact/", form(phone="555 12 34 56"))
        assert response.status_code == 302 and response.url.startswith("/en/contact/?sent=1")
        message = ContactMessage.objects.get()
        assert (message.name, message.phone, message.language) == ("Nino", "+995555123456", "en")
        assert not message.is_handled
        reply, owner = mail.outbox
        assert reply.to == ["nino@example.com"] and reply.subject == "We received your message"
        assert reply.reply_to == ["shop@example.com"]
        assert "Is the amber necklace still available?" in reply.body
        assert owner.to == ["owner@example.com"] and owner.reply_to == ["nino@example.com"]
        assert "Nino" in owner.subject
        page = client.get(response.url).content.decode()
        assert "your message has arrived" in page

    def test_htmx_swaps_in_the_thank_you(self, client, en, capture):
        response = capture(client, "/en/contact/", form(), **HTMX)
        html = response.content.decode()
        assert response.status_code == 200 and "your message has arrived" in html
        assert "<html" not in html and ContactMessage.objects.count() == 1

    def test_owner_email_is_in_georgian(self, client, en, capture):
        capture(client, "/en/contact/", form())
        assert '<html lang="ka">' in mail.outbox[1].alternatives[0][0]
        assert '<html lang="en">' in mail.outbox[0].alternatives[0][0]

    def test_auto_reply_in_the_senders_language(self, client, capture):
        capture(client, "/ka/contact/", form())
        assert ContactMessage.objects.get().language == "ka"
        assert '<html lang="ka">' in mail.outbox[0].alternatives[0][0]

    def test_extra_line_only_in_its_own_language(self, client, en, capture, site):
        site.contact_auto_reply_note_ka = "ვპასუხობთ ორ დღეში."
        site.contact_auto_reply_note_en = ""
        site.save()
        capture(client, "/en/contact/", form())
        assert "ვპასუხობთ" not in mail.outbox[0].body
        site.contact_auto_reply_note_en = "We usually answer within two days."
        site.save()
        capture(client, "/en/contact/", form())
        assert "We usually answer within two days." in mail.outbox[2].body

    def test_order_number_links_the_order(self, client, en, capture):
        from tests.orders.helpers import order_for, piece

        order = order_for(piece())
        capture(client, "/en/contact/", form(order_number=f" {order.number} "))
        assert ContactMessage.objects.get().order == order
        capture(client, "/en/contact/", form(order_number="26-9999"))
        assert ContactMessage.objects.latest("pk").order is None
        assert "ვერ მოიძებნა" in mail.outbox[-1].body  # "not found", owner email in Georgian

    def test_validation(self, client, en):
        html = client.post(
            "/en/contact/", form(email="nope", message="", order_number="abc", phone="12")
        ).content.decode()
        assert "Please check the highlighted fields." in html
        assert "Order numbers look like 26-1001." in html
        assert "Enter a valid phone number." in html
        assert not ContactMessage.objects.exists()

    def test_message_length(self, client, en):
        client.post("/en/contact/", form(message="x" * 2001))
        assert not ContactMessage.objects.exists()

    def test_csrf_required(self, en):
        from django.test import Client

        assert Client(enforce_csrf_checks=True).post("/en/contact/", form()).status_code == 403


class TestSpam:
    @pytest.mark.parametrize(
        "extra",
        [
            {"website": "http://spam.example"},
            {"started": 1},
            {"started": ""},
            {"started": "forged"},
        ],
        ids=["honeypot", "too-fast", "no-stamp", "forged-stamp"],
    )
    def test_bots_see_a_thank_you_but_nothing_is_kept(self, client, en, capture, extra):
        if extra.get("started") == 1:  # stamped one second ago
            extra = {"started": stamp(seconds_ago=1)}
        response = capture(client, "/en/contact/", form(**extra))
        assert response.status_code == 302 and "sent=1" in response.url
        assert not ContactMessage.objects.exists() and not mail.outbox

    def test_a_page_open_for_days_still_sends(self, client, en, capture):
        capture(client, "/en/contact/", form(started=stamp(seconds_ago=8 * 24 * 3600)))
        assert ContactMessage.objects.count() == 1

    def test_rate_limit(self, client, en, capture, settings):
        settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
        cache.clear()
        settings.CONTACT_RATE_LIMIT = 2
        for _ in range(2):
            capture(client, "/en/contact/", form())
        response = capture(client, "/en/contact/", form())
        assert response.status_code == 429 and "Please wait a moment" in response.content.decode()
        htmx = capture(client, "/en/contact/", form(), **HTMX)
        assert htmx.status_code == 200 and "Too many messages" in htmx.content.decode()
        assert ContactMessage.objects.count() == 2
        cache.clear()


class TestAdmin:
    @pytest.fixture
    def admin_client(self, client):
        verified_login(client, User.objects.create_superuser("boss", "b@example.com", "pw"))
        return client

    def test_inbox_opens_on_waiting_messages(self, admin_client):
        ContactMessage.objects.create(name="Waiting", email="a@example.com", message="Hi")
        done = ContactMessage.objects.create(name="Done one", email="b@example.com", message="Hi")
        done.handled_at = done.created_at
        done.save()
        html = admin_client.get("/manage/pages/contactmessage/").content.decode()
        assert "Waiting" in html and "Done one" not in html
        html = admin_client.get("/manage/pages/contactmessage/?view=all").content.decode()
        assert "Done one" in html

    def test_detail_and_handled(self, admin_client):
        message = ContactMessage.objects.create(
            name="Nino", email="n@example.com", phone="+995555123456", message="Line one\nLine two"
        )
        url = f"/manage/pages/contactmessage/{message.pk}/change/"
        html = admin_client.get(url).content.decode()
        assert "mailto:n@example.com" in html and "tel:+995555123456" in html
        assert "Line one<br>Line two" in html
        assert admin_client.post(url, {"handled": "on"}).status_code == 302
        message.refresh_from_db()
        assert message.is_handled
        admin_client.post(url, {})
        message.refresh_from_db()
        assert not message.is_handled

    def test_bulk_action(self, admin_client):
        message = ContactMessage.objects.create(name="N", email="n@example.com", message="Hi")
        admin_client.post(
            "/manage/pages/contactmessage/",
            {"action": "mark_as_handled", "_selected_action": [message.pk]},
        )
        message.refresh_from_db()
        assert message.is_handled
