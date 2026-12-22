from dataclasses import dataclass

from django.db import IntegrityError, transaction

from integrations.models import Delivery, Event, EventSubscription, Partner
from integrations.utils.hashing import compute_payload_hash


class IdempotencyConflict(Exception):
    def __init__(self, existing_event: Event):
        self.existing_event = existing_event
        super().__init__("Idempotency key was already used with a different payload.")


@dataclass(frozen=True)
class IngestionResult:
    event: Event
    created: bool
    deliveries_created: int


def ingest_event(*, source_partner: Partner, event_type: str, payload: dict, idempotency_key: str) -> IngestionResult:
    payload_hash = compute_payload_hash(payload)

    existing = Event.objects.filter(source_partner=source_partner, idempotency_key=idempotency_key).first()
    if existing:
        if existing.payload_hash != payload_hash:
            raise IdempotencyConflict(existing)
        return IngestionResult(
            event=existing,
            created=False,
            deliveries_created=existing.deliveries.count(),
        )

    try:
        with transaction.atomic():
            event = Event.objects.create(
                source_partner=source_partner,
                event_type=event_type,
                payload=payload,
                idempotency_key=idempotency_key,
                payload_hash=payload_hash,
            )

            subscriptions = (
                EventSubscription.objects.select_related("destination_partner")
                .filter(
                    event_type=event_type,
                    is_active=True,
                    destination_partner__is_active=True,
                )
                .exclude(destination_partner=source_partner)
            )

            deliveries = [
                Delivery(event=event, destination_partner=sub.destination_partner)
                for sub in subscriptions
            ]
            if deliveries:
                Delivery.objects.bulk_create(deliveries, ignore_conflicts=False)

            # Scope 5 will attach dispatch scheduling via transaction.on_commit.
            return IngestionResult(event=event, created=True, deliveries_created=len(deliveries))
    except IntegrityError as exc:
        # Race: another request created the same idempotency key concurrently.
        existing = Event.objects.filter(source_partner=source_partner, idempotency_key=idempotency_key).first()
        if existing is None:
            raise exc
        if existing.payload_hash != payload_hash:
            raise IdempotencyConflict(existing) from exc
        return IngestionResult(
            event=existing,
            created=False,
            deliveries_created=existing.deliveries.count(),
        )
