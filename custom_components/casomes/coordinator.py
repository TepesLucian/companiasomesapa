"""Data update coordinator for Compania de Apă Someș (myCAS)."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
import logging
from typing import Any

import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    TimestampDataUpdateCoordinator,
    UpdateFailed,
)
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from . import statistics
from .api import (
    CasomesAuthError,
    CasomesClient,
    CasomesConnectionError,
    CasomesError,
    CasomesUnexpectedPageError,
    NoticesClient,
)
from .bill import BillDetails
from .const import DOMAIN, ISSUES_URL, update_interval
from .outages import ListedNotice, Notice, NoticeDetails, parse_notice
from .parser import AccountData, Location

_LOGGER = logging.getLogger(__name__)

# After a failed check, try again this soon instead of waiting a whole interval.
RETRY_INTERVAL = timedelta(minutes=30)
STORAGE_VERSION = 1
# Bump when bill reading improves: bills that couldn't be read are tried again.
BILL_READER_VERSION = 1
# At most this many bills per location are downloaded to fill in the history.
BACKFILL_BILLS = 24

# How often the outage notices are read, and how long ended ones are kept (for the calendar).
OUTAGE_INTERVAL = timedelta(minutes=30)
KEEP_ENDED_NOTICES = timedelta(days=60)
# Bump when notice reading improves: notices read from their title only are read again.
NOTICE_READER_VERSION = 1


@dataclass
class CasomesData:
    """What an entry runs: an account (bills) and/or the shared outage notices."""

    account: CasomesCoordinator | None
    outages: OutageCoordinator | None
    platforms: list[Platform] = field(default_factory=list)


type CasomesConfigEntry = ConfigEntry[CasomesData]


def create_session(hass: HomeAssistant, *, auto_cleanup: bool = True) -> aiohttp.ClientSession:
    """A session of its own, without a shared cookie jar: the client keeps the
    portal's cookies itself, separately for each account (and the notices
    need none).

    Created during entry setup, Home Assistant detaches it when the entry unloads.
    """
    return async_create_clientsession(
        hass, auto_cleanup=auto_cleanup, cookie_jar=aiohttp.DummyCookieJar()
    )


def bill_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    """Meter readings already read from bill PDFs, so each PDF is downloaded once."""
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}.bills")


REPORT_HINT = (
    "The page may have changed; please report it at "
    f"{ISSUES_URL} with the diagnostics attached"
)
NOTICES_ISSUE = "notices_changed"


def portal_issue(entry_id: str) -> str:
    return f"portal_changed_{entry_id}"


def report_changed_page(
    hass: HomeAssistant, issue_id: str, translation_key: str, title: str, err: Exception
) -> None:
    """A page doesn't look as expected: not an outage, so say so where it's seen.

    Home Assistant logs a failed check once (and a failed setup only at debug
    level), so this logs a warning and opens a Repairs issue that stays until
    the page reads correctly again.
    """
    if ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is None:
        _LOGGER.warning("%s: %s. %s", title, err, REPORT_HINT)
    ir.async_create_issue(
        hass,
        DOMAIN,
        issue_id,
        is_fixable=False,
        is_persistent=False,
        severity=ir.IssueSeverity.ERROR,
        learn_more_url=ISSUES_URL,
        translation_key=translation_key,
        translation_placeholders={"title": title, "reason": str(err), "issues_url": ISSUES_URL},
    )


def page_reads_again(hass: HomeAssistant, issue_id: str, title: str) -> None:
    if ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is not None:
        _LOGGER.info("%s: the page reads correctly again", title)
        ir.async_delete_issue(hass, DOMAIN, issue_id)


def outage_store(hass: HomeAssistant) -> Store[dict[str, Any]]:
    """Notices already read (shared by all entries), so each PDF is downloaded once."""
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}.outages")


class CasomesCoordinator(TimestampDataUpdateCoordinator[AccountData]):
    """Read the portal every few hours.

    When the portal can't be reached, the entities keep the last known values
    (bills change once a month) and the portal is asked again after
    RETRY_INTERVAL. A rejected password stops polling and asks the user to log
    in again, so a changed password can't get the account locked.

    Each bill's PDF is downloaded once, when the bill first appears, for the
    meter readings on it.
    """

    config_entry: CasomesConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: CasomesConfigEntry, client: CasomesClient
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{entry.title} myCAS",
            update_interval=update_interval(entry.options),
        )
        self.client = client
        # True while showing the last known data after a failure.
        self.degraded = False
        self._store = bill_store(hass, entry.entry_id)
        # Invoice number -> {"account", "bill"} or {"account", "error", "reader"}.
        self._bills: dict[str, dict[str, Any]] = {}
        self._imported: set[str] = set()

    @property
    def configured_interval(self) -> timedelta:
        return update_interval(self.config_entry.options)

    async def _async_setup(self) -> None:
        stored = await self._store.async_load()
        if stored and isinstance(stored.get("bills"), dict):
            self._bills = stored["bills"]

    async def _async_update_data(self) -> AccountData:
        try:
            data = await self.client.async_get_data()
        except CasomesAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except CasomesError as err:
            if isinstance(err, CasomesUnexpectedPageError):
                report_changed_page(
                    self.hass,
                    portal_issue(self.config_entry.entry_id),
                    "portal_changed",
                    self.config_entry.title,
                    err,
                )
            retry = min(RETRY_INTERVAL, self.configured_interval)
            self.update_interval = retry
            if self.data is None:
                # Nothing to show yet: Home Assistant retries the setup by itself.
                raise UpdateFailed(str(err)) from err
            self.degraded = True
            raise UpdateFailed(
                f"{err}. Showing the last known bills; next try in "
                f"{int(retry.total_seconds() // 60)} minutes"
            ) from err

        page_reads_again(
            self.hass, portal_issue(self.config_entry.entry_id), self.config_entry.title
        )
        if self.degraded:
            _LOGGER.info("%s: the portal answers again", self.config_entry.title)
            self.degraded = False
        self.update_interval = self.configured_interval
        if not data.locations:
            _LOGGER.warning(
                "%s: the bills page lists no locations. Add one under Locatii on the portal",
                self.config_entry.title,
            )

        await self._read_new_bills(data)
        for account, location in data.locations.items():
            bills = self.bills_of(account)
            if bills:
                data.bills[account] = bills[-1]
            self._import_statistics(account, location, bills)
        return data

    def unreadable_bills(self, account: str) -> list[str]:
        """Why bills of a location couldn't be read (for diagnostics)."""
        return [
            item["error"]
            for item in self._bills.values()
            if item.get("account") == account and "error" in item
        ]

    def bills_of(self, account: str) -> list[BillDetails]:
        """The bills of a location read so far, oldest reading first."""
        bills = [
            BillDetails.from_json(item["bill"])
            for item in self._bills.values()
            if item.get("account") == account and "bill" in item
        ]
        return sorted(
            (b for b in bills if b.current and b.current.period_end),
            key=lambda b: b.current.period_end,  # type: ignore[union-attr]
        )

    async def _read_new_bills(self, data: AccountData) -> None:
        """Download the PDFs of bills not read yet, newest first."""
        changed = False
        try:
            for account, location in data.locations.items():
                for invoice in location.invoices[:BACKFILL_BILLS]:
                    if invoice.pdf_url is None or self._known(invoice.number):
                        continue
                    try:
                        bill = await self.client.async_get_bill(invoice)
                    except (CasomesAuthError, CasomesConnectionError):
                        raise
                    except CasomesError as err:
                        _LOGGER.warning(
                            "%s: could not read the meter readings on bill %s: %s. "
                            "The bill still shows. If newer bills can't be read either, %s",
                            self.config_entry.title,
                            invoice.number,
                            err,
                            REPORT_HINT[0].lower() + REPORT_HINT[1:],
                        )
                        self._bills[invoice.number] = {
                            "account": account,
                            "error": str(err),
                            "reader": BILL_READER_VERSION,
                        }
                    else:
                        _LOGGER.debug("Read bill %s: %s", invoice.number, bill)
                        self._bills[invoice.number] = {"account": account, "bill": bill.to_json()}
                    changed = True
        except CasomesAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except CasomesConnectionError as err:
            # The bills themselves were read; the PDFs are tried again next time.
            _LOGGER.warning(
                "%s: could not download a bill PDF, will try again later: %s",
                self.config_entry.title,
                err,
            )
        finally:
            if changed:
                self._imported.clear()
                await self._store.async_save({"bills": self._bills})

    def _known(self, number: str) -> bool:
        item = self._bills.get(number)
        if item is None:
            return False
        return "bill" in item or item.get("reader") == BILL_READER_VERSION

    def _import_statistics(
        self, account: str, location: Location, bills: list[BillDetails]
    ) -> None:
        """Add the readings to the recorder (again, if a bill was added)."""
        if account in self._imported or not bills:
            return
        if statistics.async_import(self.hass, account, f"{location.device_name} contor", bills):
            self._imported.add(account)


