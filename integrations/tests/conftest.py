import socket

import pytest


@pytest.fixture(autouse=True)
def deterministic_example_dns(monkeypatch):
    """Avoid real DNS lookups for example.com domains in tests."""
    real_getaddrinfo = socket.getaddrinfo

    def fake_getaddrinfo(host, port, *args, **kwargs):
        if (host or "").lower().endswith(".example.com"):
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))]
        return real_getaddrinfo(host, port, *args, **kwargs)

    monkeypatch.setattr("integrations.utils.urls.socket.getaddrinfo", fake_getaddrinfo)
