"""Read-only clients for the myCAS customer portal and the outage notices.

The portal (mycas.casomes.ro) has no API: pages are rendered on the server,
so CasomesClient logs in like a browser and reads two pages. NoticesClient
reads the public outage notices on notificari.casomes.ro (no login).

Read only, by design. The client can send exactly two kinds of request:
  * GET of the login page, the bills page or the meter reading page
    (READ_URLS), or of a bill's PDF whose link was on the bills page just
    read; nothing else;
  * POST of the login form (LOGIN_URL), with only `_token`, `email` and
    `password`.
It never pays, sends a meter index, changes settings or submits any other form;
do those on the portal itself. Redirects are not followed, and cookies are
kept per account and only sent back to the portal.

NoticesClient sends only GETs, without cookies: of NOTICES_URL, and of a
notice's PDF that was on that page just read.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from http.cookies import SimpleCookie
import logging

import aiohttp
from yarl import URL

from .bill import BillDetails, parse_bill_text, pdf_text
from .outages import NOTICES_HOST, NOTICES_URL, ListedNotice, parse_notices_page
from .parser import (
    AccountData,
    CasomesParseError,
    Invoice,
    is_login_page,
    parse_csrf_token,
    parse_invoices_page,
    parse_readings_page,
)

_LOGGER = logging.getLogger(__name__)

PORTAL_HOST = "mycas.casomes.ro"
LOGIN_PAGE_URL = "https://mycas.casomes.ro/"
LOGIN_URL = "https://mycas.casomes.ro/login"
INVOICES_URL = "https://mycas.casomes.ro/cont/facturi"
READINGS_URL = "https://mycas.casomes.ro/cont/autocitire"
# The only pages ever requested.
READ_URLS = frozenset({LOGIN_PAGE_URL, INVOICES_URL, READINGS_URL})

REQUEST_TIMEOUT = 30
USER_AGENT = "Mozilla/5.0 (compatible; HomeAssistant-casomes)"
_REDIRECTS = frozenset({301, 302, 303, 307, 308})
_LOGIN_PATHS = frozenset({"/", "/login"})
SESSION_COOKIE = "casomes-session"
# Log in again a little before the session cookie's Max-Age (2 hours on the portal) runs
# out, instead of asking for a page only to be sent to the login page.
SESSION_MARGIN = timedelta(minutes=1)


class CasomesError(Exception):
    """Base error."""


class CasomesConnectionError(CasomesError):
    """The portal could not be reached or answered with an error."""


class CasomesAuthError(CasomesError):
    """The portal did not accept the email and password."""


class CasomesUnexpectedPageError(CasomesError):
    """The portal answered with a page this integration does not understand."""


def describe_error(err: BaseException) -> str:
    """A readable reason for a network error (some have an empty message)."""
    if isinstance(err, TimeoutError):
        return f"no answer within {REQUEST_TIMEOUT} seconds"
    text = str(err).strip()
    return f"{type(err).__name__}: {text}" if text else type(err).__name__


def _text(body: bytes) -> str:
    return body.decode("utf-8", errors="replace")


class CasomesClient:
    """Logs in to the portal and reads the bills and meter reading pages."""

    def __init__(self, session: aiohttp.ClientSession, email: str, password: str) -> None:
        self._session = session
        self._email = email
        self._password = password
        self._cookies: dict[str, str] = {}
        # Login forms sent by this client (the costly part of a failed attempt).
        self.logins = 0
        # When the portal said the session ends (refreshed with every response).
        self._session_ends: datetime | None = None
        self._lock = asyncio.Lock()
        # PDF links seen on the last bills page: the only PDFs that may be fetched.
        self._pdf_urls: frozenset[str] = frozenset()

    async def async_get_data(self) -> AccountData:
        """Read the bills of every location and, if available, the reading windows."""
        async with self._lock:
            html = _text(await self._get_authenticated(INVOICES_URL))
            try:
                locations = parse_invoices_page(html)
            except CasomesParseError as err:
                raise CasomesUnexpectedPageError(f"could not read the bills page: {err}") from err
            self._pdf_urls = frozenset(
                i.pdf_url for loc in locations for i in loc.invoices if i.pdf_url
            )

            try:
                windows = parse_readings_page(
                    _text(await self._get_authenticated(READINGS_URL))
                )
            except CasomesAuthError:
                raise
            except (CasomesError, CasomesParseError) as err:
                # The bills are what matter; carry on without the reading windows.
                _LOGGER.warning("Could not read the meter reading page, skipping it: %s", err)
                windows = {}

        return AccountData(
            locations={loc.contract_account: loc for loc in locations},
            reading_windows=windows,
        )

    async def async_get_bill(self, invoice: Invoice) -> BillDetails:
        """Download a bill's PDF and read the meter readings on it.

        Only for a bill listed by the last async_get_data().
        """
        if invoice.pdf_url is None or invoice.pdf_url not in self._pdf_urls:
            raise CasomesUnexpectedPageError(f"bill {invoice.number} has no PDF link")
        async with self._lock:
            data = await self._get_authenticated(invoice.pdf_url)
        try:
            text = await asyncio.get_running_loop().run_in_executor(None, pdf_text, data)
            details = parse_bill_text(text)
        except CasomesParseError as err:
            raise CasomesUnexpectedPageError(f"bill {invoice.number}: {err}") from err
        if details.invoice_number not in (None, invoice.number):
            raise CasomesUnexpectedPageError(
                f"asked for bill {invoice.number}, got {details.invoice_number}"
            )
        return details

    # --- session -------------------------------------------------------------------

    async def _get_authenticated(self, url: str) -> bytes:
        """GET a page behind the login, logging in (again) when needed."""
        fresh = False
        if (
            self._cookies
            and self._session_ends is not None
            and datetime.now(UTC) >= self._session_ends - SESSION_MARGIN
        ):
            _LOGGER.debug("Session timed out, logging in again")
            self._cookies.clear()
        if not self._cookies:
            await self._login()
            fresh = True
        page = await self._get_page(url)
        if page is None and not fresh:
            _LOGGER.debug("Session expired, logging in again")
            await self._login()
            page = await self._get_page(url)
        if page is None:
            raise CasomesAuthError(
                "The portal did not accept the email and password. Check that they "
                f"work at {LOGIN_PAGE_URL} (an account made with Google sign-in "
                "needs a password set first)"
            )
        return page

    async def _get_page(self, url: str) -> bytes | None:
        """The page (HTML or PDF), or None when the portal sends us to the login page."""
        status, location, body = await self._get(url)
        if status == 200:
            if body.startswith(b"%PDF"):
                return body
            return None if is_login_page(_text(body)) else body
        if status in _REDIRECTS:
            target = URL(url).join(URL(location or "/"))
            if target.host == PORTAL_HOST and target.path in _LOGIN_PATHS:
                return None
            raise CasomesUnexpectedPageError(
                f"{url} redirects to {target}; open the portal in a browser to see why"
            )
        raise CasomesConnectionError(f"{url} answered HTTP {status}")

    async def _login(self) -> None:
        self._cookies.clear()
        status, _, body = await self._get(LOGIN_PAGE_URL)
        if status != 200:
            raise CasomesConnectionError(f"the login page answered HTTP {status}")
        try:
            token = parse_csrf_token(_text(body))
        except CasomesParseError as err:
            raise CasomesUnexpectedPageError(f"could not read the login page: {err}") from err

        self.logins += 1
        status = await self._post_login(token)
        if status == 429:
            raise CasomesConnectionError(
                "the portal refuses logins for a while after too many attempts (HTTP 429)"
            )
        if status == 419:
            raise CasomesConnectionError("the portal rejected the login form (HTTP 419)")
        if status not in _REDIRECTS and status != 200:
            raise CasomesConnectionError(f"the login form answered HTTP {status}")
        # Whether the login worked shows on the next page: the portal sends a
        # session that isn't logged in back to the login page.

    # --- the only two requests ---------------------------------------------------------

    def _headers(self) -> dict[str, str]:
        headers = {"User-Agent": USER_AGENT, "Accept": "text/html"}
        if self._cookies:
            headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in self._cookies.items())
        return headers

    def _keep_cookies(self, cookies: SimpleCookie) -> None:
        for name, morsel in cookies.items():
            if not morsel.value or morsel["max-age"] in ("0", "-1"):
                self._cookies.pop(name, None)
            else:
                self._cookies[name] = morsel.value
            if name == SESSION_COOKIE:
                max_age = str(morsel["max-age"])
                self._session_ends = (
                    datetime.now(UTC) + timedelta(seconds=int(max_age))
                    if morsel.value and max_age.isdigit()
                    else None
                )

    async def _get(self, url: str) -> tuple[int, str | None, bytes]:
        if url not in READ_URLS and url not in self._pdf_urls:
            raise ValueError(f"not a page this integration reads: {url}")
        try:
            async with self._session.get(
                url,
                headers=self._headers(),
                timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT),
                allow_redirects=False,
            ) as resp:
                self._keep_cookies(resp.cookies)
                return resp.status, resp.headers.get("Location"), await resp.read()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise CasomesConnectionError(
                f"could not reach {PORTAL_HOST} ({describe_error(err)})"
            ) from err

    async def _post_login(self, token: str) -> int:
        try:
            async with self._session.post(
                LOGIN_URL,
                data={"_token": token, "email": self._email, "password": self._password},
                headers=self._headers(),
                timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT),
                allow_redirects=False,
            ) as resp:
                self._keep_cookies(resp.cookies)
                return resp.status
        except (aiohttp.ClientError, TimeoutError) as err:
            raise CasomesConnectionError(
                f"could not reach {PORTAL_HOST} ({describe_error(err)})"
            ) from err


class NoticesClient:
    """Reads the public list of outage notices and their PDFs. No login, no cookies."""

    def __init__(self, session: aiohttp.ClientSession) -> None:
        self._session = session
        # PDF links on the list just read: the only PDFs that may be fetched.
        self._pdf_urls: frozenset[str] = frozenset()

    async def async_get_notices(self) -> list[ListedNotice]:
        body = await self._get(NOTICES_URL)
        try:
            notices = parse_notices_page(_text(body))
        except CasomesParseError as err:
            raise CasomesUnexpectedPageError(f"could not read the notices page: {err}") from err
        self._pdf_urls = frozenset(n.url for n in notices)
        return notices

    async def async_get_notice_text(self, url: str) -> str:
        """The text of a notice's PDF (one listed by the last async_get_notices())."""
        if url not in self._pdf_urls:
            raise CasomesUnexpectedPageError(f"{url} is not on the notices page")
        data = await self._get(url)
        try:
            return await asyncio.get_running_loop().run_in_executor(None, pdf_text, data)
        except CasomesParseError as err:
            raise CasomesUnexpectedPageError(str(err)) from err

    async def _get(self, url: str) -> bytes:
        if url != NOTICES_URL and url not in self._pdf_urls:
            raise ValueError(f"not a page this integration reads: {url}")
        try:
            async with self._session.get(
                url,
                headers={"User-Agent": USER_AGENT},
                timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT),
                allow_redirects=False,
            ) as resp:
                if resp.status in _REDIRECTS:
                    raise CasomesUnexpectedPageError(
                        f"{url} redirects to {resp.headers.get('Location')}"
                    )
                if resp.status != 200:
                    raise CasomesConnectionError(f"{url} answered HTTP {resp.status}")
                return await resp.read()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise CasomesConnectionError(
                f"could not reach {NOTICES_HOST} ({describe_error(err)})"
            ) from err
