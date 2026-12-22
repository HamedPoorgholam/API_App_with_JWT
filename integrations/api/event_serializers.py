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


class EventDetailSerializer(EventSerializer):
    deliveries = DeliveryStatusSerializer(many=True, read_only=True)

    class Meta(EventSerializer.Meta):
        fields = EventSerializer.Meta.fields + ["deliveries"]


class DeliveryDetailSerializer(DeliveryStatusSerializer):
    event = EventSerializer(read_only=True)
    last_attempt_at = serializers.DateTimeField(read_only=True)
    delivered_at = serializers.DateTimeField(read_only=True)

    class Meta(DeliveryStatusSerializer.Meta):
        fields = DeliveryStatusSerializer.Meta.fields + ["event", "last_attempt_at", "delivered_at"]


class DeliverySummarySerializer(serializers.Serializer):
    total = serializers.IntegerField()
    by_status = serializers.DictField(child=serializers.IntegerField())
    due_for_retry = serializers.IntegerField()
    avg_attempt_count = serializers.FloatField()
    last_delivery_at = serializers.DateTimeField(allow_null=True)
