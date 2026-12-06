"""Logging in and reading the pages, against the fake portal."""

from __future__ import annotations

from datetime import date, timedelta

import aiohttp
from freezegun.api import FrozenDateTimeFactory
import pytest

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.casomes.api import (
    INVOICES_URL,
    READINGS_URL,
    CasomesAuthError,
    CasomesClient,
    CasomesConnectionError,
    CasomesUnexpectedPageError,
)

from .conftest import ACCOUNT, EMAIL, PASSWORD, FakePortal


def _client(hass: HomeAssistant, password: str = PASSWORD) -> CasomesClient:
    return CasomesClient(async_get_clientsession(hass), EMAIL, password)


async def test_reads_bills_and_reading_window(hass: HomeAssistant, portal: FakePortal) -> None:
    data = await _client(hass).async_get_data()
    assert list(data.locations) == [ACCOUNT]
    assert len(data.locations[ACCOUNT].invoices) == 14
    assert data.reading_windows[ACCOUNT].end == date(2026, 12, 9)
    assert portal.login_posts == 1


async def test_session_is_reused(hass: HomeAssistant, portal: FakePortal) -> None:
    client = _client(hass)
    await client.async_get_data()
    await client.async_get_data()
    assert portal.login_posts == 1


async def test_session_kept_alive_by_each_check(
    hass: HomeAssistant, portal: FakePortal, freezer: FrozenDateTimeFactory
) -> None:
    """The portal ends a session after 2 hours without a request: checks an hour
    apart (the shortest interval) keep using it."""
    client = _client(hass)
    for _ in range(5):
        await client.async_get_data()
        freezer.tick(timedelta(hours=1))
    assert portal.login_posts == 1


async def test_timed_out_session_logs_in_first(
    hass: HomeAssistant, portal: FakePortal, freezer: FrozenDateTimeFactory
) -> None:
    """After the cookie's Max-Age (here 6 hours later), it logs in
    straight away instead of asking for the bills only to be sent to the login page."""
    client = _client(hass)
    await client.async_get_data()
    freezer.tick(timedelta(hours=6))
    data = await client.async_get_data()
    assert ACCOUNT in data.locations
    assert portal.login_posts == 2
    assert portal.redirects_to_login == 0


async def test_expired_session_logs_in_again(hass: HomeAssistant, portal: FakePortal) -> None:
    """Ended early by the portal (e.g. restarted): sent to the login page, logs in again."""
    client = _client(hass)
    await client.async_get_data()
    portal.expire_sessions()
    data = await client.async_get_data()
    assert ACCOUNT in data.locations
    assert portal.login_posts == 2
    assert portal.redirects_to_login == 1


async def test_wrong_password_is_tried_once(hass: HomeAssistant, portal: FakePortal) -> None:
    with pytest.raises(CasomesAuthError, match="did not accept"):
        await _client(hass, "wrong").async_get_data()
    # No retry loop that could get the account locked.
    assert portal.login_posts == 1


async def test_password_changed_after_login(hass: HomeAssistant, portal: FakePortal) -> None:
    client = _client(hass)
    await client.async_get_data()
    portal.expire_sessions()
    portal.password = "changed"
    with pytest.raises(CasomesAuthError):
        await client.async_get_data()
    assert portal.login_posts == 2


@pytest.mark.parametrize(("status", "match"), [(429, "too many"), (419, "419"), (500, "500")])
async def test_login_refused(
    hass: HomeAssistant, portal: FakePortal, status: int, match: str
) -> None:
    portal.login_status = status
    with pytest.raises(CasomesConnectionError, match=match):
        await _client(hass).async_get_data()


@pytest.mark.parametrize("exc", [TimeoutError(), aiohttp.ClientConnectionError("refused")])
async def test_portal_unreachable(
    hass: HomeAssistant, portal: FakePortal, exc: Exception
) -> None:
    portal.exc = exc
    with pytest.raises(CasomesConnectionError, match=r"could not reach mycas\.casomes\.ro"):
        await _client(hass).async_get_data()


async def test_bills_page_error(hass: HomeAssistant, portal: FakePortal) -> None:
    portal.status[INVOICES_URL] = 503
    with pytest.raises(CasomesConnectionError, match="503"):
        await _client(hass).async_get_data()


async def test_bills_page_changed(hass: HomeAssistant, portal: FakePortal) -> None:
    portal.pages[INVOICES_URL] = portal.pages[INVOICES_URL].replace(
        "<th>Valoare factura</th>", "<th>Total</th>"
    )
    with pytest.raises(CasomesUnexpectedPageError, match="valoare factura"):
        await _client(hass).async_get_data()


async def test_login_page_changed(hass: HomeAssistant, portal: FakePortal) -> None:
    portal.login_html = "<html><body>Mentenanta</body></html>"
    with pytest.raises(CasomesUnexpectedPageError, match="login page"):
        await _client(hass).async_get_data()


@pytest.mark.parametrize("problem", ["status", "layout"])
async def test_reading_page_problems_dont_hide_the_bills(
    hass: HomeAssistant, portal: FakePortal, problem: str, caplog: pytest.LogCaptureFixture
) -> None:
    if problem == "status":
        portal.status[READINGS_URL] = 500
    else:
        portal.pages[READINGS_URL] = portal.pages[READINGS_URL].replace(
            "<th>Locatie</th>", "<th>Loc</th>"
        )
    data = await _client(hass).async_get_data()
    assert ACCOUNT in data.locations
    assert data.reading_windows == {}
    assert "Could not read the meter reading page" in caplog.text


async def test_redirect_elsewhere_is_not_followed(
    hass: HomeAssistant, aioclient_mock, portal: FakePortal
) -> None:
    client = _client(hass)
    await client.async_get_data()
    aioclient_mock.clear_requests()
    aioclient_mock.get(
        INVOICES_URL, status=302, headers={"Location": "https://elsewhere.example/x"}
    )
    with pytest.raises(CasomesUnexpectedPageError, match=r"elsewhere\.example"):
        await client.async_get_data()
    assert [str(url) for _, url, _, _ in aioclient_mock.mock_calls] == [INVOICES_URL]


async def test_only_known_pages_can_be_read(hass: HomeAssistant) -> None:
    with pytest.raises(ValueError, match="not a page"):
        await _client(hass)._get("https://mycas.casomes.ro/cont/autocitire/send")
