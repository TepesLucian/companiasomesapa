"""Constants for the Compania de Apă Someș (myCAS) integration."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import timedelta
from typing import Any

DOMAIN = "casomes"
MANUFACTURER = "Compania de Apă Someș"
PORTAL_URL = "https://mycas.casomes.ro/"
ISSUES_URL = "https://github.com/TepesLucian/companiasomesapa/issues"
CURRENCY = "RON"

# Entries are either a myCAS account (email, password) or an address watched
# for outages only (locality, street).
CONF_LOCALITY = "locality"
CONF_STREET = "street"

# Option of an account: match its locations against the outage notices.
CONF_OUTAGES = "outages"

# Options: how often to read the portal, in hours. Bills come once a month, so
# there is no point in asking often.
CONF_UPDATE_INTERVAL = "update_interval_hours"
DEFAULT_UPDATE_INTERVAL_HOURS = 12
MIN_UPDATE_INTERVAL_HOURS = 1
MAX_UPDATE_INTERVAL_HOURS = 48


def update_interval(options: Mapping[str, Any]) -> timedelta:
    """The polling interval set in the entry's options (default: 12 hours)."""
    hours = options.get(CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL_HOURS)
    try:
        hours = int(hours)
    except (TypeError, ValueError):
        hours = DEFAULT_UPDATE_INTERVAL_HOURS
    hours = min(max(hours, MIN_UPDATE_INTERVAL_HOURS), MAX_UPDATE_INTERVAL_HOURS)
    return timedelta(hours=hours)
