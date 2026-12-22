from rest_framework import serializers

from integrations.models import Delivery, Event


class EventIngestSerializer(serializers.Serializer):
    event_type = serializers.RegexField(
        regex=r"^[a-z0-9]+(?:[._-][a-z0-9]+)*$",
        max_length=255,
        help_text="Dot/underscore/hyphen-separated event type (e.g. order.created).",
    )
    payload = serializers.JSONField()

    def validate_payload(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError("Payload must be a JSON object.")
        return value


class EventSerializer(serializers.ModelSerializer):
    source_partner = serializers.SlugRelatedField(slug_field="slug", read_only=True)

    class Meta:
        model = Event
        fields = [
            "id",
            "source_partner",
            "event_type",
            "payload",
            "idempotency_key",
            "payload_hash",
            "created_at",
        ]
        read_only_fields = fields


class DeliveryStatusSerializer(serializers.ModelSerializer):
    destination_partner = serializers.SlugRelatedField(slug_field="slug", read_only=True)

    class Meta:
        model = Delivery
        fields = [
            "id",
            "destination_partner",
            "status",
            "attempt_count",
            "next_retry_at",
            "last_http_status",
            "last_error",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields
