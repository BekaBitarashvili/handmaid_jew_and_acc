from huey.contrib.djhuey import db_task

from .models import ContactMessage


@db_task(retries=3, retry_delay=60)
def send_contact_emails(message_id: int) -> int:
    from .emails import send_contact_emails as send

    message = ContactMessage.objects.filter(pk=message_id).first()
    return send(message) if message else 0


@db_task(retries=2, retry_delay=30)
def generate_section_renditions(section_id: int) -> int:
    """Pre-build an About photo's crops (the page would otherwise make them on first view)."""
    from apps.catalog.images import admin_thumb, responsive

    from .models import PageSection

    section = PageSection.objects.filter(pk=section_id).first()
    if section is None or not section.image:
        return 0
    if section.layout == PageSection.Layout.FULL:
        responsive(section.image, (16, 7))
        responsive(section.image, (4, 5), widths=(480, 768, 1080))
    else:
        responsive(section.image, (4, 5))
    admin_thumb(section.image)
    return 1


@db_task(retries=3, retry_delay=60)
def send_commission_emails(request_id: int) -> int:
    from .emails import send_commission_emails as send
    from .models import CommissionRequest

    request = CommissionRequest.objects.filter(pk=request_id).first()
    return send(request) if request else 0
