import logging
from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from integrations.models import Delivery
from integrations.services.delivery_dispatch import claim_delivery, send_webhook
from integrations.utils.redaction import redact_secrets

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


def _secrets_for_delivery(delivery: Delivery) -> list[str]:
    try:
        return [delivery.destination_partner.webhook_secret_encrypted]
    except Exception:
        return []


@shared_task(bind=True, name="integrations.deliver_webhook")
def deliver_webhook(self, delivery_id: str, *, http_client=None):
    delivery = claim_delivery(delivery_id)
    if delivery is None:
        logger.debug("Delivery %s was not claimable (already processed or waiting).", delivery_id)
        return {"delivery_id": delivery_id, "status": "skipped"}

    logger.info(
        "Attempting webhook delivery %s to %s (attempt %s)",
        delivery_id,
        delivery.destination_partner.slug,
        delivery.attempt_count,
    )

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
            logger.info("Delivery %s succeeded (HTTP %s).", delivery_id, http_status)
            return {"delivery_id": delivery_id, "status": "delivered", "http_status": http_status}

        if is_retryable_status(http_status):
            max_attempts = int(getattr(settings, "WEBHOOK_MAX_ATTEMPTS", 5))
            if delivery.attempt_count < max_attempts:
                delay = compute_retry_delay(delivery.attempt_count, parse_retry_after(response))
                delivery.status = Delivery.Status.RETRYING
                delivery.next_retry_at = timezone.now() + timedelta(seconds=delay)
                logger.warning(
                    "Delivery %s got retryable HTTP %s; retry in %ss.",
                    delivery_id,
                    http_status,
                    delay,
                )
            else:
                delivery.status = Delivery.Status.FAILED
                delivery.next_retry_at = None
                logger.error("Delivery %s exhausted retries after HTTP %s.", delivery_id, http_status)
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
        logger.warning("Delivery %s failed permanently (HTTP %s).", delivery_id, http_status)
        return {"delivery_id": delivery_id, "status": "failed", "http_status": http_status}

    except Exception as exc:
        # Includes network errors/timeouts/SSRF-blocked destinations.
        safe_error = redact_secrets(f"{type(exc).__name__}: {exc}", _secrets_for_delivery(delivery))[:1000]
        logger.warning("Webhook delivery %s failed: %s", delivery_id, safe_error)
        delivery.last_error = safe_error
        delivery.last_http_status = None
        max_attempts = int(getattr(settings, "WEBHOOK_MAX_ATTEMPTS", 5))
        if delivery.attempt_count < max_attempts:
            delay = compute_retry_delay(delivery.attempt_count)
            delivery.status = Delivery.Status.RETRYING
            delivery.next_retry_at = timezone.now() + timedelta(seconds=delay)
        else:
            delivery.status = Delivery.Status.FAILED
            delivery.next_retry_at = None
            logger.error("Delivery %s exhausted retries after error: %s", delivery_id, safe_error)
        delivery.locked_at = None
        delivery.save(
            update_fields=["status", "locked_at", "next_retry_at", "last_http_status", "last_error", "updated_at"]
        )
        return {"delivery_id": delivery_id, "status": delivery.status, "error": safe_error}


@shared_task(name="integrations.recover_stuck_deliveries")
def recover_stuck_deliveries():
    """
    Periodic recovery:
    1. Reset PROCESSING deliveries whose lease expired (worker crash).
    2. Dispatch due PENDING/RETRYING records so publication failures self-heal.
    """
    now = timezone.now()
    lease_seconds = int(getattr(settings, "DELIVERY_LEASE_SECONDS", 300))
    lease_cutoff = now - timedelta(seconds=lease_seconds)

    with transaction.atomic():
        stuck_qs = Delivery.objects.select_for_update(skip_locked=True).filter(
            status=Delivery.Status.PROCESSING,
            locked_at__lt=lease_cutoff,
        )
        recovered = stuck_qs.update(status=Delivery.Status.PENDING, locked_at=None)

    due_qs = Delivery.objects.filter(
        status__in=[Delivery.Status.PENDING, Delivery.Status.RETRYING],
        locked_at__isnull=True,
    ).filter(
        models_Q(next_retry_at__isnull=True) | models_Q(next_retry_at__lte=now)
    )[: int(getattr(settings, "DELIVERY_RECOVERY_BATCH_SIZE", 100))]
    due_ids = list(due_qs.values_list("id", flat=True))

    for delivery_id in due_ids:
        transaction.on_commit(lambda did=str(delivery_id): transaction_on_commit_dispatch(did))

    logger.info("Recovery: reset %s stuck deliveries, dispatching %s due deliveries.", recovered, len(due_ids))
    return {"recovered": recovered, "dispatched": len(due_ids)}


def models_Q(*args, **kwargs):
    from django.db.models import Q

    return Q(*args, **kwargs)


def _queue_delivery(delivery_id: str) -> None:
    try:
        deliver_webhook.delay(delivery_id)
    except Exception as exc:
        # Broker outage must not break ingestion/manual-retry; periodic recovery re-dispatches.
        logger.error("Failed to enqueue webhook delivery %s: %s", delivery_id, exc)


def transaction_on_commit_dispatch(delivery_id: str) -> None:
    transaction.on_commit(lambda: _queue_delivery(delivery_id))
