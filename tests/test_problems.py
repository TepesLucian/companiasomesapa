"""What the user sees when something goes wrong: log lines and Repairs issues.

A page that no longer looks as expected (the portal changed) is told apart
from a portal that is down or a password that stopped working.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import timedelta
import logging

import aiohttp
from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from custom_components.casomes.api import INVOICES_URL
from custom_components.casomes.const import DEFAULT_UPDATE_INTERVAL_HOURS, DOMAIN, ISSUES_URL
from custom_components.casomes.coordinator import NOTICES_ISSUE, portal_issue

from .conftest import FakePortal

AddEntry = Callable[..., Awaitable[MockConfigEntry]]


@pytest.fixture(autouse=True)
async def saturday(bucharest, freezer: FrozenDateTimeFactory) -> None:
    freezer.move_to("2026-12-05 12:00:00+02:00")


async def later(hass: HomeAssistant, freezer: FrozenDateTimeFactory, delta: timedelta) -> None:
    freezer.tick(delta)
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)


def rename_column(portal: FakePortal) -> str:
    original = portal.pages[INVOICES_URL]
    portal.pages[INVOICES_URL] = original.replace("Data scadenta", "Scadenta noua")
    return original


def warnings(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        r.getMessage()
        for r in caplog.records
        if r.levelno == logging.WARNING and r.name.startswith("custom_components.casomes")
    ]


async def test_changed_portal_page(
    hass: HomeAssistant,
    portal: FakePortal,
    add_entry: AddEntry,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
) -> None:
    entry = await add_entry()
    original = rename_column(portal)
    await later(hass, freezer, timedelta(hours=DEFAULT_UPDATE_INTERVAL_HOURS, seconds=1))

    issue = ir.async_get(hass).async_get_issue(DOMAIN, portal_issue(entry.entry_id))
    assert issue is not None
    assert issue.translation_key == "portal_changed"
    assert "no 'data scadenta' column" in issue.translation_placeholders["reason"]
    assert issue.learn_more_url == ISSUES_URL
    [warning] = warnings(caplog)
    assert "no 'data scadenta' column" in warning
    assert f"please report it at {ISSUES_URL}" in warning

    # Still broken half an hour later: the issue stays, no second warning.
    await later(hass, freezer, timedelta(minutes=30, seconds=1))
    assert len(warnings(caplog)) == 1
    assert ir.async_get(hass).async_get_issue(DOMAIN, portal_issue(entry.entry_id))

    # Fixed: the issue goes away by itself.
    portal.pages[INVOICES_URL] = original
    await later(hass, freezer, timedelta(minutes=30, seconds=1))
    assert ir.async_get(hass).async_get_issue(DOMAIN, portal_issue(entry.entry_id)) is None
    assert "the page reads correctly again" in caplog.text


async def test_changed_portal_page_at_startup(
    hass: HomeAssistant,
    portal: FakePortal,
    add_entry: AddEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Home Assistant logs a setup retry only at debug level: the warning and
    the Repairs issue are what show it."""
    rename_column(portal)
    entry = await add_entry()
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert ir.async_get(hass).async_get_issue(DOMAIN, portal_issue(entry.entry_id))
    assert len(warnings(caplog)) == 1


async def test_portal_down_is_not_a_changed_page(
    hass: HomeAssistant,
    portal: FakePortal,
    add_entry: AddEntry,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
) -> None:
    entry = await add_entry()
    portal.status[INVOICES_URL] = 503
    await later(hass, freezer, timedelta(hours=DEFAULT_UPDATE_INTERVAL_HOURS, seconds=1))
    assert ir.async_get(hass).async_get_issue(DOMAIN, portal_issue(entry.entry_id)) is None
    assert "answered HTTP 503. Showing the last known bills" in caplog.text


async def test_wrong_password_is_not_a_changed_page(
    hass: HomeAssistant,
    portal: FakePortal,
    add_entry: AddEntry,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
) -> None:
    entry = await add_entry()
    portal.password = "changed-on-the-portal"
    portal.expire_sessions()
    await later(hass, freezer, timedelta(hours=DEFAULT_UPDATE_INTERVAL_HOURS, seconds=1))
    assert ir.async_get(hass).async_get_issue(DOMAIN, portal_issue(entry.entry_id)) is None
    assert "The portal did not accept the email and password" in caplog.text
    assert [flow["context"]["source"] for flow in hass.config_entries.flow.async_progress()] == [
        "reauth"
    ]


