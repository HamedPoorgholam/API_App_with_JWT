import pytest
from django.contrib.auth.models import User
from rest_framework.test import APIClient

from integrations.services.partners import create_partner


@pytest.fixture
def admin_user(db):
    return User.objects.create_user(username="admin2", password="pass12345", is_staff=True)


@pytest.mark.django_db
def test_partner_create_rejects_private_webhook_url_in_prod_mode(settings, admin_user):
    settings.DEBUG = False
    settings.WEBHOOK_ALLOW_PRIVATE_NETWORKS = False
    settings.WEBHOOK_REQUIRE_HTTPS = True
    client = APIClient()
    client.force_authenticate(user=admin_user)
    resp = client.post(
        "/api/v1/partners/",
        {"name": "Bad", "slug": "bad", "webhook_url": "http://127.0.0.1:8000/hook", "is_active": True},
        format="json",
    )
    assert resp.status_code == 400
    assert "webhook_url" in resp.json()


@pytest.mark.django_db
def test_partner_detail_does_not_expose_secrets(admin_user):
    partner, _, _ = create_partner(name="CRM", slug="crm2", webhook_url="https://crm.example.com/hook")
    client = APIClient()
    client.force_authenticate(user=admin_user)
    resp = client.get(f"/api/v1/partners/{partner.id}/")
    assert resp.status_code == 200
    body = resp.json()
    assert "api_key_hash" not in body
    assert "webhook_secret_encrypted" not in body
    assert "api_key" not in body
    assert "webhook_secret" not in body
