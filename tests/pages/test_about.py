import pytest
from django.core.exceptions import ValidationError
from PIL import Image

from apps.pages.models import Page, PageSection
from tests.catalog.factories import make_jpeg
from tests.catalog.test_images import GPS_IFD, exif_with_gps_and_rotation

pytestmark = pytest.mark.django_db

NOINDEX = '<meta name="robots" content="noindex'
PLACEHOLDER = "Text to be provided by the owner."


def about() -> Page:
    return Page.objects.get(key="about")


def section(**fields) -> PageSection:
    fields.setdefault("layout", PageSection.Layout.TEXT)
    return PageSection.objects.create(page=about(), **fields)


def test_the_about_page_exists_as_a_placeholder(client, en):
    html = client.get("/en/about/").content.decode()
    assert "<h1" in html and "About" in html
    assert PLACEHOLDER in html and NOINDEX in html
    assert about().is_legal is False


def test_intro_replaces_the_placeholder(client, en):
    page = about()
    page.body_en = "<p>The atelier began with one necklace.</p>"
    page.save()
    html = client.get("/en/about/").content.decode()
    assert "The atelier began with one necklace." in html
    assert PLACEHOLDER not in html and NOINDEX not in html
    assert '<meta name="description" content="The atelier began with one necklace.">' in html


def test_section_text_alone_is_enough(client, en):
    section(heading_en="Stones", body_en="<p>Chosen by hand.</p>")
    html = client.get("/en/about/").content.decode()
    assert "Stones" in html and "Chosen by hand." in html and NOINDEX not in html


def test_text_is_never_shown_in_the_other_language(client):
    section(heading_ka="ქვები", body_ka="<p>ხელით შერჩეული.</p>")
    english = client.get("/en/about/").content.decode()
    assert "ქვები" not in english and PLACEHOLDER in english and NOINDEX in english
    georgian = client.get("/ka/about/").content.decode()
    assert "ქვები" in georgian and NOINDEX not in georgian


def test_a_photo_without_any_text_shows_in_both_languages(ka):
    page = about()
    photo = section(layout=PageSection.Layout.FULL, image=make_jpeg(), alt_ka="ფოტო")
    worded = section(heading_ka="მხოლოდ ქართულად", sort_order=1)
    page.refresh_from_db()
    from apps.pages.services import about_sections

    assert about_sections(about(), "en") == [photo]
    assert about_sections(about(), "ka") == [photo, worded]


def test_sections_render_in_order_with_photos(client, en):
    page = about()
    page.body_en = "<p>Intro.</p>"
    page.save()
    section(
        layout=PageSection.Layout.IMAGE_RIGHT,
        image=make_jpeg(),
        alt_ka="ფოტო",
        alt_en="Linen and amber",
        heading_en="Second",
        sort_order=2,
    )
    section(heading_en="First", sort_order=1)
    html = client.get("/en/about/").content.decode()
    assert html.index("First") < html.index("Second")
    assert 'alt="Linen and amber"' in html and "<picture>" in html


def test_ends_with_a_commission_link_without_a_product(client, en):
    html = client.get("/en/about/").content.decode()
    assert "A piece of your own" in html
    assert "?product=" not in html


class TestSectionRules:
    def test_a_photo_layout_needs_a_photo(self):
        with pytest.raises(ValidationError) as error:
            PageSection(page=about(), layout=PageSection.Layout.IMAGE_LEFT, heading_ka="x").clean()
        assert "image" in error.value.message_dict

    def test_a_photo_needs_georgian_alt_text(self):
        item = PageSection(page=about(), layout=PageSection.Layout.FULL, image=make_jpeg())
        with pytest.raises(ValidationError) as error:
            item.clean()
        assert "alt_ka" in error.value.message_dict

    def test_a_text_block_needs_text(self):
        with pytest.raises(ValidationError):
            PageSection(page=about(), layout=PageSection.Layout.TEXT).clean()


def _admin_post(admin_client, sections: list[dict]):
    page = about()
    data = {
        "title_ka": page.title_ka,
        "title_en": page.title_en,
        "body_ka": "",
        "body_en": "",
        "sections-TOTAL_FORMS": str(len(sections)),
        "sections-INITIAL_FORMS": "0",
        "sections-MIN_NUM_FORMS": "0",
        "sections-MAX_NUM_FORMS": "1000",
    }
    for index, fields in enumerate(sections):
        for key, value in {
            "layout": "text",
            "alt_ka": "",
            "alt_en": "",
            "heading_ka": "",
            "heading_en": "",
            "body_ka": "",
            "body_en": "",
            "sort_order": str(index),
            **fields,
        }.items():
            data[f"sections-{index}-{key}"] = value
    return admin_client.post(f"/manage/pages/page/{page.pk}/change/", data)


class TestAdmin:
    def test_about_has_sections_and_legal_pages_do_not(self, admin_client):
        about_html = admin_client.get(f"/manage/pages/page/{about().pk}/change/").content.decode()
        assert "sections-TOTAL_FORMS" in about_html
        terms = Page.objects.get(key="terms")
        terms_html = admin_client.get(f"/manage/pages/page/{terms.pk}/change/").content.decode()
        assert "sections-TOTAL_FORMS" not in terms_html

    def test_only_one_full_width_photo(self, admin_client):
        response = _admin_post(
            admin_client,
            [
                {"layout": "full", "image": make_jpeg(name="a.jpg"), "alt_ka": "ა"},
                {"layout": "full", "image": make_jpeg(name="b.jpg"), "alt_ka": "ბ"},
            ],
        )
        assert response.status_code == 200
        # The admin speaks Georgian by default.
        assert "გვერდზე მხოლოდ ერთი სრული სიგანის ფოტო შეიძლება." in response.content.decode()
        assert not PageSection.objects.exists()

    def test_uploaded_photo_loses_its_location_data(self, admin_client):
        upload = make_jpeg(size=(800, 600), exif=exif_with_gps_and_rotation(), name="me.jpg")
        response = _admin_post(
            admin_client, [{"layout": "image_left", "image": upload, "alt_ka": "ფოტო"}]
        )
        assert response.status_code == 302
        stored = PageSection.objects.get()
        with Image.open(stored.image.path) as image:
            assert not image.getexif().get_ifd(GPS_IFD)
            assert image.size == (600, 800)  # the phone's rotation applied
