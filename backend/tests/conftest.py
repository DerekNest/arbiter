import socket

import pytest


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    """no network, no keys."""
    def refuse(*args, **kwargs):
        raise AssertionError("tests must not use the network")
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("NEWS_API_KEY", raising=False)
