import pytest
from django.contrib.auth.models import User
from rest_framework.test import APIClient

from integrations.api.authentication import PartnerAPIKeyAuthentication, PartnerPrincipal
from integrations.models import EventSubscription, Partner
from integrations.services.partners import create_partner
from integrations.utils.security import verify_api_key


@pytest.fixture
def admin_user(db):
    return User.objects.create_user(username="admin", password="pass12345", is_staff=True)


@pytest.fixture
def regular_user(db):
    return User.objects.create_user(username="user", password="pass12345", is_staff=False)


@pytest.fixture
def api_client():
    return APIClient()


@pytest.mark.django_db
class TestPartnerManagementAPI:
    def test_partner_list_requires_authentication(self, api_client):
        response = api_client.get("/api/v1/partners/")
        assert response.status_code in (401, 403)

    def test_non_admin_cannot_create_partner(self, api_client, regular_user):
        api_client.force_authenticate(user=regular_user)
        response = api_client.post(
            "/api/v1/partners/",
            {
                "name": "CRM",
                "slug": "crm",
                "webhook_url": "https://crm.example.com/hook",
                "is_active": True,
            },
            format="json",
        )
        assert response.status_code == 403

    def test_admin_can_create_partner_and_receives_credentials_once(self, api_client, admin_user):
        api_client.force_authenticate(user=admin_user)
        response = api_client.post(
            "/api/v1/partners/",
            {
                "name": "CRM",
                "slug": "crm",
                "webhook_url": "https://crm.example.com/hook",
                "is_active": True,
            },
            format="json",
        )
        assert response.status_code == 201
        data = response.json()
        assert "api_key" in data
        assert "webhook_secret" in data
        assert data["partner"]["slug"] == "crm"
        assert data["partner"]["api_key_prefix"]

        partner = Partner.objects.get(slug="crm")
        # plaintext must not be stored
        assert partner.api_key_hash != data["api_key"]
        assert verify_api_key(data["api_key"], partner.api_key_hash)
        assert data["webhook_secret"] not in partner.webhook_secret_encrypted
        assert "api_key_hash" not in data["partner"]
        assert "webhook_secret_encrypted" not in data["partner"]

    def test_admin_can_list_retrieve_update_partner(self, api_client, admin_user):
        partner, _, _ = create_partner(
            name="ERP", slug="erp", webhook_url="https://erp.example.com/hook"
        )
        api_client.force_authenticate(user=admin_user)

        list_resp = api_client.get("/api/v1/partners/")
        assert list_resp.status_code == 200
        assert list_resp.json()["count"] == 1

        detail_resp = api_client.get(f"/api/v1/partners/{partner.id}/")
        assert detail_resp.status_code == 200
        assert detail_resp.json()["slug"] == "erp"

        patch_resp = api_client.patch(
            f"/api/v1/partners/{partner.id}/",
            {"name": "ERP Updated"},
            format="json",
        )
        assert patch_resp.status_code == 200
        partner.refresh_from_db()
        assert partner.name == "ERP Updated"

    def test_activate_deactivate_and_rotate_credentials(self, api_client, admin_user):
        partner, old_key, old_secret = create_partner(
            name="Billing", slug="billing", webhook_url="https://billing.example.com/hook"
        )
        api_client.force_authenticate(user=admin_user)

        deact = api_client.post(f"/api/v1/partners/{partner.id}/deactivate/")
        assert deact.status_code == 200
        partner.refresh_from_db()
        assert partner.is_active is False

        act = api_client.post(f"/api/v1/partners/{partner.id}/activate/")
        assert act.status_code == 200
        partner.refresh_from_db()
        assert partner.is_active is True

        rot_key = api_client.post(f"/api/v1/partners/{partner.id}/rotate-api-key/")
        assert rot_key.status_code == 200
        new_key = rot_key.json()["api_key"]
        assert new_key != old_key
        partner.refresh_from_db()
        assert verify_api_key(new_key, partner.api_key_hash)
        assert not verify_api_key(old_key, partner.api_key_hash)

        rot_secret = api_client.post(f"/api/v1/partners/{partner.id}/rotate-webhook-secret/")
        assert rot_secret.status_code == 200
        new_secret = rot_secret.json()["webhook_secret"]
        assert new_secret != old_secret
        partner.refresh_from_db()
        assert old_secret not in partner.webhook_secret_encrypted


