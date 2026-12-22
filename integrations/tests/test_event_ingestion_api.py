import pytest
from rest_framework.test import APIClient

from integrations.models import Delivery, Event, EventSubscription
from integrations.services.partners import create_partner


@pytest.fixture
def api_client():
    return APIClient()


@pytest.mark.django_db
class TestEventIngestionAPI:
    def _make_source(self, slug="crm"):
        return create_partner(name=slug.upper(), slug=slug, webhook_url=f"https://{slug}.example.com/hook")

    def _make_dest(self, slug="erp", event_type="order.created", active=True):
        partner, _, _ = create_partner(name=slug.upper(), slug=slug, webhook_url=f"https://{slug}.example.com/hook")
        EventSubscription.objects.create(destination_partner=partner, event_type=event_type, is_active=active)
        return partner

    def test_requires_api_key(self, api_client):
        resp = api_client.post("/api/v1/events", {"event_type": "order.created", "payload": {"id": 1}}, format="json")
        assert resp.status_code == 401

    def test_rejects_invalid_api_key(self, api_client):
        self._make_source()
        api_client.credentials(HTTP_X_API_KEY="eia_bad_bad")
        resp = api_client.post("/api/v1/events", {"event_type": "order.created", "payload": {"id": 1}}, format="json")
        assert resp.status_code == 401

    def test_requires_idempotency_key(self, api_client):
        _, api_key, _ = self._make_source()
        api_client.credentials(HTTP_X_API_KEY=api_key)
        resp = api_client.post("/api/v1/events", {"event_type": "order.created", "payload": {"id": 1}}, format="json")
        assert resp.status_code == 400
        assert "Idempotency-Key" in resp.json()["detail"]

    def test_validates_payload_shape_and_event_type(self, api_client):
        _, api_key, _ = self._make_source()
        api_client.credentials(HTTP_X_API_KEY=api_key)

        bad_type = api_client.post(
            "/api/v1/events",
            {"event_type": "Order Created!", "payload": {"id": 1}},
            format="json",
            HTTP_IDEMPOTENCY_KEY="k1",
        )
        assert bad_type.status_code == 400

        bad_payload = api_client.post(
            "/api/v1/events",
            {"event_type": "order.created", "payload": ["not", "object"]},
            format="json",
            HTTP_IDEMPOTENCY_KEY="k2",
        )
        assert bad_payload.status_code == 400

    def test_ingests_event_and_creates_deliveries_for_active_subscribers(self, api_client):
        source, api_key, _ = self._make_source("crm")
        self._make_dest("erp", "order.created", True)
        self._make_dest("warehouse", "order.created", True)
        self._make_dest("billing", "invoice.created", True)  # different event type
        inactive_dest, _, _ = create_partner(name="OLD", slug="old", webhook_url="https://old.example.com/h")
        EventSubscription.objects.create(destination_partner=inactive_dest, event_type="order.created", is_active=False)

        api_client.credentials(HTTP_X_API_KEY=api_key)
        resp = api_client.post(
            "/api/v1/events",
            {"event_type": "order.created", "payload": {"order_id": 1250, "total_price": 2500000}},
            format="json",
            HTTP_IDEMPOTENCY_KEY="evt-1250",
        )

        assert resp.status_code == 202
        body = resp.json()
        assert body["event_type"] == "order.created"
        assert body["source_partner"] == "crm"
        assert body["replayed"] is False
        assert body["deliveries_created"] == 2
        assert Event.objects.count() == 1
        assert Delivery.objects.count() == 2
        assert set(Delivery.objects.values_list("destination_partner__slug", flat=True)) == {"erp", "warehouse"}

    def test_idempotent_replay_returns_same_event_and_no_new_deliveries(self, api_client):
        _, api_key, _ = self._make_source("crm")
        self._make_dest("erp", "order.created", True)
        api_client.credentials(HTTP_X_API_KEY=api_key)
        payload = {"event_type": "order.created", "payload": {"order_id": 1, "customer_name": "Ali"}}

        first = api_client.post("/api/v1/events", payload, format="json", HTTP_IDEMPOTENCY_KEY="same-key")
        second = api_client.post("/api/v1/events", payload, format="json", HTTP_IDEMPOTENCY_KEY="same-key")

        assert first.status_code == 202
        assert second.status_code == 200
        assert first.json()["id"] == second.json()["id"]
        assert second.json()["replayed"] is True
        assert Event.objects.count() == 1
        assert Delivery.objects.count() == 1

    def test_same_idempotency_key_with_different_payload_returns_409(self, api_client):
        _, api_key, _ = self._make_source("crm")
        self._make_dest("erp", "order.created", True)
        api_client.credentials(HTTP_X_API_KEY=api_key)

        first = api_client.post(
            "/api/v1/events",
            {"event_type": "order.created", "payload": {"order_id": 1, "total_price": 100}},
            format="json",
            HTTP_IDEMPOTENCY_KEY="conflict-key",
        )
        second = api_client.post(
            "/api/v1/events",
            {"event_type": "order.created", "payload": {"order_id": 1, "total_price": 999}},
            format="json",
            HTTP_IDEMPOTENCY_KEY="conflict-key",
        )

        assert first.status_code == 202
        assert second.status_code == 409
        assert second.json()["event_id"] == first.json()["id"]
        assert Event.objects.count() == 1
        assert Delivery.objects.count() == 1

    def test_idempotency_is_scoped_per_source_partner(self, api_client):
        _, crm_key, _ = self._make_source("crm")
        _, billing_key, _ = self._make_source("billing")
        self._make_dest("erp", "order.created", True)

        api_client.credentials(HTTP_X_API_KEY=crm_key)
        r1 = api_client.post(
            "/api/v1/events",
            {"event_type": "order.created", "payload": {"order_id": 1}},
            format="json",
            HTTP_IDEMPOTENCY_KEY="shared-key",
        )
        api_client.credentials(HTTP_X_API_KEY=billing_key)
        r2 = api_client.post(
            "/api/v1/events",
            {"event_type": "order.created", "payload": {"order_id": 1}},
            format="json",
            HTTP_IDEMPOTENCY_KEY="shared-key",
        )

        assert r1.status_code == 202
        assert r2.status_code == 202
        assert r1.json()["id"] != r2.json()["id"]
        assert Event.objects.count() == 2
