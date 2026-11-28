"""Async API client for Nortec e-Vaskeri (DatPro2 backend)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
import logging
import re
import time
from typing import Any
from urllib.parse import urlencode

import aiohttp

from .const import (
    AUTH_ERROR_CODES,
    DEFAULT_APP,
    DEFAULT_BASE_URL,
    DEFAULT_DOMAIN_URL,
    DEFAULT_LANGUAGE,
    RETURN_OK,
    RETURN_OK_GO_HOME,
    RETURN_OK_NO_DATA,
    SESSION_ERROR_CODES,
)
from .models import BookingsData, CalendarData, LiveData, MessagesData, StatementData
from .parsers import (
    parse_bookings,
    parse_calendar,
    parse_live,
    parse_messages,
    parse_statement,
)

_LOGGER = logging.getLogger(__name__)

_SECRET_PARAM_RE = re.compile(
    r"([?&](?:session|password)=)[^&\s]+", re.IGNORECASE
)


def _redact_url(url: str) -> str:
    """Redact sensitive query parameters before logging."""
    return _SECRET_PARAM_RE.sub(r"\1[REDACTED]", url)


class EVaskeriError(Exception):
    """Base exception for e-Vaskeri API errors."""


class EVaskeriConnectionError(EVaskeriError):
    """Raised when the API cannot be reached or returns an invalid HTTP response."""


class EVaskeriAuthError(EVaskeriError):
    """Raised when credentials are rejected or authentication fails."""


class EVaskeriClient:
    """Async client handling credential login, rolling sessions, and read endpoints."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        email: str,
        password: str,
        *,
        base_url: str = DEFAULT_BASE_URL,
        app: str = DEFAULT_APP,
        domain_url: str = DEFAULT_DOMAIN_URL,
        language: str = DEFAULT_LANGUAGE,
    ) -> None:
        self._http = session
        self._email = email
        self._password = password
        self._base_url = base_url.rstrip("/")
        self._app = app
        self._domain_url = domain_url
        self._language = language
        self._api_session: str = ""
        # Serialize all requests so rolling Session tokens never hit 250 SessionReUseError
        self._lock = asyncio.Lock()

    @property
    def has_session(self) -> bool:
        """Return True if an active API session token is cached in memory."""
        return bool(self._api_session)

    async def _raw_get(
        self,
        endpoint: str,
        params: dict[str, str],
    ) -> dict[str, Any]:
        """Perform a single GET request and parse JSON safely."""
        query_items = {
            "App": self._app,
            **params,
            "tick": str(int(time.time() * 1000)),
            "native": "false",
        }
        # DatPro2 expects trailing `&.json` as a bare query flag
        url = f"{self._base_url}/{endpoint.strip('/')}/"
        full_url = f"{url}?{urlencode(query_items)}&.json"

        try:
            async with self._http.get(
                full_url,
                headers={"Accept": "application/json"},
                timeout=aiohttp.ClientTimeout(total=20),
            ) as resp:
                if resp.status >= 400:
                    raise EVaskeriConnectionError(
                        f"HTTP {resp.status} for {endpoint}"
                    )
                text = await resp.text()
        except EVaskeriError:
            raise
        except (aiohttp.ClientError, TimeoutError) as err:
            raise EVaskeriConnectionError(
                f"Request failed for {_redact_url(endpoint)}: {err}"
            ) from err

        if not text.strip():
            return {"Return": RETURN_OK_NO_DATA}

        try:
            data = await asyncio.to_thread(self._loads_json, text)
        except ValueError as err:
            raise EVaskeriConnectionError(
                f"Invalid JSON from {endpoint}"
            ) from err

        if not isinstance(data, dict):
            raise EVaskeriConnectionError(f"Unexpected JSON type from {endpoint}")

        # Always capture refreshed rolling session token if returned
        returned_session = data.get("Session")
        if isinstance(returned_session, str) and returned_session:
            self._api_session = returned_session

        return data

    @staticmethod
    def _loads_json(text: str) -> Any:
        return json.loads(text)

    async def _login_locked(self) -> dict[str, Any]:
        """Authenticate with email & password via User/Login4 (caller must hold lock)."""
        # Bootstrap an initial anonymous session if we do not have one yet
        if not self._api_session:
            try:
                await self._raw_get("System/App3", {})
            except EVaskeriConnectionError:
                # Login4 can still work with an empty initial session on some deployments
                _LOGGER.debug("Optional System/App3 bootstrap skipped")

        data = await self._raw_get(
            "User/Login4",
            {
                "session": self._api_session,
                "username": self._email,
                "password": self._password,
                "language": self._language,
                "guid": "",
                "domain": self._domain_url,
            },
        )
        ret = data.get("Return")
        if ret in AUTH_ERROR_CODES:
            self._api_session = ""
            raise EVaskeriAuthError(f"Invalid credentials (Return={ret})")
        if ret != RETURN_OK or not self._api_session:
            self._api_session = ""
            raise EVaskeriAuthError(
                f"Authentication failed (Return={ret})"
            )
        return data

    async def async_login(self) -> dict[str, Any]:
        """Explicitly log in and verify credentials."""
        async with self._lock:
            self._api_session = ""
            return await self._login_locked()

    async def _request_authenticated(
        self,
        endpoint: str,
        params: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Call an authenticated endpoint, auto-logging in and retrying once on session expiry."""
        extra = params or {}
        async with self._lock:
            if not self._api_session:
                await self._login_locked()

            data = await self._raw_get(
                endpoint,
                {"session": self._api_session, **extra},
            )
            ret = data.get("Return")

            if ret in SESSION_ERROR_CODES or ret == 219:
                _LOGGER.debug(
                    "Session rejected (Return=%s) on %s; re-authenticating",
                    ret,
                    endpoint,
                )
                self._api_session = ""
                await self._login_locked()
                data = await self._raw_get(
                    endpoint,
                    {"session": self._api_session, **extra},
                )
                ret = data.get("Return")

            if ret in AUTH_ERROR_CODES:
                self._api_session = ""
                raise EVaskeriAuthError(
                    f"Authentication error on {endpoint} (Return={ret})"
                )

            if ret not in (RETURN_OK, RETURN_OK_NO_DATA, RETURN_OK_GO_HOME, None):
                raise EVaskeriError(
                    f"Unexpected Return={ret} on {endpoint}"
                )

            return data

    async def async_get_home(self) -> dict[str, Any]:
        """Fetch User/Home3 (used to validate setup & discover location title)."""
        return await self._request_authenticated("User/Home3")

    async def async_get_live(self, now: datetime | None = None) -> LiveData:
        """Fetch and parse Location/Live5."""
        data = await self._request_authenticated("Location/Live5")
        return parse_live(data, now or datetime.now(timezone.utc))

    async def async_get_bookings(self, now: datetime | None = None) -> BookingsData:
        """Fetch and parse User/Bookings5."""
        data = await self._request_authenticated("User/Bookings5")
        return parse_bookings(data, now or datetime.now(timezone.utc))

    async def async_get_calendar(self, now: datetime | None = None) -> CalendarData:
        """Fetch and parse Location/Calendar5."""
        data = await self._request_authenticated("Location/Calendar5")
        return parse_calendar(data, now or datetime.now(timezone.utc))

    async def async_get_statement(self) -> StatementData:
        """Fetch and parse User/Statement5."""
        data = await self._request_authenticated("User/Statement5")
        return parse_statement(data)

    async def async_get_messages(self) -> MessagesData:
        """Fetch and parse User/Messages1."""
        data = await self._request_authenticated("User/Messages1")
        return parse_messages(data)
