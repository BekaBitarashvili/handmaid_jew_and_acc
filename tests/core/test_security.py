"""Security headers and the template rules the strict CSP depends on (SPEC §12)."""

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.django_db
TEMPLATES = Path(__file__).resolve().parents[2] / "templates"
HTMX = {"HTTP_HX_REQUEST": "true"}


def directives(header: str) -> dict[str, list[str]]:
    parts = (part.strip().split() for part in header.split(";") if part.strip())
    return {name: values for name, *values in parts}


class TestStorefrontPolicy:
    def test_strict_policy(self, client):
        csp = directives(client.get("/en/").headers["Content-Security-Policy"])
        assert csp["default-src"] == ["'self'"]
        assert csp["style-src"] == ["'self'"]
        assert csp["script-src"][0] == "'self'"
        assert all(v == "'self'" or v.startswith("'nonce-") for v in csp["script-src"])
        for name in ("frame-ancestors", "object-src", "frame-src"):
            assert csp[name] == ["'none'"]
        assert csp["form-action"] == ["'self'"] and csp["base-uri"] == ["'self'"]
        assert csp["connect-src"] == ["'self'"] and csp["font-src"] == ["'self'"]
        header = client.get("/en/").headers["Content-Security-Policy"]
        assert "unsafe-inline" not in header and "unsafe-eval" not in header

    def test_htmx_partials_carry_it_too(self, client):
        response = client.get("/en/cart/drawer/", **HTMX)
        assert "script-src 'self'" in response.headers["Content-Security-Policy"]

    def test_json_ld_nonce_matches_the_header(self, client):
        response = client.get("/en/")
        nonce = re.search(r"'nonce-([^']+)'", response.headers["Content-Security-Policy"])[1]
        assert f'<script type="application/ld+json" nonce="{nonce}">' in response.content.decode()

    def test_htmx_runs_without_eval_or_inline_styles(self, client):
        html = client.get("/en/").content.decode()
        config = re.search(r"<meta name=\"htmx-config\" content='([^']+)'>", html)[1]
        import json

        config = json.loads(config)
        assert config["allowEval"] is False and config["includeIndicatorStyles"] is False
        assert "style" not in config["attributesToSettle"]

    def test_no_nonce_without_json_ld(self, client):
        assert "nonce-" not in client.get("/en/cart/").headers["Content-Security-Policy"]

    def test_media_host_is_allowed_for_images(self, settings, client):
        from django.test import override_settings

        directives_ = {**settings.CONTENT_SECURITY_POLICY["DIRECTIVES"]}
        directives_["img-src"] = [*directives_["img-src"], "https://media.example.com"]
        with override_settings(CONTENT_SECURITY_POLICY={"DIRECTIVES": directives_}):
            header = client.get("/en/").headers["Content-Security-Policy"]
        assert "img-src 'self' data: https://media.example.com" in header


class TestAdminPolicy:
    def test_own_policy_with_no_outside_hosts(self, client):
        header = client.get("/manage/login/").headers["Content-Security-Policy"]
        csp = directives(header)
        assert "'unsafe-inline'" in csp["script-src"] and "'unsafe-eval'" in csp["script-src"]
        assert csp["frame-ancestors"] == ["'none'"] and csp["form-action"] == ["'self'"]
        assert "http" not in header and "nonce-" not in header

    def test_admin_lives_at_the_configured_path_only(self, client):
        assert client.get("/admin/").status_code == 404
        assert client.get("/manage/login/").status_code == 200


class TestHeaders:
    @pytest.mark.parametrize("path", ["/en/", "/manage/login/", "/healthz/"])
    def test_security_headers(self, client, path):
        headers = client.get(path).headers
        assert headers["X-Content-Type-Options"] == "nosniff"
        assert headers["X-Frame-Options"] == "DENY"
        assert headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
        assert headers["Cross-Origin-Opener-Policy"] == "same-origin"
        policy = headers["Permissions-Policy"]
        for feature in ("camera=()", "microphone=()", "geolocation=()", "payment=()"):
            assert feature in policy


def storefront_templates():
    for path in TEMPLATES.rglob("*.html"):
        relative = path.relative_to(TEMPLATES).as_posix()
        if relative.startswith(("emails/", "admin/", "catalog/widgets/")):
            continue  # emails need inline styles; admin pages and widgets have their own policy
        if relative in ("core/styleguide.html", "core/_swatch_group.html"):
            continue  # DEBUG-only page, exempted with csp_update in its view
        html = path.read_text(encoding="utf-8")
        html = re.sub(r"{% comment %}.*?{% endcomment %}|{#.*?#}", "", html, flags=re.S)
        yield pytest.param(relative, html, id=relative)


# Things Alpine's CSP build can't evaluate (statements, functions, globals).
ALPINE_ATTR = re.compile(r'\s(?:x-[a-z.:-]+|@[a-z.:-]+|:[a-z-]+)="([^"]*)"')
NOT_FOR_CSP_ALPINE = re.compile(
    r"=>|\bfunction\b|\bwindow\.|\bdocument\.|\bnavigator\.|\bif\s*\(|;\s*\S|setTimeout"
)


@pytest.mark.parametrize(
    ("name", "html"),
    list(storefront_templates()),
    ids=lambda v: v if "/" in str(v) or str(v).endswith(".html") else "",
)
def test_storefront_template_follows_the_csp(name, html):
    assert 'style="' not in html, f"{name}: inline style attribute (use a class or SVG attribute)"
    for script in re.findall(r"<script\b[^>]*>", html):
        assert "src=" in script or "application/ld+json" in script or "json" in script, (
            f"{name}: inline <script> ({script})"
        )
    assert not re.search(r"\son[a-z]+=", html), f"{name}: inline event handler"
    assert not re.search(r'hx-trigger="[^"]*\[', html), f"{name}: hx-trigger filters need eval"
    assert "hx-on" not in html and 'hx-vals="js:' not in html, f"{name}: htmx eval"
    for expression in ALPINE_ATTR.findall(html):
        assert not NOT_FOR_CSP_ALPINE.search(expression), (
            f"{name}: Alpine expression {expression!r} needs the CSP-safe form (site.js)"
        )
