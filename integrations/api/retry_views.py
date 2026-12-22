from rest_framework import status
from rest_framework.decorators import action
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema

from integrations.api.event_serializers import DeliveryStatusSerializer
from integrations.models import Delivery
from integrations.services.retries import DeliveryNotRetryable, manual_retry_delivery
from integrations.tasks.deliveries import transaction_on_commit_dispatch


class DeliveryManualRetryView(APIView):
    permission_classes = [IsAdminUser]

    @extend_schema(
        tags=["Deliveries"],
        summary="Manually retry a failed delivery",
        request=None,
        responses={202: DeliveryStatusSerializer, 409: None},
    )
    def post(self, request, pk):
        try:
            delivery = manual_retry_delivery(str(pk))
        except Delivery.DoesNotExist:
            return Response({"detail": "Delivery not found."}, status=status.HTTP_404_NOT_FOUND)
        except DeliveryNotRetryable as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)

        transaction_on_commit_dispatch(str(delivery.id))
        return Response(DeliveryStatusSerializer(delivery).data, status=status.HTTP_202_ACCEPTED)
