import socket

import pytest

from integrations.utils.security import (
    decrypt_webhook_secret,
    encrypt_webhook_secret,
    generate_api_key,
    hash_api_key,
    verify_api_key,
)
from integrations.utils.urls import UnsafeWebhookURL, validate_webhook_url
from integrations.utils.webhooks import sign_webhook_body, verify_webhook_signature


@pytest.mark.parametrize(
    "url",
    [
        "https://hooks.partner.example.com/events",
        "https://8.8.8.8/hook",
        "http://8.8.8.8/hook",
    ],
)
def test_valid_public_webhook_urls(url, settings):
    settings.WEBHOOK_ALLOW_PRIVATE_NETWORKS = False
    settings.WEBHOOK_REQUIRE_HTTPS = False
    assert validate_webhook_url(url) == url


@pytest.mark.parametrize(
    "url",
    [
        "http://8.8.8.8/hook",
        "ftp://files.example.com/hook",
        "file:///etc/passwd",
        "https:///no-host",
    ],
)
def test_require_https_and_scheme_validation(url, settings):
    settings.WEBHOOK_ALLOW_PRIVATE_NETWORKS = False
    settings.WEBHOOK_REQUIRE_HTTPS = True
    with pytest.raises(UnsafeWebhookURL):
        validate_webhook_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:9000/hook",
        "http://127.0.0.1:9000/hook",
        "http://10.0.0.5/hook",
        "http://192.168.1.10/hook",
        "http://172.16.0.1/hook",
        "http://169.254.169.254/latest/meta-data",
        "http://[::1]/hook",
        "http://0.0.0.0/hook",
        "http://224.0.0.1/hook",
    ],
)
def test_private_and_restricted_ips_are_blocked(url, settings):
    settings.WEBHOOK_ALLOW_PRIVATE_NETWORKS = False
    settings.WEBHOOK_REQUIRE_HTTPS = False
    with pytest.raises(UnsafeWebhookURL):
        validate_webhook_url(url)


def test_dns_resolution_to_private_ip_is_blocked(settings, monkeypatch):
    settings.WEBHOOK_ALLOW_PRIVATE_NETWORKS = False
    settings.WEBHOOK_REQUIRE_HTTPS = True
    monkeypatch.setattr(
        "integrations.utils.urls.socket.getaddrinfo",
        lambda host, port, *a, **kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254", 0))],
    )
    with pytest.raises(UnsafeWebhookURL):
        validate_webhook_url("https://metadata.internal.example/hook")


def test_unresolvable_hostname_is_blocked(settings, monkeypatch):
    settings.WEBHOOK_ALLOW_PRIVATE_NETWORKS = False
    settings.WEBHOOK_REQUIRE_HTTPS = True

    def fail_dns(*args, **kwargs):
        raise socket.gaierror("Name or service not known")

    monkeypatch.setattr("integrations.utils.urls.socket.getaddrinfo", fail_dns)
    with pytest.raises(UnsafeWebhookURL):
        validate_webhook_url("https://nonexistent.example/hook")


def test_dev_mode_allows_loopback_but_blocks_unspecified(settings):
    settings.WEBHOOK_ALLOW_PRIVATE_NETWORKS = True
    settings.WEBHOOK_REQUIRE_HTTPS = False
    assert validate_webhook_url("http://127.0.0.1:9000/hook") == "http://127.0.0.1:9000/hook"
    with pytest.raises(UnsafeWebhookURL):
        validate_webhook_url("http://0.0.0.0/hook")


def test_hmac_signature_detects_tampering():
    body = b'{"event_type":"order.created"}'
    timestamp = "2026-12-22T10:00:00+00:00"
    secret = "demo-webhook-secret"
    signature = sign_webhook_body(body=body, secret=secret, timestamp=timestamp)

    assert verify_webhook_signature(body=body, secret=secret, timestamp=timestamp, signature=signature)
    assert not verify_webhook_signature(
        body=body + b" ", secret=secret, timestamp=timestamp, signature=signature
    )
    assert not verify_webhook_signature(
        body=body, secret=secret, timestamp="2026-12-22T10:05:00+00:00", signature=signature
    )
    assert not verify_webhook_signature(body=body, secret="wrong-secret", timestamp=timestamp, signature=signature)


def test_api_key_hash_and_constant_time_verify():
    generated = generate_api_key()
    assert generated.plaintext.startswith("eia_")
    assert generated.key_hash == hash_api_key(generated.plaintext)
    assert verify_api_key(generated.plaintext, generated.key_hash)
    assert not verify_api_key(generated.plaintext + "x", generated.key_hash)
    assert not verify_api_key("", generated.key_hash)
    assert not verify_api_key(generated.plaintext, "")


def test_webhook_secret_encryption_roundtrip():
    secret = "sensitive-webhook-secret-123"
    encrypted = encrypt_webhook_secret(secret)
    assert secret not in encrypted
    assert decrypt_webhook_secret(encrypted) == secret
    with pytest.raises(ValueError):
        decrypt_webhook_secret("not-valid-fernet-token")
