"""Shared fixtures: a fake myCAS portal that behaves like the real (Laravel) one."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from http.cookies import SimpleCookie
from itertools import count
from pathlib import Path
import re
from typing import Any

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from yarl import URL
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
    AiohttpClientMockResponse,
)

from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import HomeAssistant

from custom_components.casomes.api import (
    INVOICES_URL,
    LOGIN_PAGE_URL,
    LOGIN_URL,
    READINGS_URL,
)
from custom_components.casomes.const import DOMAIN
from custom_components.casomes.outages import NOTICES_HOST, NOTICES_URL

FIXTURES = Path(__file__).parent / "fixtures"
EMAIL = "ion.popescu@example.com"
PASSWORD = "parola-secreta"
ACCOUNT = "230000000001"
CSRF = "test-csrf-token"


def load_fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


_MONEY_CELL = re.compile(r'(<td style="white-space: nowrap">)([^<]*)(</td>)')


def with_paid(html: str, row: int, paid: str) -> str:
    """The bills page with the "Incasat" cell of bill `row` (0 = newest) changed."""
    cells = list(_MONEY_CELL.finditer(html))
    cell = cells[row * 2 + 1]  # each row has "Valoare factura" then "Incasat"
    return html[: cell.start(2)] + paid + html[cell.end(2) :]


def pdf_url(n: int) -> str:
    """The fixture's link to the PDF of bill n (1 = newest)."""
    return f"https://mycas.casomes.ro/cont/facturi/encrypted-id-{n:02d}/download"


def make_pdf(text: str) -> bytes:
    """A minimal one-page PDF with the text, one line per text line."""

    def esc(line: str) -> bytes:
        raw = line.encode("latin-1", "replace")
        return raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")

    content = (
        b"BT /F1 8 Tf 10 TL 20 800 Td "
        + b"".join(b"(" + esc(line) + b") Tj T* " for line in text.splitlines())
        + b"ET"
    )
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for n, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + obj + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1,
        xref,
    )
    return bytes(out)


def bill_text(n: int) -> str:
    """The text of bill n (1 = newest, the real bill's text).

    Older bills are made from it: 2 m³ a month, one month earlier each.
    """
    text = load_fixture("factura.txt")
    if n == 1:
        return text
    end = date(2026, 11, 10) - timedelta(days=30 * (n - 1))
    start = end - timedelta(days=28)
    new = 31 - 2 * (n - 2)
    return (
        text.replace("CPO0000001", f"CPO{n:07d}")
        .replace("    31 41 10 13.10 - 10.11", f"    {new - 2} {new} 2 {start:%d.%m} - {end:%d.%m}")
        .replace("13.10.2026 - 10.11.2026", f"{start:%d.%m.%Y} - {end:%d.%m.%Y}")
    )


def with_second_location(html: str, account: str = "230000000002") -> str:
    """The bills page with its location section repeated for another account."""
    start = html.index('<section class="abonat-section"')
    end = html.index("</section>", start) + len("</section>")
    section = html[start:end].replace(ACCOUNT, account).replace(
        "STRADA EXEMPLU, nr. 1", "STRADA A DOUA, nr. 2"
    )
    return html[:end] + section + html[end:]


# The real notices on the fixture page, by their PDF id.
NOTICE_TEXTS = {
    "6b1409f0aee8e": "notice_gilau.txt",
    "6b12d5eed3c6a": "notice_campenesti.txt",
    "6b12b9e41963d": "notice_rona.txt",
    "6b1261d0f2b14": "notice_dangau.txt",
    "6ac8be3fe797c": "notice_finciu.txt",
}


def notice_url(pdf_id: str) -> str:
    return f"https://notificari.casomes.ro/storage/website/{pdf_id}.pdf"


def failure_text(day: str, locality: str, streets: str, restore: str = "22:00") -> str:
    """A pipe-failure notice like the real ones (see notice_gilau.txt)."""
    return (
        load_fixture("notice_gilau.txt")
        .replace("05 Decembrie 2026", day)
        .replace("Localitatea/Localitatile: GILAU", f"Localitatea/Localitatile: {locality}")
        .replace(
            "Str. Nurcariei, str. Capalna, str.\nOrizontului, str. Padurii, str. Taului, "
            "str. 1 Decembrie 1918 (partial);",
            streets,
        )
        .replace("serviciului:  22:00", f"serviciului:  {restore}")
    )


