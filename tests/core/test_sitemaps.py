import json
import re
from urllib.parse import urlparse

import pytest
from django.conf import settings

from apps.catalog.models import Product
from apps.core.models import SiteSettings
from apps.pages.models import FAQGroup, FAQItem, HeroSlide, Page, PageSection
from tests.catalog.factories import CategoryFactory, ProductFactory, ProductImageFactory, make_jpeg

pytestmark = pytest.mark.django_db

LOC = re.compile(r"<loc>([^<]+)</loc>")
NOINDEX = '<meta name="robots" content="noindex'


def locs(client, path: str) -> list[str]:
    response = client.get(path)
    assert response.status_code == 200, path
    assert response["Content-Type"].startswith("application/xml")
    return LOC.findall(response.content.decode())


def all_urls(client) -> dict[str, list[str]]:
    return {urlparse(s).path: locs(client, urlparse(s).path) for s in locs(client, "/sitemap.xml")}


@pytest.fixture
def shop():
    category = CategoryFactory(name_en="Necklaces", name_ka="ყელსაბამები")
    live = ProductFactory(category=category, status=Product.Status.ACTIVE, name_en="Live piece")
    ProductImageFactory(product=live)
    sold = ProductFactory(category=category, status=Product.Status.SOLD, name_en="Sold piece")
    hidden = ProductFactory(category=category, status=Product.Status.HIDDEN, name_en="Hidden")
    draft = ProductFactory(category=category, status=Product.Status.DRAFT, name_en="Draft")
    return {"category": category, "live": live, "sold": sold, "hidden": hidden, "draft": draft}


class TestIndex:
    def test_one_file_per_section_and_language(self, client):
        sections = [urlparse(u).path for u in locs(client, "/sitemap.xml")]
        assert sections == [
            "/sitemap-pages-ka.xml",
            "/sitemap-pages-en.xml",
            "/sitemap-categories-ka.xml",
            "/sitemap-categories-en.xml",
            "/sitemap-products-ka.xml",
            "/sitemap-products-en.xml",
        ]

    def test_alternates_with_x_default(self, client, shop):
        xml = client.get("/sitemap-products-en.xml").content.decode()
        live = shop["live"]
        assert f"<loc>http://testserver/en/product/{live.slug_en}/</loc>" in xml
        assert f'hreflang="ka" href="http://testserver/ka/product/{live.slug_ka}/"' in xml
        assert f'hreflang="x-default" href="http://testserver/ka/product/{live.slug_ka}/"' in xml


class TestWhatIsListed:
    def test_public_products_only(self, client, shop):
        urls = " ".join(locs(client, "/sitemap-products-en.xml"))
        assert shop["live"].slug_en in urls and shop["sold"].slug_en in urls
        assert shop["hidden"].slug_en not in urls and shop["draft"].slug_en not in urls

    def test_never_the_private_or_noindex_pages(self, client, shop):
        everything = " ".join(u for urls in all_urls(client).values() for u in urls)
        for path in (
            "/cart/",
            "/checkout/",
            "/wishlist/",
            "/account/",
            "/order/",
            "/cookies/settings/",
        ):
            assert path not in everything
        assert settings.ADMIN_URL not in everything

    def test_placeholder_pages_are_left_out_per_language(self, client):
        Page.objects.filter(key="terms").update(body_en="<p>Terms.</p>")
        PageSection.objects.create(
            page=Page.objects.get(key="about"), layout="text", heading_ka="ისტორია"
        )
        english = " ".join(locs(client, "/sitemap-pages-en.xml"))
        georgian = " ".join(locs(client, "/sitemap-pages-ka.xml"))
        assert "/en/terms/" in english and "/ka/terms/" not in georgian
        assert "/ka/about/" in georgian and "/en/about/" not in english
        assert "/privacy/" not in english + georgian

    def test_faq_only_with_questions(self, client):
        assert "/faq/" not in " ".join(locs(client, "/sitemap-pages-en.xml"))
        group = FAQGroup.objects.create(title_en="Care", title_ka="მოვლა")
        FAQItem.objects.create(group=group, question_en="Q?", question_ka="კ?", answer_en="A")
        assert "/en/faq/" in " ".join(locs(client, "/sitemap-pages-en.xml"))

    def test_sale_only_while_a_sale_has_pieces(self, client, shop):
        assert "/shop/sale/" not in " ".join(locs(client, "/sitemap-pages-en.xml"))


