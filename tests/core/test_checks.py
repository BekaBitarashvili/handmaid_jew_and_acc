from apps.core.checks import admin_url_not_guessable, proxy_count_set


def test_guessable_admin_url_fails_the_deploy_check(settings):
    for url in ("admin/", "manage/", "manage-change-me/"):
        settings.ADMIN_URL = url
        assert [e.id for e in admin_url_not_guessable(None)] == ["core.E001"]
    settings.ADMIN_URL = "studio-7f3k/"
    assert admin_url_not_guessable(None) == []


def test_proxy_count_must_be_set_for_deploys(settings):
    settings.TRUSTED_PROXY_COUNT = 0
    assert [e.id for e in proxy_count_set(None)] == ["core.E002"]
    settings.TRUSTED_PROXY_COUNT = 1
    assert proxy_count_set(None) == []
