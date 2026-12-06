"""The integration only reads, and only talks to mycas.casomes.ro and the
public outage notices on notificari.casomes.ro.

These tests back the README's "Read only" and "Privacy" sections. If one
fails, fix the code or update the README before releasing.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import timedelta
import json
from pathlib import Path
import re

from freezegun.api import FrozenDateTimeFactory
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
from yarl import URL

from homeassistant import config_entries
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import HomeAssistant

from custom_components.casomes.api import LOGIN_URL, PORTAL_HOST, READ_URLS
from custom_components.casomes.const import (
    CONF_LOCALITY,
    CONF_OUTAGES,
    CONF_STREET,
    CONF_UPDATE_INTERVAL,
    DOMAIN,
    ISSUES_URL,
)
from custom_components.casomes.diagnostics import async_get_config_entry_diagnostics
from custom_components.casomes.outages import NOTICE_PDF_PATTERN, NOTICES_HOST, NOTICES_URL
from custom_components.casomes.parser import PDF_URL_PATTERN

from .conftest import ACCOUNT, EMAIL, PASSWORD, FakePortal

INTEGRATION = Path(__file__).parents[1] / "custom_components" / DOMAIN
AddEntry = Callable[..., Awaitable[MockConfigEntry]]
DOCS = "https://github.com/TepesLucian/companiasomesapa"


def _sources() -> dict[str, str]:
    return {p.name: p.read_text(encoding="utf-8") for p in INTEGRATION.glob("*.py")}


# --- static checks on the source ----------------------------------------------------


def test_every_url_is_the_portal_or_the_notices() -> None:
    """Every URL in the code is on the portal or the notices site, except the
    issue tracker link."""
    for name, source in _sources().items():
        for url in re.findall(r"https?://[^\s\"'<>)]+", source):
            host = URL(url).host
            assert host in (PORTAL_HOST, NOTICES_HOST) or url == ISSUES_URL, f"{name}: {url}"
    for url in (*READ_URLS, LOGIN_URL):
        assert URL(url).scheme == "https" and URL(url).host == PORTAL_HOST
    assert URL(NOTICES_URL).scheme == "https" and URL(NOTICES_URL).host == NOTICES_HOST


def test_only_three_requests_exist() -> None:
    """Only api.py sends HTTP requests: the portal's GET (checked at run time
    against READ_URLS and the bill PDF links on the bills page), the POST of
    the login form, and the notices' GET (NOTICES_URL and the PDFs on it)."""
    request_call = re.compile(
        r"session\.(get|post|put|patch|delete|head|options|request|ws_connect)\(\s*([^,)\s]+)"
    )
    for name, source in _sources().items():
        calls = request_call.findall(source)
        if name == "api.py":
            assert calls == [("get", "url"), ("post", "LOGIN_URL"), ("get", "url")]
        else:
            assert calls == [], name


def test_no_write_endpoints_in_code() -> None:
    """The portal's own forms that change something are never referenced."""
    write_paths = (
        "/plateste",
        "/autocitire/send",
        "/actualizare-date",
        "/factura-electronic",
        "/editare",
        "/sesizari",
        "/logout",
    )
    for name, source in _sources().items():
        for path in write_paths:
            assert path not in source, f"{name} mentions {path}"


def test_no_other_network_libraries() -> None:
    forbidden = re.compile(
        r"^\s*(import|from)\s+(socket|urllib|http\.client|requests|httpx|smtplib|ftplib)\b",
        re.M,
    )
    for name, source in _sources().items():
        assert not forbidden.search(source), name


def test_only_pypdf_is_required() -> None:
    """pypdf reads the bill PDFs; the recorder (optional) keeps the index history."""
    manifest = json.loads((INTEGRATION / "manifest.json").read_text())
    assert manifest["requirements"] == ["pypdf>=5.1.0,<8"]
    assert manifest.get("dependencies", []) == []
    assert manifest["after_dependencies"] == ["recorder"]
    assert manifest["documentation"] == DOCS
    assert manifest["issue_tracker"] == ISSUES_URL


# --- what is actually sent ----------------------------------------------------------


