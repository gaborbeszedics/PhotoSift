"""Tests for the minimal path router."""

from __future__ import annotations

from spmanager.api.http import Request, Response
from spmanager.api.router import Router


def handler(request: Request, params: dict[str, str]) -> Response:
    return Response.json({"ok": True, "params": params})


def test_resolve_exact_route():
    router = Router()
    router.add("GET", "/api/health", handler)
    resolved = router.resolve("GET", "/api/health")
    assert resolved is not None
    resolved_handler, params = resolved
    assert params == {}
    assert resolved_handler(request=Request.create("GET", "/api/health"), params={}) is not None


def test_resolve_with_path_param():
    router = Router()
    router.add("GET", "/api/items/{item_id}", handler)
    resolved = router.resolve("GET", "/api/items/abc-123")
    assert resolved is not None
    _, params = resolved
    assert params == {"item_id": "abc-123"}


def test_path_param_does_not_match_slash():
    router = Router()
    router.add("GET", "/api/items/{item_id}", handler)
    assert router.resolve("GET", "/api/items/a/b") is None


def test_path_param_is_url_decoded():
    router = Router()
    router.add("GET", "/api/items/{item_id}", handler)
    resolved = router.resolve("GET", "/api/items/%2Fvolume2%2Fphoto%2FFelt%C3%B6lt%C3%A9s%2Fa.jpg")
    assert resolved is not None
    _, params = resolved
    assert params == {"item_id": "/volume2/photo/Feltöltés/a.jpg"}


def test_method_mismatch_returns_none_but_path_exists():
    router = Router()
    router.add("GET", "/api/items", handler)
    assert router.resolve("POST", "/api/items") is None
    assert router.path_exists("/api/items") is True


def test_unknown_path_not_exists():
    router = Router()
    router.add("GET", "/api/items", handler)
    assert router.path_exists("/api/nope") is False


def test_case_insensitive_method_registration():
    router = Router()
    router.add("get", "/api/x", handler)
    assert router.resolve("GET", "/api/x") is not None
