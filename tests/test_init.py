"""Setting up an account and the entities it creates."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

from custom_components.casomes.api import INVOICES_URL, READINGS_URL
from custom_components.casomes.const import (
    CONF_OUTAGES,
    CONF_UPDATE_INTERVAL,
    DEFAULT_UPDATE_INTERVAL_HOURS,
    DOMAIN,
)

from .conftest import ACCOUNT, FakePortal, with_paid, with_second_location

AddEntry = Callable[..., Awaitable[MockConfigEntry]]


def state(hass: HomeAssistant, platform: str, key: str, account: str = ACCOUNT):
    entity_id = er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"{account}_{key}")
    assert entity_id, f"no {platform} {key}"
    return hass.states.get(entity_id)


def tick(hass: HomeAssistant, freezer: FrozenDateTimeFactory, delta: timedelta) -> None:
    freezer.tick(delta)
    async_fire_time_changed(hass)


@pytest.fixture(autouse=True)
async def in_reading_window(bucharest, freezer: FrozenDateTimeFactory) -> None:
    """5 December 2026: inside the fixture's reading window (30.11-09.12)."""
    freezer.move_to("2026-12-05 10:00:00+02:00")


async def test_all_paid(hass: HomeAssistant, portal: FakePortal, add_entry: AddEntry) -> None:
    entry = await add_entry()
    assert entry.state is ConfigEntryState.LOADED

    amount_due = state(hass, "sensor", "amount_due")
    assert float(amount_due.state) == 0
    assert amount_due.attributes["unit_of_measurement"] == "RON"
    assert amount_due.attributes["unpaid_invoices"] == []
    assert state(hass, "sensor", "unpaid_invoices").state == "0"
    assert state(hass, "sensor", "next_due_date").state == STATE_UNKNOWN

    latest = state(hass, "sensor", "latest_invoice_amount")
    assert float(latest.state) == 186.96
    assert latest.attributes["number"] == "CPO0000001"
    assert latest.attributes["status"] == "Incasat"
    assert state(hass, "sensor", "latest_invoice_issue_date").state == "2026-11-16"
    assert state(hass, "sensor", "latest_invoice_due_date").state == "2026-12-01"

    assert state(hass, "sensor", "reading_window_start").state == "2026-11-30"
    assert state(hass, "sensor", "reading_window_end").state == "2026-12-09"
    assert state(hass, "binary_sensor", "reading_window_open").state == STATE_ON
    assert state(hass, "binary_sensor", "unpaid").state == STATE_OFF
    assert state(hass, "binary_sensor", "overdue").state == STATE_OFF


async def test_entity_names(hass: HomeAssistant, portal: FakePortal, add_entry: AddEntry) -> None:
    await add_entry()
    device = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, ACCOUNT)})
    assert device is not None
    assert device.name == "Apă STRADA EXEMPLU, nr. 1"
    assert device.serial_number == ACCOUNT
    assert state(hass, "sensor", "amount_due").entity_id == (
        "sensor.apa_strada_exemplu_nr_1_amount_due"
    )
    assert state(hass, "binary_sensor", "unpaid").name == "Apă STRADA EXEMPLU, nr. 1 Unpaid bills"


