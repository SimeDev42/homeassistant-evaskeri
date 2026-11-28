"""The e-Vaskeri (Nortec) integration."""

from __future__ import annotations

from homeassistant.const import CONF_EMAIL, CONF_PASSWORD, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import EVaskeriClient
from .const import (
    CONF_LIVE_SCAN_INTERVAL,
    CONF_SLOW_SCAN_INTERVAL,
    DEFAULT_LIVE_SCAN_INTERVAL,
    DEFAULT_SLOW_SCAN_INTERVAL,
)
from .coordinator import (
    EVaskeriConfigEntry,
    EVaskeriLiveCoordinator,
    EVaskeriRuntimeData,
    EVaskeriSecondaryCoordinator,
)

PLATFORMS: list[Platform] = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.CALENDAR,
]


async def async_setup_entry(hass: HomeAssistant, entry: EVaskeriConfigEntry) -> bool:
    """Set up e-Vaskeri from a config entry."""
    session = async_get_clientsession(hass)
    client = EVaskeriClient(
        session=session,
        email=entry.data[CONF_EMAIL],
        password=entry.data[CONF_PASSWORD],
    )

    live_interval = int(
        entry.options.get(CONF_LIVE_SCAN_INTERVAL, DEFAULT_LIVE_SCAN_INTERVAL)
    )
    slow_interval = int(
        entry.options.get(CONF_SLOW_SCAN_INTERVAL, DEFAULT_SLOW_SCAN_INTERVAL)
    )

    live_coordinator = EVaskeriLiveCoordinator(
        hass, entry, client, live_interval
    )
    secondary_coordinator = EVaskeriSecondaryCoordinator(
        hass, entry, client, slow_interval
    )

    await live_coordinator.async_config_entry_first_refresh()
    await secondary_coordinator.async_config_entry_first_refresh()

    location_title = (
        live_coordinator.data.location_title
        or secondary_coordinator.data.calendar.location_title
        or entry.title
        or "e-Vaskeri"
    )

    entry.runtime_data = EVaskeriRuntimeData(
        client=client,
        live_coordinator=live_coordinator,
        secondary_coordinator=secondary_coordinator,
        location_title=location_title,
    )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def _async_update_listener(
    hass: HomeAssistant, entry: EVaskeriConfigEntry
) -> None:
    """Reload integration when options are updated."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: EVaskeriConfigEntry) -> bool:
    """Unload an e-Vaskeri config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
