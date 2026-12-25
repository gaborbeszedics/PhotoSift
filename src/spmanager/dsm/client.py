"""Minimal DSM HTTP API client.

Uses only the standard library (ADR-0009: no heavy native dependencies).
The transport is injectable so tests run against recorded fixtures without
touching a real NAS.

Note: the Synology Photos endpoints used by :mod:`spmanager.dsm.photos` are
not officially documented by Synology; they follow the widely used
``SYNO.FotoStation.*`` entry points. The client keeps endpoint knowledge out
of the transport layer so DSM changes only affect the mapping modules.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Protocol


class DsmApiError(RuntimeError):
    """Raised when a DSM API call fails or reports an error."""


@dataclass(frozen=True)
class DsmCredentials:
    """Connection settings for one NAS. Never hardcode these in the repo."""

    host: str
    account: str
    password: str
    use_https: bool = True
    port: int | None = None


class Transport(Protocol):
    """Performs one HTTP GET and returns the parsed JSON body."""

    def get_json(self, url: str, params: dict[str, str]) -> dict[str, Any]: ...


class UrllibTransport:
    """Default transport built on urllib (stdlib only)."""

    def get_json(self, url: str, params: dict[str, str]) -> dict[str, Any]:
        query = urllib.parse.urlencode(params)
        full_url = f"{url}?{query}"
        try:
            with urllib.request.urlopen(full_url, timeout=30) as response:  # noqa: S310
                body = response.read().decode("utf-8")
        except (urllib.error.URLError, OSError) as exc:
            raise DsmApiError(f"request to {url} failed: {exc}") from exc
        try:
            parsed: object = json.loads(body)
        except json.JSONDecodeError as exc:
            raise DsmApiError(f"non-JSON response from {url}") from exc
        if not isinstance(parsed, dict):
            raise DsmApiError(f"unexpected JSON shape from {url}")
        result: dict[str, Any] = parsed
        return result


@dataclass
class DsmClient:
    """Authenticated session against one DSM host."""

    credentials: DsmCredentials
    transport: Transport = field(default_factory=UrllibTransport)
    _sid: str | None = field(default=None, init=False, repr=False)

    @property
    def base_url(self) -> str:
        scheme = "https" if self.credentials.use_https else "http"
        host = self.credentials.host
        port_part = f":{self.credentials.port}" if self.credentials.port else ""
        return f"{scheme}://{host}{port_part}"

    def login(self) -> None:
        payload = self.transport.get_json(
            f"{self.base_url}/webapi/auth.cgi",
            {
                "api": "SYNO.API.Auth",
                "version": "3",
                "method": "login",
                "account": self.credentials.account,
                "passwd": self.credentials.password,
                "session": "spmanager",
                "format": "sid",
            },
        )
        data: dict[str, Any] = payload.get("data") or {}
        sid = data.get("sid")
        if not payload.get("success") or not sid:
            raise DsmApiError(f"login failed: {payload.get('error', {}).get('code', 'unknown')}")
        self._sid = str(sid)

    def logout(self) -> None:
        if self._sid is None:
            return
        try:
            self.transport.get_json(
                f"{self.base_url}/webapi/auth.cgi",
                {
                    "api": "SYNO.API.Auth",
                    "version": "3",
                    "method": "logout",
                    "session": "spmanager",
                    "_sid": self._sid,
                },
            )
        finally:
            self._sid = None

    def api_call(self, api: str, version: str, method: str, **extra_params: str) -> dict[str, Any]:
        """Call a ``webapi/entry.cgi`` endpoint with the active session."""
        if self._sid is None:
            raise DsmApiError("not logged in; call login() first")
        params = {"api": api, "version": version, "method": method, "_sid": self._sid}
        params.update(extra_params)
        payload = self.transport.get_json(f"{self.base_url}/webapi/entry.cgi", params)
        if not payload.get("success"):
            code = payload.get("error", {}).get("code", "unknown")
            raise DsmApiError(f"{api}.{method} failed: error {code}")
        data: dict[str, Any] = payload.get("data") or {}
        return data
