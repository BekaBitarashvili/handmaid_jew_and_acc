"""Commission requests (SPEC §5 pages, Phase 2): store the request and its reference photos
(metadata removed, private storage), then email the owner and send the customer an
auto-reply, both by huey after the transaction commits."""

import logging

from django.db import transaction
from django.utils import timezone

from apps.catalog.models import Product
from apps.catalog.services.images import InvalidImageError, process_upload

from .models import CommissionPhoto, CommissionRequest

logger = logging.getLogger(__name__)


def reference_product(sku: str) -> Product | None:
    """The piece a request starts from: public (active or sold) and open to commissions."""
    sku = (sku or "").strip()
    if not sku:
        return None
    return (
        Product.objects.filter(
            sku=sku,
            allow_commission_request=True,
            status__in=(Product.Status.ACTIVE, Product.Status.SOLD),
        )
        .prefetch_related("images")
        .first()
    )


@transaction.atomic
def receive(data: dict, product: Product | None, language: str) -> CommissionRequest:
    budget = data.get("budget")
    request = CommissionRequest.objects.create(
        reference_product=product,
        reference_sku=product.sku if product else "",
        name=data["name"],
        email=data["email"],
        phone=data.get("phone", ""),
        description=data["description"],
        budget=budget,
        budget_label=budget.label if budget else "",
        language=language,
    )
    for order, upload in enumerate(data.get("photos") or []):
        try:
            processed = process_upload(upload)  # rotation applied, ALL metadata removed
        except InvalidImageError:
            logger.warning("commission %s: unreadable photo skipped", request.pk)
            continue
        CommissionPhoto.objects.create(request=request, image=processed.file, sort_order=order)
    from .tasks import send_commission_emails

    request_id = request.pk
    transaction.on_commit(lambda: send_commission_emails(request_id))
    return request


def delete_photos(request: CommissionRequest) -> int:
    """Delete the files from storage and their rows."""
    count = 0
    for photo in request.photos.all():
        photo.image.delete(save=False)
        photo.delete()
        count += 1
    return count


def anonymize_request(request: CommissionRequest) -> None:
    """Remove the customer's details, text and photos (on request, SPEC §11)."""
    if request.anonymized_at is not None:
        return
    delete_photos(request)
    request.name = "—"
    request.email = f"anonymized-{request.pk}@example.invalid"
    request.phone = ""
    request.description = ""
    request.internal_notes = ""
    request.anonymized_at = timezone.now()
    request.save(
        update_fields=[
            "name",
            "email",
            "phone",
            "description",
            "internal_notes",
            "anonymized_at",
        ]
    )
