"""Water outage sensors and calendars, for an account's homes and for watched addresses."""

from __future__ import annotations

import string

from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Any

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

from custom_components.casomes.const import (
    CONF_LOCALITY,
    CONF_OUTAGES,
    CONF_STREET,
    CONF_UPDATE_INTERVAL,
    DOMAIN,
)
from custom_components.casomes.calendar import _TEXTS as calendar_texts
from custom_components.casomes.coordinator import outage_store
from custom_components.casomes.diagnostics import async_get_config_entry_diagnostics
from custom_components.casomes.outages import NOTICES_URL

from .conftest import ACCOUNT, FakePortal, failure_text, notice_url, without_notices

AddEntry = Callable[..., Awaitable[MockConfigEntry]]

CLUJ_TITLE = (
    "Anunț privind întreruperea furnizării apei ca urmare a unei avarii, "
    "Sâmbătă, 5 Decembrie, valabil pentru localitatea Cluj-Napoca"
)
GILAU = notice_url("6b1409f0aee8e")


def entity_id(hass: HomeAssistant, platform: str, unique_id: str) -> str:
    found = er.async_get(hass).async_get_entity_id(platform, DOMAIN, unique_id)
    assert found, f"no {platform} {unique_id}"
    return found


def outage(hass: HomeAssistant, key: str = ACCOUNT):
    return hass.states.get(entity_id(hass, "binary_sensor", f"{key}_outage"))


def tick(hass: HomeAssistant, freezer: FrozenDateTimeFactory, delta: timedelta) -> None:
    freezer.tick(delta)
    async_fire_time_changed(hass)


async def events(hass: HomeAssistant, calendar: str, days: int = 30) -> list[dict[str, Any]]:
    response = await hass.services.async_call(
        "calendar",
        "get_events",
        {"start_date_time": "2026-11-01T00:00:00+02:00", "duration": {"days": days + 35}},
        target={"entity_id": calendar},
        blocking=True,
        return_response=True,
    )
    return response[calendar]["events"]


def notices_fetches(portal: FakePortal, aioclient_mock) -> int:
    return sum(1 for call in aioclient_mock.mock_calls if str(call[1]) == NOTICES_URL)


@pytest.fixture(autouse=True)
async def saturday_noon(bucharest, freezer: FrozenDateTimeFactory) -> None:
    """5 December 2026, 12:00: the fixture's Gilău notice is on (until 22:00)."""
    freezer.move_to("2026-12-05 12:00:00+02:00")


@pytest.fixture
def add_address(hass: HomeAssistant) -> Callable[..., Awaitable[MockConfigEntry]]:
    async def _add(locality: str = "Gilău", street: str = "Strada Padurii") -> MockConfigEntry:
        entry = MockConfigEntry(
            domain=DOMAIN,
            title=", ".join(p for p in (street, locality) if p),
            unique_id=f"address:{locality}|{street}",
            data={CONF_LOCALITY: locality, CONF_STREET: street},
        )
        entry.add_to_hass(hass)
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        return entry

    return _add


def cluj_failure(portal: FakePortal, streets: str = "Str. Exemplu, str. Alta;", restore: str = "18:00") -> str:
    return portal.add_notice(
        "aaaaaaaaaaaa1",
        CLUJ_TITLE,
        failure_text("05 Decembrie 2026", "CLUJ-NAPOCA", streets, restore),
    )


# --- an account's homes -------------------------------------------------------------


async def test_no_outage_at_home(hass: HomeAssistant, portal: FakePortal, add_entry: AddEntry) -> None:
    """The real notices are all outside Cluj-Napoca."""
    await add_entry()
    state = outage(hass)
    assert state.state == STATE_OFF
    assert state.attributes["device_class"] == "problem"
    assert state.attributes["outages"] == []
    assert state.attributes["notices_url"] == NOTICES_URL
    # On the location's device, next to the bills.
    entry = er.async_get(hass).async_get(state.entity_id)
    device = dr.async_get(hass).async_get(entry.device_id)
    assert device.name == "Apă STRADA EXEMPLU, nr. 1"
    assert state.entity_id == "binary_sensor.apa_strada_exemplu_nr_1_water_outage"


