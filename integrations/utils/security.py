import base64
import hashlib
import hmac
import secrets
from dataclasses import dataclass

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings

API_KEY_PREFIX_BYTES = 6
API_KEY_TOKEN_BYTES = 32


def _fernet() -> Fernet:
    """
    Build a Fernet instance from settings.WEBHOOK_SECRET_ENCRYPTION_KEY.

    For dev convenience, if a raw secret is provided (not a Fernet key), derive
    a stable Fernet key from it. In production, provide a proper Fernet key.
    """
    raw = getattr(settings, "WEBHOOK_SECRET_ENCRYPTION_KEY", "") or settings.SECRET_KEY
    raw_bytes = raw.encode("utf-8")
    try:
        # Validate provided key shape.
        Fernet(raw_bytes)
        key = raw_bytes
    except Exception:
        digest = hashlib.sha256(raw_bytes).digest()
        key = base64.urlsafe_b64encode(digest)
    return Fernet(key)


@dataclass(frozen=True)
class GeneratedAPIKey:
    plaintext: str
    key_hash: str
    prefix: str


def generate_api_key() -> GeneratedAPIKey:
    prefix = secrets.token_hex(API_KEY_PREFIX_BYTES)
    token = secrets.token_urlsafe(API_KEY_TOKEN_BYTES)
    plaintext = f"eia_{prefix}_{token}"
    return GeneratedAPIKey(
        plaintext=plaintext,
        key_hash=hash_api_key(plaintext),
        prefix=prefix,
    )


def hash_api_key(plaintext_key: str) -> str:
    return hashlib.sha256(plaintext_key.encode("utf-8")).hexdigest()


def verify_api_key(plaintext_key: str, stored_hash: str) -> bool:
    if not plaintext_key or not stored_hash:
        return False
    candidate = hash_api_key(plaintext_key)
    return hmac.compare_digest(candidate, stored_hash)


def encrypt_webhook_secret(secret: str) -> str:
    if secret is None:
        raise ValueError("Webhook secret cannot be None")
    return _fernet().encrypt(secret.encode("utf-8")).decode("utf-8")


def decrypt_webhook_secret(encrypted_secret: str) -> str:
    try:
        return _fernet().decrypt(encrypted_secret.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Invalid encrypted webhook secret") from exc
