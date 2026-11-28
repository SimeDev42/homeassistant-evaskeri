"""Pure parsing functions for Nortec e-Vaskeri API JSON responses."""

from __future__ import annotations

from datetime import datetime, timedelta, tzinfo
import re
from typing import Any
import unicodedata

from .const import TURN_TYPE_BOOKED, TURN_TYPE_PAST
from .models import (
    BookingsData,
    BuildingMessage,
    CalendarData,
    CalendarSlot,
    LiveData,
    MachineStatus,
    MessagesData,
    StatementData,
    UserBooking,
    WashLine,
)

MONTH_MAP: dict[str, int] = {
    # Danish
    "januar": 1,
    "februar": 2,
    "marts": 3,
    "april": 4,
    "maj": 5,
    "juni": 6,
    "juli": 7,
    "august": 8,
    "september": 9,
    "oktober": 10,
    "november": 11,
    "december": 12,
    # Danish short
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "okt": 10,
    "nov": 11,
    "dec": 12,
    # English
    "january": 1,
    "february": 2,
    "march": 3,
    "may": 5,
    "june": 6,
    "july": 7,
    "october": 10,
}

AVAILABLE_STATUSES = frozenset({"fri", "ledig", "free", "available", "klar", "ready"})
RUNNING_STATUSES = frozenset({"optaget", "busy", "running", "i gang", "kører", "occupied"})
FINISHED_STATUSES = frozenset({"færdig", "faerdig", "done", "finished", "afsluttet"})

_HOURS_RE = re.compile(r"(\d+)\s*(?:time|timer|hour|hours|hr|hrs|t\b|h\b)", re.IGNORECASE)
_MINUTES_RE = re.compile(r"(\d+)\s*(?:minut|minutter|minute|minutes|min\.?|m\b)", re.IGNORECASE)
_CLOCK_RE = re.compile(r"\b(\d{1,2}):(\d{2})\b")
_TIME_RANGE_RE = re.compile(r"(\d{1,2}):(\d{2})\s*[-–]\s*(\d{1,2}):(\d{2})")
_NUMBER_RE = re.compile(r"-?\d+(?:[.,]\d+)?")


def slugify_key(text: str) -> str:
    """Create a stable ASCII snake_case key from a machine name."""
    normalized = (
        text.lower()
        .replace("æ", "ae")
        .replace("ø", "o")
        .replace("å", "aa")
    )
    normalized = unicodedata.normalize("NFKD", normalized)
    ascii_only = normalized.encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "_", ascii_only).strip("_")
    return slug or "machine"


def infer_machine_type(name: str) -> str:
    """Infer whether a machine is a washer, dryer, or generic machine."""
    lower = name.lower()
    if any(k in lower for k in ("vask", "wash", "tvätt")):
        return "washer"
    if any(k in lower for k in ("tørre", "torre", "tumbl", "dry", "tork")):
        return "dryer"
    return "machine"


def parse_remaining_minutes(process: str) -> int | None:
    """Parse remaining minutes from strings like 'Resttid 17 minutter'."""
    if not process:
        return None

    hours = 0
    minutes = 0
    matched = False

    h_match = _HOURS_RE.search(process)
    if h_match:
        hours = int(h_match.group(1))
        matched = True

    m_match = _MINUTES_RE.search(process)
    if m_match:
        minutes = int(m_match.group(1))
        matched = True

    if matched:
        return hours * 60 + minutes

    # Fallback: HH:MM duration or bare integer if "rest" / "left" / "tid" mentioned
    clock_match = _CLOCK_RE.search(process)
    if clock_match and "kl" not in process.lower():
        return int(clock_match.group(1)) * 60 + int(clock_match.group(2))

    bare_num = re.search(r"\b(\d+)\b", process)
    if bare_num and any(w in process.lower() for w in ("rest", "left", "remain", "tid", "min")):
        return int(bare_num.group(1))

    return None


def parse_iso_datetime(value: str | None, tz: tzinfo | None = None) -> datetime | None:
    """Parse ISO-like datetime strings returned by Nortec (e.g. 2026-11-28T00:00:00.000)."""
    if not value:
        return None
    cleaned = value.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(cleaned)
    except ValueError:
        return None
    if dt.tzinfo is None and tz is not None:
        return dt.replace(tzinfo=tz)
    return dt