async def test_every_request_is_a_read_or_the_login(
    hass: HomeAssistant,
    aioclient_mock,
    portal: FakePortal,
    freezer: FrozenDateTimeFactory,
) -> None:
    # Add through the UI, change the interval, poll, expire the session, reload.
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "account"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_EMAIL: EMAIL, CONF_PASSWORD: PASSWORD}
    )
    await hass.async_block_till_done()
    entry = result["result"]
    result = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_UPDATE_INTERVAL: 1}
    )
    await hass.async_block_till_done()
    portal.expire_sessions()
    freezer.tick(timedelta(hours=1, seconds=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()

    calls = aioclient_mock.mock_calls
    assert portal.login_posts >= 3
    assert len(portal.pdf_downloads) == 14
    assert len(portal.notice_downloads) == 5
    for method, url, data, headers in calls:
        if URL(str(url)).host == NOTICES_HOST:
            # The public notices: GET only, nothing about the user, no cookies.
            assert method.upper() == "GET"
            assert str(url) == NOTICES_URL or NOTICE_PDF_PATTERN.match(str(url))
            assert data is None
            assert "Cookie" not in (headers or {})
            assert EMAIL not in json.dumps(headers) and PASSWORD not in json.dumps(headers)
            continue
        if method.upper() == "GET":
            assert str(url) in READ_URLS or PDF_URL_PATTERN.match(str(url))
            assert data is None
        else:
            assert method.upper() == "POST"
            assert str(url) == LOGIN_URL
            assert set(data) == {"_token", "email", "password"}
            assert data["email"] == EMAIL
        # Only cookies the portal set are sent back.
        cookie = headers.get("Cookie", "")
        names = {part.split("=")[0].strip() for part in cookie.split(";") if part}
        assert names <= {"casomes-session", "XSRF-TOKEN"}
        # The password goes only in the login form.
        assert PASSWORD not in str(url) and PASSWORD not in json.dumps(headers)


async def test_outages_only_never_contacts_the_portal(
    hass: HomeAssistant, aioclient_mock, portal: FakePortal
) -> None:
    """An address watched for outages: no account, no request to mycas.casomes.ro."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "address"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_LOCALITY: "Gilău", CONF_STREET: "Strada Padurii"}
    )
    await hass.async_block_till_done()
    assert set(result["result"].data) == {CONF_LOCALITY, CONF_STREET}
    hosts = {URL(str(call[1])).host for call in aioclient_mock.mock_calls}
    assert hosts == {NOTICES_HOST}


async def test_outages_off_never_contacts_the_notices(
    hass: HomeAssistant, aioclient_mock, portal: FakePortal, add_entry: AddEntry
) -> None:
    await add_entry({CONF_OUTAGES: False})
    hosts = {URL(str(call[1])).host for call in aioclient_mock.mock_calls}
    assert hosts == {PORTAL_HOST}


async def test_entry_holds_only_the_login(
    hass: HomeAssistant, portal: FakePortal, add_entry: AddEntry
) -> None:
    entry = await add_entry()
    assert set(entry.data) == {CONF_EMAIL, CONF_PASSWORD}


async def test_diagnostics_hide_personal_data(
    hass: HomeAssistant, portal: FakePortal, add_entry: AddEntry
) -> None:
    entry = await add_entry()
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    text = json.dumps(diagnostics)
    for secret in (
        EMAIL,
        PASSWORD,
        ACCOUNT,
        "1000000001",
        "5000000001",
        "POPESCU",
        "EXEMPLU",
        "I26BA000001",  # meter serial
        "encrypted-id",  # PDF links
    ):
        assert secret not in text, secret
    [location] = diagnostics["locations"]
    assert len(location["invoices"]) == 14
    assert location["invoices"][0]["amount"] == "186.96"
    assert len(location["meter_readings"]) == 14
    assert location["meter_readings"][-1]["index"] == "41"
    assert location["unreadable_bills"] == []
    assert location["reading_window"] == {
        "start": "2026-11-30",
        "end": "2026-12-09",
        "has_self_read_index": False,
    }
    assert diagnostics["status"]["last_check_ok"] is True
