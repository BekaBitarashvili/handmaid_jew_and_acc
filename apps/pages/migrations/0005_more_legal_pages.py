"""Shipping & Returns and the Cookie Policy join Terms and Privacy (Phase 1f). Empty text:
the owner provides it; the pages say so until then. Pages that already have text start at
version 1."""

from django.db import migrations

PAGES = [
    ("shipping_returns", "მიწოდება და დაბრუნება", "Shipping and returns"),
    ("cookies", "ქუქი-ფაილების პოლიტიკა", "Cookie policy"),
]


def create(apps, schema_editor):
    Page = apps.get_model("pages", "Page")
    for key, title_ka, title_en in PAGES:
        Page.objects.get_or_create(
            key=key, defaults={"title": title_ka, "title_ka": title_ka, "title_en": title_en}
        )
    for page in Page.objects.filter(version=0):
        if (page.body_ka or "").strip() or (page.body_en or "").strip():
            page.version = 1
            page.text_updated_at = page.updated_at
            page.save(update_fields=["version", "text_updated_at"])


class Migration(migrations.Migration):
    dependencies = [("pages", "0004_legal_versions")]

    operations = [migrations.RunPython(create, migrations.RunPython.noop)]