def parse_live(payload: dict[str, Any], now: datetime) -> LiveData:
    """Parse Location/Live5 JSON payload."""
    machines: list[MachineStatus] = []
    notes: list[str] = []
    location_title = ""
    seen_keys: dict[str, int] = {}

    for section in payload.get("Sections") or []:
        if not isinstance(section, dict):
            continue
        if not location_title and section.get("Title"):
            location_title = str(section["Title"]).strip()

        for row in section.get("Rows") or []:
            if not isinstance(row, dict):
                continue

            for unit in row.get("Units") or []:
                if not isinstance(unit, dict):
                    continue
                name = str(unit.get("Text") or "").strip()
                if not name:
                    continue
                status = str(unit.get("Status") or "").strip()
                process = str(unit.get("Process") or "").strip()
                svg = str(unit.get("SVG") or "").strip()

                base_key = slugify_key(name)
                count = seen_keys.get(base_key, 0) + 1
                seen_keys[base_key] = count
                key = base_key if count == 1 else f"{base_key}_{count}"

                status_lower = status.lower()
                is_available = status_lower in AVAILABLE_STATUSES
                is_finished = status_lower in FINISHED_STATUSES
                remaining = parse_remaining_minutes(process)
                is_running = (
                    status_lower in RUNNING_STATUSES
                    or (
                        not is_available
                        and not is_finished
                        and remaining is not None
                        and remaining > 0
                    )
                )

                estimated_finish: datetime | None = None
                if is_running and remaining is not None and remaining > 0:
                    # Round to minute precision so timestamp sensor doesn't jitter by seconds
                    base_now = now.replace(second=0, microsecond=0)
                    estimated_finish = base_now + timedelta(minutes=remaining)

                normalized_remaining = (
                    remaining
                    if is_running
                    else 0
                    if (is_available or is_finished)
                    else remaining
                )

                machines.append(
                    MachineStatus(
                        key=key,
                        name=name,
                        status=status or "Unknown",
                        machine_type=infer_machine_type(name),
                        is_running=is_running,
                        is_available=is_available,
                        process=process,
                        remaining_minutes=normalized_remaining,
                        estimated_finish=estimated_finish,
                        svg=svg,
                    )
                )

            cols = row.get("Columns2")
            if isinstance(cols, dict):
                for cell in cols.get("Cells") or []:
                    text = str(cell).strip()
                    if text:
                        notes.append(text)

    return LiveData(
        location_title=location_title,
        machines=machines,
        notes=notes,
    )


def _resolve_booking_date(day: int, month_str: str, now: datetime) -> datetime | None:
    """Resolve a (day, localized month name) pair to a date near `now`."""
    month_num = MONTH_MAP.get(month_str.strip().lower().rstrip("."))
    if not month_num or not (1 <= day <= 31):
        return None

    year = now.year
    # Handle Dec -> Jan rollover
    if month_num < now.month - 2:
        year += 1
    elif month_num > now.month + 9:
        year -= 1

    try:
        return datetime(year, month_num, day, tzinfo=now.tzinfo)
    except ValueError:
        return None


