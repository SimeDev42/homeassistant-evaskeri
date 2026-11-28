"""Typed data models for the e-Vaskeri integration."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass(slots=True)
class MachineStatus:
    """Live status of a single laundry machine."""

    key: str
    name: str
    status: str
    machine_type: str  # "washer", "dryer", "machine"
    is_running: bool
    is_available: bool
    process: str = ""
    remaining_minutes: int | None = None
    estimated_finish: datetime | None = None
    svg: str = ""


@dataclass(slots=True)
class LiveData:
    """Parsed payload from Location/Live5."""

    location_title: str = ""
    machines: list[MachineStatus] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def total_machines(self) -> int:
        return len(self.machines)

    @property
    def available_machines(self) -> int:
        return sum(1 for m in self.machines if m.is_available)

    @property
    def running_machines(self) -> int:
        return sum(1 for m in self.machines if m.is_running)

    @property
    def available_washers(self) -> int:
        return sum(
            1 for m in self.machines if m.machine_type == "washer" and m.is_available
        )

    @property
    def available_dryers(self) -> int:
        return sum(
            1 for m in self.machines if m.machine_type == "dryer" and m.is_available
        )


@dataclass(slots=True)
class UserBooking:
    """A personal booking from User/Bookings5."""

    start: datetime
    end: datetime
    machine: str
    day_name: str = ""
    calendar_id: int = 0
    occupied: int = 0
    infos: list[str] = field(default_factory=list)


@dataclass(slots=True)
class BookingsData:
    """Parsed payload from User/Bookings5."""

    bookings: list[UserBooking] = field(default_factory=list)
    booking_enabled: bool = True
    window_start: datetime | None = None
    window_end: datetime | None = None


@dataclass(slots=True)
class CalendarSlot:
    """A booking time slot from Location/Calendar5."""

    start: datetime
    end: datetime
    duration_minutes: int
    slot_type: int
    occupancy_pct: int
    is_past: bool
    is_available: bool
    is_fully_booked: bool
    green: int = 0


@dataclass(slots=True)
class CalendarData:
    """Parsed payload from Location/Calendar5."""

    calendar_id: int = 0
    location_title: str = ""
    remaining_bookings: int | None = None
    disabled: bool = False
    units: list[str] = field(default_factory=list)
    slots: list[CalendarSlot] = field(default_factory=list)


@dataclass(slots=True)
class WashLine:
    """Single machine usage entry from a statement receipt."""

    receipt_title: str
    time_str: str
    unit: str
    unit_id: int
    description: str
    amount: float
    currency: str
    returned: bool = False


@dataclass(slots=True)
class StatementData:
    """Parsed payload from User/Statement5."""

    balance: float | None = None
    last_period_total: float | None = None
    currency: str = "DKK"
    receipts_count: int = 0
    recent_washes: list[WashLine] = field(default_factory=list)


@dataclass(slots=True)
class BuildingMessage:
    """Single message from User/Messages1."""

    message_id: str
    title: str
    body: str
    category: str = ""


@dataclass(slots=True)
class MessagesData:
    """Parsed payload from User/Messages1."""

    messages: list[BuildingMessage] = field(default_factory=list)


@dataclass(slots=True)
class SecondaryData:
    """Combined payload for slower-changing endpoints."""

    bookings: BookingsData = field(default_factory=BookingsData)
    calendar: CalendarData = field(default_factory=CalendarData)
    statement: StatementData = field(default_factory=StatementData)
    messages: MessagesData = field(default_factory=MessagesData)
