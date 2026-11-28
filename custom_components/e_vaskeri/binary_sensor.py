"""Binary sensor platform for e-Vaskeri (Nortec)."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import EVaskeriConfigEntry, EVaskeriLiveCoordinator
from .entity import hub_device_info, machine_device_info
from .models import MachineStatus


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EVaskeriConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up e-Vaskeri binary sensor entities."""
    runtime = entry.runtime_data
    live_coord = runtime.live_coordinator

    entities: list[BinarySensorEntity] = [
        EVaskeriMachineRunningBinarySensor(live_coord, entry.entry_id, machine)
        for machine in live_coord.data.machines
    ]
    entities.append(
        EVaskeriAnyMachineAvailableBinarySensor(
            live_coord, entry.entry_id, runtime.location_title
        )
    )
    async_add_entities(entities)


class EVaskeriMachineRunningBinarySensor(
    CoordinatorEntity[EVaskeriLiveCoordinator], BinarySensorEntity
):
    """Binary sensor indicating whether a machine is currently running/occupied."""

    _attr_has_entity_name = True
    _attr_name = "Running"
    _attr_device_class = BinarySensorDeviceClass.RUNNING

    def __init__(
        self,
        coordinator: EVaskeriLiveCoordinator,
        entry_id: str,
        machine: MachineStatus,
    ) -> None:
        super().__init__(coordinator)
        self._machine_key = machine.key
        self._attr_unique_id = f"{entry_id}_{machine.key}_running"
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

    @property
    def is_on(self) -> bool | None:
        machine = self._machine
        return machine.is_running if machine else None


class EVaskeriAnyMachineAvailableBinarySensor(
    CoordinatorEntity[EVaskeriLiveCoordinator], BinarySensorEntity
):
    """Binary sensor indicating whether at least one machine is free."""

    _attr_has_entity_name = True
    _attr_name = "Any machine available"
    _attr_icon = "mdi:check-circle-outline"

    def __init__(
        self,
        coordinator: EVaskeriLiveCoordinator,
        entry_id: str,
        location_title: str,
    ) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry_id}_any_machine_available"
        self._attr_device_info = hub_device_info(entry_id, location_title)

    @property
    def is_on(self) -> bool | None:
        if not self.coordinator.data:
            return None
        return self.coordinator.data.available_machines > 0
