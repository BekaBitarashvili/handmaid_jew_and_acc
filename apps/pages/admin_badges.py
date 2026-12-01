def unhandled_messages(request) -> str:
    """Sidebar badge: contact messages waiting for an answer ("" hides it)."""
    from .models import ContactMessage

    count = ContactMessage.objects.filter(handled_at__isnull=True).count()
    return str(count) if count else ""


def new_commissions(request) -> str:
    """Sidebar badge: commission requests nobody has looked at yet ("" hides it)."""
    from .models import CommissionRequest

    count = CommissionRequest.objects.filter(status=CommissionRequest.Status.NEW).count()
    return str(count) if count else ""
