from django.db import transaction

from integrations.models import Partner
from integrations.utils.security import encrypt_webhook_secret, generate_api_key


def create_partner(*, name: str, slug: str, webhook_url: str, is_active: bool = True, webhook_secret: str | None = None) -> tuple[Partner, str, str]:
    """
    Create a partner and generate credentials.

    Returns (partner, plaintext_api_key, plaintext_webhook_secret).
    Plaintext values are returned once and must not be stored.
    """
    api_key = generate_api_key()
    raw_secret = webhook_secret or generate_api_key().plaintext  # high-entropy secret
    encrypted_secret = encrypt_webhook_secret(raw_secret)

    with transaction.atomic():
        partner = Partner.objects.create(
            name=name,
            slug=slug,
            webhook_url=webhook_url,
            api_key_hash=api_key.key_hash,
            api_key_prefix=api_key.prefix,
            webhook_secret_encrypted=encrypted_secret,
            is_active=is_active,
        )
    return partner, api_key.plaintext, raw_secret


def rotate_partner_api_key(partner: Partner) -> str:
    api_key = generate_api_key()
    partner.api_key_hash = api_key.key_hash
    partner.api_key_prefix = api_key.prefix
    partner.save(update_fields=["api_key_hash", "api_key_prefix", "updated_at"])
    return api_key.plaintext


def rotate_partner_webhook_secret(partner: Partner, *, webhook_secret: str | None = None) -> str:
    raw_secret = webhook_secret or generate_api_key().plaintext
    partner.webhook_secret_encrypted = encrypt_webhook_secret(raw_secret)
    partner.save(update_fields=["webhook_secret_encrypted", "updated_at"])
    return raw_secret
