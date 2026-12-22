from django.db.models import Avg, Count, Max, Q, QuerySet
from django.utils import timezone

from integrations.models import Delivery


def deliveries_queryset() -> QuerySet[Delivery]:
    return Delivery.objects.select_related("event", "event__source_partner", "destination_partner").all()


def filter_deliveries(
    queryset: QuerySet[Delivery],
    *,
    status: str | None = None,
    destination_partner: str | None = None,
    event_type: str | None = None,
    event=None,
    last_http_status: int | None = None,
    created_after=None,
    created_before=None,
    has_error: bool | None = None,
) -> QuerySet[Delivery]:
    if status:
        queryset = queryset.filter(status=status)
    if destination_partner:
        queryset = queryset.filter(destination_partner__slug=destination_partner)
    if event_type:
        queryset = queryset.filter(event__event_type=event_type)
    if event:
        queryset = queryset.filter(event=event)
    if last_http_status is not None:
        queryset = queryset.filter(last_http_status=last_http_status)
    if created_after:
        queryset = queryset.filter(created_at__gte=created_after)
    if created_before:
        queryset = queryset.filter(created_at__lte=created_before)
    if has_error is True:
        queryset = queryset.exclude(last_error="")
    elif has_error is False:
        queryset = queryset.filter(last_error="")
    return queryset


def delivery_summary() -> dict:
    """Aggregate delivery status counters for monitoring."""
    rows = Delivery.objects.values("status").annotate(count=Count("id"))
    by_status = {status: 0 for status in Delivery.Status.values}
    for row in rows:
        by_status[row["status"]] = row["count"]

    now = timezone.now()
    due_for_retry = (
        Delivery.objects.filter(
            status__in=[Delivery.Status.PENDING, Delivery.Status.RETRYING],
            locked_at__isnull=True,
        )
        .filter(Q(next_retry_at__isnull=True) | Q(next_retry_at__lte=now))
        .count()
    )
    aggregates = Delivery.objects.aggregate(
        total=Count("id"),
        avg_attempt_count=Avg("attempt_count"),
        last_delivery_at=Max("delivered_at"),
    )
    return {
        "total": aggregates["total"] or 0,
        "by_status": by_status,
        "due_for_retry": due_for_retry,
        "avg_attempt_count": round(aggregates["avg_attempt_count"] or 0.0, 2),
        "last_delivery_at": aggregates["last_delivery_at"],
    }