class OutageCoordinator(DataUpdateCoordinator[dict[str, Notice]]):
    """The outage notices, read every 30 minutes; shared by all entries.

    Each notice's PDF is downloaded once. Notices that left the list are kept
    for KEEP_ENDED_NOTICES, so past outages stay on the calendars. When the
    page can't be read, the last known notices stay.
    """

    def __init__(self, hass: HomeAssistant, client: NoticesClient) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=None,
            name="Compania de Apă Someș outage notices",
            update_interval=OUTAGE_INTERVAL,
        )
        self.client = client
        self._store = outage_store(hass)
        self._notices: dict[str, Notice] = {}
        self._loaded = False

    async def _async_update_data(self) -> dict[str, Notice]:
        if not self._loaded:
            self._loaded = True
            stored = await self._store.async_load()
            if stored and isinstance(stored.get("notices"), list):
                for item in stored["notices"]:
                    try:
                        notice = Notice.from_json(item)
                    except (KeyError, TypeError, ValueError):
                        continue
                    self._notices[notice.url] = notice

        try:
            listed = await self.client.async_get_notices()
        except CasomesError as err:
            if isinstance(err, CasomesUnexpectedPageError):
                report_changed_page(
                    self.hass, NOTICES_ISSUE, "notices_changed", "Outage notices", err
                )
            if self.data is None and self._notices:
                _LOGGER.warning("Could not read the outage notices, showing the last known: %s", err)
                return dict(self._notices)
            raise UpdateFailed(f"Could not read the outage notices: {err}") from err

        page_reads_again(self.hass, NOTICES_ISSUE, "Outage notices")
        now = dt_util.utcnow()
        changed = False
        listed_urls = {n.url for n in listed}
        for item in listed:
            known = self._notices.get(item.url)
            if known is None or known.retry:
                self._notices[item.url] = await self._read(item, known, now)
                changed = True
            else:
                if not known.listed or known.title != item.title:
                    changed = True
                self._notices[item.url] = known.seen_again(item, now)
        for url, notice in list(self._notices.items()):
            if url in listed_urls:
                continue
            if notice.listed:
                self._notices[url] = replace(notice, listed=False)
                changed = True
            elif now - notice.last_seen > KEEP_ENDED_NOTICES:
                del self._notices[url]
                changed = True
        if changed:
            await self._store.async_save(
                {
                    "reader": NOTICE_READER_VERSION,
                    "notices": [n.to_json() for n in self._notices.values()],
                }
            )
        return dict(self._notices)

    async def _read(
        self, item: ListedNotice, known: Notice | None, now: datetime
    ) -> Notice:
        """Download and read a new notice's PDF; fall back to its title."""
        first_seen = known.first_seen if known else now
        seen_day: date = dt_util.as_local(first_seen).date()
        error: str | None = None
        retry = False
        text = ""
        try:
            text = await self.client.async_get_notice_text(item.url)
        except CasomesConnectionError as err:
            error, retry = str(err), True
            _LOGGER.debug("Could not download notice %s, will try again: %s", item.url, err)
        except CasomesError as err:
            error = str(err)
            _LOGGER.warning(
                "Could not read the outage notice %r: %s. Its title is used instead", item.title, err
            )
        details: NoticeDetails = parse_notice(text, item.title, seen_day)
        return Notice(
            url=item.url,
            title=item.title,
            kind=item.kind,
            first_seen=first_seen,
            last_seen=now,
            listed=True,
            details=details,
            error=error,
            retry=retry,
        )


