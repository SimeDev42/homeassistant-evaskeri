"""Sensor platform for e-Vaskeri (Nortec)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .coordinator import (
    EVaskeriConfigEntry,
    EVaskeriLiveCoordinator,
    EVaskeriSecondaryCoordinator,
)
from .entity import hub_device_info, machine_device_info
from .models import MachineStatus


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EVaskeriConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up e-Vaskeri sensor entities."""
    runtime = entry.runtime_data
    live_coord = runtime.live_coordinator
    sec_coord = runtime.secondary_coordinator
    location_title = runtime.location_title

    entities: list[SensorEntity] = []

    # Per-machine sensors (from Location/Live5)
    for machine in live_coord.data.machines:
        entities.extend(
            [
                EVaskeriMachineStatusSensor(live_coord, entry.entry_id, machine),
                EVaskeriMachineRemainingSensor(live_coord, entry.entry_id, machine),
                EVaskeriMachineFinishSensor(live_coord, entry.entry_id, machine),
            ]
        )

    # Laundry room summary sensors (from Location/Live5)
    entities.extend(
        [
            EVaskeriRoomCountSensor(
                live_coord,
                entry.entry_id,
                location_title,
                metric="available_machines",
                name="Available machines",
                icon="mdi:washing-machine",
            ),
            EVaskeriRoomCountSensor(
                live_coord,
                entry.entry_id,
                location_title,
                metric="available_washers",
                name="Available washers",
                icon="mdi:washing-machine",
            ),
            EVaskeriRoomCountSensor(
                live_coord,
                entry.entry_id,
                location_title,
                metric="available_dryers",
                name="Available dryers",
                icon="mdi:tumble-dryer",
            ),
        ]
    )

    # Secondary sensors (bookings, calendar, statement, messages)
    entities.extend(
        [
            EVaskeriNextBookingSensor(sec_coord, entry.entry_id, location_title),
            EVaskeriActiveBookingsSensor(sec_coord, entry.entry_id, location_title),
            EVaskeriNextFreeSlotSensor(sec_coord, entry.entry_id, location_title),
            EVaskeriAccountBalanceSensor(sec_coord, entry.entry_id, location_title),
            EVaskeriLastWashSensor(sec_coord, entry.entry_id, location_title),
            EVaskeriLatestMessageSensor(sec_coord, entry.entry_id, location_title),
        ]
    )

    async_add_entities(entities)


class _MachineSensorBase(CoordinatorEntity[EVaskeriLiveCoordinator], SensorEntity):
    """Base class for per-machine sensors."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: EVaskeriLiveCoordinator,
        entry_id: str,
        machine: MachineStatus,
    ) -> None:
        super().__init__(coordinator)
        self._entry_id = entry_id
        self._machine_key = machine.key
        self._attr_device_info = machine_device_info(entry_id, machine)

    @property
    def _machine(self) -> MachineStatus | None:
        if not self.coordinator.data:
            return None
        for machine in self.coordinator.data.machines:
            if machine.key == self._machine_key:
                return machine
        return None

    @property
    def available(self) -> bool:
        return super().available and self._machine is not None


class EVaskeriMachineStatusSensor(_MachineSensorBase):
    """Current status string of a laundry machine (e.g. Fri, Optaget)."""

    _attr_name = "Status"

    def __init__(
        self,
        coordinator: EVaskeriLiveCoordinator,
        entry_id: str,
        machine: MachineStatus,
    ) -> None:
        super().__init__(coordinator, entry_id, machine)
        self._attr_unique_id = f"{entry_id}_{machine.key}_status"
        self._attr_icon = (
            "mdi:tumble-dryer"
            if machine.machine_type == "dryer"
            else "mdi:washing-machine"
        )

    @property
    def native_value(self) -> str | None:
        machine = self._machine
        return machine.status if machine else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        machine = self._machine
        if not machine:
            return {}
        return {
            "machine_type": machine.machine_type,
            "is_running": machine.is_running,
            "is_available": machine.is_available,
            "process": machine.process,
            "remaining_minutes": machine.remaining_minutes,
        }


class EVaskeriMachineRemainingSensor(_MachineSensorBase):
    """Remaining cycle time in minutes."""

    _attr_name = "Remaining time"
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:timer-sand"

    def __init__(
        self,
        coordinator: EVaskeriLiveCoordinator,
        entry_id: str,
        machine: MachineStatus,
    ) -> None:
        super().__init__(coordinator, entry_id, machine)
        self._attr_unique_id = f"{entry_id}_{machine.key}_remaining_time"

    @property
    def native_value(self) -> int | None:
        machine = self._machine
        return machine.remaining_minutes if machine else None


class EVaskeriMachineFinishSensor(_MachineSensorBase):
    """Estimated cycle completion timestamp."""

    _attr_name = "Estimated finish"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:clock-check-outline"

    def __init__(
        self,
        coordinator: EVaskeriLiveCoordinator,
        entry_id: str,
        machine: MachineStatus,
    ) -> None:
        super().__init__(coordinator, entry_id, machine)
        self._attr_unique_id = f"{entry_id}_{machine.key}_estimated_finish"

    @property
    def native_value(self) -> datetime | None:
        machine = self._machine
        return machine.estimated_finish if machine else None


class EVaskeriRoomCountSensor(CoordinatorEntity[EVaskeriLiveCoordinator], SensorEntity):
    """Summary count sensor for available machines in the laundry room."""

    _attr_has_entity_name = True
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(
        self,
        coordinator: EVaskeriLiveCoordinator,
        entry_id: str,
        location_title: str,
        *,
        metric: str,
        name: str,
        icon: str,
    ) -> None:
        super().__init__(coordinator)
        self._metric = metric
        self._attr_name = name
        self._attr_icon = icon
        self._attr_unique_id = f"{entry_id}_room_{metric}"
        self._attr_device_info = hub_device_info(entry_id, location_title)

    @property
    def native_value(self) -> int | None:
        data = self.coordinator.data
        if not data:
            return None
        return int(getattr(data, self._metric))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.coordinator.data
        if not data or self._metric != "available_machines":
            return {}
        return {
            "total_machines": data.total_machines,
            "running_machines": data.running_machines,
            "available_washers": data.available_washers,
            "available_dryers": data.available_dryers,
            "machines": {m.name: m.status for m in data.machines},
            "notes": data.notes,
        }


class _HubSecondarySensorBase(
    CoordinatorEntity[EVaskeriSecondaryCoordinator], SensorEntity
):
    """Base class for laundry room sensors backed by the secondary coordinator."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: EVaskeriSecondaryCoordinator,
        entry_id: str,
        location_title: str,
    ) -> None:
        super().__init__(coordinator)
        self._attr_device_info = hub_device_info(entry_id, location_title)


