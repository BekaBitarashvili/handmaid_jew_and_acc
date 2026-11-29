import pytest
from django.utils import translation


@pytest.fixture
def ka():
    with translation.override("ka"):
        yield


@pytest.fixture
def en():
    with translation.override("en"):
        yield


@pytest.fixture(autouse=True)
def _isolated_media(settings, tmp_path):
    """Uploads and thumbnails go to a temp folder, never into media/."""
    settings.MEDIA_ROOT = tmp_path / "media"


def verified_login(client, user):
    """Sign in as a staff member whose session passed two-step sign-in (SPEC §10)."""
    from django_otp import DEVICE_ID_SESSION_KEY
    from django_otp.plugins.otp_totp.models import TOTPDevice

    device = TOTPDevice.objects.filter(user=user, confirmed=True).first()
    if device is None:
        device = TOTPDevice.objects.create(user=user, name="test", confirmed=True)
    client.force_login(user)
    session = client.session
    session[DEVICE_ID_SESSION_KEY] = device.persistent_id
    session.save()
    return client


@pytest.fixture
def admin_client(db, admin_user):
    """pytest-django's admin_client (its own Client), signed in with a verified second
    factor."""
    from django.test import Client

    return verified_login(Client(), admin_user)
