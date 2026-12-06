"""Shared entity bases: one device per location (contract account) or watched address."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .bill import BillDetails
from .const import CONF_LOCALITY, CONF_STREET, DOMAIN, MANUFACTURER, PORTAL_URL
from .coordinator import CasomesConfigEntry, CasomesCoordinator
from .outages import NOTICES_URL, Notice, Place
from .parser import Location, ReadingWindow


def location_device(coordinator: CasomesCoordinator, account: str) -> DeviceInfo:
    location = coordinator.data.locations.get(account)
    return DeviceInfo(
        identifiers={(DOMAIN, account)},
        name=location.device_name if location else f"Apă {account}",
        manufacturer=MANUFACTURER,
        model="Loc de consum",
        serial_number=account,
        entry_type=DeviceEntryType.SERVICE,
        configuration_url=PORTAL_URL,
    )


@dataclass(frozen=True)
class Target:
    """A place that gets an outage sensor and a calendar."""

    key: str  # unique id prefix: the contract account, or the watched address
    device: DeviceInfo
    place: Callable[[], Place | None]
    account: str | None = None  # the location, for an account


def targets(entry: CasomesConfigEntry) -> list[Target]:
    """Each location of an account, or the entry's watched address."""
    coordinator = entry.runtime_data.account
    if coordinator is not None:

        def place_of(account: str) -> Callable[[], Place | None]:
            def place() -> Place | None:
                location = coordinator.data.locations.get(account) if coordinator.data else None
                return Place.from_address(location.address) if location else None

            return place

        return [
            Target(
                key=account,
                device=location_device(coordinator, account),
                place=place_of(account),
                account=account,
            )
            for account in coordinator.data.locations
        ]

    key = entry.unique_id or entry.entry_id
    watched = Place(entry.data[CONF_LOCALITY], entry.data.get(CONF_STREET) or None)
    return [
        Target(
            key=key,
            device=DeviceInfo(
                identifiers={(DOMAIN, key)},
                name=f"Apă {entry.title}",
                manufacturer=MANUFACTURER,
                model="Adresă urmărită",
                entry_type=DeviceEntryType.SERVICE,
                configuration_url=NOTICES_URL,
            ),
            place=lambda: watched,
        )
    ]


def matching_notices(
    notices: dict[str, Notice] | None, place: Place | None
) -> list[tuple[Notice, bool]]:
    """The notices about a place, with whether each affects it only partly."""
    if not notices or place is None:
        return []
    return [
        (notice, partial)
        for notice in notices.values()
        if (partial := notice.matches(place)) is not None
    ]


def notice_attributes(notice: Notice, partial: bool, now: datetime) -> dict[str, Any]:
    start, end = notice.window(now)
    return {
        "title": notice.title,
        "kind": notice.kind,
        "start": start.isoformat(),
        "end": end.isoformat() if end else None,
        "localities": list(notice.details.localities),
        "streets": list(notice.details.streets),
        "partial": partial,
        "url": notice.url,
    }


class CasomesEntity(CoordinatorEntity[CasomesCoordinator]):
    """An entity of one location."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: CasomesCoordinator, account: str, key: str) -> None:
        super().__init__(coordinator)
        self.account = account
        self._attr_unique_id = f"{account}_{key}"
        self._attr_device_info = location_device(coordinator, account)

    @property
    def location(self) -> Location | None:
        data = self.coordinator.data
        return data.locations.get(self.account) if data else None

    @property
    def reading_window(self) -> ReadingWindow | None:
        data = self.coordinator.data
        return data.reading_windows.get(self.account) if data else None

    @property
    def bill(self) -> BillDetails | None:
        """The newest bill with meter readings."""
        data = self.coordinator.data
        return data.bills.get(self.account) if data else None

    @property
    def available(self) -> bool:
        """Available while the location is known.

        If a check fails, the last known bills are almost certainly still right
        (they change once a month), so the entities keep them; the failure is
        logged instead.
        """
        return self.location is not None
