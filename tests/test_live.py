"""Checks against the real portal and notices site.

The account tests are skipped unless CASOMES_EMAIL and CASOMES_PASSWORD are
set; the notices test (public, no account) runs with those or CASOMES_LIVE=1.
Read only, like the integration: it logs in, reads the bills and meter
reading pages, downloads the newest bill's PDF and reads the outage notices.

    CASOMES_EMAIL=... CASOMES_PASSWORD=... pytest tests/test_live.py -v
    CASOMES_LIVE=1 pytest tests/test_live.py -v -k notices
"""

from __future__ import annotations

from datetime import date
import os

import aiohttp
import pytest
import pytest_socket

from custom_components.casomes.api import (
    PORTAL_HOST,
    CasomesAuthError,
    CasomesClient,
    NoticesClient,
)
from custom_components.casomes.outages import NOTICES_HOST, parse_notice

EMAIL = os.environ.get("CASOMES_EMAIL", "")
PASSWORD = os.environ.get("CASOMES_PASSWORD", "")

with_account = pytest.mark.skipif(
    not (EMAIL and PASSWORD), reason="set CASOMES_EMAIL and CASOMES_PASSWORD to use the real portal"
)
online = pytest.mark.skipif(
    not ((EMAIL and PASSWORD) or os.environ.get("CASOMES_LIVE")),
    reason="set CASOMES_LIVE=1 to read the real outage notices",
)


@pytest.fixture
def socket_enabled():
    pytest_socket.enable_socket()
    pytest_socket.socket_allow_hosts([PORTAL_HOST, NOTICES_HOST], allow_unix_socket=True)
    yield
    # Back to what pytest-homeassistant-custom-component sets up for every test.
    pytest_socket.socket_allow_hosts(["127.0.0.1"])
    pytest_socket.disable_socket(allow_unix_socket=True)


@with_account
async def test_login_and_read(socket_enabled) -> None:
    async with aiohttp.ClientSession(cookie_jar=aiohttp.DummyCookieJar()) as session:
        client = CasomesClient(session, EMAIL, PASSWORD)
        data = await client.async_get_data()
        # A second read reuses the session instead of logging in again.
        again = await client.async_get_data()
        # The newest bill's PDF, if the account has electronic bills. The PDF
        # links change on every page load, so they come from the last read.
        bills = [
            await client.async_get_bill(loc.invoices[0])
            for loc in again.locations.values()
            if loc.invoices and loc.invoices[0].pdf_url
        ]

    assert data.locations, "logged in, but the bills page lists no locations"
    assert again.locations.keys() == data.locations.keys()
    for loc in data.locations.values():
        assert loc.contract_account.isdigit()
        for invoice in loc.invoices:
            assert invoice.number
            assert invoice.issue_date is not None
            assert invoice.due_date is not None
            assert invoice.amount >= 0
    for bill in bills:
        assert bill.invoice_number
        for meter in bill.meters:
            assert meter.index - meter.previous_index == meter.consumption
            assert meter.period_end is not None


@with_account
async def test_wrong_password_is_rejected(socket_enabled) -> None:
    async with aiohttp.ClientSession(cookie_jar=aiohttp.DummyCookieJar()) as session:
        with pytest.raises(CasomesAuthError):
            await CasomesClient(session, EMAIL, PASSWORD + "-wrong").async_get_data()


@online
async def test_notices(socket_enabled) -> None:
    async with aiohttp.ClientSession(cookie_jar=aiohttp.DummyCookieJar()) as session:
        client = NoticesClient(session)
        notices = await client.async_get_notices()
        texts = [await client.async_get_notice_text(n.url) for n in notices[:3]]

    # The list may be empty on a quiet day; each notice needs a title and a PDF.
    for notice in notices:
        assert notice.title and notice.url.endswith(".pdf")
    for notice, text in zip(notices, texts, strict=False):
        details = parse_notice(text, notice.title, date.today())
        assert details.localities, f"no locality found in {notice.title!r}"
