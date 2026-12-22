from datetime import timedelta

import httpx
import pytest
from django.utils import timezone

from integrations.models import Delivery, Event, EventSubscription
from integrations.services.delivery_dispatch import claim_delivery
from integrations.services.partners import create_partner
from integrations.tasks.deliveries import (
    compute_retry_delay,
    deliver_webhook,
    recover_stuck_deliveries,
)
from integrations.utils.webhooks import verify_webhook_signature


@pytest.fixture
def delivery_setup(db, settings):
    settings.DEBUG = True
    settings.WEBHOOK_ALLOW_PRIVATE_NETWORKS = True
    source, _, _ = create_partner(name="CRM", slug="crm", webhook_url="https://crm.example.com/hook")
    dest, _, dest_secret = create_partner(name="ERP", slug="erp", webhook_url="https://erp.example.com/hook")
    EventSubscription.objects.create(destination_partner=dest, event_type="order.created", is_active=True)
    event = Event.objects.create(
        source_partner=source,
        event_type="order.created",
        payload={"order_id": 10},
        idempotency_key="delivery-test-1",
        payload_hash="hash",
    )
    delivery = Delivery.objects.create(event=event, destination_partner=dest)
    return delivery, dest_secret


@pytest.mark.django_db
class TestWebhookDelivery:
    def test_claim_delivery_sets_processing_lease(self, delivery_setup):
        delivery, _ = delivery_setup
        claimed = claim_delivery(str(delivery.id))
        assert claimed is not None
        assert claimed.status == Delivery.Status.PROCESSING
        assert claimed.locked_at is not None
        assert claimed.attempt_count == 1
        assert claim_delivery(str(delivery.id)) is None

    def test_successful_delivery_with_valid_hmac_signature(self, delivery_setup):
        delivery, secret = delivery_setup
        captured = {}

        def handler(request: httpx.Request) -> httpx.Response:
            captured["request"] = request
            return httpx.Response(200, json={"ok": True})

        client = httpx.Client(transport=httpx.MockTransport(handler))
        result = deliver_webhook(str(delivery.id), http_client=client)

        assert result["status"] == "delivered"
        delivery.refresh_from_db()
        assert delivery.status == Delivery.Status.DELIVERED
        assert delivery.last_http_status == 200
        assert delivery.locked_at is None
        assert delivery.delivered_at is not None

        request = captured["request"]
        assert request.url.path == "/hook"
        assert request.headers["X-Integration-Event-Id"] == str(delivery.event_id)
        assert request.headers["X-Integration-Delivery-Id"] == str(delivery.id)
        assert verify_webhook_signature(
            body=request.content,
            secret=secret,
            timestamp=request.headers["X-Integration-Timestamp"],
            signature=request.headers["X-Integration-Signature"],
        )

    def test_network_error_sets_retrying(self, delivery_setup):
        delivery, _ = delivery_setup

        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("connection refused")

        client = httpx.Client(transport=httpx.MockTransport(handler))
        result = deliver_webhook(str(delivery.id), http_client=client)
        assert result["status"] == "retrying"
        delivery.refresh_from_db()
        assert delivery.status == Delivery.Status.RETRYING
        assert delivery.next_retry_at is not None
        assert "ConnectError" in delivery.last_error

    def test_429_respects_retry_after(self, delivery_setup):
        delivery, _ = delivery_setup

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(429, headers={"Retry-After": "17"})

        client = httpx.Client(transport=httpx.MockTransport(handler))
        deliver_webhook(str(delivery.id), http_client=client)

        delivery.refresh_from_db()
        assert delivery.status == Delivery.Status.RETRYING
        assert delivery.last_http_status == 429
        assert timedelta(seconds=14) <= delivery.next_retry_at - timezone.now() <= timedelta(seconds=17)

    def test_5xx_retries_with_backoff(self, delivery_setup):
        delivery, _ = delivery_setup

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(503)

        client = httpx.Client(transport=httpx.MockTransport(handler))
        deliver_webhook(str(delivery.id), http_client=client)
        delivery.refresh_from_db()
        assert delivery.status == Delivery.Status.RETRYING
        assert delivery.attempt_count == 1
        assert claim_delivery(str(delivery.id)) is None

    def test_permanent_4xx_does_not_retry(self, delivery_setup):
        delivery, _ = delivery_setup

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(422)

        client = httpx.Client(transport=httpx.MockTransport(handler))
        deliver_webhook(str(delivery.id), http_client=client)
        delivery.refresh_from_db()
        assert delivery.status == Delivery.Status.FAILED
        assert delivery.next_retry_at is None
        assert delivery.last_http_status == 422

    def test_recovery_resets_expired_processing_lease(self, delivery_setup, monkeypatch):
        delivery, _ = delivery_setup
        delivery.status = Delivery.Status.PROCESSING
        delivery.locked_at = timezone.now() - timedelta(seconds=600)
        delivery.save(update_fields=["status", "locked_at", "updated_at"])

        import integrations.tasks.deliveries as tasks_mod

        captured = []
        monkeypatch.setattr(tasks_mod, "transaction_on_commit_dispatch", lambda did: captured.append(did))
        result = recover_stuck_deliveries()

        assert result["recovered"] == 1
        delivery.refresh_from_db()
        assert delivery.status == Delivery.Status.PENDING
        assert delivery.locked_at is None

    def test_retry_backoff_schedule(self):
        assert compute_retry_delay(1) == 5
        assert compute_retry_delay(2) == 30
        assert compute_retry_delay(3) == 120
        assert compute_retry_delay(4) == 120
        assert compute_retry_delay(1, retry_after=42) == 42

    def test_ssrf_blocked_in_prod_configuration(self, delivery_setup, settings):
        delivery, _ = delivery_setup
        settings.DEBUG = False
        settings.WEBHOOK_ALLOW_PRIVATE_NETWORKS = False
        settings.WEBHOOK_REQUIRE_HTTPS = True
        delivery.destination_partner.webhook_url = "http://127.0.0.1:9999/hook"
        delivery.destination_partner.save(update_fields=["webhook_url"])

        result = deliver_webhook(str(delivery.id))
        assert result["status"] == "retrying"
        delivery.refresh_from_db()
        assert delivery.status == Delivery.Status.RETRYING
        assert "UnsafeWebhookURL" in delivery.last_error