class EVaskeriNextBookingSensor(_HubSecondarySensorBase):
    """Timestamp of the user's next upcoming (or active) laundry booking."""

    _attr_name = "Next booking"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:calendar-clock"

    def __init__(
        self,
        coordinator: EVaskeriSecondaryCoordinator,
        entry_id: str,
        location_title: str,
    ) -> None:
        super().__init__(coordinator, entry_id, location_title)
        self._attr_unique_id = f"{entry_id}_next_booking"

    def _upcoming(self) -> list[Any]:
        data = self.coordinator.data
        if not data:
            return []
        now = dt_util.now()
        return [b for b in data.bookings.bookings if b.end > now]

    @property
    def native_value(self) -> datetime | None:
        upcoming = self._upcoming()
        return upcoming[0].start if upcoming else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        upcoming = self._upcoming()
        if not upcoming:
            return {"active_bookings_count": 0, "upcoming_bookings": []}
        first = upcoming[0]
        return {
            "machine": first.machine,
            "end": first.end.isoformat(),
            "day_name": first.day_name,
            "active_bookings_count": len(upcoming),
            "upcoming_bookings": [
                {
                    "machine": b.machine,
                    "start": b.start.isoformat(),
                    "end": b.end.isoformat(),
                }
                for b in upcoming
            ],
        }


class EVaskeriActiveBookingsSensor(_HubSecondarySensorBase):
    """Number of active/upcoming personal bookings."""

    _attr_name = "Active bookings"
    _attr_icon = "mdi:calendar-check"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(
        self,
        coordinator: EVaskeriSecondaryCoordinator,
        entry_id: str,
        location_title: str,
    ) -> None:
        super().__init__(coordinator, entry_id, location_title)
        self._attr_unique_id = f"{entry_id}_active_bookings"

    @property
    def native_value(self) -> int | None:
        data = self.coordinator.data
        if not data:
            return None
        now = dt_util.now()
        return sum(1 for b in data.bookings.bookings if b.end > now)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.coordinator.data
        if not data:
            return {}
        bk = data.bookings
        return {
            "booking_enabled": bk.booking_enabled,
            "window_start": bk.window_start.isoformat() if bk.window_start else None,
            "window_end": bk.window_end.isoformat() if bk.window_end else None,
            "remaining_bookings_quota": data.calendar.remaining_bookings,
        }


