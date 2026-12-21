from django.db import IntegrityError
from django.test import TestCase

from integrations.models import Delivery, Event, EventSubscription, Partner


class IntegrationModelTests(TestCase):
    def setUp(self):
        self.source = Partner.objects.create(
            name="CRM",
            slug="crm",
            webhook_url="https://crm.example.com/webhooks/inbound",
            api_key_hash="hash-source",
            webhook_secret_encrypted="enc-secret-source",
        )
        self.destination = Partner.objects.create(
            name="ERP",
            slug="erp",
            webhook_url="https://erp.example.com/webhooks/inbound",
            api_key_hash="hash-dest",
            webhook_secret_encrypted="enc-secret-dest",
        )

    def test_event_idempotency_unique_per_source_partner(self):
        Event.objects.create(
            source_partner=self.source,
            event_type="order.created",
            payload={"order_id": 1},
            idempotency_key="abc-123",
            payload_hash="payload-hash-1",
        )
        with self.assertRaises(IntegrityError):
            Event.objects.create(
                source_partner=self.source,
                event_type="order.created",
                payload={"order_id": 1},
                idempotency_key="abc-123",
                payload_hash="payload-hash-1",
            )

    def test_same_idempotency_key_allowed_for_different_source(self):
        Event.objects.create(
            source_partner=self.source,
            event_type="order.created",
            payload={"order_id": 1},
            idempotency_key="abc-123",
            payload_hash="payload-hash-1",
        )
        other = Partner.objects.create(
            name="Billing",
            slug="billing",
            webhook_url="https://billing.example.com/webhooks/inbound",
            api_key_hash="hash-billing",
            webhook_secret_encrypted="enc-secret-billing",
        )
        event = Event.objects.create(
            source_partner=other,
            event_type="order.created",
            payload={"order_id": 1},
            idempotency_key="abc-123",
            payload_hash="payload-hash-1",
        )
        self.assertEqual(event.source_partner, other)

    def test_subscription_unique_per_destination_and_event_type(self):
        EventSubscription.objects.create(destination_partner=self.destination, event_type="order.created")
        with self.assertRaises(IntegrityError):
            EventSubscription.objects.create(destination_partner=self.destination, event_type="order.created")

    def test_delivery_unique_per_event_and_destination(self):
        event = Event.objects.create(
            source_partner=self.source,
            event_type="order.created",
            payload={"order_id": 1},
            idempotency_key="delivery-1",
            payload_hash="payload-hash-1",
        )
        Delivery.objects.create(event=event, destination_partner=self.destination)
        with self.assertRaises(IntegrityError):
            Delivery.objects.create(event=event, destination_partner=self.destination)
