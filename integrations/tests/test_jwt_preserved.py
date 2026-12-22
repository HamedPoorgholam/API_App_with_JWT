import pytest
from django.contrib.auth.models import User
from rest_framework.test import APIClient


@pytest.mark.django_db
def test_existing_jwt_token_obtain_and_refresh_still_works_for_admin():
    User.objects.create_superuser(username="adminjwt", password="pass12345", email="a@example.com")
    client = APIClient()

    obtain = client.post(
        "/api/token/",
        {"username": "adminjwt", "password": "pass12345"},
        format="json",
    )
    assert obtain.status_code == 200
    assert "access" in obtain.data
    assert "refresh" in obtain.data
    # Existing custom claim preserved
    import jwt

    payload = jwt.decode(obtain.data["access"], options={"verify_signature": False})
    assert payload["username"] == "adminjwt"

    refresh = client.post("/api/token/refresh/", {"refresh": obtain.data["refresh"]}, format="json")
    assert refresh.status_code == 200
    assert "access" in refresh.data
