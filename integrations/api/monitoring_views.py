from drf_spectacular.utils import extend_schema
from rest_framework import generics
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

from integrations.api.event_serializers import (
    DeliveryDetailSerializer,
    DeliveryStatusSerializer,
    DeliverySummarySerializer,
    EventDetailSerializer,
    EventSerializer,
)
from integrations.api.filters import DeliveryFilter, EventFilter
from integrations.models import Delivery, Event
from integrations.selectors.deliveries import deliveries_queryset, delivery_summary
from integrations.selectors.events import events_queryset


class EventListView(generics.ListAPIView):
    """Admin-only event listing with filtering, ordering and pagination."""

    permission_classes = [IsAdminUser]
    serializer_class = EventSerializer
    filterset_class = EventFilter
    ordering_fields = ["created_at", "event_type"]
    ordering = ["-created_at"]

    def get_queryset(self):
        return events_queryset()


class EventDetailView(generics.RetrieveAPIView):
    permission_classes = [IsAdminUser]
    serializer_class = EventDetailSerializer
    lookup_field = "pk"

    def get_queryset(self):
        return events_queryset().prefetch_related("deliveries__destination_partner")


class DeliveryListView(generics.ListAPIView):
    """Admin-only delivery listing with filtering, ordering and pagination."""

    permission_classes = [IsAdminUser]
    serializer_class = DeliveryStatusSerializer
    filterset_class = DeliveryFilter
    ordering_fields = ["created_at", "updated_at", "attempt_count", "last_http_status"]
    ordering = ["-created_at"]

    def get_queryset(self):
        return deliveries_queryset()


class DeliveryDetailView(generics.RetrieveAPIView):
    permission_classes = [IsAdminUser]
    serializer_class = DeliveryDetailSerializer
    lookup_field = "pk"

    def get_queryset(self):
        return deliveries_queryset()


class DeliverySummaryView(APIView):
    """Admin-only delivery status snapshot for monitoring."""

    permission_classes = [IsAdminUser]

    @extend_schema(
        tags=["Monitoring"],
        summary="Get aggregated delivery status counters",
        responses={200: DeliverySummarySerializer},
    )
    def get(self, request):
        return Response(DeliverySummarySerializer(delivery_summary()).data)
