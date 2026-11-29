import json

import pytest
from django.template import Context, Template
from django.test import RequestFactory

from apps.core import consent
from apps.core.cookies import CONSENT_COOKIE

pytestmark = pytest.mark.django_db
HTMX = {"HTTP_HX_REQUEST": "true"}
BAR = 'id="cookie-banner"'


@pytest.fixture
def analytics_on(settings):
    settings.ANALYTICS_ENABLED = True


def choice_cookie(client):
    return json.loads(client.cookies[CONSENT_COOKIE].value)


class TestBar:
    def test_hidden_while_there_is_no_analytics(self, client, en):
        assert BAR not in client.get("/en/").content.decode()

    def test_shown_until_the_visitor_chooses(self, client, en, analytics_on):
        html = client.get("/en/").content.decode()
        assert BAR in html
        # Accept and Reject look exactly alike (same classes), Reject first.
        reject = html.index('value="reject" class="btn btn-outline')
        accept = html.index('value="accept" class="btn btn-outline')
        assert reject < accept

    @pytest.mark.parametrize(("choice", "allowed"), [("accept", True), ("reject", False)])
    def test_choice_is_remembered(self, client, en, analytics_on, choice, allowed):
        response = client.post("/en/cookies/consent/", {"choice": choice, "next": "/en/shop/"})
        assert response.status_code == 302 and response.url == "/en/shop/"
        assert choice_cookie(client) == {"v": consent.CONSENT_VERSION, "analytics": allowed}
        morsel = client.cookies[CONSENT_COOKIE]
        assert morsel["httponly"] and morsel["samesite"] == "Lax"
        assert int(morsel["max-age"]) == 365 * 24 * 3600
        assert BAR not in client.get("/en/").content.decode()

    def test_htmx_removes_the_bar(self, client, en, analytics_on):
        response = client.post("/en/cookies/consent/", {"choice": "reject"}, **HTMX)
        assert response.status_code == 200 and response.content == b""
        assert choice_cookie(client)["analytics"] is False

    def test_a_new_consent_version_asks_again(self, client, en, analytics_on, monkeypatch):
        client.post("/en/cookies/consent/", {"choice": "accept"})
        monkeypatch.setattr(consent, "CONSENT_VERSION", consent.CONSENT_VERSION + 1)
        assert BAR in client.get("/en/").content.decode()

    def test_garbage_cookie_counts_as_no_choice(self, client, en, analytics_on):
        client.cookies[CONSENT_COOKIE] = "not json"
        assert BAR in client.get("/en/").content.decode()

    def test_unknown_choice_and_foreign_next(self, client, en):
        assert client.post("/en/cookies/consent/", {"choice": "maybe"}).status_code == 400
        response = client.post(
            "/en/cookies/consent/", {"choice": "reject", "next": "https://evil.example/"}
        )
        assert response.url == "/en/"

    def test_get_is_not_allowed(self, client, en):
        assert client.get("/en/cookies/consent/").status_code == 405


class TestSettings:
    def test_footer_link(self, client, en):
        footer = client.get("/en/shop/").content.decode().split("<footer", 1)[1]
        assert 'hx-get="/en/cookies/settings/"' in footer
        assert 'href="/en/cookies/settings/?next=/en/shop/"' in footer

    def test_reopens_with_the_current_choice(self, client, en):
        html = client.get("/en/cookies/settings/", **HTMX).content.decode()
        assert BAR in html and "chosen yet." in html and "<html" not in html
        client.post("/en/cookies/consent/", {"choice": "accept"})
        html = client.get("/en/cookies/settings/", **HTMX).content.decode()
        assert "Your choice: analytics allowed." in html
        client.post("/en/cookies/consent/", {"choice": "reject"})
        html = client.get("/en/cookies/settings/", **HTMX).content.decode()
        assert "Your choice: essential cookies only." in html

    def test_works_without_js(self, client, en, analytics_on):
        html = client.get("/en/cookies/settings/?next=/en/shop/").content.decode()
        assert html.count(BAR) == 1 and 'name="next" value="/en/shop/"' in html
        assert '<meta name="robots" content="noindex' in html


class TestHook:
    TEMPLATE = Template(
        '{% load consent %}{% consent_allows "analytics" %}TRACK{% endconsent_allows %}'
    )

    def render(self, cookie=None):
        request = RequestFactory().get("/")
        if cookie is not None:
            request.COOKIES[CONSENT_COOKIE] = json.dumps(cookie)
        return self.TEMPLATE.render(Context({"request": request}))

    def test_renders_only_after_accept_and_with_analytics_on(self, settings):
        accepted = {"v": consent.CONSENT_VERSION, "analytics": True}
        assert self.render(accepted) == ""  # analytics not switched on
        settings.ANALYTICS_ENABLED = True
        assert self.render() == ""
        assert self.render({"v": consent.CONSENT_VERSION, "analytics": False}) == ""
        assert self.render(accepted) == "TRACK"

    def test_rejecting_keeps_the_shop_working(self, client, en, analytics_on):
        client.post("/en/cookies/consent/", {"choice": "reject"})
        for path in ("/en/", "/en/shop/", "/en/cart/", "/en/wishlist/", "/en/checkout/"):
            assert client.get(path).status_code in (200, 302), path
