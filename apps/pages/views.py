from django.conf import settings
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.html import strip_tags
from django.utils.translation import get_language
from django.utils.translation import gettext as _
from django.views.decorators.http import require_http_methods

from apps.catalog.models import Category
from apps.catalog.queries import (
    COLLECTION_NEW,
    COLLECTION_SALE,
    ProductFilters,
    filter_products,
    listed_products,
)
from apps.core.cookies import site_cookies
from apps.core.models import SiteSettings
from apps.core.ratelimit import limited, too_many
from apps.core.seo import Seo, alternates, describe, simple_seo
from apps.promotions.services import applies, running_sales

from . import commission as commissions
from .contact import receive
from .forms import (
    DESCRIPTION_MAX,
    MESSAGE_MAX,
    PHOTO_ACCEPT,
    CommissionForm,
    ContactForm,
    new_stamp,
)
from .models import HeroSlide, Page
from .services import about_page, about_sections, faq_groups


def home(request: HttpRequest) -> HttpResponse:
    """Home page (redesign, docs/design/home-reference.jpeg)."""
    sales = running_sales()
    new_items = list(
        filter_products(listed_products(), ProductFilters(), collection=COLLECTION_NEW)[:4]
    )
    banner_sale = next((sale for sale in sales if sale.show_on_home), None)
    example = None
    if banner_sale is not None:
        # The banner's old -> new price is a real discounted piece, never invented numbers.
        on_sale = filter_products(listed_products(), ProductFilters(), collection=COLLECTION_SALE)
        example = next((p for p in on_sale[:24] if applies(banner_sale, p)), None)
        if example is None:
            banner_sale = None  # nothing in this sale is listed right now
    brand = SiteSettings.load().brand_name
    seo = Seo(
        title=f"{brand} — {_('Handmade jewelry with natural stones')}",
        description=describe(
            SiteSettings.load().intro_text, _("Handmade jewelry with natural stones")
        ),
        canonical=request.build_absolute_uri(reverse("pages:home")),
        alternates=alternates(request, lambda: reverse("pages:home")),
        json_ld=[
            {
                "@context": "https://schema.org",
                "@type": "Organization",
                "name": brand,
                "url": request.build_absolute_uri("/"),
            }
        ],
    )
    return render(
        request,
        "pages/home.html",
        {
            "slides": list(HeroSlide.objects.filter(is_active=True)),
            "tiles": Category.objects.filter(is_active=True, show_on_home=True).order_by(
                "home_order", "pk"
            )[:4],
            "new_items": new_items,
            "banner_sale": banner_sale,
            "example": example,
            "seo": seo,
        },
    )


def about(request: HttpRequest) -> HttpResponse:
    """The owner's story: intro + editorial blocks (SPEC §9.4). Until it has text in this
    language the page says so and stays out of search results (no invented text)."""
    page = about_page()
    language = (get_language() or "ka")[:2]
    placeholder = page is None or page.is_placeholder
    sections = [] if placeholder else about_sections(page, language)
    title = page.title if page else _("About")
    seo = simple_seo(request, "pages:about", title, noindex=placeholder)
    if not placeholder:
        seo.description = describe(
            page.text_for(language),
            *(getattr(s, f"body_{language}", "") for s in sections),
            seo.description,
        )
        first_photo = next((s.image for s in sections if s.image), None)
        if first_photo:
            seo.og_image = request.build_absolute_uri(first_photo.url)
    return render(
        request,
        "pages/about.html",
        {
            "page": page,
            "title": title,
            "intro": page.text_for(language) if page and not placeholder else "",
            "sections": sections,
            "placeholder": placeholder,
            "seo": seo,
        },
    )


CONTACT_WINDOW = 60 * 60  # settings.CONTACT_RATE_LIMIT messages per IP per hour


