import logging
from datetime import timedelta

import httpx
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from integrations.models import Delivery
from integrations.utils.urls import validate_webhook_url
from integrations.utils.webhooks import (
    build_webhook_body,
    delivery_lease_seconds,
    get_destination_secret,
    sign_webhook_body,
)

logger = logging.getLogger(__name__)


class DeliveryClaimError(Exception):
    pass


def claim_delivery(delivery_id: str) -> Delivery | None:
    now = timezone.now()
    lease_cutoff = now - timedelta(seconds=delivery_lease_seconds())
    with transaction.atomic():
        claimed = (
            Delivery.objects.select_for_update(skip_locked=True)
            .filter(
                id=delivery_id,
                status__in=[Delivery.Status.PENDING, Delivery.Status.RETRYING],
            )
            .filter(
                # Ready to run now or locked by a crashed worker whose lease expired.
                models_Q(next_retry_at__isnull=True)
                | models_Q(next_retry_at__lte=now)
                | models_Q(locked_at__isnull=False, locked_at__lt=lease_cutoff)
            )
            .first()
        )
        if claimed is None:
            return None
        claimed.status = Delivery.Status.PROCESSING
        claimed.locked_at = now
        claimed.attempt_count += 1
        claimed.last_attempt_at = now
        claimed.save(
            update_fields=["status", "locked_at", "attempt_count", "last_attempt_at", "updated_at"]
        )
    return claimed


def models_Q(*args, **kwargs):
    from django.db.models import Q

    return Q(*args, **kwargs)


def send_webhook(*, delivery: Delivery, client: httpx.Client | None = None) -> httpx.Response:
    url = validate_webhook_url(delivery.destination_partner.webhook_url)
    body = build_webhook_body(event=delivery.event, delivery=delivery)
    body_bytes = httpx.Request("POST", url, json=body).content
    timestamp = body["timestamp"]
    secret = get_destination_secret(delivery.destination_partner)
    signature = sign_webhook_body(body=body_bytes, secret=secret, timestamp=timestamp)

    headers = {
        "Content-Type": "application/json",
        "X-Integration-Event-Id": str(delivery.event_id),
        "X-Integration-Delivery-Id": str(delivery.id),
        "X-Integration-Timestamp": timestamp,
        "X-Integration-Signature": signature,
    }

    owns_client = client is None
    client = client or httpx.Client(timeout=float(getattr(settings, "WEBHOOK_TIMEOUT_SECONDS", 10)))
    try:
        # No redirects by default (follow_redirects=False); prevents redirect-based SSRF.
        return client.post(url, content=body_bytes, headers=headers, follow_redirects=False)
    finally:
        if owns_client:
            client.close()
