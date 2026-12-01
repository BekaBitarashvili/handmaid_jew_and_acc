"""Performance settings (SPEC §12): compressed HTML, static files left to WhiteNoise."""

import gzip

import pytest

pytestmark = pytest.mark.django_db


def test_html_is_compressed(client, en):
    response = client.get("/en/", HTTP_ACCEPT_ENCODING="gzip, br")
    assert response["Content-Encoding"] == "gzip"
    assert "Accept-Encoding" in response["Vary"]
    assert b"<html" in gzip.decompress(response.content)


def test_static_files_never_pass_through_gzip(client, settings):
    settings.WHITENOISE_USE_FINDERS = True  # serve from static/ without collectstatic
    middleware = settings.MIDDLEWARE
    assert middleware.index("django.middleware.gzip.GZipMiddleware") > middleware.index(
        "whitenoise.middleware.WhiteNoiseMiddleware"
    )
    response = client.get("/static/fonts/firago-400-latin.woff2", HTTP_ACCEPT_ENCODING="gzip")
    assert response.status_code == 200
    assert not response.has_header("Content-Encoding")  # woff2 is compressed already
