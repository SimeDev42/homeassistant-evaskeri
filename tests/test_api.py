"""Async tests for EVaskeriClient login, rolling session updates, and auto-reauth."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys
import types
import unittest

PKG_ROOT = Path(__file__).resolve().parent.parent / "custom_components" / "e_vaskeri"


def _ensure_aiohttp_stub():
    """Provide a lightweight aiohttp stub when running tests outside HA's venv."""
    if "aiohttp" in sys.modules:
        return
    stub = types.ModuleType("aiohttp")

    class ClientError(Exception):
        pass

    class ClientTimeout:
        def __init__(self, total: float | None = None) -> None:
            self.total = total

    class ClientSession:
        pass

    stub.ClientError = ClientError
    stub.ClientTimeout = ClientTimeout
    stub.ClientSession = ClientSession
    sys.modules["aiohttp"] = stub


def _load_api_module():
    _ensure_aiohttp_stub()
    pkg_name = "custom_components.e_vaskeri"
    if "custom_components" not in sys.modules:
        cc = types.ModuleType("custom_components")
        cc.__path__ = [str(PKG_ROOT.parent)]
        sys.modules["custom_components"] = cc
    if pkg_name not in sys.modules:
        pkg = types.ModuleType(pkg_name)
        pkg.__path__ = [str(PKG_ROOT)]
        sys.modules[pkg_name] = pkg

    loaded = {}
    for mod in ("const", "models", "parsers", "api"):
        full_name = f"{pkg_name}.{mod}"
        if full_name in sys.modules:
            loaded[mod] = sys.modules[full_name]
            continue
        spec = importlib.util.spec_from_file_location(full_name, PKG_ROOT / f"{mod}.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[full_name] = module
        spec.loader.exec_module(module)
        loaded[mod] = module
    return loaded["api"]


api_mod = _load_api_module()


class _FakeResponse:
    def __init__(self, status: int, payload: dict) -> None:
        self.status = status
        self._payload = payload

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def text(self) -> str:
        return json.dumps(self._payload)


class _FakeSession:
    def __init__(self, responses: list[tuple[int, dict]]) -> None:
        self._responses = list(responses)
        self.urls: list[str] = []

    def get(self, url: str, headers=None, timeout=None):
        self.urls.append(url)
        status, payload = self._responses.pop(0)
        return _FakeResponse(status, payload)


class TestEVaskeriClient(unittest.IsolatedAsyncioTestCase):
    async def test_login_and_rolling_session(self) -> None:
        fake_http = _FakeSession(
            [
                # System/App3 bootstrap
                (200, {"Return": 100, "Session": "anon_tok"}),
                # User/Login4
                (200, {"Return": 100, "Session": "auth_tok_1"}),
                # Location/Live5
                (
                    200,
                    {
                        "Return": 100,
                        "Session": "auth_tok_2",
                        "Sections": [
                            {
                                "Title": "My Laundry",
                                "Rows": [
                                    {
                                        "Units": [
                                            {
                                                "Text": "Vaskemaskine 1",
                                                "Status": "Fri",
                                            }
                                        ]
                                    }
                                ],
                            }
                        ],
                    },
                ),
                # User/Statement5 -> must use rotated auth_tok_2
                (
                    200,
                    {
                        "Return": 100,
                        "Session": "auth_tok_3",
                        "Currency": "DKK",
                        "Receipts": [{"Saldo": 5000, "Currency": "DKK", "Lines": []}],
                    },
                ),
            ]
        )

        client = api_mod.EVaskeriClient(fake_http, "user@example.com", "secret123")
        live = await client.async_get_live()
        self.assertEqual(live.location_title, "My Laundry")
        self.assertEqual(live.available_machines, 1)
        self.assertIn("session=anon_tok", fake_http.urls[1])
        self.assertIn("session=auth_tok_1", fake_http.urls[2])

        st = await client.async_get_statement()
        self.assertEqual(st.balance, 50.0)
        self.assertIn("session=auth_tok_2", fake_http.urls[3])

    async def test_auto_relogin_on_session_expired(self) -> None:
        fake_http = _FakeSession(
            [
                # Initial bootstrap + login
                (200, {"Return": 100, "Session": "anon_1"}),
                (200, {"Return": 100, "Session": "sess_1"}),
                # First Live5 call returns 207 SessionExpired
                (200, {"Return": 207}),
                # Re-bootstrap + re-login
                (200, {"Return": 100, "Session": "anon_2"}),
                (200, {"Return": 100, "Session": "sess_2"}),
                # Retry Live5 succeeds
                (
                    200,
                    {
                        "Return": 100,
                        "Session": "sess_3",
                        "Sections": [{"Title": "Room", "Rows": []}],
                    },
                ),
            ]
        )

        client = api_mod.EVaskeriClient(fake_http, "alice@example.com", "pw")
        live = await client.async_get_live()
        self.assertEqual(live.location_title, "Room")
        self.assertIn("session=sess_2", fake_http.urls[5])

    async def test_invalid_credentials_raises_auth_error(self) -> None:
        fake_http = _FakeSession(
            [
                (200, {"Return": 100, "Session": "anon_1"}),
                (200, {"Return": 244}),  # PasswordWrong
            ]
        )
        client = api_mod.EVaskeriClient(fake_http, "alice@example.com", "wrong")
        with self.assertRaises(api_mod.EVaskeriAuthError):
            await client.async_login()

    def test_redact_url_hides_secrets(self) -> None:
        redacted = api_mod._redact_url(
            "https://back-nortec.datpro2.dk/User/Login4/?App=TUK&session=TOPSECRET&password=MYPASS&.json"
        )
        self.assertNotIn("TOPSECRET", redacted)
        self.assertNotIn("MYPASS", redacted)
        self.assertIn("session=[REDACTED]", redacted)
        self.assertIn("password=[REDACTED]", redacted)


if __name__ == "__main__":
    unittest.main()
