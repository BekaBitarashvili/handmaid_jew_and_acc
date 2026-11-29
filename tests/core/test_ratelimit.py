import pytest
from django.test import RequestFactory

from apps.core.ratelimit import client_ip, limited

rf = RequestFactory()


def request(remote="10.0.0.2", forwarded=None):
    meta = {"REMOTE_ADDR": remote}
    if forwarded is not None:
        meta["HTTP_X_FORWARDED_FOR"] = forwarded
    return rf.get("/", **meta)


class TestClientIp:
    def test_no_proxy_uses_remote_addr_and_ignores_the_header(self, settings):
        settings.TRUSTED_PROXY_COUNT = 0
        assert client_ip(request(forwarded="1.2.3.4")) == "10.0.0.2"

    def test_one_proxy_takes_the_right_most_entry(self, settings):
        settings.TRUSTED_PROXY_COUNT = 1
        assert client_ip(request(forwarded="203.0.113.7")) == "203.0.113.7"

    def test_a_forged_left_entry_is_ignored(self, settings):
        settings.TRUSTED_PROXY_COUNT = 1
        assert client_ip(request(forwarded="6.6.6.6, 203.0.113.7")) == "203.0.113.7"

    def test_two_proxies(self, settings):
        settings.TRUSTED_PROXY_COUNT = 2
        assert client_ip(request(forwarded="6.6.6.6, 203.0.113.7, 10.0.0.9")) == "203.0.113.7"

    def test_missing_or_garbage_header_falls_back_to_remote_addr(self, settings):
        settings.TRUSTED_PROXY_COUNT = 1
        assert client_ip(request()) == "10.0.0.2"
        assert client_ip(request(forwarded="not-an-ip")) == "10.0.0.2"

    def test_ipv6(self, settings):
        settings.TRUSTED_PROXY_COUNT = 1
        assert client_ip(request(forwarded=" 2001:db8::1")) == "2001:db8::1"


@pytest.fixture
def real_cache(settings):
    settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
    from django.core.cache import cache

    cache.clear()
    yield
    cache.clear()


class TestLimited:
    def test_counts_per_ip_and_scope(self, settings, real_cache):
        settings.TRUSTED_PROXY_COUNT = 1
        a, b = request(forwarded="203.0.113.1"), request(forwarded="203.0.113.2")
        assert [limited(a, "x", 2, 60) for _ in range(3)] == [False, False, True]
        assert limited(b, "x", 2, 60) is False  # another client behind the same proxy
        assert limited(a, "y", 2, 60) is False  # another scope

    def test_dummy_cache_never_blocks(self):
        assert limited(request(), "x", 0, 60) is False