def parse_bookings(payload: dict[str, Any], now: datetime) -> BookingsData:
    """Parse User/Bookings5 JSON payload."""
    bookings: list[UserBooking] = []
    booking_enabled = True
    window_start: datetime | None = None
    window_end: datetime | None = None

    for section in payload.get("Sections") or []:
        if not isinstance(section, dict):
            continue
        for row in section.get("Rows") or []:
            if not isinstance(row, dict):
                continue

            book = row.get("Book")
            if isinstance(book, dict):
                day_val = book.get("Day")
                month_str = str(book.get("Month") or "")
                infos = [str(x).strip() for x in (book.get("Infos") or []) if str(x).strip()]
                base_date = (
                    _resolve_booking_date(int(day_val), month_str, now)
                    if isinstance(day_val, int)
                    else None
                )
                machine = ""
                start_dt: datetime | None = None
                end_dt: datetime | None = None

                for info in infos:
                    m_range = _TIME_RANGE_RE.search(info)
                    if m_range and base_date is not None:
                        sh, sm, eh, em = (int(g) for g in m_range.groups())
                        start_dt = base_date.replace(hour=sh, minute=sm, second=0, microsecond=0)
                        if eh == 24 and em == 0:
                            end_dt = (base_date + timedelta(days=1)).replace(
                                hour=0, minute=0, second=0, microsecond=0
                            )
                        else:
                            end_dt = base_date.replace(hour=eh, minute=em, second=0, microsecond=0)
                            if end_dt <= start_dt:
                                end_dt += timedelta(days=1)
                    elif not machine:
                        machine = info

                if start_dt is not None and end_dt is not None:
                    bookings.append(
                        UserBooking(
                            start=start_dt,
                            end=end_dt,
                            machine=machine or "Laundry",
                            day_name=str(book.get("DayName") or "").strip(),
                            calendar_id=int(book.get("CalendarId") or 0),
                            occupied=int(book.get("Occupied") or 0),
                            infos=infos,
                        )
                    )

            book_new = row.get("BookNew")
            if isinstance(book_new, dict):
                booking_enabled = bool(book_new.get("Enabled", True))
                window_start = parse_iso_datetime(book_new.get("From"), now.tzinfo)
                window_end = parse_iso_datetime(book_new.get("To"), now.tzinfo)

    bookings.sort(key=lambda b: (b.start, b.machine))
    return BookingsData(
        bookings=bookings,
        booking_enabled=booking_enabled,
        window_start=window_start,
        window_end=window_end,
    )


def parse_calendar(payload: dict[str, Any], now: datetime) -> CalendarData:
    """Parse Location/Calendar5 JSON payload."""
    slots: list[CalendarSlot] = []
    calendar_id = 0
    location_title = ""
    remaining_bookings: int | None = None
    disabled = False
    units: list[str] = []

    for section in payload.get("Sections") or []:
        if not isinstance(section, dict):
            continue
        if not location_title and section.get("Title"):
            location_title = str(section["Title"]).strip()

        for row in section.get("Rows") or []:
            if not isinstance(row, dict):
                continue
            cal = row.get("Calendar")
            if not isinstance(cal, dict):
                continue

            calendar_id = int(cal.get("CalendarId") or 0)
            # Note: Nortec backend spells this key "Remaning"
            rem_val = cal.get("Remaning", cal.get("Remaining"))
            if isinstance(rem_val, int):
                remaining_bookings = rem_val
            disabled = bool(cal.get("Disabled", False))
            units = [
                str(u.get("Text") or "").strip()
                for u in (cal.get("Units") or [])
                if isinstance(u, dict) and u.get("Text")
            ]

            start_offset = int(cal.get("Start") or 0)
            for day in cal.get("Days") or []:
                if not isinstance(day, dict):
                    continue
                day_dt = parse_iso_datetime(day.get("Date"), now.tzinfo)
                if day_dt is None:
                    continue
                day_midnight = day_dt.replace(hour=0, minute=0, second=0, microsecond=0)
                cursor_min = start_offset

                for turn in day.get("Turns") or []:
                    if not isinstance(turn, dict):
                        continue
                    dur = int(turn.get("Duration") or 0)
                    crop = int(turn.get("Crop") or 0)
                    slot_start = day_midnight + timedelta(minutes=cursor_min + crop)
                    slot_end = day_midnight + timedelta(minutes=cursor_min + dur)
                    cursor_min += dur

                    if dur <= 0:
                        continue

                    slot_type = int(turn.get("Type") or 0)
                    pct = int(turn.get("Pct") or 0)
                    has_occupied_key = "Occupied" in turn
                    is_past = (
                        slot_type == TURN_TYPE_PAST
                        or not has_occupied_key
                        or slot_end <= now
                    )
                    is_fully_booked = (not is_past) and (
                        pct >= 100 or slot_type == TURN_TYPE_BOOKED
                    )
                    is_available = (not is_past) and (not is_fully_booked) and pct < 100

                    slots.append(
                        CalendarSlot(
                            start=slot_start,
                            end=slot_end,
                            duration_minutes=dur,
                            slot_type=slot_type,
                            occupancy_pct=pct,
                            is_past=is_past,
                            is_available=is_available,
                            is_fully_booked=is_fully_booked,
                            green=int(turn.get("Green") or 0),
                        )
                    )

    slots.sort(key=lambda s: s.start)
    return CalendarData(
        calendar_id=calendar_id,
        location_title=location_title,
        remaining_bookings=remaining_bookings,
        disabled=disabled,
        units=units,
        slots=slots,
    )