class EVaskeriNextFreeSlotSensor(_HubSecondarySensorBase):
    """Timestamp of the next available booking slot in the building calendar."""

    _attr_name = "Next free slot"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:calendar-star"

    def __init__(
        self,
        coordinator: EVaskeriSecondaryCoordinator,
        entry_id: str,
        location_title: str,
    ) -> None:
        super().__init__(coordinator, entry_id, location_title)
        self._attr_unique_id = f"{entry_id}_next_free_slot"

    def _free_slots(self) -> list[Any]:
        data = self.coordinator.data
        if not data:
            return []
        now = dt_util.now()
        return [
            s
            for s in data.calendar.slots
            if s.is_available and s.end > now
        ]

    @property
    def native_value(self) -> datetime | None:
        slots = self._free_slots()
        return slots[0].start if slots else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.coordinator.data
        if not data:
            return {}
        free = self._free_slots()
        attrs: dict[str, Any] = {
            "remaining_bookings_quota": data.calendar.remaining_bookings,
            "calendar_disabled": data.calendar.disabled,
            "bookable_units": data.calendar.units,
            "free_slots_count": len(free),
        }
        if free:
            first = free[0]
            attrs.update(
                {
                    "end": first.end.isoformat(),
                    "duration_minutes": first.duration_minutes,
                    "occupancy_pct": first.occupancy_pct,
                    "upcoming_free_slots": [
                        {
                            "start": s.start.isoformat(),
                            "end": s.end.isoformat(),
                            "occupancy_pct": s.occupancy_pct,
                        }
                        for s in free[:10]
                    ],
                }
            )
        return attrs


class EVaskeriAccountBalanceSensor(_HubSecondarySensorBase):
    """User's e-Vaskeri laundry account balance."""

    _attr_name = "Account balance"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_icon = "mdi:wallet-outline"

    def __init__(
        self,
        coordinator: EVaskeriSecondaryCoordinator,
        entry_id: str,
        location_title: str,
    ) -> None:
        super().__init__(coordinator, entry_id, location_title)
        self._attr_unique_id = f"{entry_id}_account_balance"

    @property
    def native_unit_of_measurement(self) -> str | None:
        data = self.coordinator.data
        return data.statement.currency if data else "DKK"

    @property
    def native_value(self) -> float | None:
        data = self.coordinator.data
        return data.statement.balance if data else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.coordinator.data
        if not data:
            return {}
        st = data.statement
        return {
            "last_period_total": st.last_period_total,
            "receipts_count": st.receipts_count,
            "currency": st.currency,
            "recent_washes": [
                {
                    "receipt": w.receipt_title,
                    "time": w.time_str,
                    "unit": w.unit,
                    "description": w.description,
                    "amount": w.amount,
                    "returned": w.returned,
                }
                for w in st.recent_washes[:10]
            ],
        }


class EVaskeriLastWashSensor(_HubSecondarySensorBase):
    """Summary of the most recent recorded wash on the user's statement."""

    _attr_name = "Last wash"
    _attr_icon = "mdi:history"

    def __init__(
        self,
        coordinator: EVaskeriSecondaryCoordinator,
        entry_id: str,
        location_title: str,
    ) -> None:
        super().__init__(coordinator, entry_id, location_title)
        self._attr_unique_id = f"{entry_id}_last_wash"

    @property
    def native_value(self) -> str | None:
        data = self.coordinator.data
        if not data or not data.statement.recent_washes:
            return None
        w = data.statement.recent_washes[0]
        label = w.unit or w.description or "Wash"
        return f"{label} ({w.amount:.2f} {w.currency})"[:255]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.coordinator.data
        if not data or not data.statement.recent_washes:
            return {}
        w = data.statement.recent_washes[0]
        return {
            "unit": w.unit,
            "unit_id": w.unit_id,
            "time": w.time_str,
            "receipt_title": w.receipt_title,
            "description": w.description,
            "amount": w.amount,
            "currency": w.currency,
            "returned": w.returned,
        }


class EVaskeriLatestMessageSensor(_HubSecondarySensorBase):
    """Latest building/system notice from User/Messages1."""

    _attr_name = "Latest message"
    _attr_icon = "mdi:message-text-outline"

    def __init__(
        self,
        coordinator: EVaskeriSecondaryCoordinator,
        entry_id: str,
        location_title: str,
    ) -> None:
        super().__init__(coordinator, entry_id, location_title)
        self._attr_unique_id = f"{entry_id}_latest_message"

    @property
    def native_value(self) -> str | None:
        data = self.coordinator.data
        if not data or not data.messages.messages:
            return None
        latest = data.messages.messages[0]
        return latest.title[:255]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.coordinator.data
        if not data:
            return {"message_count": 0, "recent_messages": []}
        msgs = data.messages.messages
        attrs: dict[str, Any] = {
            "message_count": len(msgs),
            "recent_messages": [
                {
                    "id": m.message_id,
                    "title": m.title,
                    "category": m.category,
                    "body": m.body,
                }
                for m in msgs[:10]
            ],
        }
        if msgs:
            latest = msgs[0]
            attrs.update(
                {
                    "message_id": latest.message_id,
                    "title": latest.title,
                    "category": latest.category,
                    "body": latest.body,
                }
            )
        return attrs
