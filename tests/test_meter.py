"""Meter readings from the bill PDFs: sensors, download-once, history."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from custom_components.casomes.api import CasomesClient, CasomesUnexpectedPageError
from custom_components.casomes.const import DEFAULT_UPDATE_INTERVAL_HOURS, DOMAIN
from custom_components.casomes.coordinator import BILL_READER_VERSION, bill_store
from custom_components.casomes.parser import Invoice

from .conftest import ACCOUNT, EMAIL, PASSWORD, FakePortal, load_fixture, make_pdf, pdf_url

AddEntry = Callable[..., Awaitable[MockConfigEntry]]


def state(hass: HomeAssistant, key: str):
    entity_id = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{ACCOUNT}_{key}")
    assert entity_id
    return hass.states.get(entity_id)


@pytest.fixture(autouse=True)
async def december(bucharest, freezer: FrozenDateTimeFactory) -> None:
    freezer.move_to("2026-12-05 10:00:00+02:00")


async def test_meter_sensors(hass: HomeAssistant, portal: FakePortal, add_entry: AddEntry) -> None:
    await add_entry()
    index = state(hass, "meter_index")
    assert index.state == "41"
    assert index.attributes["unit_of_measurement"] == "m³"
    assert index.attributes["device_class"] == "water"
    # No state_class: the history comes from the bills, see statistic_id.
    assert "state_class" not in index.attributes
    assert index.attributes["previous_index"] == 31
    assert index.attributes["read_on"] == "2026-11-10"
    assert index.attributes["period_start"] == "2026-10-13"
    assert index.attributes["reading_type"] == "Citit"
    assert index.attributes["invoice"] == "CPO0000001"
    assert index.attributes["meter"] == "I26BA000001"
    assert index.attributes["statistic_id"] == f"casomes:water_{ACCOUNT}"
    assert state(hass, "latest_consumption").state == "10"


async def test_each_pdf_is_downloaded_once(
    hass: HomeAssistant,
    portal: FakePortal,
    add_entry: AddEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    entry = await add_entry()
    assert sorted(portal.pdf_downloads) == sorted(portal.pdfs)

    # Later checks don't download them again...
    freezer.tick(timedelta(hours=DEFAULT_UPDATE_INTERVAL_HOURS, seconds=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    # ...nor after a restart (reload), thanks to .storage.
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert len(portal.pdf_downloads) == 14
    assert state(hass, "meter_index").state == "41"


async def test_new_bill_is_downloaded(
    hass: HomeAssistant,
    portal: FakePortal,
    add_entry: AddEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    # At first the newest bill has no PDF link (e.g. not yet available).
    html = portal.pages["https://mycas.casomes.ro/cont/facturi"]
    portal.pages["https://mycas.casomes.ro/cont/facturi"] = html.replace(
        pdf_url(1), "https://mycas.casomes.ro/cont/facturi"
    )
    await add_entry()
    assert pdf_url(1) not in portal.pdf_downloads
    assert state(hass, "meter_index").state == "31"  # from bill 2

    portal.pages["https://mycas.casomes.ro/cont/facturi"] = html
    freezer.tick(timedelta(hours=DEFAULT_UPDATE_INTERVAL_HOURS, seconds=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert portal.pdf_downloads.count(pdf_url(1)) == 1
    assert state(hass, "meter_index").state == "41"


async def test_unreadable_bill_is_not_downloaded_again(
    hass: HomeAssistant,
    portal: FakePortal,
    add_entry: AddEntry,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
) -> None:
    portal.pdfs[pdf_url(1)] = make_pdf("Factura fara tabel")
    entry = await add_entry()
    assert "could not read the meter readings on bill CPO0000001" in caplog.text
    # The bills still show, and the meter comes from the newest readable bill.
    assert entry.state is ConfigEntryState.LOADED
    assert state(hass, "meter_index").state == "31"

    freezer.tick(timedelta(hours=DEFAULT_UPDATE_INTERVAL_HOURS, seconds=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert portal.pdf_downloads.count(pdf_url(1)) == 1

    stored = await bill_store(hass, entry.entry_id).async_load()
    assert stored["bills"]["CPO0000001"]["reader"] == BILL_READER_VERSION
    assert "no meter table" in stored["bills"]["CPO0000001"]["error"]


async def test_pdf_download_failure_is_retried(
    hass: HomeAssistant,
    portal: FakePortal,
    add_entry: AddEntry,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
) -> None:
    portal.status[pdf_url(1)] = 503
    entry = await add_entry()
    assert entry.state is ConfigEntryState.LOADED
    assert "could not download a bill PDF, will try again later" in caplog.text
    assert state(hass, "meter_index").state == STATE_UNKNOWN
    # The bills themselves are there.
    assert float(state(hass, "latest_invoice_amount").state) == 186.96

    del portal.status[pdf_url(1)]
    freezer.tick(timedelta(hours=DEFAULT_UPDATE_INTERVAL_HOURS, seconds=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert state(hass, "meter_index").state == "41"
    assert len(set(portal.pdf_downloads)) == 14


async def test_account_without_electronic_bills(
    hass: HomeAssistant, portal: FakePortal, add_entry: AddEntry
) -> None:
    """Without e-invoice the bills page has no PDF links: no meter, no error."""
    html = portal.pages["https://mycas.casomes.ro/cont/facturi"]
    for n in range(1, 15):
        html = html.replace(pdf_url(n), "https://mycas.casomes.ro/cont/facturi")
    portal.pages["https://mycas.casomes.ro/cont/facturi"] = html
    entry = await add_entry()
    assert entry.state is ConfigEntryState.LOADED
    assert portal.pdf_downloads == []
    assert state(hass, "meter_index").state == STATE_UNKNOWN


async def test_removing_the_entry_forgets_the_readings(
    hass: HomeAssistant, portal: FakePortal, add_entry: AddEntry
) -> None:
    entry = await add_entry()
    assert await bill_store(hass, entry.entry_id).async_load()
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert await bill_store(hass, entry.entry_id).async_load() is None


async def test_client_only_fetches_listed_pdfs(hass: HomeAssistant, portal: FakePortal) -> None:
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    client = CasomesClient(async_get_clientsession(hass), EMAIL, PASSWORD)
    data = await client.async_get_data()
    latest = data.locations[ACCOUNT].invoices[0]
    assert (await client.async_get_bill(latest)).current.index == 41

    stranger = Invoice(
        "X1", None, None, latest.amount, latest.paid, "", pdf_url=pdf_url(1) + "x"
    )
    with pytest.raises(CasomesUnexpectedPageError, match="no PDF link"):
        await client.async_get_bill(stranger)


async def test_pdf_of_another_bill_is_rejected(
    hass: HomeAssistant, portal: FakePortal
) -> None:
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    portal.pdfs[pdf_url(1)] = make_pdf(load_fixture("factura.txt").replace("CPO0000001", "CPO9"))
    client = CasomesClient(async_get_clientsession(hass), EMAIL, PASSWORD)
    data = await client.async_get_data()
    with pytest.raises(CasomesUnexpectedPageError, match="got CPO9"):
        await client.async_get_bill(data.locations[ACCOUNT].invoices[0])