def _parse_localized_amount(text: str) -> float | None:
    """Parse Danish/English formatted monetary strings like '123,50' or '1.234,50 kr'."""
    cleaned = text.strip()
    # Handle Danish thousands separator '.' with decimal ','
    if "," in cleaned and "." in cleaned:
        cleaned = cleaned.replace(".", "").replace(",", ".")
    elif "," in cleaned:
        cleaned = cleaned.replace(",", ".")
    match = _NUMBER_RE.search(cleaned)
    if not match:
        return None
    try:
        return round(float(match.group(0)), 2)
    except ValueError:
        return None


def parse_statement(payload: dict[str, Any]) -> StatementData:
    """Parse User/Statement5 JSON payload.

    Monetary integers (Saldo, Amount, LinesTotal) are returned in minor units (1/100).
    """
    currency = str(payload.get("Currency") or "DKK").strip() or "DKK"
    receipts = payload.get("Receipts") or []
    balance: float | None = None
    last_period_total: float | None = None
    recent_washes: list[WashLine] = []

    if receipts and isinstance(receipts[0], dict):
        first = receipts[0]
        if first.get("Currency"):
            currency = str(first["Currency"]).strip()
        saldo_minor = first.get("Saldo")
        if isinstance(saldo_minor, (int, float)):
            balance = round(float(saldo_minor) / 100.0, 2)

    # Also inspect Sections for current balance fallback and last period total
    for section in payload.get("Sections") or []:
        if not isinstance(section, dict):
            continue
        for row in section.get("Rows") or []:
            if not isinstance(row, dict):
                continue
            cols = row.get("Columns2")
            if not isinstance(cols, dict):
                continue
            cells = cols.get("Cells") or []
            if len(cells) >= 2:
                label = str(cells[0]).lower()
                parsed_val = _parse_localized_amount(str(cells[1]))
                if parsed_val is None:
                    continue
                if balance is None and ("saldo" in label or "balance" in label):
                    balance = parsed_val
                elif "sidste" in label or "last" in label or "periode" in label:
                    last_period_total = parsed_val

    for receipt in receipts[:10]:
        if not isinstance(receipt, dict):
            continue
        r_title = str(receipt.get("Title") or "").strip()
        r_currency = str(receipt.get("Currency") or currency).strip()
        for line in receipt.get("Lines") or []:
            if not isinstance(line, dict):
                continue
            amount_minor = line.get("Amount", 0)
            recent_washes.append(
                WashLine(
                    receipt_title=r_title,
                    time_str=str(line.get("Time") or "").strip(),
                    unit=str(line.get("Unit") or "").strip(),
                    unit_id=int(line.get("UnitId") or 0),
                    description=str(line.get("Text") or "").strip(),
                    amount=round(float(amount_minor) / 100.0, 2),
                    currency=r_currency,
                    returned=bool(line.get("Returned", False)),
                )
            )
            if len(recent_washes) >= 15:
                break
        if len(recent_washes) >= 15:
            break

    return StatementData(
        balance=balance,
        last_period_total=last_period_total,
        currency=currency,
        receipts_count=len(receipts),
        recent_washes=recent_washes,
    )


def parse_messages(payload: dict[str, Any]) -> MessagesData:
    """Parse User/Messages1 JSON payload."""
    messages: list[BuildingMessage] = []

    for section in payload.get("Sections") or []:
        if not isinstance(section, dict):
            continue
        msg_id = str(section.get("Name") or "").strip()
        title = str(section.get("Title") or "").strip()
        category = ""
        body_parts: list[str] = []

        for row in section.get("Rows") or []:
            if not isinstance(row, dict):
                continue
            cols = row.get("Columns2")
            if not isinstance(cols, dict):
                continue
            col_type = cols.get("Type")
            cells = [str(c).strip() for c in (cols.get("Cells") or []) if str(c).strip()]
            if not cells:
                continue
            joined = " ".join(cells)
            if col_type == 11 and not category:
                category = joined
            else:
                body_parts.append(joined)

        if title or body_parts or category:
            messages.append(
                BuildingMessage(
                    message_id=msg_id,
                    title=title or category,
                    body="\n".join(body_parts),
                    category=category,
                )
            )

    return MessagesData(messages=messages)
