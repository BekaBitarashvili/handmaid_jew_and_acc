import pytest
from django.contrib.auth.models import User

from apps.pages.models import Page
from apps.pages.services import accepted_versions, save_page
from tests.conftest import verified_login

pytestmark = pytest.mark.django_db

PAGES = (
    ("/en/terms/", "Terms and conditions"),
    ("/en/privacy/", "Privacy policy"),
    ("/en/shipping-returns/", "Shipping and returns"),
    ("/en/cookies/", "Cookie policy"),
)
NOINDEX = '<meta name="robots" content="noindex'


@pytest.mark.parametrize(("path", "title"), PAGES)
def test_every_legal_page_exists_as_a_placeholder(client, en, path, title):
    page = client.get(path).content.decode()
    assert title in page
    assert "Text to be provided by the owner." in page
    assert NOINDEX in page


def test_georgian_titles(client):
    assert "წესები და პირობები" in client.get("/ka/terms/").content.decode()
    assert "მიწოდება და დაბრუნება" in client.get("/ka/shipping-returns/").content.decode()


def test_owner_text_replaces_the_placeholder(client, en):
    page = Page.objects.get(key="privacy")
    page.body_en = "<p>Owner text.</p>"
    save_page(page, ["body_en"])
    html = client.get("/en/privacy/").content.decode()
    assert "Owner text." in html and "to be provided" not in html
    assert NOINDEX not in html
    assert "Last updated" in html


def test_a_text_in_one_language_is_never_shown_in_the_other(client):
    Page.objects.filter(key="terms").update(body_ka="<p>ქართული ტექსტი</p>", body_en="")
    english = client.get("/en/terms/").content.decode()
    assert "ქართული ტექსტი" not in english
    assert "Text to be provided by the owner." in english and NOINDEX in english
    georgian = client.get("/ka/terms/").content.decode()
    assert "ქართული ტექსტი" in georgian and NOINDEX not in georgian


def test_an_empty_editor_paragraph_is_still_a_placeholder(en):
    page = Page.objects.get(key="terms")
    page.body_en = "<p><br></p>"
    assert page.is_placeholder


def test_footer_links_to_all_four(client, en):
    footer = client.get("/en/").content.decode().split("<footer", 1)[1]
    for path, _title in PAGES:
        assert f'href="{path}"' in footer


class TestCookieList:
    def test_the_cookie_policy_lists_the_real_cookies(self, client, en):
        html = client.get("/en/cookies/").content.decode()
        for name in ("sessionid", "csrftoken", "django_language", "wishlist", "cookie_consent"):
            assert f"<code>{name}</code>" in html
        assert "Cookies this site sets" in html

    def test_other_pages_have_no_cookie_list(self, client, en):
        assert "Cookies this site sets" not in client.get("/en/terms/").content.decode()

    def test_the_list_covers_every_cookie_a_shopping_visit_sets(self, client, en):
        """Cart, wishlist, language switch and messages: each cookie set must be listed."""
        from apps.core.cookies import site_cookies

        listed = {cookie.name for cookie in site_cookies()}
        client.get("/en/")
        client.post("/i18n/setlang/", {"language": "ka", "next": "/ka/"})
        client.post("/en/cookies/consent/", {"choice": "reject"})
        set_names = set(client.cookies.keys())
        assert set_names <= listed, set_names - listed


class TestVersions:
    def test_a_text_change_is_a_new_version(self):
        page = Page.objects.get(key="terms")
        assert page.version == 0
        page.body_ka = "<p>ერთი</p>"
        save_page(page, ["body_ka"])
        save_page(page, ["title_ka"])  # a title change is not a new text
        page.body_en = "<p>One</p>"
        save_page(page, ["body_en"])
        page.refresh_from_db()
        assert page.version == 2 and page.text_updated_at is not None

    def test_accepted_versions(self):
        Page.objects.filter(key="terms").update(version=3)
        assert accepted_versions() == {"terms_version": 3, "privacy_version": 0}

    def test_admin_save_bumps_the_version(self, client):
        admin = User.objects.create_superuser("boss", "b@example.com", "pw")
        verified_login(client, admin)
        page = Page.objects.get(key="privacy")
        url = f"/manage/pages/page/{page.pk}/change/"
        data = {"title_ka": page.title_ka, "title_en": page.title_en, "body_ka": "<p>ა</p>"}
        assert client.post(url, data).status_code == 302
        page.refresh_from_db()
        assert page.version == 1

    def test_orders_record_the_accepted_versions(self, en):
        from tests.orders.helpers import order_for, piece

        Page.objects.filter(key="terms").update(version=4)
        Page.objects.filter(key="privacy").update(version=2)
        order = order_for(piece())
        assert (order.terms_version, order.privacy_version) == (4, 2)
