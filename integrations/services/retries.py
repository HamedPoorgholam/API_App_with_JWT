from django.db import transaction

from integrations.models import Delivery


class DeliveryNotRetryable(Exception):
    pass


def manual_retry_delivery(delivery_id: str) -> Delivery:
    """
    Reset an eligible failed delivery for another attempt.

    Safe under concurrency via row locking. Only FAILED deliveries are eligible.
    Retrying/pending/processing/delivered deliveries are rejected to keep state
    transitions predictable.
    """
    with transaction.atomic():
        delivery = (
            Delivery.objects.select_for_update()
            .filter(id=delivery_id)
            .first()
        )
        if delivery is None:
            raise Delivery.DoesNotExist(f"Delivery {delivery_id} does not exist.")
        if delivery.status != Delivery.Status.FAILED:
            raise DeliveryNotRetryable(
                f"Delivery is {delivery.status}; only failed deliveries can be retried manually."
            )
        delivery.status = Delivery.Status.PENDING
        delivery.attempt_count = 0
        delivery.locked_at = None
        delivery.next_retry_at = None
        delivery.save(
            update_fields=[
                "status",
                "attempt_count",
                "locked_at",
                "next_retry_at",
                "updated_at",
            ]
        )
        return delivery
