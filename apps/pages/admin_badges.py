def unhandled_messages(request) -> str:
    """Sidebar badge: contact messages waiting for an answer ("" hides it)."""
    from .models import ContactMessage

    count = ContactMessage.objects.filter(handled_at__isnull=True).count()
    return str(count) if count else ""
