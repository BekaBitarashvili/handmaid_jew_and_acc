import io
from pathlib import Path

import pytest
from django.conf import settings as django_settings
from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from apps.catalog.models import Product
from apps.core.models import SiteSettings
from apps.pages.admin_badges import new_commissions
from apps.pages.commission import anonymize_request
from apps.pages.models import BudgetRange, CommissionPhoto, CommissionRequest
from tests.catalog.factories import ProductFactory, ProductImageFactory, make_jpeg
from tests.catalog.test_images import GPS_IFD, exif_with_gps_and_rotation
from tests.conftest import verified_login
from tests.pages.test_contact import HTMX, stamp

pytestmark = pytest.mark.django_db

ACTIVE, SOLD, HIDDEN = Product.Status.ACTIVE, Product.Status.SOLD, Product.Status.HIDDEN


@pytest.fixture(autouse=True)
def site():
    site = SiteSettings.load()
    site.contact_email = "shop@example.com"
    site.owner_notification_email = "owner@example.com"
    site.save()
    return site


@pytest.fixture
def capture(django_capture_on_commit_callbacks):
    def post(client, url, data, **headers):
        with django_capture_on_commit_callbacks(execute=True):
            return client.post(url, data, **headers)

    return post


def form(**extra):
    return {
        "name": "Nino",
        "email": "nino@example.com",
        "phone": "",
        "description": "A lapis necklace like the sold one, a little shorter.",
        "website": "",
        "started": stamp(),
        **extra,
    }


