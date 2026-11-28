"""Calendar platform for e-Vaskeri (personal bookings & building schedule)."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .coordinator import EVaskeriConfigEntry, EVaskeriSecondaryCoordinator
from .entity import hub_device_info


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EVaskeriConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up e-Vaskeri calendar entities."""
    runtime = entry.runtime_data
    sec_coord = runtime.secondary_coordinator
    location_title = runtime.location_title

    async_add_entities(
        [
            EVaskeriMyBookingsCalendar(sec_coord, entry.entry_id, location_title),
            EVaskeriBuildingCalendar(sec_coord, entry.entry_id, location_title),
        ]
    )


class EVaskeriMyBookingsCalendar(
    CoordinatorEntity[EVaskeriSecondaryCoordinator], CalendarEntity
):
    """Calendar exposing the user's personal upcoming laundry bookings."""

    _attr_has_entity_name = True
    _attr_name = "My bookings"
    _attr_icon = "mdi:calendar-account"

    def __init__(
        self,
        coordinator: EVaskeriSecondaryCoordinator,
        entry_id: str,
        location_title: str,
    ) -> None:
        super().__init__(coordinator)
        self._location_title = location_title
        self._attr_unique_id = f"{entry_id}_my_bookings_calendar"
        self._attr_device_info = hub_device_info(entry_id, location_title)

    def _to_events(self) -> list[CalendarEvent]:
        if not self.coordinator.data:
            return []
        return [
            CalendarEvent(
                start=booking.start,
                end=booking.end,
                summary=booking.machine,
                description=" • ".join(booking.infos) if booking.infos else None,
                location=self._location_title or None,
            )
            for booking in self.coordinator.data.bookings.bookings
        ]

    @property
    def event(self) -> CalendarEvent | None:
        now = dt_util.now()
        for ev in self._to_events():
            if ev.end > now:
                return ev
        return None

    async def async_get_events(
        self,
        hass: HomeAssistant,
        start_date: datetime,
        end_date: datetime,
    ) -> list[CalendarEvent]:
        return [
            ev
            for ev in self._to_events()
            if ev.end > start_date and ev.start < end_date
        ]


class EVaskeriBuildingCalendar(
    CoordinatorEntity[EVaskeriSecondaryCoordinator], CalendarEntity
):
    """Calendar exposing booked/occupied slots in the building booking schedule."""

    _attr_has_entity_name = True
    _attr_name = "Building booking calendar"
    _attr_icon = "mdi:calendar-month"

    def __init__(
        self,
        coordinator: EVaskeriSecondaryCoordinator,
        entry_id: str,
        location_title: str,
    ) -> None:
        super().__init__(coordinator)
        self._location_title = location_title
        self._attr_unique_id = f"{entry_id}_building_booking_calendar"
        self._attr_device_info = hub_device_info(entry_id, location_title)

    def _to_events(self) -> list[CalendarEvent]:
        if not self.coordinator.data:
            return []
        cal = self.coordinator.data.calendar
        units_desc = ", ".join(cal.units) if cal.units else None
        events: list[CalendarEvent] = []
        for slot in cal.slots:
            if slot.is_past or (not slot.is_fully_booked and slot.occupancy_pct <= 0):
                continue
            if slot.is_fully_booked:
                summary = "Laundry booked (100%)"
            else:
                summary = f"Laundry partially booked ({slot.occupancy_pct}%)"
            events.append(
                CalendarEvent(
                    start=slot.start,
                    end=slot.end,
                    summary=summary,
                    description=f"Bookable machines: {units_desc}" if units_desc else None,
                    location=self._location_title or None,
                )
            )
        return events

    @property
    def event(self) -> CalendarEvent | None:
        now = dt_util.now()
        for ev in self._to_events():
            if ev.end > now:
                return ev
        return None

    async def async_get_events(
        self,
        hass: HomeAssistant,
        start_date: datetime,
        end_date: datetime,
    ) -> list[CalendarEvent]:
        return [
            ev
            for ev in self._to_events()
            if ev.end > start_date and ev.start < end_date
        ]
