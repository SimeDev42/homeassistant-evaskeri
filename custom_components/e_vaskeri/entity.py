"""Shared device info helpers for e-Vaskeri entities."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo

from .const import DOMAIN
from .models import MachineStatus


def hub_device_info(entry_id: str, location_title: str) -> DeviceInfo:
    """Return DeviceInfo for the laundry room hub device."""
    return DeviceInfo(
        identifiers={(DOMAIN, f"{entry_id}_hub")},
        name=location_title or "e-Vaskeri",
        manufacturer="Nortec",
        model="e-Vaskeri Laundry Room",
        entry_type=DeviceEntryType.SERVICE,
    )


def machine_device_info(
    entry_id: str, machine: MachineStatus
) -> DeviceInfo:
    """Return DeviceInfo for an individual washing machine or dryer."""
    model_map = {
        "washer": "Washing Machine",
        "dryer": "Tumble Dryer",
        "machine": "Laundry Machine",
    }
    return DeviceInfo(
        identifiers={(DOMAIN, f"{entry_id}_machine_{machine.key}")},
        name=machine.name,
        manufacturer="Nortec",
        model=model_map.get(machine.machine_type, "Laundry Machine"),
        via_device=(DOMAIN, f"{entry_id}_hub"),
    )
