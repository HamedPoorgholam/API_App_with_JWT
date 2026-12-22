from django.db.models import QuerySet

from integrations.models import Event


def events_queryset() -> QuerySet[Event]:
    return Event.objects.select_related("source_partner").all()


def filter_events(
    queryset: QuerySet[Event],
    *,
    event_type: str | None = None,
    source_partner: str | None = None,
    created_after=None,
    created_before=None,
) -> QuerySet[Event]:
    """Apply supported event query filters. Kept in selectors for reuse by APIs/reports."""
    if event_type:
        queryset = queryset.filter(event_type=event_type)
    if source_partner:
        queryset = queryset.filter(source_partner__slug=source_partner)
    if created_after:
        queryset = queryset.filter(created_at__gte=created_after)
    if created_before:
        queryset = queryset.filter(created_at__lte=created_before)
    return queryset