@pytest.mark.django_db
class TestSubscriptionAPI:
    def test_admin_can_manage_subscriptions_for_partner(self, api_client, admin_user):
        dest, _, _ = create_partner(name="ERP", slug="erp", webhook_url="https://erp.example.com/hook")
        api_client.force_authenticate(user=admin_user)

        create_resp = api_client.post(
            f"/api/v1/partners/{dest.id}/subscriptions/",
            {"event_type": "order.created", "is_active": True},
            format="json",
        )
        assert create_resp.status_code == 201
        sub_id = create_resp.json()["id"]
        assert create_resp.json()["destination_partner"] == "erp"

        list_resp = api_client.get(f"/api/v1/partners/{dest.id}/subscriptions/")
        assert list_resp.status_code == 200
        assert list_resp.json()["count"] == 1

        patch_resp = api_client.patch(
            f"/api/v1/partners/{dest.id}/subscriptions/{sub_id}/",
            {"is_active": False},
            format="json",
        )
        assert patch_resp.status_code == 200
        sub = EventSubscription.objects.get(id=sub_id)
        assert sub.is_active is False

        del_resp = api_client.delete(f"/api/v1/partners/{dest.id}/subscriptions/{sub_id}/")
        assert del_resp.status_code == 204
        assert EventSubscription.objects.count() == 0

    def test_subscription_unique_constraint_returns_400(self, api_client, admin_user):
        dest, _, _ = create_partner(name="ERP", slug="erp", webhook_url="https://erp.example.com/hook")
        api_client.force_authenticate(user=admin_user)
        payload = {"event_type": "order.created", "is_active": True}
        first = api_client.post(f"/api/v1/partners/{dest.id}/subscriptions/", payload, format="json")
        second = api_client.post(f"/api/v1/partners/{dest.id}/subscriptions/", payload, format="json")
        assert first.status_code == 201
        assert second.status_code == 400


@pytest.mark.django_db
class TestPartnerAPIKeyAuthentication:
    def test_authenticates_active_partner_with_valid_key(self, rf=None):
        from rest_framework.test import APIRequestFactory

        partner, api_key, _ = create_partner(name="CRM", slug="crm", webhook_url="https://crm.example.com/hook")
        factory = APIRequestFactory()
        request = factory.post("/api/v1/events")
        request.headers = {"X-API-Key": api_key}

        auth = PartnerAPIKeyAuthentication()
        user, auth_partner = auth.authenticate(request)
        assert isinstance(user, PartnerPrincipal)
        assert user.partner_id == partner.id
        assert auth_partner.id == partner.id

    def test_rejects_invalid_key(self):
        from rest_framework.exceptions import AuthenticationFailed
        from rest_framework.test import APIRequestFactory

        create_partner(name="CRM", slug="crm", webhook_url="https://crm.example.com/hook")
        factory = APIRequestFactory()
        request = factory.post("/api/v1/events")
        request.headers = {"X-API-Key": "eia_deadbeef_wrong"}

        auth = PartnerAPIKeyAuthentication()
        with pytest.raises(AuthenticationFailed):
            auth.authenticate(request)

    def test_rejects_inactive_partner_key(self):
        from rest_framework.exceptions import AuthenticationFailed
        from rest_framework.test import APIRequestFactory

        partner, api_key, _ = create_partner(
            name="CRM", slug="crm", webhook_url="https://crm.example.com/hook", is_active=False
        )
        factory = APIRequestFactory()
        request = factory.post("/api/v1/events")
        request.headers = {"X-API-Key": api_key}

        auth = PartnerAPIKeyAuthentication()
        with pytest.raises(AuthenticationFailed):
            auth.authenticate(request)
        assert partner.is_active is False
