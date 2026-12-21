from django.contrib import admin

from .models import Delivery, Event, EventSubscription, Partner


@admin.register(Partner)
class PartnerAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "is_active", "api_key_prefix", "created_at")
    list_filter = ("is_active",)
    search_fields = ("name", "slug", "webhook_url")
    readonly_fields = ("id", "api_key_hash", "api_key_prefix", "webhook_secret_encrypted", "created_at", "updated_at")


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ("id", "event_type", "source_partner", "created_at")
    list_filter = ("event_type", "created_at")
    search_fields = ("idempotency_key", "payload_hash", "event_type")
    readonly_fields = ("id", "source_partner", "event_type", "payload", "idempotency_key", "payload_hash", "created_at")


@admin.register(EventSubscription)
class EventSubscriptionAdmin(admin.ModelAdmin):
    list_display = ("destination_partner", "event_type", "is_active", "created_at")
    list_filter = ("is_active", "event_type")
    search_fields = ("destination_partner__name", "destination_partner__slug", "event_type")


@admin.register(Delivery)
class DeliveryAdmin(admin.ModelAdmin):
    list_display = ("id", "event", "destination_partner", "status", "attempt_count", "next_retry_at", "last_http_status")
    list_filter = ("status", "event__event_type")
    search_fields = ("id", "event__id", "destination_partner__slug", "last_error")
    readonly_fields = ("id", "created_at", "updated_at")