@require_http_methods(["GET", "POST"])
def contact(request: HttpRequest) -> HttpResponse:
    """Contact details from Site settings and the contact form. With HTMX the form swaps to
    the thank-you note in place; without JS it is a normal POST + redirect."""
    form = ContactForm(request.POST if request.method == "POST" else None)
    sent = request.method == "GET" and request.GET.get("sent") == "1"
    if request.method == "POST" and form.is_valid():
        if limited(request, "contact", settings.CONTACT_RATE_LIMIT, CONTACT_WINDOW):
            if not request.htmx:
                return too_many(request)
            form.add_error(None, _("Too many messages. Please wait a while and try again."))
        else:
            if not form.is_bot():  # a bot gets the same thank-you, but nothing is kept
                receive(form.cleaned_data, get_language() or "ka")
            if not request.htmx:
                return redirect(f"{reverse('pages:contact')}?sent=1#contact-form")
            sent = True
    context = {
        "form": form,
        "sent": sent,
        "stamp": request.POST.get("started") or new_stamp(),
        "message_max": MESSAGE_MAX,
        "seo": simple_seo(request, "pages:contact", _("Contact"), noindex=sent),
    }
    if request.htmx:
        return render(request, "pages/_contact_form_partial.html", context)
    return render(request, "pages/contact.html", context)


COMMISSION_WINDOW = 60 * 60  # settings.COMMISSION_RATE_LIMIT requests per IP per hour


@require_http_methods(["GET", "POST"])
def commission(request: HttpRequest) -> HttpResponse:
    """“Commission a similar piece” (SPEC §5 pages): `?product=<SKU>` shows the piece it
    starts from (only public pieces open to commissions). Same protection and HTMX /
    no-JS behaviour as the contact form."""
    posted = request.method == "POST"
    sku = (request.POST if posted else request.GET).get("product", "")
    product = commissions.reference_product(sku)
    form = CommissionForm(request.POST, request.FILES) if posted else CommissionForm()
    sent = not posted and request.GET.get("sent") == "1"
    if posted and form.is_valid():
        if limited(request, "commission", settings.COMMISSION_RATE_LIMIT, COMMISSION_WINDOW):
            if not request.htmx:
                return too_many(request)
            form.add_error(None, _("Too many requests. Please wait a while and try again."))
        else:
            if not form.is_bot():  # a bot gets the same thank-you, but nothing is kept
                commissions.receive(form.cleaned_data, product, get_language() or "ka")
            if not request.htmx:
                return redirect(f"{reverse('pages:commission')}?sent=1#commission-form")
            sent = True
    context = {
        "form": form,
        "sent": sent,
        "product": product,
        "stamp": request.POST.get("started") or new_stamp(),
        "description_max": DESCRIPTION_MAX,
        "photo_accept": PHOTO_ACCEPT,
        "seo": simple_seo(request, "pages:commission", _("Commission a piece"), noindex=sent),
    }
    if request.htmx:
        return render(request, "pages/_commission_form_partial.html", context)
    return render(request, "pages/commission.html", context)


def account(request: HttpRequest) -> HttpResponse:
    """Optional customer accounts are Phase 3; checkout never requires one (guest checkout)."""
    return render(
        request,
        "pages/account.html",
        {"seo": simple_seo(request, "pages:account", _("Account"), noindex=True)},
    )


def faq(request: HttpRequest) -> HttpResponse:
    """FAQ (owner-written). Until there are questions, a short note and noindex."""
    groups = faq_groups()
    seo = simple_seo(request, "pages:faq", _("Frequently asked questions"), noindex=not groups)
    if groups:
        seo.json_ld = [
            {
                "@context": "https://schema.org",
                "@type": "FAQPage",
                "mainEntity": [
                    {
                        "@type": "Question",
                        "name": item.question,
                        "acceptedAnswer": {"@type": "Answer", "text": strip_tags(item.answer)},
                    }
                    for group in groups
                    for item in group.shown
                ],
            }
        ]
    return render(request, "pages/faq.html", {"groups": groups, "seo": seo})


def legal_page(request: HttpRequest, key: str) -> HttpResponse:
    """Terms, Privacy, Shipping & Returns, Cookie Policy. Until the owner adds the text in
    this language, the page says it is coming (and stays out of search results). The
    Cookie Policy also lists the cookies the site really sets."""
    page = get_object_or_404(Page, key=key)
    return render(
        request,
        "pages/legal.html",
        {
            "page": page,
            "cookies": site_cookies() if key == Page.Key.COOKIES else None,
            "seo": simple_seo(
                request, Page.URL_NAMES[page.key], page.title, noindex=page.is_placeholder
            ),
        },
    )
