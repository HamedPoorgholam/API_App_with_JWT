import ipaddress
import socket
from urllib.parse import urlparse

from django.conf import settings


class UnsafeWebhookURL(ValueError):
    pass


def validate_webhook_url(url: str) -> str:
    parsed = urlparse(url)
    scheme = (parsed.scheme or "").lower()
    hostname = (parsed.hostname or "").lower().strip(".")

    if scheme not in {"http", "https"}:
        raise UnsafeWebhookURL("Webhook URL must use http or https.")
    if not hostname:
        raise UnsafeWebhookURL("Webhook URL must include a valid hostname.")

    allow_private = bool(getattr(settings, "WEBHOOK_ALLOW_PRIVATE_NETWORKS", settings.DEBUG))
    require_https = bool(getattr(settings, "WEBHOOK_REQUIRE_HTTPS", not settings.DEBUG))

    if require_https and scheme != "https":
        raise UnsafeWebhookURL("Webhook URL must use https in this environment.")

    if not allow_private:
        if hostname in {"localhost", "localhost.localdomain"} or hostname.endswith(".local"):
            raise UnsafeWebhookURL("Webhook URL hostname is not allowed.")
        try:
            ip = ipaddress.ip_address(hostname)
        except ValueError:
            _validate_resolved_hostname(hostname)
            return url
        _reject_ip(ip)

    else:
        # Even in dev mode, block clearly invalid/local metadata-style surprises? keep permissive for localhost.
        try:
            ip = ipaddress.ip_address(hostname)
        except ValueError:
            return url
        # Allow private/loopback in dev, but still block unspecified/multicast where nonsensical.
        if ip.is_unspecified or ip.is_multicast:
            raise UnsafeWebhookURL("Webhook URL IP address is not allowed.")

    return url


def _validate_resolved_hostname(hostname: str) -> None:
    """Reject hostnames that resolve to private/loopback/reserved addresses."""
    try:
        infos = socket.getaddrinfo(hostname, None, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, OSError) as exc:
        raise UnsafeWebhookURL("Webhook hostname could not be resolved.") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        _reject_ip(ip)


def _reject_ip(ip: ipaddress._BaseAddress) -> None:
    if (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    ):
        raise UnsafeWebhookURL("Webhook URL resolves to a restricted IP address.")
