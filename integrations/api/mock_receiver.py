import hashlib
import hmac
import json

from django.conf import settings
from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from integrations.utils.security import decrypt_webhook_secret


@csrf_exempt
@require_http_methods(["POST"])
def mock_webhook_receiver(request):
    """Local-only mock receiver to verify signed webhook deliveries."""
    if not settings.DEBUG or not getattr(settings, "WEBHOOK_ALLOW_PRIVATE_NETWORKS", False):
        return JsonResponse({"detail": "Mock receiver is only available in development."}, status=403)

    partner_slug = request.headers.get("X-Mock-Partner") or ""
    if not partner_slug:
        return JsonResponse({"detail": "X-Mock-Partner header is required."}, status=400)

    from integrations.models import Partner

    partner = Partner.objects.filter(slug=partner_slug).first()
    if partner is None:
        return JsonResponse({"detail": "Unknown partner."}, status=404)

    body = request.body
    timestamp = request.headers.get("X-Integration-Timestamp", "")
    signature = request.headers.get("X-Integration-Signature", "")
    secret = decrypt_webhook_secret(partner.webhook_secret_encrypted)
    expected = "sha256=" + hmac.new(
        secret.encode("utf-8"),
        timestamp.encode("utf-8") + b"." + body,
        hashlib.sha256,
    ).hexdigest()

    if not hmac.compare_digest(expected, signature):
        return JsonResponse({"detail": "Invalid signature."}, status=401)

    payload = json.loads(body.decode("utf-8"))
    return JsonResponse({"received": True, "event_id": payload.get("event_id"), "delivery_id": payload.get("delivery_id")})
