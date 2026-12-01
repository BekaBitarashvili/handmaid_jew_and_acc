"""Demo hero slides and intro line (dev only). Copy is placeholder text the owner replaces."""

from apps.core.models import SiteSettings
from apps.core.placeholders import hero_image

from .models import HeroSlide

SLIDES = [
    # title en, title ka, subtitle en, subtitle ka
    (
        "Made by hand, made to last",
        "ხელით შექმნილი, დიდხანს სატარებელი",
        "Natural stones, slow work, one piece at a time.",
        "ბუნებრივი ქვები, აუჩქარებელი შრომა, თითო ნივთი ერთხელ.",
    ),
    (
        "Quiet colours of natural stone",
        "ბუნებრივი ქვის მშვიდი ფერები",
        "Amber, lapis and pearl, set in silver and brass.",
        "ქარვა, ლაჟვარდი და მარგალიტი — ვერცხლსა და თითბერში.",
    ),
    (
        "Pieces made only once",
        "ნივთები, რომლებიც მხოლოდ ერთხელ იქმნება",
        "When it is gone, a similar one can be made for you.",
        "როცა ნივთი გაიყიდება, შეგვიძლია მსგავსი შევქმნათ.",
    ),
]


def seed_hero() -> str:
    if HeroSlide.objects.exists():
        return "kept"
    for order, (title_en, title_ka, sub_en, sub_ka) in enumerate(SLIDES):
        HeroSlide.objects.create(
            image=hero_image(order, f"demo-hero-{order + 1}.jpg"),
            title_en=title_en,
            title_ka=title_ka,
            subtitle_en=sub_en,
            subtitle_ka=sub_ka,
            primary_text_en="Shop Now",
            primary_text_ka="ყიდვა",
            primary_link="/shop/",
            secondary_text_en="Explore Collections",
            secondary_text_ka="კოლექციების ნახვა",
            secondary_link="/shop/new/",
            sort_order=order,
        )
    site = SiteSettings.load()
    if not site.intro_text_en:
        site.intro_text_en = (
            "A small atelier of handmade jewelry and accessories — natural stones, "
            "one piece at a time."
        )
        site.intro_text_ka = (
            "ხელნაკეთი სამკაულებისა და აქსესუარების პატარა ატელიე — ბუნებრივი ქვები, "
            "თითო ნივთი ერთხელ."
        )
        site.save()
    return f"{len(SLIDES)} created (+ demo intro line)"


# Demo FAQ (dev only): generic questions, answers clearly marked as placeholders. The
# owner writes the real questions and answers (no invented policies, CLAUDE.md).
FAQ = [
    (
        ("ნივთები", "The pieces"),
        [
            ("თითოეული ნივთი ერთადერთია?", "Is every piece one of a kind?"),
            ("როგორ მოვუარო ბუნებრივ ქვას?", "How do I care for natural stones?"),
        ],
    ),
    (
        ("შეკვეთა და მიწოდება", "Ordering and delivery"),
        [
            ("როგორ გავიგო, სად არის ჩემი შეკვეთა?", "How do I know where my order is?"),
            ("შემიძლია საჩუქრად შეფუთვა?", "Can I have it gift wrapped?"),
        ],
    ),
]
DEMO_ANSWER = (
    "<p>სადემონსტრაციო პასუხი — რეალურ ტექსტს მფლობელი დაწერს.</p>",
    "<p>Demo answer — the owner writes the real text.</p>",
)


def seed_faq() -> str:
    from .models import FAQGroup, FAQItem

    if FAQGroup.objects.exists():
        return "kept"
    for order, ((group_ka, group_en), questions) in enumerate(FAQ):
        group = FAQGroup.objects.create(title_ka=group_ka, title_en=group_en, sort_order=order)
        for position, (question_ka, question_en) in enumerate(questions):
            FAQItem.objects.create(
                group=group,
                question_ka=question_ka,
                question_en=question_en,
                answer_ka=DEMO_ANSWER[0],
                answer_en=DEMO_ANSWER[1],
                sort_order=position,
            )
    return f"{sum(len(q) for _g, q in FAQ)} demo questions (placeholder answers)"


# Demo About page (dev only): shows the layout; every text says it is a placeholder.
DEMO_ABOUT = (
    "<p>სადემონსტრაციო ტექსტი — ატელიეს ისტორიას მფლობელი დაწერს.</p>",
    "<p>Demo text — the owner writes the atelier's story.</p>",
)


def seed_about() -> str:
    from apps.core.placeholders import category_tile, hero_image

    from .models import Page, PageSection

    page = Page.objects.filter(key=Page.Key.ABOUT).first()
    if page is None or page.sections.exists():
        return "kept"
    page.body_ka, page.body_en = DEMO_ABOUT
    page.save()
    blocks = [
        (PageSection.Layout.IMAGE_LEFT, category_tile("necklace", 1, "demo-about-1.jpg")),
        (PageSection.Layout.TEXT, None),
        (PageSection.Layout.IMAGE_RIGHT, category_tile("bracelet", 2, "demo-about-2.jpg")),
        (PageSection.Layout.FULL, hero_image(1, "demo-about-wide.jpg")),
    ]
    for order, (layout, image) in enumerate(blocks):
        section = PageSection(
            page=page,
            layout=layout,
            heading_ka=f"სადემონსტრაციო სათაური {order + 1}",
            heading_en=f"Demo heading {order + 1}",
            body_ka=DEMO_ABOUT[0],
            body_en=DEMO_ABOUT[1],
            sort_order=order,
        )
        if image is not None:
            section.image = image
            section.alt_ka = "სადემონსტრაციო ფოტო"
            section.alt_en = "Demo photo"
        if layout == PageSection.Layout.FULL:
            section.heading_ka = section.heading_en = ""
            section.body_ka = section.body_en = ""
        section.save()
    return f"{len(blocks)} demo sections (placeholder text)"
