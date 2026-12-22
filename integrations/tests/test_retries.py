import pytest
from django.contrib.auth.models import User
from rest_framework.test import APIClient

from integrations.models import Delivery, Event
from integrations.services.partners import create_partner
from integrations.services.retries import DeliveryNotRetryable, manual_retry_delivery
from integrations.utils.redaction import redact_secrets


@pytest.fixture
def failed_delivery(db):
    source, _, _ = create_partner(name="CRM", slug="crm", webhook_url="https://crm.example.com/hook")
    dest, _, _ = create_partner(name="ERP", slug="erp", webhook_url="https://erp.example.com/hook")
    event = Event.objects.create(
        source_partner=source,
        event_type="order.created",
        payload={"order_id": 7},
        idempotency_key="retry-test-1",
        payload_hash="hash",
    )
    delivery = Delivery.objects.create(
        event=event,
        destination_partner=dest,
        status=Delivery.Status.FAILED,
        attempt_count=5,
        last_http_status=422,
        last_error="HTTP 422",
    )
    return delivery


@pytest.mark.django_db
class TestManualRetry:
    def test_manual_retry_resets_failed_delivery(self, failed_delivery):
        retried = manual_retry_delivery(str(failed_delivery.id))
        assert retried.status == Delivery.Status.PENDING
        assert retried.attempt_count == 0
        assert retried.locked_at is None
        assert retried.next_retry_at is None

    def test_non_failed_delivery_is_not_retryable(self, failed_delivery):
        failed_delivery.status = Delivery.Status.DELIVERED
        failed_delivery.save(update_fields=["status"])
        with pytest.raises(DeliveryNotRetryable):
            manual_retry_delivery(str(failed_delivery.id))

    def test_manual_retry_api_requires_admin(self, failed_delivery):
        client = APIClient()
        resp = client.post(f"/api/v1/deliveries/{failed_delivery.id}/retry/")
        assert resp.status_code in (401, 403)

        user = User.objects.create_user(username="regular", password="pass12345")
        client.force_authenticate(user=user)
        assert client.post(f"/api/v1/deliveries/{failed_delivery.id}/retry/").status_code == 403

    def test_manual_retry_api_returns_202_and_409(self, failed_delivery, monkeypatch):
        import integrations.api.retry_views as mod

        dispatched = []
        monkeypatch.setattr(mod, "transaction_on_commit_dispatch", lambda did: dispatched.append(did))
        admin = User.objects.create_user(username="adminr", password="pass12345", is_staff=True)
        client = APIClient()
        client.force_authenticate(user=admin)

        ok = client.post(f"/api/v1/deliveries/{failed_delivery.id}/retry/")
        assert ok.status_code == 202
        assert ok.json()["status"] == "pending"
        assert str(failed_delivery.id) in dispatched

        conflict = client.post(f"/api/v1/deliveries/{failed_delivery.id}/retry/")
        assert conflict.status_code == 409

    def test_manual_retry_unknown_delivery_returns_404(self):
        admin = User.objects.create_user(username="adminr2", password="pass12345", is_staff=True)
        client = APIClient()
        client.force_authenticate(user=admin)
        resp = client.post("/api/v1/deliveries/00000000-0000-0000-0000-000000000000/retry/")
        assert resp.status_code == 404


@pytest.mark.django_db
def test_recovery_dispatches_due_pending_deliveries(failed_delivery, monkeypatch, django_capture_on_commit_callbacks):
    import integrations.tasks.deliveries as tasks_mod

    failed_delivery.status = Delivery.Status.PENDING
    failed_delivery.locked_at = None
    failed_delivery.next_retry_at = None
    failed_delivery.save(update_fields=["status", "locked_at", "next_retry_at"])

    dispatched = []
    monkeypatch.setattr(tasks_mod, "transaction_on_commit_dispatch", lambda did: dispatched.append(did))
    with django_capture_on_commit_callbacks(execute=True):
        result = tasks_mod.recover_stuck_deliveries()
    assert result["dispatched"] >= 1
    assert str(failed_delivery.id) in dispatched


def test_redaction_removes_secret_material():
    redacted = redact_secrets("failed with secret eia_abc_xyz", ["eia_abc_xyz"])
    assert "eia_abc_xyz" not in redacted
    assert "[REDACTED]" in redacted


def test_broker_outage_does_not_raise(monkeypatch):
    import integrations.tasks.deliveries as tasks_mod

    class BrokenBroker:
        def delay(self, delivery_id):
            raise ConnectionError("redis unavailable")

    monkeypatch.setattr(tasks_mod.deliver_webhook, "delay", BrokenBroker().delay)
    assert tasks_mod._queue_delivery("some-id") is None
