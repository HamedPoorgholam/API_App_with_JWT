from datetime import timedelta
from unittest.mock import patch

import httpx
import pytest
from django.db import IntegrityError
from django.utils import timezone

from integrations.models import Delivery, Event
from integrations.services.delivery_dispatch import claim_delivery
from integrations.services.events import IdempotencyConflict, ingest_event
from integrations.services.partners import create_partner
from integrations.tasks.deliveries import deliver_webhook, recover_stuck_deliveries
from integrations.utils.hashing import compute_payload_hash


@pytest.fixture
def resilience_delivery(db):
    source, _, _ = create_partner(name="CRM", slug="crm", webhook_url="https://crm.example.com/hook")
    dest, _, _ = create_partner(name="ERP", slug="erp", webhook_url="https://erp.example.com/hook")
    event = Event.objects.create(
        source_partner=source,
        event_type="order.created",
        payload={"order_id": 42},
        idempotency_key="resilience-1",
        payload_hash=compute_payload_hash({"order_id": 42}),
    )
    delivery = Delivery.objects.create(event=event, destination_partner=dest)
    return delivery, source


@pytest.mark.django_db
class TestDeliveryResilience:
    def test_retry_exhaustion_marks_failed(self, resilience_delivery, settings):
        delivery, _ = resilience_delivery
        settings.WEBHOOK_MAX_ATTEMPTS = 2
        client = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(503)))

        first = deliver_webhook(str(delivery.id), http_client=client)
        assert first["status"] == "retrying"

        delivery.refresh_from_db()
        delivery.next_retry_at = timezone.now() - timedelta(seconds=1)
        delivery.save(update_fields=["next_retry_at"])
        second = deliver_webhook(str(delivery.id), http_client=client)

        assert second["status"] == "failed"
        delivery.refresh_from_db()
        assert delivery.status == Delivery.Status.FAILED
        assert delivery.attempt_count == 2
        assert delivery.next_retry_at is None

    def test_retry_after_is_capped(self, resilience_delivery, settings):
        delivery, _ = resilience_delivery
        settings.WEBHOOK_MAX_RETRY_AFTER_SECONDS = 60
        client = httpx.Client(
            transport=httpx.MockTransport(lambda req: httpx.Response(429, headers={"Retry-After": "9999"}))
        )
        deliver_webhook(str(delivery.id), http_client=client)
        delivery.refresh_from_db()
        assert delivery.status == Delivery.Status.RETRYING
        assert timedelta(seconds=55) <= delivery.next_retry_at - timezone.now() <= timedelta(seconds=60)

    def test_dns_ssrf_check_prevents_http_call(self, resilience_delivery, settings, monkeypatch):
        delivery, _ = resilience_delivery
        settings.DEBUG = False
        settings.WEBHOOK_ALLOW_PRIVATE_NETWORKS = False
        settings.WEBHOOK_REQUIRE_HTTPS = True
        delivery.destination_partner.webhook_url = "https://metadata.internal.example/hook"
        delivery.destination_partner.save(update_fields=["webhook_url"])
        monkeypatch.setattr(
            "integrations.utils.urls.socket.getaddrinfo",
            lambda host, port, *a, **kw: [(2, 1, 6, "", ("169.254.169.254", 0))],
        )
        called = []

        def handler(request):
            called.append(request)
            return httpx.Response(200)

        client = httpx.Client(transport=httpx.MockTransport(handler))
        result = deliver_webhook(str(delivery.id), http_client=client)
        assert result["status"] == "retrying"
        assert called == []
        delivery.refresh_from_db()
        assert "UnsafeWebhookURL" in delivery.last_error

    def test_expired_lease_recovery_then_claim(self, resilience_delivery, monkeypatch):
        delivery, _ = resilience_delivery
        delivery.status = Delivery.Status.PROCESSING
        delivery.locked_at = timezone.now() - timedelta(seconds=900)
        delivery.save(update_fields=["status", "locked_at"])

        import integrations.tasks.deliveries as tasks_mod

        monkeypatch.setattr(tasks_mod, "transaction_on_commit_dispatch", lambda did: None)
        summary = recover_stuck_deliveries()
        assert summary["recovered"] == 1

        claimed = claim_delivery(str(delivery.id))
        assert claimed is not None
        assert claimed.status == Delivery.Status.PROCESSING
        assert claimed.attempt_count == 1

    def test_ingest_integrity_error_race_returns_replay(self, resilience_delivery):
        delivery, source = resilience_delivery
        existing_event = delivery.event

        def racing_create(*args, **kwargs):
            raise IntegrityError("duplicate key value violates unique constraint")

        with patch.object(Event.objects, "create", side_effect=racing_create):
            result = ingest_event(
                source_partner=source,
                event_type="order.created",
                payload={"order_id": 42},
                idempotency_key="resilience-1",
            )
        assert result.created is False
        assert result.event.id == existing_event.id

        with patch.object(Event.objects, "create", side_effect=racing_create):
            with pytest.raises(IdempotencyConflict):
                ingest_event(
                    source_partner=source,
                    event_type="order.created",
                    payload={"order_id": 999},
                    idempotency_key="resilience-1",
                )
