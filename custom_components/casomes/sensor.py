"""Sensors: what is owed, the latest bill and the meter reading window."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
)
from homeassistant.const import UnitOfVolume
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import statistics
from .api import INVOICES_URL
from .bill import BillDetails
from .const import CURRENCY
from .coordinator import CasomesConfigEntry, CasomesCoordinator
from .entity import CasomesEntity
from .parser import Invoice, Location, ReadingWindow


def _money(value: Decimal) -> float:
    return float(value)


def _invoice_attrs(invoice: Invoice) -> dict[str, Any]:
    return {
        "number": invoice.number,
        "issue_date": invoice.issue_date.isoformat() if invoice.issue_date else None,
        "due_date": invoice.due_date.isoformat() if invoice.due_date else None,
        "amount": _money(invoice.amount),
        "paid": _money(invoice.paid),
        "outstanding": _money(invoice.outstanding),
        "status": invoice.status,
    }


@dataclass(frozen=True, kw_only=True)
class CasomesSensorDescription(SensorEntityDescription):
    """How a sensor gets its value from the location's data."""

    value_fn: Callable[
        [Location, ReadingWindow | None, BillDetails | None], Decimal | int | date | None
    ]
    attrs_fn: Callable[
        [Location, ReadingWindow | None, BillDetails | None], dict[str, Any] | None
    ] = lambda loc, win, bill: None


def _latest(loc: Location) -> Invoice | None:
    return loc.latest_invoice


def _reading_attrs(loc: Location, bill: BillDetails | None) -> dict[str, Any] | None:
    if bill is None or (meter := bill.current) is None:
        return None
    return {
        "meter": meter.meter,
        "previous_index": float(meter.previous_index),
        "read_on": meter.period_end.isoformat() if meter.period_end else None,
        "period_start": meter.period_start.isoformat() if meter.period_start else None,
        "reading_type": bill.reading_type,
        "invoice": bill.invoice_number,
        # The full history, for a Statistics graph card or the Energy dashboard.
        "statistic_id": statistics.statistic_id(loc.contract_account),
    }


SENSORS: tuple[CasomesSensorDescription, ...] = (
    CasomesSensorDescription(
        key="amount_due",
        translation_key="amount_due",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY,
        suggested_display_precision=2,
        value_fn=lambda loc, win, bill: loc.amount_due,
        attrs_fn=lambda loc, win, bill: {
            "unpaid_invoices": [_invoice_attrs(i) for i in loc.unpaid_invoices],
            # Bills are paid on the portal's bills page (never by this integration).
            "pay_url": INVOICES_URL,
        },
    ),
    CasomesSensorDescription(
        key="unpaid_invoices",
        translation_key="unpaid_invoices",
        value_fn=lambda loc, win, bill: len(loc.unpaid_invoices),
    ),
    CasomesSensorDescription(
        key="next_due_date",
        translation_key="next_due_date",
        device_class=SensorDeviceClass.DATE,
        value_fn=lambda loc, win, bill: loc.next_due_date,
    ),
    CasomesSensorDescription(
        key="latest_invoice_amount",
        translation_key="latest_invoice_amount",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY,
        suggested_display_precision=2,
        value_fn=lambda loc, win, bill: inv.amount if (inv := _latest(loc)) else None,
        attrs_fn=lambda loc, win, bill: _invoice_attrs(inv) if (inv := _latest(loc)) else None,
    ),
    CasomesSensorDescription(
        key="latest_invoice_issue_date",
        translation_key="latest_invoice_issue_date",
        device_class=SensorDeviceClass.DATE,
        value_fn=lambda loc, win, bill: inv.issue_date if (inv := _latest(loc)) else None,
    ),
    CasomesSensorDescription(
        key="latest_invoice_due_date",
        translation_key="latest_invoice_due_date",
        device_class=SensorDeviceClass.DATE,
        value_fn=lambda loc, win, bill: inv.due_date if (inv := _latest(loc)) else None,
    ),
    # From the bill PDFs. No state_class on purpose: the history (dated by the
    # actual reading, not by when the bill was downloaded) is in the
    # statistic named in the attributes.
    CasomesSensorDescription(
        key="meter_index",
        translation_key="meter_index",
        device_class=SensorDeviceClass.WATER,
        native_unit_of_measurement=UnitOfVolume.CUBIC_METERS,
        suggested_display_precision=0,
        value_fn=lambda loc, win, bill: m.index if bill and (m := bill.current) else None,
        attrs_fn=lambda loc, win, bill: _reading_attrs(loc, bill),
    ),
    CasomesSensorDescription(
        key="latest_consumption",
        translation_key="latest_consumption",
        device_class=SensorDeviceClass.WATER,
        native_unit_of_measurement=UnitOfVolume.CUBIC_METERS,
        suggested_display_precision=0,
        value_fn=lambda loc, win, bill: bill.consumption if bill else None,
        attrs_fn=lambda loc, win, bill: _reading_attrs(loc, bill),
    ),
    CasomesSensorDescription(
        key="reading_window_start",
        translation_key="reading_window_start",
        device_class=SensorDeviceClass.DATE,
        value_fn=lambda loc, win, bill: win.start if win else None,
    ),
    CasomesSensorDescription(
        key="reading_window_end",
        translation_key="reading_window_end",
        device_class=SensorDeviceClass.DATE,
        value_fn=lambda loc, win, bill: win.end if win else None,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CasomesConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data.account
    assert coordinator is not None
    async_add_entities(
        CasomesSensor(coordinator, account, description)
        for account in coordinator.data.locations
        for description in SENSORS
    )


class CasomesSensor(CasomesEntity, SensorEntity):
    """A value read from the portal."""

    entity_description: CasomesSensorDescription

    def __init__(
        self,
        coordinator: CasomesCoordinator,
        account: str,
        description: CasomesSensorDescription,
    ) -> None:
        super().__init__(coordinator, account, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Decimal | int | date | None:
        if (loc := self.location) is None:
            return None
        return self.entity_description.value_fn(loc, self.reading_window, self.bill)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if (loc := self.location) is None:
            return None
        return self.entity_description.attrs_fn(loc, self.reading_window, self.bill)
