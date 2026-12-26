"""Tests for the DSM HTTP client using a fake transport (no real NAS)."""

from __future__ import annotations

from typing import Any

import pytest

from spmanager.dsm.client import DsmApiError, DsmClient, DsmCredentials


class FakeTransport:
    """Records calls and returns canned responses keyed by api+method."""

    def __init__(self, responses: dict[tuple[str, str], dict[str, Any]]) -> None:
        self._responses = responses
        self.calls: list[tuple[str, dict[str, str]]] = []

    def get_json(self, url: str, params: dict[str, str]) -> dict[str, Any]:
        self.calls.append((url, params))
        key = (params.get("api", ""), params.get("method", ""))
        if key not in self._responses:
            raise AssertionError(f"unexpected call: {key}")
        return self._responses[key]


def make_client(
    responses: dict[tuple[str, str], dict[str, Any]],
) -> tuple[DsmClient, FakeTransport]:
    creds = DsmCredentials(host="nas.example", account="user", password="secret")
    transport = FakeTransport(responses)
    return DsmClient(creds, transport=transport), transport


LOGIN_OK = {("SYNO.API.Auth", "login"): {"success": True, "data": {"sid": 7}}}
LOGIN_FAIL = {("SYNO.API.Auth", "login"): {"success": False, "error": {"code": 403}}}


def test_base_url_https_default():
    client, _ = make_client({})
    assert client.base_url == "https://nas.example"


def test_base_url_http_and_port():
    creds = DsmCredentials(
        host="nas.example", account="u", password="p", use_https=False, port=5000
    )
    client = DsmClient(creds, transport=FakeTransport({}))
    assert client.base_url == "http://nas.example:5000"


def test_login_stores_sid():
    client, transport = make_client(LOGIN_OK)
    client.login()
    url, params = transport.calls[0]
    assert url.endswith("/webapi/auth.cgi")
    assert params["method"] == "login"
    assert params["account"] == "user"


def test_login_failure_raises():
    client, _ = make_client(LOGIN_FAIL)
    with pytest.raises(DsmApiError, match="login failed"):
        client.login()


def test_login_logs_request_and_rejection_without_password(caplog):
    client, _ = make_client(LOGIN_FAIL)
    with (
        caplog.at_level("INFO", logger="spmanager.dsm.client"),
        pytest.raises(DsmApiError, match="login failed: 403"),
    ):
        client.login()
    text = caplog.text
    assert "DSM login request" in text
    assert "nas.example" in text
    # The password must never appear in logs.
    assert "secret" not in text
    assert "***" in text
    assert "DSM login rejected" in text
    assert "error=403" in text


def test_api_call_requires_login():
    client, _ = make_client({})
    with pytest.raises(DsmApiError, match="not logged in"):
        client.api_call("SYNO.Foo", "1", "list")


def test_api_call_sends_sid_and_returns_data():
    responses = dict(LOGIN_OK)
    responses[("SYNO.FotoStation.Browse", "list")] = {
        "success": True,
        "data": {"files": []},
    }
    client, transport = make_client(responses)
    client.login()
    data = client.api_call("SYNO.FotoStation.Browse", "1", "list", album_id="42")
    assert data == {"files": []}
    url, params = transport.calls[-1]
    assert url.endswith("/webapi/entry.cgi")
    assert params["_sid"] == "7"
    assert params["album_id"] == "42"


def test_api_call_error_raises():
    responses = dict(LOGIN_OK)
    responses[("SYNO.Foo", "list")] = {"success": False, "error": {"code": 119}}
    client, _ = make_client(responses)
    client.login()
    with pytest.raises(DsmApiError, match="error 119"):
        client.api_call("SYNO.Foo", "1", "list")


def test_logout_clears_sid():
    responses = dict(LOGIN_OK)
    responses[("SYNO.API.Auth", "logout")] = {"success": True}
    client, _ = make_client(responses)
    client.login()
    client.logout()
    with pytest.raises(DsmApiError, match="not logged in"):
        client.api_call("SYNO.Foo", "1", "list")


def test_logout_without_login_is_noop():
    client, transport = make_client({})
    client.logout()
    assert transport.calls == []


class ForbiddenTransport:
    """Mimics UrllibTransport rejecting a request with HTTP 403."""

    def get_json(self, url, params):  # noqa: ANN001, ANN202
        raise DsmApiError(f"request to {url} failed: HTTP Error 403")


def test_login_403_explains_two_factor_limitation():
    client = DsmClient(
        DsmCredentials(host="nas.example", account="u", password="p"),
        transport=ForbiddenTransport(),
    )
    with pytest.raises(DsmApiError, match="two-factor"):
        client.login()


def test_non_login_403_stays_generic():
    client, _ = make_client(LOGIN_OK)
    client._sid = "7"  # noqa: SLF001 — test wiring
    client.transport = ForbiddenTransport()  # noqa: SLF001 — test wiring
    with pytest.raises(DsmApiError, match="HTTP Error 403"):
        client.api_call("SYNO.Foo", "1", "list")
