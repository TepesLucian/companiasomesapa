"""Binary sensors: unpaid and overdue bills, whether the reading window is open,
and whether the water is off (from the outage notices)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_point_in_time, async_track_time_change
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .api import INVOICES_URL
from .coordinator import CasomesConfigEntry, CasomesCoordinator, OutageCoordinator
from .entity import CasomesEntity, Target, matching_notices, notice_attributes, targets
from .outages import NOTICES_URL
from .parser import Location, ReadingWindow


@dataclass(frozen=True, kw_only=True)
class CasomesBinarySensorDescription(BinarySensorEntityDescription):
    """How a binary sensor is worked out from the location's data and today's date."""

    is_on_fn: Callable[[Location, ReadingWindow | None, date], bool | None]
    attrs: dict[str, Any] | None = None


BINARY_SENSORS: tuple[CasomesBinarySensorDescription, ...] = (
    CasomesBinarySensorDescription(
        key="unpaid",
        translation_key="unpaid",
        device_class=BinarySensorDeviceClass.PROBLEM,
        is_on_fn=lambda loc, win, today: loc.amount_due > 0,
        attrs={"pay_url": INVOICES_URL},
    ),
    CasomesBinarySensorDescription(
        key="overdue",
        translation_key="overdue",
        device_class=BinarySensorDeviceClass.PROBLEM,
        is_on_fn=lambda loc, win, today: loc.overdue(today),
        attrs={"pay_url": INVOICES_URL},
    ),
    CasomesBinarySensorDescription(
        key="reading_window_open",
        translation_key="reading_window_open",
        is_on_fn=lambda loc, win, today: win.is_open(today) if win else None,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CasomesConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    data = entry.runtime_data
    if (coordinator := data.account) is not None:
        async_add_entities(
            CasomesBinarySensor(coordinator, account, description)
            for account in coordinator.data.locations
            for description in BINARY_SENSORS
        )
    if (outages := data.outages) is not None:
        async_add_entities(
            OutageBinarySensor(outages, target, data.account) for target in targets(entry)
        )


class CasomesBinarySensor(CasomesEntity, BinarySensorEntity):
    """A yes/no fact about a location.

    "Overdue" and "reading window open" depend on today's date, so they are
    worked out again just after midnight, not only when the portal is read.
    """

    entity_description: CasomesBinarySensorDescription

    def __init__(
        self,
        coordinator: CasomesCoordinator,
        account: str,
        description: CasomesBinarySensorDescription,
    ) -> None:
        super().__init__(coordinator, account, description.key)
        self.entity_description = description

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_track_time_change(self.hass, self._midnight, hour=0, minute=0, second=5)
        )

    @callback
    def _midnight(self, now: datetime) -> None:
        self.async_write_ha_state()

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        return self.entity_description.attrs

    @property
    def is_on(self) -> bool | None:
        if (loc := self.location) is None:
            return None
        return self.entity_description.is_on_fn(
            loc, self.reading_window, dt_util.now().date()
        )


class OutageBinarySensor(CoordinatorEntity[OutageCoordinator], BinarySensorEntity):
    """On while a notice says the water is off at this place.

    Turns on and off at the times the notice gives (e.g. the estimated
    restore time), not only when the notices are read.
    """

    _attr_has_entity_name = True
    _attr_translation_key = "outage"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(
        self,
        coordinator: OutageCoordinator,
        target: Target,
        account: CasomesCoordinator | None,
    ) -> None:
        super().__init__(coordinator)
        self._target = target
        self._account = account
        self._attr_unique_id = f"{target.key}_outage"
        self._attr_device_info = target.device
        self._unsub_timer: CALLBACK_TYPE | None = None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if self._account is not None:
            # The address comes from the bills page.
            self.async_on_remove(self._account.async_add_listener(self.async_write_ha_state))
        self.async_on_remove(self._cancel_timer)

    @property
    def available(self) -> bool:
        """Available once the notices were read; the last known stay if a later read fails."""
        return self.coordinator.data is not None and self._target.place() is not None

    def _matching(self):
        return matching_notices(self.coordinator.data, self._target.place())

    @property
    def is_on(self) -> bool:
        now = dt_util.now()
        return any(notice.is_active(now) for notice, _ in self._matching())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        now = dt_util.now()
        matching = sorted(self._matching(), key=lambda m: m[0].window(now)[0])
        return {
            "outages": [
                notice_attributes(n, partial, now) for n, partial in matching if n.is_active(now)
            ],
            "upcoming": [
                notice_attributes(n, partial, now)
                for n, partial in matching
                if n.is_upcoming(now)
            ],
            "notices_url": NOTICES_URL,
        }

    @callback
    def async_write_ha_state(self) -> None:
        super().async_write_ha_state()
        self._schedule_next_change()

    @callback
    def _schedule_next_change(self) -> None:
        """Wake up when a matching outage starts or ends."""
        self._cancel_timer()
        if not self.hass or not self.enabled:
            return
        now = dt_util.now()
        times = [
            moment
            for notice, _ in self._matching()
            if notice.listed
            for moment in notice.window(now)
            if moment is not None and moment > now
        ]
        if times:
            self._unsub_timer = async_track_point_in_time(self.hass, self._changed, min(times))

    @callback
    def _changed(self, now: datetime) -> None:
        self._unsub_timer = None
        self.async_write_ha_state()

    @callback
    def _cancel_timer(self) -> None:
        if self._unsub_timer is not None:
            self._unsub_timer()
            self._unsub_timer = None
