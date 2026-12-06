"""Diagnostics download (Settings → Devices & services → ⋮ → Download diagnostics).

Safe to attach to an issue: the email, password, holder name, address,
watched street and account numbers are redacted. Bill amounts and dates are
kept, since they are what a parsing problem is about; so are the outage
notices, which are public.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration
from homeassistant.util import dt as dt_util

from .const import CONF_STREET, DOMAIN
from .coordinator import CasomesConfigEntry, CasomesCoordinator, OutageCoordinator
from .entity import matching_notices, targets


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: CasomesConfigEntry
) -> dict[str, Any]:
    integration = await async_get_integration(hass, DOMAIN)
    runtime = entry.runtime_data
    result: dict[str, Any] = {
        "integration_version": str(integration.version),
        "entry": {
            "data": async_redact_data(dict(entry.data), {CONF_EMAIL, CONF_PASSWORD, CONF_STREET}),
            "options": dict(entry.options),
        },
    }
    if runtime.account is not None:
        result.update(_account(runtime.account))
    if runtime.outages is not None:
        result["outages"] = _outages(runtime.outages, entry)
    return result


def _outages(coordinator: OutageCoordinator, entry: CasomesConfigEntry) -> dict[str, Any]:
    now = dt_util.now()
    notices = coordinator.data or {}
    return {
        "last_check_ok": coordinator.last_update_success,
        "last_error": str(coordinator.last_exception) if coordinator.last_exception else None,
        "notices": [
            {
                "title": n.title,
                "kind": n.kind,
                "listed": n.listed,
                "window": [t.isoformat() if t else None for t in n.window(now)],
                "localities": list(n.details.localities),
                "streets": len(n.details.streets),
                "error": n.error,
            }
            for n in notices.values()
        ],
        # Per location (numbered) or watched address: how many notices match it.
        "matching": [
            {
                "has_place": target.place() is not None,
                "notices": len(matching_notices(notices, target.place())),
            }
            for target in targets(entry)
        ],
    }


def _account(coordinator: CasomesCoordinator) -> dict[str, Any]:
    data = coordinator.data
    today = dt_util.now().date()
    success_time = coordinator.last_update_success_time

    locations: list[dict[str, Any]] = []
    if data is not None:
        for n, (account, loc) in enumerate(data.locations.items(), start=1):
            window = data.reading_windows.get(account)
            locations.append(
                {
                    "location": n,
                    "has_partner_code": loc.partner_code is not None,
                    "has_holder": loc.holder is not None,
                    "has_address": loc.address is not None,
                    "amount_due": str(loc.amount_due),
                    "next_due_date": loc.next_due_date.isoformat() if loc.next_due_date else None,
                    "overdue": loc.overdue(today),
                    "invoices": [
                        {
                            "issue_date": i.issue_date.isoformat() if i.issue_date else None,
                            "due_date": i.due_date.isoformat() if i.due_date else None,
                            "amount": str(i.amount),
                            "paid": str(i.paid),
                            "status": i.status,
                        }
                        for i in loc.invoices
                    ],
                    "meter_readings": [
                        {
                            "read_on": m.period_end.isoformat() if m.period_end else None,
                            "previous_index": str(m.previous_index),
                            "index": str(m.index),
                            "consumption": str(m.consumption),
                            "reading_type": b.reading_type,
                        }
                        for b in coordinator.bills_of(account)
                        for m in b.meters
                    ],
                    "unreadable_bills": coordinator.unreadable_bills(account),
                    "reading_window": {
                        "start": window.start.isoformat() if window.start else None,
                        "end": window.end.isoformat() if window.end else None,
                        "has_self_read_index": window.self_read_index is not None,
                    }
                    if window
                    else None,
                }
            )

    return {
        "status": {
            "last_check_ok": coordinator.last_update_success,
            "last_successful_check": success_time.isoformat() if success_time else None,
            "last_error": str(coordinator.last_exception)
            if coordinator.last_exception
            else None,
            "showing_last_known_data": coordinator.degraded,
            "next_check_in_minutes": int(coordinator.update_interval.total_seconds() // 60)
            if coordinator.update_interval
            else None,
        },
        "locations": locations,
        "reading_windows_without_bills": (
            len(set(data.reading_windows) - set(data.locations)) if data else 0
        ),
    }
