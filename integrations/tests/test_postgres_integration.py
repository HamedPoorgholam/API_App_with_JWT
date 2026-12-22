"""End-to-end and real-concurrency integration tests.

Run against PostgreSQL with:
  DB_ENGINE=django.db.backends.postgresql DB_HOST=... DB_PORT=... \
  DB_NAME=... DB_USER=... DB_PASSWORD=... python -m pytest -q -m integration
"""

from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from django.conf import settings
from django.contrib.auth.models import User
from django.db import close_old_connections
from rest_framework.test import APIClient

from integrations.models import Delivery, Event, EventSubscription, Partner
from integrations.services.partners import create_partner
from integrations.tasks.deliveries import deliver_webhook
from integrations.utils.webhooks import verify_webhook_signature

pytestmark = pytest.mark.integration


@pytest.mark.django_db
def test_end_to_end_ingest_dispatch_and_monitoring():
    source, api_key, _ = create_partner(name="CRM", slug="crm", webhook_url="https://crm.example.com/hook")
    dest, _, dest_secret = create_partner(name="ERP", slug="erp", webhook_url="https://erp.example.com/hook")
    EventSubscription.objects.create(destination_partner=dest, event_type="order.created", is_active=True)

    admin = User.objects.create_user(username="e2e_admin", password="pass12345", is_staff=True)
    partner_client = APIClient()
    partner_client.credentials(HTTP_X_API_KEY=api_key)

    ingest = partner_client.post(
        "/api/v1/events",
        data={"event_type": "order.created", "payload": {"order_id": 100}},
        format="json",
        HTTP_IDEMPOTENCY_KEY="e2e-order-100",
    )
    assert ingest.status_code == 202
    event_id = ingest.json()["id"]
    assert ingest.json()["deliveries_created"] == 1

    delivery = Delivery.objects.get(event_id=event_id)
    captured = {}

    def receiver(request: httpx.Request) -> httpx.Response:
        captured["request"] = request
        return httpx.Response(200, json={"ok": True})

    client = httpx.Client(transport=httpx.MockTransport(receiver))
    result = deliver_webhook(str(delivery.id), http_client=client)
    assert result["status"] == "delivered"
    assert verify_webhook_signature(
        body=captured["request"].content,
        secret=dest_secret,
        timestamp=captured["request"].headers["X-Integration-Timestamp"],
        signature=captured["request"].headers["X-Integration-Signature"],
    )

    admin_client = APIClient()
    admin_client.force_authenticate(user=admin)
    summary = admin_client.get("/api/v1/deliveries/summary/").json()
    assert summary["total"] == 1
    assert summary["by_status"]["delivered"] == 1
    delivery_row = admin_client.get(f"/api/v1/deliveries/{delivery.id}/").json()
    assert delivery_row["last_http_status"] == 200


@pytest.mark.skipif(
    settings.DATABASES["default"]["ENGINE"] != "django.db.backends.postgresql",
    reason="real concurrency test requires PostgreSQL",
)
@pytest.mark.django_db(transaction=True)
def test_concurrent_idempotent_ingestion_on_postgres():
    from integrations.services.events import ingest_event

    source, _, _ = create_partner(name="CRM", slug="crm", webhook_url="https://crm.example.com/hook")
    payload = {"order_id": 555}

    def worker(_):
        close_old_connections()
        try:
            partner = Partner.objects.get(pk=source.pk)
            result = ingest_event(
                source_partner=partner,
                event_type="order.created",
                payload=payload,
                idempotency_key="concurrent-key-555",
            )
            return result.created
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=4) as pool:
        created_flags = list(pool.map(worker, range(4)))

    assert created_flags.count(True) == 1
    assert created_flags.count(False) == 3
    assert Event.objects.filter(source_partner=source, idempotency_key="concurrent-key-555").count() == 1