async def test_outage_at_home_until_the_restore_time(
    hass: HomeAssistant,
    aioclient_mock,
    portal: FakePortal,
    add_entry: AddEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    url = cluj_failure(portal)
    # Bills read every 48 h, so nothing but the outage's own timer updates it at 18:00.
    await add_entry({CONF_UPDATE_INTERVAL: 48})
    state = outage(hass)
    assert state.state == STATE_ON
    [current] = state.attributes["outages"]
    assert current["title"] == CLUJ_TITLE
    assert current["kind"] == "failure"
    assert current["start"] == "2026-12-05T12:00:00+02:00"  # when it was first seen
    assert current["end"] == "2026-12-05T18:00:00+02:00"  # estimated restore time
    assert current["streets"] == ["Str. Exemplu", "str. Alta"]
    assert current["partial"] is False
    assert current["url"] == url

    # Off at the restore time, without reading the notices again.
    tick(hass, freezer, timedelta(hours=5, minutes=59))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert outage(hass).state == STATE_ON
    fetches = notices_fetches(portal, aioclient_mock)
    tick(hass, freezer, timedelta(minutes=1, seconds=1))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert outage(hass).state == STATE_OFF
    assert notices_fetches(portal, aioclient_mock) == fetches


async def test_new_notice_is_picked_up(
    hass: HomeAssistant, portal: FakePortal, add_entry: AddEntry, freezer: FrozenDateTimeFactory
) -> None:
    await add_entry()
    assert outage(hass).state == STATE_OFF
    cluj_failure(portal)
    tick(hass, freezer, timedelta(minutes=30, seconds=1))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert outage(hass).state == STATE_ON


async def test_notice_taken_off_the_list(
    hass: HomeAssistant, portal: FakePortal, add_entry: AddEntry, freezer: FrozenDateTimeFactory
) -> None:
    cluj_failure(portal, restore="23:00")
    await add_entry()
    assert outage(hass).state == STATE_ON
    portal.notices_html = without_notices(portal.notices_html)
    tick(hass, freezer, timedelta(minutes=30, seconds=1))
    await hass.async_block_till_done(wait_background_tasks=True)
    # Water back before the estimate: off, but still on the calendar.
    assert outage(hass).state == STATE_OFF
    calendar = entity_id(hass, "calendar", f"{ACCOUNT}_calendar")
    assert [e["summary"] for e in await events(hass, calendar) if "outage" in e["summary"]] == [
        "Water outage (pipe failure)"
    ]


async def test_part_of_the_street(hass: HomeAssistant, portal: FakePortal, add_entry: AddEntry) -> None:
    cluj_failure(portal, streets="Str. Exemplu (intre nr. 10-40);")
    await add_entry()
    assert outage(hass).attributes["outages"][0]["partial"] is True
    calendar = entity_id(hass, "calendar", f"{ACCOUNT}_calendar")
    assert hass.states.get(calendar).attributes["message"] == (
        "Water outage (pipe failure) – may affect only part of the street"
    )


async def test_planned_works_tomorrow(
    hass: HomeAssistant, portal: FakePortal, add_entry: AddEntry, freezer: FrozenDateTimeFactory
) -> None:
    portal.add_notice(
        "aaaaaaaaaaaa2",
        "Anunț lucrări programate, Duminică, 6 Decembrie, Cluj-Napoca",
        "BULETIN INFORMATIV\n"
        "Data efectuarii lucrarii: 06 Decembrie 2026\n"
        "Localitatea/Localitatile: CLUJ-NAPOCA\n"
        "Strada/lista strazilor afectate: Strada Exemplu nr. 1-9;\n"
        "Interval orar: 09:00 - 15:00\n",
        icon="lucrari-programate.gif",
    )
    await add_entry()
    state = outage(hass)
    assert state.state == STATE_OFF
    [upcoming] = state.attributes["upcoming"]
    assert (upcoming["kind"], upcoming["start"], upcoming["end"]) == (
        "planned",
        "2026-12-06T09:00:00+02:00",
        "2026-12-06T15:00:00+02:00",
    )
    freezer.move_to("2026-12-06 09:00:01+02:00")
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert outage(hass).state == STATE_ON


async def test_calendar_of_a_home(hass: HomeAssistant, portal: FakePortal, add_entry: AddEntry) -> None:
    cluj_failure(portal)
    await add_entry()
    calendar = entity_id(hass, "calendar", f"{ACCOUNT}_calendar")
    assert calendar == "calendar.apa_strada_exemplu_nr_1_calendar"
    found = await events(hass, calendar)
    by_summary = {e["summary"]: e for e in found}
    assert by_summary["Water outage (pipe failure)"]["start"] == "2026-12-05T12:00:00+02:00"
    assert by_summary["Water outage (pipe failure)"]["location"] == "CLUJ-NAPOCA"
    bill = by_summary["Water bill due: 186.96 lei"]
    assert (bill["start"], bill["end"]) == ("2026-12-01", "2026-12-02")
    assert bill["description"] == "Bill CPO0000001, issued 16.11.2026. Paid."
    reading = by_summary["Send the water meter index"]
    assert (reading["start"], reading["end"]) == ("2026-11-30", "2026-12-10")
    # Now: the outage (it started at 12:00 today).
    assert hass.states.get(calendar).state == STATE_ON


async def test_calendar_in_romanian(hass: HomeAssistant, portal: FakePortal, add_entry: AddEntry) -> None:
    hass.config.language = "ro"
    cluj_failure(portal)
    await add_entry()
    calendar = entity_id(hass, "calendar", f"{ACCOUNT}_calendar")
    summaries = {e["summary"] for e in await events(hass, calendar)}
    assert {"Apă oprită (avarie)", "Scadență factură apă: 186.96 lei", "Autocitire index apă"} <= summaries


async def test_calendar_in_hungarian(hass: HomeAssistant, portal: FakePortal, add_entry: AddEntry) -> None:
    hass.config.language = "hu"
    cluj_failure(portal)
    await add_entry()
    calendar = entity_id(hass, "calendar", f"{ACCOUNT}_calendar")
    found = {e["summary"]: e for e in await events(hass, calendar)}
    assert {"Vízkimaradás (üzemzavar)", "Vízmérőállás bejelentése"} <= set(found)
    bill = found["Vízszámla esedékes: 186.96 lej"]
    assert bill["description"] == "CPO0000001 számú számla, kelte: 16.11.2026. Kifizetve."


def test_calendar_texts_match() -> None:
    """Every language has the same texts with the same placeholders."""
    def fields(text: str) -> set[str]:
        return {name for _, name, _, _ in string.Formatter().parse(text) if name}

    english = calendar_texts["en"]
    for language, texts in calendar_texts.items():
        assert texts.keys() == english.keys(), language
        for key, text in texts.items():
            assert fields(text) == fields(english[key]), (language, key)


async def test_outages_turned_off(
    hass: HomeAssistant, aioclient_mock, portal: FakePortal, add_entry: AddEntry
) -> None:
    entry = await add_entry()
    assert outage(hass).state == STATE_OFF
    result = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(
        result["flow_id"], {"update_interval_hours": 6, CONF_OUTAGES: False}
    )
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.outages is None
    state = hass.states.get(entity_id(hass, "binary_sensor", f"{ACCOUNT}_outage"))
    assert state is None or state.state == STATE_UNAVAILABLE
    # The calendar keeps the bills.
    calendar = entity_id(hass, "calendar", f"{ACCOUNT}_calendar")
    assert any("bill" in e["summary"] for e in await events(hass, calendar))


# --- a watched address ---------------------------------------------------------------


async def test_watched_address(
    hass: HomeAssistant, aioclient_mock, portal: FakePortal, add_address
) -> None:
    entry = await add_address()
    state = outage(hass, entry.unique_id)
    assert state.entity_id == "binary_sensor.apa_strada_padurii_gilau_water_outage"
    assert state.state == STATE_ON
    assert state.attributes["outages"][0]["end"] == "2026-12-05T22:00:00+02:00"
    device = dr.async_get(hass).async_get_device({(DOMAIN, entry.unique_id)})
    assert device.model == "Adresă urmărită"
    calendar = entity_id(hass, "calendar", f"{entry.unique_id}_calendar")
    assert [e["summary"] for e in await events(hass, calendar)] == ["Water outage (pipe failure)"]
    assert portal.login_posts == 0


async def test_watched_locality(hass: HomeAssistant, portal: FakePortal, add_address) -> None:
    """Without a street: any outage in the locality, flagged as maybe not ours."""
    entry = await add_address("Gilău", "")
    state = outage(hass, entry.unique_id)
    assert state.state == STATE_ON
    assert state.attributes["outages"][0]["partial"] is True


async def test_notices_are_read_once_for_all_entries(
    hass: HomeAssistant,
    aioclient_mock,
    portal: FakePortal,
    add_entry: AddEntry,
    add_address,
    freezer: FrozenDateTimeFactory,
) -> None:
    await add_entry()
    await add_address()
    await add_address("Câmpenești", "Str. Saturn")
    assert notices_fetches(portal, aioclient_mock) == 1
    assert sorted(portal.notice_downloads) == sorted(portal.notice_pdfs)
    tick(hass, freezer, timedelta(minutes=30, seconds=1))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert notices_fetches(portal, aioclient_mock) == 2
    assert len(portal.notice_downloads) == 5  # each PDF once


async def test_pdfs_are_not_downloaded_again_after_a_restart(
    hass: HomeAssistant, portal: FakePortal, add_address
) -> None:
    entry = await add_address()
    assert len(portal.notice_downloads) == 5
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert len(portal.notice_downloads) == 5
    assert outage(hass, entry.unique_id).state == STATE_ON


async def test_unreadable_notice_uses_its_title(hass: HomeAssistant, portal: FakePortal, add_address) -> None:
    portal.notice_pdfs[GILAU] = b"<html>not a pdf</html>"
    entry = await add_address()
    # The title says Gilău and the day; without the street list, all of Gilău.
    state = outage(hass, entry.unique_id)
    assert state.state == STATE_ON
    assert state.attributes["outages"][0]["streets"] == []
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    gilau = next(n for n in diagnostics["outages"]["notices"] if "Gilău" in n["title"])
    assert gilau["error"] == "the download is not a PDF"


async def test_notices_down_at_startup(
    hass: HomeAssistant, portal: FakePortal, add_entry: AddEntry, freezer: FrozenDateTimeFactory
) -> None:
    portal.notices_status = 503
    entry = await add_entry()
    # The bills don't depend on the notices.
    assert entry.state is ConfigEntryState.LOADED
    assert outage(hass).state == STATE_UNAVAILABLE
    portal.notices_status = None
    tick(hass, freezer, timedelta(minutes=30, seconds=1))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert outage(hass).state == STATE_OFF


async def test_notices_down_later_keeps_the_last(
    hass: HomeAssistant, portal: FakePortal, add_address, freezer: FrozenDateTimeFactory
) -> None:
    entry = await add_address()
    portal.notices_status = 503
    tick(hass, freezer, timedelta(minutes=30, seconds=1))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert outage(hass, entry.unique_id).state == STATE_ON


async def test_removing_the_last_entry_forgets_the_notices(
    hass: HomeAssistant, portal: FakePortal, add_entry: AddEntry, add_address
) -> None:
    account = await add_entry()
    address = await add_address()
    assert await outage_store(hass).async_load()
    assert await hass.config_entries.async_remove(account.entry_id)
    await hass.async_block_till_done()
    assert await outage_store(hass).async_load()  # still used by the address
    assert await hass.config_entries.async_remove(address.entry_id)
    await hass.async_block_till_done()
    assert await outage_store(hass).async_load() is None


async def test_diagnostics_of_a_watched_address(
    hass: HomeAssistant, portal: FakePortal, add_address
) -> None:
    entry = await add_address()
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert diagnostics["entry"]["data"] == {CONF_LOCALITY: "Gilău", CONF_STREET: "**REDACTED**"}
    assert diagnostics["outages"]["last_check_ok"] is True
    assert len(diagnostics["outages"]["notices"]) == 5
    assert diagnostics["outages"]["matching"] == [{"has_place": True, "notices": 1}]
    assert "locations" not in diagnostics
