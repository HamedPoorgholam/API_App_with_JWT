from django.shortcuts import get_object_or_404
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response

from integrations.api.serializers import (
    EventSubscriptionSerializer,
    PartnerAPIKeyResponseSerializer,
    PartnerCreateSerializer,
    PartnerCredentialResponseSerializer,
    PartnerSecretResponseSerializer,
    PartnerSerializer,
)
from integrations.models import EventSubscription, Partner
from integrations.services.partners import (
    create_partner,
    rotate_partner_api_key,
    rotate_partner_webhook_secret,
)


class PartnerViewSet(viewsets.ModelViewSet):
    queryset = Partner.objects.all().order_by("name")
    serializer_class = PartnerSerializer
    permission_classes = [IsAdminUser]

    def get_serializer_class(self):
        if self.action == "create":
            return PartnerCreateSerializer
        return PartnerSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        partner, api_key, webhook_secret = create_partner(**serializer.validated_data)
        response = PartnerCredentialResponseSerializer(
            {"partner": partner, "api_key": api_key, "webhook_secret": webhook_secret}
        )
        headers = self.get_success_headers(response.data)
        return Response(response.data, status=status.HTTP_201_CREATED, headers=headers)

    @action(detail=True, methods=["post"], url_path="activate")
    def activate(self, request, pk=None):
        partner = self.get_object()
        if not partner.is_active:
            partner.is_active = True
            partner.save(update_fields=["is_active", "updated_at"])
        return Response(PartnerSerializer(partner).data)

    @action(detail=True, methods=["post"], url_path="deactivate")
    def deactivate(self, request, pk=None):
        partner = self.get_object()
        if partner.is_active:
            partner.is_active = False
            partner.save(update_fields=["is_active", "updated_at"])
        return Response(PartnerSerializer(partner).data)

    @action(detail=True, methods=["post"], url_path="rotate-api-key")
    def rotate_api_key(self, request, pk=None):
        partner = self.get_object()
        api_key = rotate_partner_api_key(partner)
        payload = {"partner_id": partner.id, "api_key": api_key}
        return Response(PartnerAPIKeyResponseSerializer(payload).data)

    @action(detail=True, methods=["post"], url_path="rotate-webhook-secret")
    def rotate_webhook_secret(self, request, pk=None):
        partner = self.get_object()
        secret = rotate_partner_webhook_secret(partner)
        payload = {"partner_id": partner.id, "webhook_secret": secret}
        return Response(PartnerSecretResponseSerializer(payload).data)


class PartnerSubscriptionViewSet(viewsets.ModelViewSet):
    serializer_class = EventSubscriptionSerializer
    permission_classes = [IsAdminUser]

    def get_partner(self):
        return get_object_or_404(Partner, pk=self.kwargs["partner_pk"])

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return EventSubscription.objects.none()
        return EventSubscription.objects.filter(destination_partner_id=self.kwargs["partner_pk"]).select_related(
            "destination_partner"
        )

    def perform_create(self, serializer):
        serializer.save(destination_partner=self.get_partner())

    def create(self, request, *args, **kwargs):
        # Ensure partner exists before creating subscription.
        self.get_partner()
        return super().create(request, *args, **kwargs)
