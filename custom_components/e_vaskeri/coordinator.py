"""DataUpdateCoordinators for the e-Vaskeri integration."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import EVaskeriAuthError, EVaskeriClient, EVaskeriError
from .const import DOMAIN
from .models import (
    BookingsData,
    CalendarData,
    LiveData,
    MessagesData,
    SecondaryData,
    StatementData,
)

_LOGGER = logging.getLogger(__name__)


@dataclass
class EVaskeriRuntimeData:
    """Runtime data stored on the ConfigEntry."""

    client: EVaskeriClient
    live_coordinator: EVaskeriLiveCoordinator
    secondary_coordinator: EVaskeriSecondaryCoordinator
    location_title: str


type EVaskeriConfigEntry = ConfigEntry[EVaskeriRuntimeData]


class EVaskeriLiveCoordinator(DataUpdateCoordinator[LiveData]):
    """Coordinator polling Location/Live5 for live washing machine status."""

    config_entry: EVaskeriConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: EVaskeriConfigEntry,
        client: EVaskeriClient,
        scan_interval_seconds: int,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=f"{DOMAIN}_live",
            update_interval=timedelta(seconds=scan_interval_seconds),
        )
        self.client = client

    async def _async_update_data(self) -> LiveData:
        try:
            return await self.client.async_get_live(now=dt_util.now())
        except EVaskeriAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except EVaskeriError as err:
            raise UpdateFailed(f"Error fetching live machine status: {err}") from err


class EVaskeriSecondaryCoordinator(DataUpdateCoordinator[SecondaryData]):
    """Coordinator polling bookings, calendar, statement, and building messages."""

    config_entry: EVaskeriConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: EVaskeriConfigEntry,
        client: EVaskeriClient,
        scan_interval_seconds: int,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=f"{DOMAIN}_secondary",
            update_interval=timedelta(seconds=scan_interval_seconds),
        )
        self.client = client

    async def _async_update_data(self) -> SecondaryData:
        now = dt_util.now()
        previous = self.data
        errors: list[str] = []

        bookings = previous.bookings if previous else BookingsData()
        calendar = previous.calendar if previous else CalendarData()
        statement = previous.statement if previous else StatementData()
        messages = previous.messages if previous else MessagesData()

        try:
            bookings = await self.client.async_get_bookings(now=now)
        except EVaskeriAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except EVaskeriError as err:
            _LOGGER.warning("Failed updating bookings: %s", err)
            errors.append(f"bookings: {err}")

        try:
            calendar = await self.client.async_get_calendar(now=now)
        except EVaskeriAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except EVaskeriError as err:
            _LOGGER.warning("Failed updating calendar: %s", err)
            errors.append(f"calendar: {err}")

        try:
            statement = await self.client.async_get_statement()
        except EVaskeriAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except EVaskeriError as err:
            _LOGGER.warning("Failed updating statement: %s", err)
            errors.append(f"statement: {err}")

        try:
            messages = await self.client.async_get_messages()
        except EVaskeriAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except EVaskeriError as err:
            _LOGGER.warning("Failed updating messages: %s", err)
            errors.append(f"messages: {err}")

        # Only fail the entire refresh if every endpoint failed
        if len(errors) == 4:
            raise UpdateFailed("; ".join(errors))

        return SecondaryData(
            bookings=bookings,
            calendar=calendar,
            statement=statement,
            messages=messages,
        )
