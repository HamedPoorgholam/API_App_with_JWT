import pytest
from django.contrib.auth.models import User
from django.utils import timezone
from rest_framework.test import APIClient

from integrations.models import Delivery, Event, EventSubscription
from integrations.services.partners import create_partner


@pytest.fixture
def monitoring_data(db):
    source, _, _ = create_partner(name="CRM", slug="crm", webhook_url="https://crm.example.com/hook")
    dest, _, _ = create_partner(name="ERP", slug="erp", webhook_url="https://erp.example.com/hook")
    EventSubscription.objects.create(destination_partner=dest, event_type="order.created", is_active=True)

    event_a = Event.objects.create(
        source_partner=source,
        event_type="order.created",
        payload={"order_id": 1},
        idempotency_key="mon-1",
        payload_hash="hash-1",
    )
    event_b = Event.objects.create(
        source_partner=source,
        event_type="invoice.paid",
        payload={"invoice_id": 2},
        idempotency_key="mon-2",
        payload_hash="hash-2",
    )
    delivery_ok = Delivery.objects.create(
        event=event_a,
        destination_partner=dest,
        status=Delivery.Status.DELIVERED,
        attempt_count=1,
        last_http_status=200,
        delivered_at=timezone.now(),
    )
    delivery_failed = Delivery.objects.create(
        event=event_b,
        destination_partner=dest,
        status=Delivery.Status.FAILED,
        attempt_count=3,
        last_http_status=422,
        last_error="HTTP 422",
    )
    return {
        "source": source,
        "dest": dest,
        "event_a": event_a,
        "event_b": event_b,
        "delivery_ok": delivery_ok,
        "delivery_failed": delivery_failed,
    }


@pytest.fixture
def admin_client(db):
    admin = User.objects.create_user(username="monitor_admin", password="pass12345", is_staff=True)
    client = APIClient()
    client.force_authenticate(user=admin)
    return client


@pytest.mark.django_db
class TestMonitoringAuth:
    def test_anonymous_and_non_staff_are_denied(self, monitoring_data):
        client = APIClient()
        for url in [
            "/api/v1/events/",
            f"/api/v1/events/{monitoring_data['event_a'].id}/",
            "/api/v1/deliveries/",
            "/api/v1/deliveries/summary/",
            f"/api/v1/deliveries/{monitoring_data['delivery_ok'].id}/",
        ]:
            assert client.get(url).status_code in (401, 403)

        user = User.objects.create_user(username="regular_monitor", password="pass12345")
        client.force_authenticate(user=user)
        for url in ["/api/v1/events/", "/api/v1/deliveries/", "/api/v1/deliveries/summary/"]:
            assert client.get(url).status_code == 403


@pytest.mark.django_db
class TestEventQueryAPI:
    def test_event_list_filter_order_and_detail(self, admin_client, monitoring_data):
        resp = admin_client.get("/api/v1/events/")
        assert resp.status_code == 200
        assert resp.json()["count"] == 2

        filtered = admin_client.get("/api/v1/events/?event_type=order.created&source_partner=crm")
        assert filtered.status_code == 200
        assert filtered.json()["count"] == 1
        assert filtered.json()["results"][0]["id"] == str(monitoring_data["event_a"].id)

        ordered = admin_client.get("/api/v1/events/?ordering=event_type")
        assert ordered.json()["results"][0]["event_type"] == "invoice.paid"

        detail = admin_client.get(f"/api/v1/events/{monitoring_data['event_a'].id}/")
        assert detail.status_code == 200
        body = detail.json()
        assert body["source_partner"] == "crm"
        assert len(body["deliveries"]) == 1
        assert body["deliveries"][0]["status"] == "delivered"

    def test_event_list_pagination(self, admin_client, monitoring_data):
        source = monitoring_data["source"]
        Event.objects.bulk_create(
            [
                Event(
                    source_partner=source,
                    event_type="bulk.created",
                    payload={},
                    idempotency_key=f"bulk-{i}",
                    payload_hash=f"hash-{i}",
                )
                for i in range(25)
            ]
        )
        page1 = admin_client.get("/api/v1/events/")
        assert page1.json()["count"] == 27
        assert len(page1.json()["results"]) == 20
        page2 = admin_client.get("/api/v1/events/?page=2")
        assert len(page2.json()["results"]) == 7


@pytest.mark.django_db
class TestDeliveryQueryAPI:
    def test_delivery_list_filters(self, admin_client, monitoring_data):
        ok_id = str(monitoring_data["delivery_ok"].id)
        failed_id = str(monitoring_data["delivery_failed"].id)

        cases = [
            ("/api/v1/deliveries/", {ok_id, failed_id}),
            ("/api/v1/deliveries/?status=failed", {failed_id}),
            ("/api/v1/deliveries/?destination_partner=erp", {ok_id, failed_id}),
            ("/api/v1/deliveries/?event_type=invoice.paid", {failed_id}),
            (f"/api/v1/deliveries/?event={monitoring_data['event_a'].id}", {ok_id}),
            ("/api/v1/deliveries/?last_http_status=422", {failed_id}),
            ("/api/v1/deliveries/?has_error=true", {failed_id}),
            ("/api/v1/deliveries/?has_error=false", {ok_id}),
        ]
        for url, expected in cases:
            resp = admin_client.get(url)
            assert resp.status_code == 200, url
            assert {row["id"] for row in resp.json()["results"]} == expected, url

    def test_delivery_detail_includes_event(self, admin_client, monitoring_data):
        delivery = monitoring_data["delivery_ok"]
        resp = admin_client.get(f"/api/v1/deliveries/{delivery.id}/")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "delivered"
        assert body["event"]["id"] == str(delivery.event_id)
        assert body["delivered_at"] is not None

    def test_delivery_summary(self, admin_client, monitoring_data):
        resp = admin_client.get("/api/v1/deliveries/summary/")
        assert resp.status_code == 200
        body = resp.json()
        assert body["total"] == 2
        assert body["by_status"]["delivered"] == 1
        assert body["by_status"]["failed"] == 1
        assert body["by_status"]["pending"] == 0
        assert body["due_for_retry"] == 0
        assert body["avg_attempt_count"] == 2.0
        assert body["last_delivery_at"] is not None

    def test_summary_counts_due_retry_deliveries(self, admin_client, monitoring_data):
        event_c = Event.objects.create(
            source_partner=monitoring_data["source"],
            event_type="order.created",
            payload={"order_id": 3},
            idempotency_key="mon-3",
            payload_hash="hash-3",
        )
        Delivery.objects.create(
            event=event_c,
            destination_partner=monitoring_data["dest"],
            status=Delivery.Status.RETRYING,
            attempt_count=1,
            next_retry_at=timezone.now() - timezone.timedelta(seconds=10),
        )
        body = admin_client.get("/api/v1/deliveries/summary/").json()
        assert body["total"] == 3
        assert body["by_status"]["retrying"] == 1
        assert body["due_for_retry"] == 1
