import hashlib
import hmac
from typing import Any

from django.conf import settings
from django.utils import timezone

from integrations.utils.security import decrypt_webhook_secret


def build_webhook_body(*, event: Any, delivery: Any) -> dict:
    return {
        "event_id": str(event.id),
        "delivery_id": str(delivery.id),
        "event_type": event.event_type,
        "payload": event.payload,
        "timestamp": timezone.now().isoformat(),
    }


def sign_webhook_body(*, body: bytes, secret: str, timestamp: str) -> str:
    """Compute HMAC-SHA256 over `<timestamp>.<body>`, returning `sha256=<hex>`."""
    message = timestamp.encode("utf-8") + b"." + body
    digest = hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def verify_webhook_signature(*, body: bytes, secret: str, timestamp: str, signature: str) -> bool:
    expected = sign_webhook_body(body=body, secret=secret, timestamp=timestamp)
    return hmac.compare_digest(expected, signature)


def get_destination_secret(partner: Any) -> str:
    return decrypt_webhook_secret(partner.webhook_secret_encrypted)


def delivery_lease_seconds() -> int:
    return int(getattr(settings, "DELIVERY_LEASE_SECONDS", "300"))
