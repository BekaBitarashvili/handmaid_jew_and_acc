from huey.contrib.djhuey import db_task


@db_task(retries=3, retry_delay=60)
def send_security_email(kind: str, context: dict) -> int:
    from .security_emails import send

    return send(kind, context)
