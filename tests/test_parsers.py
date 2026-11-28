"""Unit tests for e-Vaskeri API payload parsers."""

from __future__ import annotations

from datetime import datetime, timezone
import importlib.util
from pathlib import Path
import sys
import types
import unittest

# Load package modules directly without requiring Home Assistant to be installed
PKG_ROOT = Path(__file__).resolve().parent.parent / "custom_components" / "e_vaskeri"


def _load_pkg_modules():
    pkg_name = "custom_components.e_vaskeri"
    if "custom_components" not in sys.modules:
        cc = types.ModuleType("custom_components")
        cc.__path__ = [str(PKG_ROOT.parent)]
        sys.modules["custom_components"] = cc
    if pkg_name not in sys.modules:
        pkg = types.ModuleType(pkg_name)
        pkg.__path__ = [str(PKG_ROOT)]
        sys.modules[pkg_name] = pkg

    loaded = {}
    for mod in ("const", "models", "parsers"):
        full_name = f"{pkg_name}.{mod}"
        spec = importlib.util.spec_from_file_location(full_name, PKG_ROOT / f"{mod}.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[full_name] = module
        spec.loader.exec_module(module)
        loaded[mod] = module
    return loaded["parsers"]


parsers = _load_pkg_modules()


class TestParsers(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 11, 28, 15, 42, 30, tzinfo=timezone.utc)

    def test_slugify_and_machine_type(self) -> None:
        self.assertEqual(parsers.slugify_key("Vaskemaskine 1"), "vaskemaskine_1")
        self.assertEqual(parsers.slugify_key("Tørretumbler 3"), "torretumbler_3")
        self.assertEqual(parsers.slugify_key("Åben Vask ÆØ"), "aaben_vask_aeo")
        self.assertEqual(parsers.infer_machine_type("Vaskemaskine 1"), "washer")
        self.assertEqual(parsers.infer_machine_type("Tørretumbler 3"), "dryer")
        self.assertEqual(parsers.infer_machine_type("Mangle 1"), "machine")

    def test_parse_remaining_minutes(self) -> None:
        self.assertEqual(parsers.parse_remaining_minutes("Resttid 17 minutter"), 17)
        self.assertEqual(parsers.parse_remaining_minutes("Resttid 1 minut"), 1)
        self.assertEqual(parsers.parse_remaining_minutes("Resttid 1 time 15 minutter"), 75)
        self.assertEqual(parsers.parse_remaining_minutes("2 hours 5 minutes left"), 125)
        self.assertIsNone(parsers.parse_remaining_minutes(""))

    def test_parse_live(self) -> None:
        payload = {
            "Sections": [
                {
                    "Name": "Live",
                    "Title": "Example Laundry Room",
                    "Rows": [
                        {
                            "Units": [
                                {
                                    "Text": "Vaskemaskine 1",
                                    "Status": "Optaget",
                                    "Process": "Resttid 17 minutter",
                                    "SVG": "unit5/abc",
                                },
                                {
                                    "Text": "Vaskemaskine 2",
                                    "Status": "Optaget",
                                    "Process": "Resttid 18 minutter",
                                    "SVG": "unit5/def",
                                },
                                {
                                    "Text": "Tørretumbler 3",
                                    "Status": "Fri",
                                    "SVG": "unit5/ghi",
                                },
                                {
                                    "Text": "Vaskemaskine 4",
                                    "Status": "Færdig",
                                    "SVG": "unit5/jkl",
                                },
                            ]
                        },
                        {
                            "Columns2": {
                                "Cells": ["Opdateret nu"],
                                "Type": 5,
                            }
                        },
                    ],
                }
            ],
            "Return": 100,
        }

        live = parsers.parse_live(payload, self.now)
        self.assertEqual(live.location_title, "Example Laundry Room")
        self.assertEqual(live.total_machines, 4)
        self.assertEqual(live.available_machines, 1)
        self.assertEqual(live.running_machines, 2)
        self.assertEqual(live.available_washers, 0)
        self.assertEqual(live.available_dryers, 1)
        self.assertEqual(live.notes, ["Opdateret nu"])

        m1 = live.machines[0]
        self.assertEqual(m1.key, "vaskemaskine_1")
        self.assertTrue(m1.is_running)
        self.assertFalse(m1.is_available)
        self.assertEqual(m1.remaining_minutes, 17)
        self.assertEqual(
            m1.estimated_finish,
            datetime(2026, 11, 28, 15, 59, 0, tzinfo=timezone.utc),
        )

        m3 = live.machines[2]
        self.assertEqual(m3.key, "torretumbler_3")
        self.assertFalse(m3.is_running)
        self.assertTrue(m3.is_available)
        self.assertEqual(m3.remaining_minutes, 0)
        self.assertIsNone(m3.estimated_finish)

        m4 = live.machines[3]
        self.assertEqual(m4.status, "Færdig")
        self.assertFalse(m4.is_running)
        self.assertFalse(m4.is_available)
        self.assertEqual(m4.remaining_minutes, 0)
        self.assertIsNone(m4.estimated_finish)

    def test_parse_bookings_and_year_rollover(self) -> None:
        payload = {
            "Sections": [
                {
                    "Title": "Mine reservationer",
                    "Rows": [
                        {
                            "Book": {
                                "DayName": "i dag",
                                "Day": 28,
                                "Month": "november",
                                "Text": "Slet",
                                "Infos": ["Vaskemaskine 1", "kl. 19:00 - 21:00"],
                                "CalendarId": 1,
                                "Occupied": 7,
                            }
                        },
                        {
                            "Book": {
                                "DayName": "fredag",
                                "Day": 2,
                                "Month": "januar",
                                "Text": "Slet",
                                "Infos": ["Vaskemaskine 2", "kl. 09:00 - 11:00"],
                                "CalendarId": 1,
                                "Occupied": 2,
                            }
                        },
                    ],
                },
                {
                    "Name": "Book",
                    "Rows": [
                        {
                            "BookNew": {
                                "CalendarId": 1,
                                "From": "2026-11-28T07:00:00.000",
                                "To": "2026-12-05T21:00:00.000",
                                "Enabled": True,
                            }
                        }
                    ],
                },
            ]
        }

        bk = parsers.parse_bookings(payload, self.now)
        self.assertTrue(bk.booking_enabled)
        self.assertEqual(len(bk.bookings), 2)
        self.assertEqual(bk.bookings[0].machine, "Vaskemaskine 1")
        self.assertEqual(
            bk.bookings[0].start,
            datetime(2026, 11, 28, 19, 0, tzinfo=timezone.utc),
        )
        self.assertEqual(
            bk.bookings[0].end,
            datetime(2026, 11, 28, 21, 0, tzinfo=timezone.utc),
        )
        # January booking resolved from November should roll into 2027
        self.assertEqual(
            bk.bookings[1].start,
            datetime(2027, 1, 2, 9, 0, tzinfo=timezone.utc),
        )

    def test_parse_calendar(self) -> None:
        payload = {
            "Sections": [
                {
                    "Title": "Laundry Room",
                    "Rows": [
                        {
                            "Calendar": {
                                "CalendarId": 1,
                                "Start": 420,  # 07:00
                                "Duration": 840,
                                "Now": 954,
                                "Remaning": 2,
                                "Disabled": False,
                                "Units": [
                                    {"UnitId": 1, "Text": "Vaskemaskine 1"},
                                    {"UnitId": 2, "Text": "Vaskemaskine 2"},
                                ],
                                "Days": [
                                    {
                                        "Date": "2026-11-28T00:00:00.000",
                                        "DayName": "I dag",
                                        "Turns": [
                                            {"Duration": 600, "Crop": 0, "Type": 3, "Pct": 0, "Green": 0},
                                            {"Duration": 120, "Crop": 0, "Type": 6, "Pct": 0, "Green": 222, "Occupied": 0},
                                            {"Duration": 120, "Crop": 0, "Type": 8, "Pct": 100, "Green": 222, "Occupied": 7},
                                        ],
                                    }
                                ],
                            }
                        }
                    ],
                }
            ]
        }

        cal = parsers.parse_calendar(payload, self.now)
        self.assertEqual(cal.calendar_id, 1)
        self.assertEqual(cal.remaining_bookings, 2)
        self.assertEqual(cal.units, ["Vaskemaskine 1", "Vaskemaskine 2"])
        self.assertEqual(len(cal.slots), 3)

        # First turn: 07:00-17:00 Type 3 -> past/unavailable
        self.assertTrue(cal.slots[0].is_past)
        self.assertFalse(cal.slots[0].is_available)

        # Second turn: 17:00-19:00 Type 6, Pct 0 -> available
        self.assertEqual(cal.slots[1].start, datetime(2026, 11, 28, 17, 0, tzinfo=timezone.utc))
        self.assertEqual(cal.slots[1].end, datetime(2026, 11, 28, 19, 0, tzinfo=timezone.utc))
        self.assertTrue(cal.slots[1].is_available)
        self.assertFalse(cal.slots[1].is_fully_booked)

        # Third turn: 19:00-21:00 Type 8, Pct 100 -> fully booked
        self.assertTrue(cal.slots[2].is_fully_booked)
        self.assertFalse(cal.slots[2].is_available)

    def test_parse_statement_minor_units(self) -> None:
        payload = {
            "Currency": "DKK",
            "Receipts": [
                {
                    "Title": "I dag 28. november 2026",
                    "Saldo": 14550,
                    "Currency": "DKK",
                    "Lines": [
                        {
                            "UnitId": 1,
                            "Time": "14:10",
                            "Unit": "Vaskemaskine 1",
                            "Text": "Kogevask 60C",
                            "Amount": 1500,
                            "Returned": False,
                        }
                    ],
                }
            ],
            "Sections": [
                {
                    "Rows": [
                        {"Columns2": {"Cells": ["Nuværende saldo:", "145,50 kr."], "Type": 2}},
                        {"Columns2": {"Cells": ["Sidste periode:", "120,00 kr."], "Type": 2}},
                    ]
                }
            ],
        }

        st = parsers.parse_statement(payload)
        self.assertEqual(st.balance, 145.5)
        self.assertEqual(st.last_period_total, 120.0)
        self.assertEqual(st.currency, "DKK")
        self.assertEqual(st.receipts_count, 1)
        self.assertEqual(len(st.recent_washes), 1)
        self.assertEqual(st.recent_washes[0].amount, 15.0)
        self.assertEqual(st.recent_washes[0].unit, "Vaskemaskine 1")

    def test_parse_messages(self) -> None:
        payload = {
            "Sections": [
                {
                    "Name": "Messages1",
                    "Title": "28-11-2026 14:15",
                    "Rows": [
                        {"Columns2": {"Cells": ["Ny saldo"], "Type": 11}},
                        {"Columns2": {"Cells": ["Indbetaling modtaget"], "Type": 12}},
                    ],
                }
            ]
        }

        msgs = parsers.parse_messages(payload)
        self.assertEqual(len(msgs.messages), 1)
        self.assertEqual(msgs.messages[0].message_id, "Messages1")
        self.assertEqual(msgs.messages[0].title, "28-11-2026 14:15")
        self.assertEqual(msgs.messages[0].category, "Ny saldo")
        self.assertEqual(msgs.messages[0].body, "Indbetaling modtaget")


if __name__ == "__main__":
    unittest.main()
