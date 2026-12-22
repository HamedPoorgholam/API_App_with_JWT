from django.contrib.auth.models import AnonymousUser
from rest_framework import exceptions
from rest_framework.authentication import BaseAuthentication

from integrations.models import Partner
from integrations.utils.security import verify_api_key


class PartnerPrincipal:
    """Lightweight authenticated principal for partner API-key requests."""

    is_authenticated = True
    is_partner = True

    def __init__(self, partner: Partner):
        self.partner = partner

    @property
    def id(self):
        return self.partner_id

    @property
    def partner_id(self):
        return self.partner.id

    def __str__(self) -> str:
        return f"PartnerPrincipal({self.partner.slug})"


class PartnerAPIKeyAuthentication(BaseAuthentication):
    """
    Authenticate external partner systems using `X-API-Key`.

    Intended for machine-to-machine endpoints (e.g. event ingestion).
    """

    keyword = "X-API-Key"

    def authenticate(self, request):
        provided = request.headers.get(self.keyword)
        if not provided:
            return None

        prefix = ""
        parts = provided.split("_", 2)
        if len(parts) == 3 and parts[0] == "eia":
            prefix = parts[1]

        candidates = Partner.objects.filter(is_active=True)
        if prefix:
            candidates = candidates.filter(api_key_prefix=prefix)

        for partner in candidates.iterator():
            if verify_api_key(provided, partner.api_key_hash):
                return (PartnerPrincipal(partner), partner)

        raise exceptions.AuthenticationFailed("Invalid API key.")

    def authenticate_header(self, request):
        return self.keyword
