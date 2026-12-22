from django.urls import include, path
from rest_framework.routers import DefaultRouter

from integrations.api.event_views import EventIngestView
from integrations.api.mock_receiver import mock_webhook_receiver
from integrations.api.retry_views import DeliveryManualRetryView
from integrations.api.views import PartnerSubscriptionViewSet, PartnerViewSet

router = DefaultRouter()
router.register(r"partners", PartnerViewSet, basename="partner")

partner_subscriptions_list = PartnerSubscriptionViewSet.as_view({"get": "list", "post": "create"})
partner_subscriptions_detail = PartnerSubscriptionViewSet.as_view(
    {"get": "retrieve", "put": "update", "patch": "partial_update", "delete": "destroy"}
)

urlpatterns = [
    path("v1/", include(router.urls)),
    path("v1/events", EventIngestView.as_view(), name="event-ingest"),
    path("v1/events/", EventIngestView.as_view(), name="event-ingest-slash"),
    path("v1/mock-receiver/", mock_webhook_receiver, name="mock-webhook-receiver"),
    path("v1/deliveries/<uuid:pk>/retry/", DeliveryManualRetryView.as_view(), name="delivery-manual-retry"),
    path(
        "v1/partners/<uuid:partner_pk>/subscriptions/",
        partner_subscriptions_list,
        name="partner-subscriptions-list",
    ),
    path(
        "v1/partners/<uuid:partner_pk>/subscriptions/<uuid:pk>/",
        partner_subscriptions_detail,
        name="partner-subscriptions-detail",
    ),
]
