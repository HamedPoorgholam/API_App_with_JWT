from django.db import transaction
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import OpenApiParameter, extend_schema

from integrations.api.authentication import PartnerAPIKeyAuthentication
from integrations.api.event_serializers import EventIngestSerializer, EventSerializer
from integrations.api.monitoring_views import EventListView
from integrations.api.permissions import IsPartnerAuthenticated
from integrations.models import Delivery
from integrations.services.events import IdempotencyConflict, ingest_event
from integrations.tasks.deliveries import transaction_on_commit_dispatch


class EventIngestView(APIView):
    authentication_classes = [PartnerAPIKeyAuthentication]
    permission_classes = [IsPartnerAuthenticated]

    @extend_schema(
        tags=["Events"],
        summary="Ingest an event from an authenticated partner",
        request=EventIngestSerializer,
        responses={202: EventSerializer},
        parameters=[
            OpenApiParameter(
                name="Idempotency-Key",
                location=OpenApiParameter.HEADER,
                required=True,
                type=str,
                description="Unique idempotency key scoped to the source partner.",
            )
        ],
    )
    def post(self, request):
        idempotency_key = request.headers.get("Idempotency-Key")
        if not idempotency_key or not idempotency_key.strip():
            return Response(
                {"detail": "Idempotency-Key header is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        idempotency_key = idempotency_key.strip()
        if len(idempotency_key) > 255:
            return Response(
                {"detail": "Idempotency-Key must be at most 255 characters."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = EventIngestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        source_partner = request.auth
        try:
            result = ingest_event(
                source_partner=source_partner,
                event_type=serializer.validated_data["event_type"],
                payload=serializer.validated_data["payload"],
                idempotency_key=idempotency_key,
            )
        except IdempotencyConflict as exc:
            return Response(
                {"detail": str(exc), "event_id": str(exc.existing_event.id)},
                status=status.HTTP_409_CONFLICT,
            )

        # Schedule only newly created deliveries after the DB transaction commits.
        if result.created and result.deliveries_created:
            delivery_ids = list(Delivery.objects.filter(event=result.event).values_list("id", flat=True))
            for delivery_id in delivery_ids:
                transaction.on_commit(
                    lambda did=str(delivery_id): transaction_on_commit_dispatch(did)
                )

        payload = EventSerializer(result.event).data
        payload["deliveries_created"] = result.deliveries_created
        payload["replayed"] = not result.created
        return Response(
            payload,
            status=status.HTTP_202_ACCEPTED if result.created else status.HTTP_200_OK,
        )


class EventsView(EventListView, EventIngestView):
    """GET: admin event listing; POST: partner API-key event ingestion."""

    def get_authenticators(self):
        if getattr(self.request, "method", None) == "POST":
            return [auth() for auth in EventIngestView.authentication_classes]
        return super().get_authenticators()

    def get_permissions(self):
        if getattr(self.request, "method", None) == "POST":
            return [perm() for perm in EventIngestView.permission_classes]
        return super().get_permissions()
