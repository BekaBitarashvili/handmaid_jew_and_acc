import json
import re

import pytest

from apps.pages.models import FAQGroup, FAQItem

pytestmark = pytest.mark.django_db
NOINDEX = '<meta name="robots" content="noindex'


def ld(html):
    return [
        json.loads(b)
        for b in re.findall(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', html)
    ]


def make(group_order=0, **item):
    group = FAQGroup.objects.create(
        title_ka="მიწოდება", title_en=f"Delivery {group_order}", sort_order=group_order
    )
    defaults = {
        "question_ka": "კითხვა?",
        "question_en": "Question?",
        "answer_ka": "<p>პასუხი</p>",
        "answer_en": "<p>Answer</p>",
    }
    return group, FAQItem.objects.create(group=group, **{**defaults, **item})


def test_empty_faq_is_a_noindex_note(client, en):
    html = client.get("/en/faq/").content.decode()
    assert "Questions and answers will appear here soon." in html and NOINDEX in html
    assert not any(block.get("@type") == "FAQPage" for block in ld(html))


def test_groups_and_items_in_order(client, en):
    later, _ = make(group_order=5, question_en="Later question?")
    first, item = make(group_order=1, question_en="First question?")
    FAQItem.objects.create(
        group=first,
        question_ka="ა",
        question_en="Second in group?",
        answer_ka="<p>ა</p>",
        sort_order=3,
    )
    FAQItem.objects.create(
        group=first, question_ka="ბ", question_en="Hidden?", answer_ka="<p>ბ</p>", is_active=False
    )
    FAQGroup.objects.create(title_ka="ცარიელი", title_en="Empty group")
    html = client.get("/en/faq/").content.decode()
    assert (
        html.index("First question?")
        < html.index("Second in group?")
        < html.index("Later question?")
    )
    assert "Hidden?" not in html and "Empty group" not in html
    assert NOINDEX not in html
    (faq,) = [block for block in ld(html) if block.get("@type") == "FAQPage"]
    assert [q["name"] for q in faq["mainEntity"]] == [
        "First question?",
        "Second in group?",
        "Later question?",
    ]
    assert faq["mainEntity"][0]["acceptedAnswer"]["text"] == "Answer"


def test_english_falls_back_to_georgian(client, en):
    make(question_en="", answer_en="")
    html = client.get("/en/faq/").content.decode()
    assert "კითხვა?" in html and "პასუხი" in html


def test_footer_links_to_the_faq_only_once_it_has_questions(client, en):
    footer = lambda: client.get("/en/").content.decode().split("<footer", 1)[1]  # noqa: E731
    assert 'href="/en/faq/"' not in footer()
    make()
    assert 'href="/en/faq/"' in footer()


def test_answers_are_sanitised():
    _, item = make(answer_ka='<p onclick="x()">ok</p><script>alert(1)</script>')
    item.refresh_from_db()
    assert "script" not in item.answer_ka and "onclick" not in item.answer_ka
