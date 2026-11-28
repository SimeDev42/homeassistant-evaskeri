"""Constants for the e-Vaskeri (Nortec) Home Assistant integration."""

from __future__ import annotations

DOMAIN = "e_vaskeri"

DEFAULT_BASE_URL = "https://back-nortec.datpro2.dk"
DEFAULT_APP = "TUK"
DEFAULT_DOMAIN_URL = "https://e-vaskeri.dk"
DEFAULT_LANGUAGE = "da"

CONF_LIVE_SCAN_INTERVAL = "live_scan_interval"
CONF_SLOW_SCAN_INTERVAL = "slow_scan_interval"

DEFAULT_LIVE_SCAN_INTERVAL = 60  # seconds
DEFAULT_SLOW_SCAN_INTERVAL = 300  # seconds (5 minutes)

MIN_LIVE_SCAN_INTERVAL = 30
MAX_LIVE_SCAN_INTERVAL = 600
MIN_SLOW_SCAN_INTERVAL = 60
MAX_SLOW_SCAN_INTERVAL = 3600

# API Return codes from /System/App3/
RETURN_OK = 100
RETURN_OK_NO_DATA = 103
RETURN_OK_GO_HOME = 110

AUTH_ERROR_CODES = frozenset(
    {
        201,  # IllegalPassword
        202,  # UserNotFound
        219,  # AuthenticationError
        222,  # AccessDenied
        244,  # PasswordWrong
        247,  # IllegalUsername
    }
)

SESSION_ERROR_CODES = frozenset(
    {
        207,  # SessionExpired
        208,  # SessionError
        250,  # SessionReUseError
    }
)

# Calendar5 turn types
TURN_TYPE_PAST = 3
TURN_TYPE_AVAILABLE = 6
TURN_TYPE_BOOKED = 8
