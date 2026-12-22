import django_filters

from integrations.models import Delivery, Event
from integrations.selectors.deliveries import filter_deliveries
from integrations.selectors.events import filter_events


class EventFilter(django_filters.FilterSet):
    event_type = django_filters.CharFilter(field_name="event_type")
    source_partner = django_filters.CharFilter(field_name="source_partner__slug")
    created_after = django_filters.IsoDateTimeFilter(field_name="created_at", lookup_expr="gte")
    created_before = django_filters.IsoDateTimeFilter(field_name="created_at", lookup_expr="lte")

    class Meta:
        model = Event
        fields = ["event_type", "source_partner", "created_after", "created_before"]

    def filter_queryset(self, queryset):
        # Selectors are the single source of truth for filtering logic.
        self.form.is_valid()
        data = self.form.cleaned_data
        return filter_events(
            queryset,
            event_type=data.get("event_type"),
            source_partner=data.get("source_partner"),
            created_after=data.get("created_after"),
            created_before=data.get("created_before"),
        )


class DeliveryFilter(django_filters.FilterSet):
    status = django_filters.ChoiceFilter(field_name="status", choices=Delivery.Status.choices)
    destination_partner = django_filters.CharFilter(field_name="destination_partner__slug")
    event_type = django_filters.CharFilter(field_name="event__event_type")
    event = django_filters.UUIDFilter(field_name="event_id")
    last_http_status = django_filters.NumberFilter(field_name="last_http_status")
    created_after = django_filters.IsoDateTimeFilter(field_name="created_at", lookup_expr="gte")
    created_before = django_filters.IsoDateTimeFilter(field_name="created_at", lookup_expr="lte")
    has_error = django_filters.BooleanFilter()

    class Meta:
        model = Delivery
        fields = [
            "status",
            "destination_partner",
            "event_type",
            "event",
            "last_http_status",
            "created_after",
            "created_before",
            "has_error",
        ]

    def filter_queryset(self, queryset):
        self.form.is_valid()
        data = self.form.cleaned_data
        return filter_deliveries(
            queryset,
            status=data.get("status"),
            destination_partner=data.get("destination_partner"),
            event_type=data.get("event_type"),
            event=data.get("event"),
            last_http_status=data.get("last_http_status"),
            created_after=data.get("created_after"),
            created_before=data.get("created_before"),
            has_error=data.get("has_error"),
        )