def with_notice(html: str, url: str, title: str, icon: str = "anunt-avarii.gif") -> str:
    """The notices page with one more notice on top."""
    card = (
        '<div class="row justify-content-center mb-3"><div class="card col-12"><div class="card-body p-3">'
        f'<div class="row"><div class="col-12 row"><img src="https://notificari.casomes.ro/anunturiTip/{icon}">'
        f'<div class="text-left p-3"><div class="title"><a href="{url}" target="_blank">'
        f'<h2 class="mb-0">{title}</h2></a></div><div class="description">...</div>'
        "</div></div></div></div></div></div>"
    )
    first = html.index('<div class="row justify-content-center mb-3">')
    return html[:first] + card + html[first:]


def without_notices(html: str) -> str:
    """The notices page with no notices left on it."""
    return re.sub(
        r'<a href="https://notificari\.casomes\.ro/storage/website/[^"]+"[^>]*>\s*<h2.*?</h2>\s*</a>',
        "",
        html,
        flags=re.S,
    )


class FakePortal:
    """Behaves like mycas.casomes.ro.

    * GET / shows the login form and starts a session (cookie).
    * POST /login needs that session's cookie and the form's _token (else
      HTTP 419). Right credentials log the session in and replace its cookie;
      wrong ones redirect back to /.
    * The account pages redirect to / unless the session is logged in.
    """

    def __init__(self, mocker: AiohttpClientMocker) -> None:
        self._mocker = mocker
        self.email = EMAIL
        self.password = PASSWORD
        self.pages = {
            INVOICES_URL: load_fixture("facturi.html"),
            READINGS_URL: load_fixture("autocitire.html"),
        }
        self.pdfs = {pdf_url(n): make_pdf(bill_text(n)) for n in range(1, 15)}
        self.pdf_downloads: list[str] = []
        self.status: dict[str, int] = {}
        self.exc: Exception | None = None
        self.login_posts = 0
        self.login_status: int | None = None  # e.g. 429
        self.login_html = load_fixture("login.html")
        # The public notices site (notificari.casomes.ro): no login, no cookies.
        self.notices_html = load_fixture("notices.html")
        self.notice_pdfs = {
            notice_url(pdf_id): make_pdf(load_fixture(name)) for pdf_id, name in NOTICE_TEXTS.items()
        }
        self.notice_downloads: list[str] = []
        self.notices_status: int | None = None
        self._ids = count(1)
        self._sessions: set[str] = set()
        self._logged_in: set[str] = set()
        # Like the real portal: a session ends after 2 hours without a request, and
        # every response sets its cookies again with Max-Age=7200.
        self.session_lifetime = timedelta(hours=2)
        self._last_seen: dict[str, datetime] = {}
        self.redirects_to_login = 0

    def expire_sessions(self) -> None:
        self._sessions.clear()
        self._logged_in.clear()

    def _respond(self, method: str, url: Any, sid: str | None, **kwargs: Any) -> AiohttpClientMockResponse:
        """A response that sets the session cookies the way the portal does."""
        new = kwargs.pop("cookies", None) or (
            {"casomes-session": sid, "XSRF-TOKEN": f"x{sid}"} if sid in self._sessions else {}
        )
        response = AiohttpClientMockResponse(method, url, **kwargs)
        jar = SimpleCookie()
        for name, value in new.items():
            jar[name] = value
            jar[name]["max-age"] = str(int(self.session_lifetime.total_seconds()))
            self._last_seen[new["casomes-session"]] = datetime.now(UTC)
        response._cookies = dict(jar.items())
        return response

    def _alive(self, sid: str | None) -> str | None:
        if sid is None or sid not in self._sessions:
            return None
        if datetime.now(UTC) - self._last_seen[sid] >= self.session_lifetime:
            self._sessions.discard(sid)
            self._logged_in.discard(sid)
            return None
        return sid

    def _cookie(self) -> dict[str, str]:
        headers = self._mocker.mock_calls[-1][3] or {}
        cookies: dict[str, str] = {}
        for part in headers.get("Cookie", "").split(";"):
            name, _, value = part.strip().partition("=")
            if name:
                cookies[name] = value
        return cookies

    def _new_session(self) -> dict[str, str]:
        sid = f"s{next(self._ids)}"
        self._sessions.add(sid)
        return {"casomes-session": sid, "XSRF-TOKEN": f"x{sid}"}

    async def handle(self, method: str, url: Any, data: Any) -> AiohttpClientMockResponse:
        if self.exc is not None:
            return AiohttpClientMockResponse(method, url, exc=self.exc)
        url_s = str(url)
        if URL(url_s).host == NOTICES_HOST:
            return self._notices(method, url)
        sid = self._alive(self._cookie().get("casomes-session"))

        if method.upper() == "POST":
            self.login_posts += 1
            if self.login_status is not None:
                return self._respond(method, url, sid, status=self.login_status)
            if sid is None or data.get("_token") != CSRF:
                return self._respond(method, url, sid, status=419)
            if data.get("email") == self.email and data.get("password") == self.password:
                self._sessions.discard(sid)
                cookies = self._new_session()
                self._logged_in.add(cookies["casomes-session"])
                return self._respond(
                    method, url, None, status=302, headers={"Location": INVOICES_URL}, cookies=cookies
                )
            return self._respond(method, url, sid, status=302, headers={"Location": LOGIN_PAGE_URL})

        if url_s == LOGIN_PAGE_URL:
            return self._respond(
                method, url, None, text=self.login_html, cookies=self._new_session()
            )
        if (status := self.status.get(url_s)) is not None:
            return self._respond(method, url, sid, status=status, text="error")
        if sid not in self._logged_in:
            self.redirects_to_login += 1
            return self._respond(
                method, url, sid, status=302, headers={"Location": LOGIN_PAGE_URL}
            )
        if url_s in self.pdfs:
            self.pdf_downloads.append(url_s)
            return self._respond(
                method,
                url,
                sid,
                response=self.pdfs[url_s],
                headers={"Content-Type": "application/pdf"},
            )
        return self._respond(method, url, sid, text=self.pages[url_s])


    def _notices(self, method: str, url: Any) -> AiohttpClientMockResponse:
        url_s = str(url)
        if self.notices_status is not None:
            return AiohttpClientMockResponse(method, url, status=self.notices_status, text="error")
        if url_s == NOTICES_URL:
            return AiohttpClientMockResponse(method, url, text=self.notices_html)
        self.notice_downloads.append(url_s)
        return AiohttpClientMockResponse(
            method, url, response=self.notice_pdfs[url_s], headers={"Content-Type": "application/pdf"}
        )

    def add_notice(
        self, pdf_id: str, title: str, text: str, icon: str = "anunt-avarii.gif"
    ) -> str:
        url = notice_url(pdf_id)
        self.notices_html = with_notice(self.notices_html, url, title, icon)
        self.notice_pdfs[url] = make_pdf(text)
        self._mocker.get(url, side_effect=self.handle)
        return url

    def portal_requests(self) -> int:
        """Requests to mycas.casomes.ro so far (the notices site not counted)."""
        return sum(1 for call in self._mocker.mock_calls if URL(str(call[1])).host != NOTICES_HOST)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Let Home Assistant load custom_components/ in every test."""
    yield


@pytest.fixture
async def bucharest(hass: HomeAssistant) -> None:
    await hass.config.async_set_time_zone("Europe/Bucharest")


@pytest.fixture
def portal(aioclient_mock: AiohttpClientMocker) -> FakePortal:
    fake = FakePortal(aioclient_mock)
    for url in (LOGIN_PAGE_URL, INVOICES_URL, READINGS_URL, *fake.pdfs, NOTICES_URL, *fake.notice_pdfs):
        aioclient_mock.get(url, side_effect=fake.handle)
    aioclient_mock.post(LOGIN_URL, side_effect=fake.handle)
    return fake


@pytest.fixture
def add_entry(hass: HomeAssistant) -> Callable[..., Awaitable[MockConfigEntry]]:
    """Add and set up a config entry directly, without the config flow."""

    async def _add(options: dict[str, Any] | None = None) -> MockConfigEntry:
        entry = MockConfigEntry(
            domain=DOMAIN,
            title=EMAIL,
            unique_id=EMAIL,
            data={CONF_EMAIL: EMAIL, CONF_PASSWORD: PASSWORD},
            options=options or {},
        )
        entry.add_to_hass(hass)
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        return entry

    return _add
