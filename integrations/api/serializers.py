from django.conf import settings
from rest_framework import serializers

from integrations.models import EventSubscription, Partner
from integrations.utils.urls import UnsafeWebhookURL, validate_webhook_url


class PartnerSerializer(serializers.ModelSerializer):
    class Meta:
        model = Partner
        fields = [
            "id",
            "name",
            "slug",
            "webhook_url",
            "api_key_prefix",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "api_key_prefix", "created_at", "updated_at"]

    def validate_webhook_url(self, value):
        try:
            return validate_webhook_url(value)
        except UnsafeWebhookURL as exc:
            raise serializers.ValidationError(str(exc)) from exc


class PartnerCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Partner
        fields = ["name", "slug", "webhook_url", "is_active"]

    def validate_webhook_url(self, value):
        try:
            return validate_webhook_url(value)
        except UnsafeWebhookURL as exc:
            raise serializers.ValidationError(str(exc)) from exc


class PartnerCredentialResponseSerializer(serializers.Serializer):
    partner = PartnerSerializer()
    api_key = serializers.CharField(read_only=True)
    webhook_secret = serializers.CharField(read_only=True)


class PartnerSecretResponseSerializer(serializers.Serializer):
    partner_id = serializers.UUIDField()
    webhook_secret = serializers.CharField(read_only=True)


class PartnerAPIKeyResponseSerializer(serializers.Serializer):
    partner_id = serializers.UUIDField()
    api_key = serializers.CharField(read_only=True)


class EventSubscriptionSerializer(serializers.ModelSerializer):
    destination_partner = serializers.SlugRelatedField(slug_field="slug", read_only=True)

    class Meta:
        model = EventSubscription
        fields = [
            "id",
            "destination_partner",
            "event_type",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "destination_partner", "created_at", "updated_at"]

    def validate(self, attrs):
        view = self.context.get("view")
        partner = None
        if view and hasattr(view, "get_partner"):
            partner = view.get_partner()
        instance = getattr(self, "instance", None)
        destination_partner = partner or (instance.destination_partner if instance else None)
        event_type = attrs.get("event_type", getattr(instance, "event_type", None))
        if destination_partner and event_type:
            qs = EventSubscription.objects.filter(destination_partner=destination_partner, event_type=event_type)
            if instance:
                qs = qs.exclude(pk=instance.pk)
            if qs.exists():
                raise serializers.ValidationError(
                    {"event_type": "Subscription for this event type already exists for this partner."}
                )
        return attrs
