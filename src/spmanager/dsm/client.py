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
import logging
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Protocol

logger = logging.getLogger(__name__)

#: Hint shown when DSM rejects the login with HTTP 403 — almost always a
#: two-factor-authentication-protected account, which the webapi cannot use.
_TWO_FA_HINT = (
    "HTTP 403: the DSM web API does not support two-factor authentication. "
    "Create a dedicated local account without 2FA (Control Panel > User & "
    "Group), grant it access to the Photos shared folder, and use it here."
)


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
        except urllib.error.HTTPError as exc:
            raise DsmApiError(f"request to {url} failed: HTTP Error {exc.code}") from exc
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
        params = {
            "api": "SYNO.API.Auth",
            "version": "3",
            "method": "login",
            "account": self.credentials.account,
            "passwd": self.credentials.password,
            "session": "spmanager",
            "format": "sid",
        }
        # Debug aid for NAS-side troubleshooting: log the exact request shape
        # with the password masked so rejections can be compared against a
        # known-good curl call. INFO level so it shows in the service log.
        masked = dict(params)
        masked["passwd"] = "***"
        logger.info("DSM login request: %s params=%s", f"{self.base_url}/webapi/auth.cgi", masked)
        try:
            payload = self.transport.get_json(f"{self.base_url}/webapi/auth.cgi", params)
        except DsmApiError as exc:
            if "HTTP Error 403" in str(exc):
                raise DsmApiError(f"login failed: {_TWO_FA_HINT}") from exc
            raise
        data: dict[str, Any] = payload.get("data") or {}
        sid = data.get("sid")
        if not payload.get("success") or not sid:
            error_code = payload.get("error", {}).get("code", "unknown")
            logger.warning(
                "DSM login rejected: account=%s host=%s port=%s https=%s error=%s",
                self.credentials.account,
                self.credentials.host,
                self.credentials.port,
                self.credentials.use_https,
                error_code,
            )
            raise DsmApiError(f"login failed: {error_code}")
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