@dataclass
class _OutageHub:
    coordinator: OutageCoordinator
    session: aiohttp.ClientSession
    first_refresh: asyncio.Task[None]
    users: set[str] = field(default_factory=set)


DATA_OUTAGES: HassKey[_OutageHub] = HassKey(f"{DOMAIN}_outages")


async def async_use_outages(hass: HomeAssistant, entry_id: str) -> OutageCoordinator:
    """The shared outage coordinator, started by the first entry that needs it."""
    hub = hass.data.get(DATA_OUTAGES)
    if hub is None:
        # Not tied to one entry: detached when the last entry stops using it.
        session = create_session(hass, auto_cleanup=False)
        coordinator = OutageCoordinator(hass, NoticesClient(session))
        hub = _OutageHub(
            coordinator=coordinator,
            session=session,
            first_refresh=hass.async_create_task(
                coordinator.async_refresh(), "casomes outage notices", eager_start=True
            ),
        )
        hass.data[DATA_OUTAGES] = hub
    hub.users.add(entry_id)
    await asyncio.shield(hub.first_refresh)
    return hub.coordinator


async def async_release_outages(hass: HomeAssistant, entry_id: str) -> None:
    """An entry no longer needs the notices; stop reading them after the last one."""
    hub = hass.data.get(DATA_OUTAGES)
    if hub is None:
        return
    hub.users.discard(entry_id)
    if not hub.users:
        ir.async_delete_issue(hass, DOMAIN, NOTICES_ISSUE)
        del hass.data[DATA_OUTAGES]
        await hub.coordinator.async_shutdown()
        hub.session.detach()
