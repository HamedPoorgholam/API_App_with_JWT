import uuid

from django.db import models
from django.db.models import Q


class Partner(models.Model):
    """
    External system connected to the integration platform.

    Secrets policy:
    - API keys are stored only as a hash (never plaintext).
    - Webhook secrets are stored encrypted (never plaintext).
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255)
    slug = models.SlugField(max_length=100, unique=True)
    webhook_url = models.URLField(max_length=500)
    api_key_hash = models.CharField(max_length=128, unique=True)
    api_key_prefix = models.CharField(max_length=16, blank=True)
    webhook_secret_encrypted = models.TextField()
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        indexes = [
            models.Index(fields=["is_active", "name"], name="partner_active_name_idx"),
            models.Index(fields=["api_key_prefix"], name="partner_key_prefix_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.slug})"


class Event(models.Model):
    """
    Immutable event received from a source partner.

    Idempotency is scoped per source partner. The idempotency key is stored so
    duplicate submissions can be detected; payload_hash is used to detect
    conflicting replays (same key, different payload).
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    source_partner = models.ForeignKey(
        Partner,
        on_delete=models.PROTECT,
        related_name="source_events",
    )
    event_type = models.CharField(max_length=255)
    payload = models.JSONField(default=dict)
    idempotency_key = models.CharField(max_length=255)
    payload_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["source_partner", "idempotency_key"],
                name="event_source_idempotency_uniq",
            ),
        ]
        indexes = [
            models.Index(fields=["event_type", "-created_at"], name="event_type_created_idx"),
            models.Index(fields=["source_partner", "-created_at"], name="event_source_created_idx"),
            models.Index(fields=["payload_hash"], name="event_payload_hash_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.event_type} ({self.id})"


class EventSubscription(models.Model):
    """Subscription: deliver events of a type to a destination partner."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    destination_partner = models.ForeignKey(
        Partner,
        on_delete=models.CASCADE,
        related_name="subscriptions",
    )
    event_type = models.CharField(max_length=255)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["event_type", "destination_partner__name"]
        constraints = [
            models.UniqueConstraint(
                fields=["destination_partner", "event_type"],
                name="subscription_partner_event_uniq",
            ),
        ]
        indexes = [
            models.Index(
                fields=["event_type", "is_active"],
                name="subscription_type_active_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.destination_partner.slug} <- {self.event_type}"


class Delivery(models.Model):
    """Delivery attempt record for an event to a destination partner."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PROCESSING = "processing", "Processing"
        DELIVERED = "delivered", "Delivered"
        RETRYING = "retrying", "Retrying"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.ForeignKey(
        Event,
        on_delete=models.CASCADE,
        related_name="deliveries",
    )
    destination_partner = models.ForeignKey(
        Partner,
        on_delete=models.PROTECT,
        related_name="deliveries",
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    attempt_count = models.PositiveIntegerField(default=0)
    next_retry_at = models.DateTimeField(null=True, blank=True)
    locked_at = models.DateTimeField(null=True, blank=True)
    last_http_status = models.PositiveIntegerField(null=True, blank=True)
    last_error = models.TextField(blank=True)
    last_attempt_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["event", "destination_partner"],
                name="delivery_event_destination_uniq",
            ),
            models.CheckConstraint(
                condition=Q(attempt_count__gte=0),
                name="delivery_attempt_count_non_negative",
            ),
        ]
        indexes = [
            models.Index(fields=["status", "next_retry_at"], name="delivery_status_retry_idx"),
            models.Index(fields=["status", "locked_at"], name="delivery_status_locked_idx"),
            models.Index(fields=["destination_partner", "-created_at"], name="delivery_dest_created_idx"),
            models.Index(fields=["event", "-created_at"], name="delivery_event_created_idx"),
        ]

    def __str__(self) -> str:
        return f"Delivery {self.id} ({self.status})"