async def test_unpaid_then_overdue(
    hass: HomeAssistant,
    aioclient_mock,
    portal: FakePortal,
    add_entry: AddEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    # The newest bill (due 01.12) unpaid, checked on 30.11.
    freezer.move_to("2026-11-30 10:00:00+02:00")
    portal.pages[INVOICES_URL] = with_paid(portal.pages[INVOICES_URL], 0, "0.00 lei")
    await add_entry({CONF_UPDATE_INTERVAL: 48})

    assert float(state(hass, "sensor", "amount_due").state) == 186.96
    assert state(hass, "sensor", "unpaid_invoices").state == "1"
    assert state(hass, "sensor", "next_due_date").state == "2026-12-01"
    assert state(hass, "binary_sensor", "unpaid").state == STATE_ON
    assert state(hass, "binary_sensor", "overdue").state == STATE_OFF
    [unpaid] = state(hass, "sensor", "amount_due").attributes["unpaid_invoices"]
    assert unpaid["number"] == "CPO0000001"
    assert unpaid["outstanding"] == 186.96
    # Where to pay: the portal's bills page (the integration never pays).
    assert state(hass, "sensor", "amount_due").attributes["pay_url"] == INVOICES_URL
    assert state(hass, "binary_sensor", "unpaid").attributes["pay_url"] == INVOICES_URL
    assert state(hass, "binary_sensor", "overdue").attributes["pay_url"] == INVOICES_URL
    calendar = er.async_get(hass).async_get_entity_id("calendar", DOMAIN, f"{ACCOUNT}_calendar")
    events = await hass.services.async_call(
        "calendar",
        "get_events",
        {"start_date_time": "2026-12-01T00:00:00+02:00", "duration": {"days": 1}},
        target={"entity_id": calendar},
        blocking=True,
        return_response=True,
    )
    [due] = [e for e in events[calendar]["events"] if e["summary"].startswith("Water bill due")]
    assert due["description"] == (
        "Bill CPO0000001, issued 16.11.2026. Left to pay: 186.96 lei. "
        "Pay on the portal: https://mycas.casomes.ro/cont/facturi"
    )

    # Due today is not overdue yet...
    freezer.move_to("2026-12-01 23:59:00+02:00")
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert state(hass, "binary_sensor", "overdue").state == STATE_OFF

    # ...but just after midnight it is, without the portal being read again.
    requests = portal.portal_requests()
    freezer.move_to("2026-12-02 00:00:06+02:00")
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert state(hass, "binary_sensor", "overdue").state == STATE_ON
    assert portal.portal_requests() == requests


async def test_reading_window_closes_at_midnight(
    hass: HomeAssistant,
    aioclient_mock,
    portal: FakePortal,
    add_entry: AddEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    await add_entry({CONF_UPDATE_INTERVAL: 48})
    freezer.move_to("2026-12-09 23:59:00+02:00")
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert state(hass, "binary_sensor", "reading_window_open").state == STATE_ON

    requests = portal.portal_requests()
    freezer.move_to("2026-12-10 00:00:06+02:00")
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert state(hass, "binary_sensor", "reading_window_open").state == STATE_OFF
    assert portal.portal_requests() == requests


async def test_no_reading_window(
    hass: HomeAssistant, portal: FakePortal, add_entry: AddEntry
) -> None:
    portal.status[READINGS_URL] = 500
    await add_entry()
    assert state(hass, "sensor", "reading_window_end").state == STATE_UNKNOWN
    assert state(hass, "binary_sensor", "reading_window_open").state == STATE_UNKNOWN
    # The bills still show.
    assert float(state(hass, "sensor", "latest_invoice_amount").state) == 186.96


async def test_two_locations(hass: HomeAssistant, portal: FakePortal, add_entry: AddEntry) -> None:
    portal.pages[INVOICES_URL] = with_second_location(portal.pages[INVOICES_URL])
    await add_entry()
    devices = dr.async_entries_for_config_entry(
        dr.async_get(hass), hass.config_entries.async_entries(DOMAIN)[0].entry_id
    )
    assert sorted(d.name for d in devices) == [
        "Apă STRADA A DOUA, nr. 2",
        "Apă STRADA EXEMPLU, nr. 1",
    ]
    # The second location has no reading window on the fixture page.
    second = "230000000002"
    assert state(hass, "binary_sensor", "reading_window_open", second).state == STATE_UNKNOWN
    assert float(state(hass, "sensor", "latest_invoice_amount", second).state) == 186.96


async def test_portal_down_at_startup_retries(
    hass: HomeAssistant, portal: FakePortal, add_entry: AddEntry
) -> None:
    portal.exc = TimeoutError()
    entry = await add_entry()
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_portal_down_later_keeps_last_bills(
    hass: HomeAssistant,
    portal: FakePortal,
    add_entry: AddEntry,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
) -> None:
    entry = await add_entry()
    coordinator = entry.runtime_data.account

    portal.exc = TimeoutError()
    tick(hass, freezer, timedelta(hours=DEFAULT_UPDATE_INTERVAL_HOURS, seconds=1))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert not coordinator.last_update_success
    assert coordinator.degraded
    assert coordinator.update_interval == timedelta(minutes=30)
    assert float(state(hass, "sensor", "latest_invoice_amount").state) == 186.96
    assert "Showing the last known bills" in caplog.text

    portal.exc = None
    tick(hass, freezer, timedelta(minutes=30, seconds=1))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert coordinator.last_update_success
    assert not coordinator.degraded
    assert coordinator.update_interval == timedelta(hours=DEFAULT_UPDATE_INTERVAL_HOURS)


async def test_rejected_password_asks_to_log_in_again(
    hass: HomeAssistant,
    portal: FakePortal,
    add_entry: AddEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    entry = await add_entry()
    portal.expire_sessions()
    portal.password = "changed-on-the-portal"
    tick(hass, freezer, timedelta(hours=DEFAULT_UPDATE_INTERVAL_HOURS, seconds=1))
    await hass.async_block_till_done(wait_background_tasks=True)

    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [f["context"]["source"] for f in flows] == [SOURCE_REAUTH]
    posts = portal.login_posts
    # Polling stops: no more login attempts with the old password.
    tick(hass, freezer, timedelta(hours=12))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert portal.login_posts == posts
    assert entry.state is ConfigEntryState.LOADED


async def test_options_change_the_interval(
    hass: HomeAssistant, portal: FakePortal, add_entry: AddEntry
) -> None:
    entry = await add_entry()
    result = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_UPDATE_INTERVAL: 12}
    )
    await hass.async_block_till_done()
    assert entry.options == {CONF_UPDATE_INTERVAL: 12, CONF_OUTAGES: True}
    assert entry.runtime_data.account.update_interval == timedelta(hours=12)


async def test_unload(hass: HomeAssistant, portal: FakePortal, add_entry: AddEntry) -> None:
    entry = await add_entry()
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED
