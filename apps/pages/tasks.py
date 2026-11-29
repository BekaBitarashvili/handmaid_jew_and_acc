from huey.contrib.djhuey import db_task

from .models import ContactMessage


@db_task(retries=3, retry_delay=60)
def send_contact_emails(message_id: int) -> int:
    from .emails import send_contact_emails as send

    message = ContactMessage.objects.filter(pk=message_id).first()
    return send(message) if message else 0