def png(name="ref.png"):
    buffer = io.BytesIO()
    Image.new("RGBA", (500, 400), (120, 90, 60, 200)).save(buffer, format="PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


def private_root() -> Path:
    return Path(django_settings.STORAGES["private"]["OPTIONS"]["location"])


class TestBudgetRanges:
    def test_seeded_with_the_owners_four_ranges(self):
        labels = [(b.label_en, b.label_ka) for b in BudgetRange.objects.all()]
        assert labels == [
            ("up to 100 ₾", "100 ₾-მდე"),
            ("100–250 ₾", "100–250 ₾"),
            ("250 ₾+", "250 ₾+"),
            ("Not sure — advise me", "არ ვიცი — მირჩიეთ"),
        ]

    def test_hidden_ranges_are_not_offered(self, client, en):
        BudgetRange.objects.filter(label_en="250 ₾+").update(is_active=False)
        html = client.get("/en/commission/").content.decode()
        assert "up to 100 ₾" in html and "250 ₾+" not in html


class TestPage:
    def test_without_a_product(self, client, en):
        html = client.get("/en/commission/").content.decode()
        assert "Commission a piece" in html and "How it works" in html
        assert 'name="product"' not in html
        assert 'type="file" name="photos" multiple accept="image/jpeg,image/png,image/webp"' in html
        assert 'enctype="multipart/form-data"' in html

    def test_starts_from_a_sold_piece(self, client, en):
        product = ProductFactory(status=SOLD, name_en="Lapis necklace")
        ProductImageFactory(product=product)
        html = client.get(f"/en/commission/?product={product.sku}").content.decode()
        assert "Inspired by" in html and "Lapis necklace" in html
        assert f'name="product" value="{product.sku}"' in html
        assert "<picture>" in html

    @pytest.mark.parametrize(
        "fields", [{"status": HIDDEN}, {"status": SOLD, "allow_commission_request": False}]
    )
    def test_ignores_pieces_that_are_not_open_to_commissions(self, client, en, fields):
        product = ProductFactory(name_en="Secret piece", **fields)
        html = client.get(f"/en/commission/?product={product.sku}").content.decode()
        assert "Secret piece" not in html and 'name="product"' not in html

    def test_canonical_drops_the_product(self, client, en):
        product = ProductFactory(status=SOLD)
        html = client.get(f"/en/commission/?product={product.sku}").content.decode()
        assert '<link rel="canonical" href="http://testserver/en/commission/">' in html

    def test_sold_product_page_links_here(self, client, en):
        product = ProductFactory(status=SOLD)
        html = client.get(product.get_absolute_url()).content.decode()
        assert f'href="/en/commission/?product={product.sku}"' in html


class TestSend:
    def test_stores_mails_and_redirects(self, client, en, capture):
        product = ProductFactory(status=SOLD, name_en="Lapis necklace")
        budget = BudgetRange.objects.get(label_en="100–250 ₾")
        response = capture(
            client,
            "/en/commission/",
            form(product=product.sku, budget=budget.pk, phone="555 12 34 56"),
        )
        assert response.status_code == 302
        assert response.url.startswith("/en/commission/?sent=1")
        request = CommissionRequest.objects.get()
        assert request.reference_product == product and request.reference_sku == product.sku
        assert (request.budget, request.budget_label) == (budget, "100–250 ₾")
        assert (request.phone, request.language, request.status) == ("+995555123456", "en", "new")
        reply, owner = mail.outbox
        assert reply.to == ["nino@example.com"] and reply.subject == "We received your request"
        assert "Lapis necklace" in reply.body and "100–250 ₾" in reply.body
        assert owner.to == ["owner@example.com"] and owner.reply_to == ["nino@example.com"]
        assert "/manage/pages/commissionrequest/" in owner.body

    def test_htmx_swaps_in_the_thank_you(self, client, en, capture):
        response = capture(client, "/en/commission/", form(), **HTMX)
        html = response.content.decode()
        assert response.status_code == 200 and "your request has arrived" in html
        assert "<html" not in html

    def test_errors_keep_the_form(self, client, en, capture):
        html = capture(client, "/en/commission/", form(email="nope"), **HTMX).content.decode()
        assert 'aria-invalid="true"' in html and "Please check the highlighted fields." in html
        assert not CommissionRequest.objects.exists()

    def test_budget_is_optional(self, client, en, capture):
        capture(client, "/en/commission/", form())
        assert CommissionRequest.objects.get().budget_label == ""

    def test_the_owners_extra_line_in_the_auto_reply(self, client, en, capture, site):
        site.commission_auto_reply_note_en = "I usually answer on weekdays."
        site.save()
        capture(client, "/en/commission/", form())
        assert "I usually answer on weekdays." in mail.outbox[0].body

    def test_a_bot_gets_the_thank_you_but_nothing_is_kept(self, client, en, capture):
        response = capture(client, "/en/commission/", form(website="http://spam"))
        assert response.status_code == 302
        assert not CommissionRequest.objects.exists() and not mail.outbox

    def test_rate_limit(self, client, en, capture, settings):
        settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
        cache.clear()
        settings.COMMISSION_RATE_LIMIT = 1
        capture(client, "/en/commission/", form())
        assert capture(client, "/en/commission/", form()).status_code == 429
        htmx = capture(client, "/en/commission/", form(), **HTMX)
        assert "Too many requests" in htmx.content.decode()
        assert CommissionRequest.objects.count() == 1
        cache.clear()


class TestPhotos:
    def test_up_to_three_stored_privately_without_location(self, client, en, capture):
        photos = [
            make_jpeg(size=(800, 600), exif=exif_with_gps_and_rotation(), name="a.jpg"),
            png(),
            make_jpeg(name="c.jpg"),
        ]
        capture(client, "/en/commission/", form(photos=photos))
        stored = list(CommissionRequest.objects.get().photos.all())
        assert len(stored) == 3
        for photo in stored:
            path = Path(photo.image.path)
            assert path.is_relative_to(private_root())
            assert not path.is_relative_to(Path(django_settings.MEDIA_ROOT))
            with Image.open(path) as image:
                assert image.format == "JPEG" and not image.getexif().get_ifd(GPS_IFD)
        with Image.open(stored[0].image.path) as image:
            assert image.size == (600, 800)  # the phone's rotation applied

    def test_four_is_too_many(self, client, en, capture):
        photos = [make_jpeg(name=f"{n}.jpg") for n in range(4)]
        html = capture(client, "/en/commission/", form(photos=photos), **HTMX).content.decode()
        assert "Up to 3 photos, please." in html and not CommissionRequest.objects.exists()

    def test_larger_than_10_mb(self, client, en, capture):
        big = SimpleUploadedFile("big.jpg", b"\xff\xd8" + b"0" * (10 * 1024 * 1024))
        html = capture(client, "/en/commission/", form(photos=[big]), **HTMX).content.decode()
        assert "is larger than 10.0" in html and not CommissionRequest.objects.exists()

    @pytest.mark.parametrize(
        ("name", "content"),
        [("doc.pdf", b"%PDF-1.4 not a photo"), ("anim.gif", None)],
    )
    def test_only_jpeg_png_webp(self, client, en, capture, name, content):
        if content is None:
            buffer = io.BytesIO()
            Image.new("RGB", (10, 10)).save(buffer, format="GIF")
            content = buffer.getvalue()
        upload = SimpleUploadedFile(name, content)
        html = capture(client, "/en/commission/", form(photos=[upload]), **HTMX).content.decode()
        assert "is not a JPEG, PNG or WebP photo." in html
        assert not CommissionRequest.objects.exists()


def make_request(client, capture, **extra) -> CommissionRequest:
    capture(client, "/en/commission/", form(photos=[make_jpeg(name="ref.jpg")], **extra))
    return CommissionRequest.objects.latest("pk")


class TestAdmin:
    def test_inbox_opens_on_open_requests(self, client, admin_client, en, capture):
        first = make_request(client, capture, name="Open one")
        CommissionRequest.objects.create(
            name="Done one", email="d@example.com", description="x", status="declined"
        )
        html = admin_client.get("/manage/pages/commissionrequest/").content.decode()
        assert "Open one" in html and "Done one" not in html
        everything = admin_client.get("/manage/pages/commissionrequest/?view=all").content.decode()
        assert "Done one" in everything
        assert first.pk

    def test_badge_counts_new_requests(self, client, en, capture):
        make_request(client, capture)
        assert new_commissions(None) == "1"
        CommissionRequest.objects.update(status="in_talks")
        assert new_commissions(None) == ""

    def test_staff_see_the_private_photo(self, client, admin_client, en, capture):
        request = make_request(client, capture)
        photo = request.photos.get()
        url = f"/manage/pages/commissionrequest/{request.pk}/photo/{photo.pk}/"
        response = admin_client.get(url)
        assert response.status_code == 200 and response["Content-Type"] == "image/jpeg"
        assert "private" in response["Cache-Control"] and "no-store" in response["Cache-Control"]
        assert b"".join(response.streaming_content)[:2] == b"\xff\xd8"
        page = admin_client.get(f"/manage/pages/commissionrequest/{request.pk}/change/")
        assert url in page.content.decode()

    def test_nobody_else_sees_it(self, client, en, capture):
        request = make_request(client, capture)
        photo = request.photos.get()
        url = f"/manage/pages/commissionrequest/{request.pk}/photo/{photo.pk}/"
        assert client.get(url).status_code == 302  # to the admin login
        shopper = User.objects.create_user("shopper", "s@example.com", "pw")
        verified_login(client, shopper)
        assert client.get(url).status_code == 302
        assert "/media/" not in photo.image.name

    def test_a_photo_of_another_request_is_404(self, client, admin_client, en, capture):
        one = make_request(client, capture)
        two = make_request(client, capture, name="Other")
        photo = two.photos.get()
        url = f"/manage/pages/commissionrequest/{one.pk}/photo/{photo.pk}/"
        assert admin_client.get(url).status_code == 404

    def test_owner_moves_the_status_on(self, client, admin_client, en, capture):
        request = make_request(client, capture)
        response = admin_client.post(
            f"/manage/pages/commissionrequest/{request.pk}/change/",
            {"status": "in_talks", "internal_notes": "Called her."},
        )
        assert response.status_code == 302
        request.refresh_from_db()
        assert (request.status, request.internal_notes) == ("in_talks", "Called her.")

    def test_remove_personal_data_deletes_the_photos(self, client, admin_client, en, capture):
        request = make_request(client, capture)
        path = Path(request.photos.get().image.path)
        assert path.exists()
        admin_client.post(
            "/manage/pages/commissionrequest/?view=all",
            {"action": "anonymize", "_selected_action": [request.pk]},
        )
        request.refresh_from_db()
        assert request.anonymized_at is not None
        assert (request.name, request.phone, request.description) == ("—", "", "")
        assert request.email.endswith("@example.invalid")
        assert not CommissionPhoto.objects.exists() and not path.exists()

    def test_anonymize_twice_is_harmless(self, client, en, capture):
        request = make_request(client, capture)
        anonymize_request(request)
        anonymize_request(request)
        assert request.name == "—"


def test_deleting_a_request_deletes_its_photo_files(client, en, capture):
    request = make_request(client, capture)
    path = Path(request.photos.get().image.path)
    assert path.exists()
    request.delete()  # the admin's "Delete" (photos cascade)
    assert not path.exists()
