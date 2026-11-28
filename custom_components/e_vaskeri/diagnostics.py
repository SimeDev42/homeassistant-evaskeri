"""Diagnostics support for e-Vaskeri with strict secret redaction."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import HomeAssistant

from .coordinator import EVaskeriConfigEntry

TO_REDACT = {
    CONF_EMAIL,
    CONF_PASSWORD,
    "Session",
    "session",
    "token",
    "Token",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: EVaskeriConfigEntry
) -> dict[str, Any]:
    """Return redacted diagnostics for a config entry."""
    runtime = entry.runtime_data
    return async_redact_data(
        {
            "entry": {
                "title": entry.title,
                "data": dict(entry.data),
                "options": dict(entry.options),
            },
            "live": asdict(runtime.live_coordinator.data)
            if runtime.live_coordinator.data
            else None,
            "secondary": asdict(runtime.secondary_coordinator.data)
            if runtime.secondary_coordinator.data
            else None,
        },
        TO_REDACT,
    )
