import logging
from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.utils import timezone

from integrations.models import Delivery
from integrations.services.delivery_dispatch import claim_delivery, send_webhook

logger = logging.getLogger(__name__)


def compute_retry_delay(attempt_count: int, retry_after: int | None = None) -> int:
    if retry_after is not None:
        return max(0, min(retry_after, int(getattr(settings, "WEBHOOK_MAX_RETRY_AFTER_SECONDS", 3600))))
    backoff = getattr(settings, "WEBHOOK_RETRY_BACKOFF_SECONDS", (5, 30, 120))
    index = min(max(attempt_count - 1, 0), len(backoff) - 1)
    return int(backoff[index])


def is_retryable_status(http_status: int | None) -> bool:
    if http_status is None:
        return True
    return http_status == 429 or 500 <= http_status <= 599


def parse_retry_after(response) -> int | None:
    value = getattr(response, "headers", {}).get("Retry-After")
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


@shared_task(bind=True, name="integrations.deliver_webhook")
def deliver_webhook(self, delivery_id: str, *, http_client=None):
    delivery = claim_delivery(delivery_id)
    if delivery is None:
        return {"delivery_id": delivery_id, "status": "skipped"}

    try:
        response = send_webhook(delivery=delivery, client=http_client)
        http_status = response.status_code
        delivery.last_http_status = http_status
        delivery.last_error = "" if 200 <= http_status < 300 else f"HTTP {http_status}"

        if 200 <= http_status < 300:
            delivery.status = Delivery.Status.DELIVERED
            delivery.locked_at = None
            delivery.next_retry_at = None
            delivery.delivered_at = timezone.now()
            delivery.save(
                update_fields=[
                    "status",
                    "locked_at",
                    "next_retry_at",
                    "last_http_status",
                    "last_error",
                    "delivered_at",
                    "updated_at",
                ]
            )
            return {"delivery_id": delivery_id, "status": "delivered", "http_status": http_status}

        if is_retryable_status(http_status):
            max_attempts = int(getattr(settings, "WEBHOOK_MAX_ATTEMPTS", 5))
            if delivery.attempt_count < max_attempts:
                delay = compute_retry_delay(delivery.attempt_count, parse_retry_after(response))
                delivery.status = Delivery.Status.RETRYING
                delivery.next_retry_at = timezone.now() + timedelta(seconds=delay)
            else:
                delivery.status = Delivery.Status.FAILED
                delivery.next_retry_at = None
            delivery.locked_at = None
            delivery.save(
                update_fields=["status", "locked_at", "next_retry_at", "last_http_status", "last_error", "updated_at"]
            )
            return {"delivery_id": delivery_id, "status": delivery.status, "http_status": http_status}

        # Ordinary 4xx: no automatic retry.
        delivery.status = Delivery.Status.FAILED
        delivery.locked_at = None
        delivery.next_retry_at = None
        delivery.save(
            update_fields=["status", "locked_at", "next_retry_at", "last_http_status", "last_error", "updated_at"]
        )
        return {"delivery_id": delivery_id, "status": "failed", "http_status": http_status}

    except Exception as exc:
        # Includes network errors/timeouts/SSRF-blocked destinations.
        logger.warning("Webhook delivery %s failed: %s", delivery_id, exc)
        delivery.last_error = f"{type(exc).__name__}: {exc}"[:1000]
        delivery.last_http_status = None
        max_attempts = int(getattr(settings, "WEBHOOK_MAX_ATTEMPTS", 5))
        if delivery.attempt_count < max_attempts:
            delay = compute_retry_delay(delivery.attempt_count)
            delivery.status = Delivery.Status.RETRYING
            delivery.next_retry_at = timezone.now() + timedelta(seconds=delay)
        else:
            delivery.status = Delivery.Status.FAILED
            delivery.next_retry_at = None
        delivery.locked_at = None
        delivery.save(
            update_fields=["status", "locked_at", "next_retry_at", "last_http_status", "last_error", "updated_at"]
        )
        return {"delivery_id": delivery_id, "status": delivery.status, "error": str(exc)}


@shared_task(name="integrations.recover_stuck_deliveries")
def recover_stuck_deliveries():
    """Requeue pending/retrying deliveries whose processing lease expired."""
    lease_cutoff = timezone.now() - timedelta(seconds=int(getattr(settings, "DELIVERY_LEASE_SECONDS", 300)))
    stuck = Delivery.objects.filter(status=Delivery.Status.PROCESSING, locked_at__lt=lease_cutoff)
    count = stuck.count()
    updated = stuck.update(status=Delivery.Status.PENDING, locked_at=None)
    for delivery in stuck.iterator():
        transaction_on_commit_dispatch(str(delivery.id))
    return {"recovered": updated, "candidates": count}


def transaction_on_commit_dispatch(delivery_id: str) -> None:
    from django.db import transaction

    transaction.on_commit(lambda: deliver_webhook.delay(delivery_id))
