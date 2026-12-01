"""Private file storage (SPEC §5 pages: commission reference photos).

Files here never get a public URL: dev keeps them in `private_media/` (outside
MEDIA_ROOT, so `/media/` never serves them), production in a separate private bucket.
Staff open them through a staff-only admin view that streams the file
(`apps/pages/admin.py`).
"""

from django.core.files.storage import storages


def private_storage():
    """Callable for `FileField(storage=...)`: evaluated when the models load."""
    return storages["private"]