class TestEveryListedUrlIsIndexable:
    """The sitemap and the pages' own robots / canonical tags must agree."""

    def test_200_no_noindex_canonical_is_itself(self, client, shop):
        Page.objects.filter(key="privacy").update(body_ka="<p>ტექსტი</p>", body_en="<p>Text</p>")
        group = FAQGroup.objects.create(title_en="Care", title_ka="მოვლა")
        FAQItem.objects.create(group=group, question_en="Q?", question_ka="კ?", answer_en="A")
        checked = 0
        for urls in all_urls(client).values():
            for url in urls:
                path = urlparse(url).path
                response = client.get(path)
                assert response.status_code == 200, path
                html = response.content.decode()
                assert NOINDEX not in html, path
                assert f'<link rel="canonical" href="{url}">' in html, path
                checked += 1
        assert checked >= 20


class TestRobots:
    def test_rules_and_sitemap(self, client):
        response = client.get("/robots.txt")
        text = response.content.decode()
        assert response["Content-Type"] == "text/plain; charset=utf-8"
        assert text.startswith("User-agent: *\n")
        for line in (
            "Disallow: /ka/cart/",
            "Disallow: /en/checkout/",
            "Disallow: /en/order/",
            "Disallow: /ka/wishlist/s/",
            "Disallow: /payments/",
            "Sitemap: http://testserver/sitemap.xml",
        ):
            assert line in text
        assert settings.ADMIN_URL.strip("/") not in text
        # Pages that are only noindex stay crawlable (search engines must see the tag).
        assert "Disallow: /en/wishlist/\n" not in text


def ld_blocks(html: str) -> list[dict]:
    return [
        json.loads(block)
        for block in re.findall(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', html)
    ]


class TestStructuredData:
    def test_organization_and_website_on_home(self, client, en):
        site = SiteSettings.load()
        site.brand_name = "Atelier"
        site.instagram_url = "https://instagram.com/atelier"
        site.contact_email = "hello@example.com"
        site.save()
        blocks = {b["@type"]: b for b in ld_blocks(client.get("/en/").content.decode())}
        organization = blocks["Organization"]
        assert organization["name"] == "Atelier"
        assert organization["sameAs"] == ["https://instagram.com/atelier"]
        assert organization["contactPoint"]["email"] == "hello@example.com"
        assert "telephone" not in organization["contactPoint"]
        assert blocks["WebSite"]["url"] == "http://testserver/"


class TestOpenGraph:
    def test_no_image_without_a_source(self, client, en):
        html = client.get("/en/contact/").content.decode()
        assert 'property="og:image"' not in html
        assert '<meta name="twitter:card" content="summary">' in html

    def test_falls_back_to_the_first_hero_slide(self, client, en):
        HeroSlide.objects.create(image=make_jpeg(size=(2400, 1050), name="hero.jpg"), title="Hi")
        html = client.get("/en/contact/").content.decode()
        image = re.search(r'property="og:image" content="([^"]+)"', html).group(1)
        assert image.startswith("http://testserver/") and image.endswith(".jpg")
        assert '<meta property="og:image:width" content="1200">' in html
        assert '<meta property="og:image:height" content="630">' in html
        assert '<meta name="twitter:card" content="summary_large_image">' in html

    def test_site_photo_wins_over_the_slide(self, client, en):
        HeroSlide.objects.create(image=make_jpeg(size=(2400, 1050), name="hero.jpg"), title="Hi")
        site = SiteSettings.load()
        site.og_image = make_jpeg(size=(1600, 1000), name="share.jpg")
        site.save()
        html = client.get("/en/contact/").content.decode()
        assert re.search(r'property="og:image" content="[^"]*share[^"]*\.jpg"', html)

    def test_products_keep_their_own_photo(self, client, en, shop):
        html = client.get(shop["live"].get_absolute_url()).content.decode()
        image = re.search(r'property="og:image" content="([^"]+)"', html).group(1)
        assert "/products/" in image or "product" in image
        assert 'property="og:image:alt"' in html
