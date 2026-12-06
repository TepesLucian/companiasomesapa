"""A calendar per location or watched address: outages, bill due dates and the
meter reading window."""

from __future__ import annotations

from datetime import datetime, time, timedelta

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .api import INVOICES_URL, READINGS_URL
from .coordinator import CasomesConfigEntry, CasomesData
from .entity import Target, matching_notices, targets
from .outages import KIND_FAILURE, KIND_PLANNED, Notice

# Event texts can't use Home Assistant's translations: English, or Romanian
# when Home Assistant is set to Romanian.
_TEXTS = {
    "en": {
        KIND_FAILURE: "Water outage (pipe failure)",
        KIND_PLANNED: "Water outage (works)",
        "notice": "Water supply notice",
        "partial": "may affect only part of the street",
        "due": "Water bill due: {amount} lei",
        "bill": "Bill {number}, issued {issued}.",
        "paid": "Paid.",
        "to_pay": "Left to pay: {amount} lei. Pay on the portal: {url}",
        "reading": "Send the water meter index",
        "reading_how": "On the portal: {url}",
    },
    "ro": {
        KIND_FAILURE: "Apă oprită (avarie)",
        KIND_PLANNED: "Apă oprită (lucrări)",
        "notice": "Anunț furnizare apă",
        "partial": "poate afecta doar o parte a străzii",
        "due": "Scadență factură apă: {amount} lei",
        "bill": "Factura {number}, emisă {issued}.",
        "paid": "Plătită.",
        "to_pay": "Rest de plată: {amount} lei. Plătește pe portal: {url}",
        "reading": "Autocitire index apă",
        "reading_how": "Pe portal: {url}",
    },
    "hu": {
        KIND_FAILURE: "Vízkimaradás (üzemzavar)",
        KIND_PLANNED: "Vízkimaradás (tervezett munkálatok)",
        "notice": "Vízszolgáltatási közlemény",
        "partial": "az utcának csak egy részét érintheti",
        "due": "Vízszámla esedékes: {amount} lej",
        "bill": "{number} számú számla, kelte: {issued}.",
        "paid": "Kifizetve.",
        "to_pay": "Fizetendő: {amount} lej. Fizetés a portálon: {url}",
        "reading": "Vízmérőállás bejelentése",
        "reading_how": "A portálon: {url}",
    },
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CasomesConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(
        CasomesCalendar(entry.runtime_data, target) for target in targets(entry)
    )


class CasomesCalendar(CalendarEntity):
    """Outages at this place, and for an account its bills and reading window."""

    _attr_has_entity_name = True
    _attr_translation_key = "calendar"
    _attr_should_poll = False

    def __init__(self, data: CasomesData, target: Target) -> None:
        self._data = data
        self._target = target
        self._attr_unique_id = f"{target.key}_calendar"
        self._attr_device_info = target.device

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        for coordinator in (self._data.account, self._data.outages):
            if coordinator is not None:
                self.async_on_remove(coordinator.async_add_listener(self.async_write_ha_state))

    @property
    def available(self) -> bool:
        if (account := self._data.account) is not None:
            return account.data is not None and self._target.account in account.data.locations
        return self._data.outages is not None and self._data.outages.data is not None

    @property
    def _texts(self) -> dict[str, str]:
        language = (self.hass.config.language or "en").split("-")[0]
        return _TEXTS.get(language, _TEXTS["en"])

    def _events(self) -> list[CalendarEvent]:
        now = dt_util.now()
        events = [*self._outage_events(now), *self._account_events()]
        return sorted(events, key=lambda e: e.start_datetime_local)

    def _outage_events(self, now: datetime) -> list[CalendarEvent]:
        if self._data.outages is None:
            return []
        texts = self._texts
        events = []
        for notice, partial in matching_notices(self._data.outages.data, self._target.place()):
            start, end = notice.window(now)
            if end is None:
                # Still listed, no end given: until the end of today, then extended.
                end = datetime.combine(now.date() + timedelta(days=1), time(0), now.tzinfo)
            end = max(end, start + timedelta(minutes=1))
            summary = texts.get(notice.kind, texts["notice"])
            if partial:
                summary = f"{summary} – {texts['partial']}"
            events.append(
                CalendarEvent(
                    start=start,
                    end=end,
                    summary=summary,
                    description=_describe(notice),
                    location=", ".join(notice.details.localities) or None,
                    uid=notice.url,
                )
            )
        return events

    def _account_events(self) -> list[CalendarEvent]:
        account = self._data.account
        if account is None or account.data is None or self._target.account is None:
            return []
        texts = self._texts
        events = []
        if location := account.data.locations.get(self._target.account):
            for invoice in location.invoices:
                if invoice.due_date is None:
                    continue
                issued = f"{invoice.issue_date:%d.%m.%Y}" if invoice.issue_date else "?"
                status = (
                    texts["paid"]
                    if invoice.is_paid
                    else texts["to_pay"].format(amount=invoice.outstanding, url=INVOICES_URL)
                )
                events.append(
                    CalendarEvent(
                        start=invoice.due_date,
                        end=invoice.due_date + timedelta(days=1),
                        summary=texts["due"].format(amount=invoice.amount),
                        description=f"{texts['bill'].format(number=invoice.number, issued=issued)} {status}",
                        uid=f"bill-{invoice.number}",
                    )
                )
        window = account.data.reading_windows.get(self._target.account)
        if window and window.start and window.end and window.start <= window.end:
            events.append(
                CalendarEvent(
                    start=window.start,
                    end=window.end + timedelta(days=1),
                    summary=texts["reading"],
                    description=texts["reading_how"].format(url=READINGS_URL),
                    uid=f"reading-{window.start.isoformat()}",
                )
            )
        return events

    @property
    def event(self) -> CalendarEvent | None:
        """The event going on now (an outage first), or else the next one."""
        now = dt_util.now()
        events = [e for e in self._events() if e.end_datetime_local > now]
        current = [e for e in events if e.start_datetime_local <= now]
        outages = [e for e in current if e.uid and e.uid.startswith("https://")]
        return next(iter(outages or current or events), None)

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        return [
            e
            for e in self._events()
            if e.start_datetime_local < end_date and e.end_datetime_local > start_date
        ]


def _describe(notice: Notice) -> str:
    lines = [notice.title]
    if notice.details.streets:
        lines.append(", ".join(notice.details.streets))
    lines.append(notice.url)
    return "\n".join(lines)