async def test_unloading_clears_the_issue(
    hass: HomeAssistant, portal: FakePortal, add_entry: AddEntry, freezer: FrozenDateTimeFactory
) -> None:
    entry = await add_entry()
    rename_column(portal)
    await later(hass, freezer, timedelta(hours=DEFAULT_UPDATE_INTERVAL_HOURS, seconds=1))
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert ir.async_get(hass).async_get_issue(DOMAIN, portal_issue(entry.entry_id)) is None


async def test_changed_notices_page(
    hass: HomeAssistant,
    portal: FakePortal,
    add_entry: AddEntry,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
) -> None:
    await add_entry()
    original = portal.notices_html
    portal.notices_html = "<html><body><form>Sign in</form></body></html>"
    await later(hass, freezer, timedelta(minutes=30, seconds=1))
    issue = ir.async_get(hass).async_get_issue(DOMAIN, NOTICES_ISSUE)
    assert issue is not None and issue.translation_key == "notices_changed"
    assert any("Outage notices" in w and ISSUES_URL in w for w in warnings(caplog))

    portal.notices_html = original
    await later(hass, freezer, timedelta(minutes=30, seconds=1))
    assert ir.async_get(hass).async_get_issue(DOMAIN, NOTICES_ISSUE) is None


async def test_notices_site_down_is_not_a_changed_page(
    hass: HomeAssistant, portal: FakePortal, add_entry: AddEntry, freezer: FrozenDateTimeFactory
) -> None:
    await add_entry()
    portal.notices_status = 502
    await later(hass, freezer, timedelta(minutes=30, seconds=1))
    assert ir.async_get(hass).async_get_issue(DOMAIN, NOTICES_ISSUE) is None


async def retries(hass: HomeAssistant, freezer: FrozenDateTimeFactory, minutes: float) -> None:
    """Let Home Assistant's own setup retries (5 s, 10 s, … then every 80 s) run."""
    for _ in range(int(minutes * 60 / 20)):
        await later(hass, freezer, timedelta(seconds=20))


async def test_startup_failure_after_login_waits_30_minutes(
    hass: HomeAssistant,
    portal: FakePortal,
    add_entry: AddEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A page that can't be read at startup: not a login every 80 seconds."""
    original = rename_column(portal)
    entry = await add_entry()
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert portal.login_posts == 1

    await retries(hass, freezer, 25)
    assert portal.login_posts == 1
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert "no 'data scadenta' column" in entry.reason
    assert "Next try at 12:30" in entry.reason

    portal.pages[INVOICES_URL] = original
    await retries(hass, freezer, 7)
    assert portal.login_posts == 2
    assert entry.state is ConfigEntryState.LOADED


async def test_throttled_at_startup_waits_30_minutes(
    hass: HomeAssistant,
    portal: FakePortal,
    add_entry: AddEntry,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
) -> None:
    portal.login_status = 429
    entry = await add_entry()
    await retries(hass, freezer, 25)
    assert portal.login_posts == 1
    assert entry.state is ConfigEntryState.SETUP_RETRY
    [warning] = warnings(caplog)
    assert "Next try at 12:30" in warning

    # Still refused at 12:30: the next try is at 13:00, without a second warning.
    await retries(hass, freezer, 7)
    assert portal.login_posts == 2
    assert len(warnings(caplog)) == 1


async def test_unreachable_at_startup_retries_quickly(
    hass: HomeAssistant,
    portal: FakePortal,
    add_entry: AddEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """No login was sent, so a network that isn't up yet is retried right away."""
    portal.exc = aiohttp.ClientConnectionError("no route to host")
    entry = await add_entry()
    assert entry.state is ConfigEntryState.SETUP_RETRY
    portal.exc = None
    await retries(hass, freezer, 2)
    assert entry.state is ConfigEntryState.LOADED
    assert portal.login_posts == 1
