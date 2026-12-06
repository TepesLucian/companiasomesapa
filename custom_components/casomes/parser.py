"""Read the data out of the myCAS portal's HTML pages.

The portal renders everything on the server, so there is no JSON API: the
pages are parsed with the standard library's HTML parser. Columns are found
by their header text, not their position, so a reordered table still reads
correctly; a renamed column is reported as a parse error instead of being
read into the wrong field.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
import re
from typing import TYPE_CHECKING
import unicodedata

if TYPE_CHECKING:
    from .bill import BillDetails


class CasomesParseError(Exception):
    """A page does not look the way this integration expects."""


# --- a small DOM -------------------------------------------------------------------

_VOID = frozenset(
    {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
)
_SKIP_TEXT = frozenset({"script", "style", "template"})


class Node:
    """An element and its children (elements and text)."""

    __slots__ = ("attrs", "children", "parent", "tag")

    def __init__(self, tag: str, attrs: dict[str, str], parent: Node | None) -> None:
        self.tag = tag
        self.attrs = attrs
        self.parent = parent
        self.children: list[Node | str] = []

    @property
    def classes(self) -> set[str]:
        return set(self.attrs.get("class", "").split())

    def iter(self) -> Iterator[Node]:
        """This element and all elements below it, in document order."""
        yield self
        for child in self.children:
            if isinstance(child, Node):
                yield from child.iter()

    def find_all(self, tag: str, cls: str | None = None, **attrs: str) -> list[Node]:
        return [
            node
            for node in self.iter()
            if node is not self
            and node.tag == tag
            and (cls is None or cls in node.classes)
            and all(node.attrs.get(k) == v for k, v in attrs.items())
        ]

    def find(self, tag: str, cls: str | None = None, **attrs: str) -> Node | None:
        found = self.find_all(tag, cls, **attrs)
        return found[0] if found else None

    def child_elements(self, tag: str) -> list[Node]:
        return [c for c in self.children if isinstance(c, Node) and c.tag == tag]

    def raw_text(self) -> str:
        parts: list[str] = []
        for child in self.children:
            if isinstance(child, str):
                parts.append(child)
            elif child.tag == "br":
                parts.append("\n")
            elif child.tag not in _SKIP_TEXT:
                parts.append(child.raw_text())
        return "".join(parts)

    def text(self) -> str:
        """The text on one line, whitespace collapsed."""
        return " ".join(self.raw_text().split())

    def lines(self) -> list[str]:
        """The text split at <br>, each line collapsed, empty lines dropped."""
        return [" ".join(line.split()) for line in self.raw_text().split("\n") if line.strip()]


class _TreeBuilder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Node("#root", {}, None)
        self._current = self.root

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = Node(tag, {k: v or "" for k, v in attrs}, self._current)
        self._current.children.append(node)
        if tag not in _VOID:
            self._current = node

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._current.children.append(Node(tag, {k: v or "" for k, v in attrs}, self._current))

    def handle_endtag(self, tag: str) -> None:
        # Close up to the matching open element; ignore stray end tags.
        node: Node | None = self._current
        while node is not None and node.tag != tag:
            node = node.parent
        if node is not None and node.parent is not None:
            self._current = node.parent

    def handle_data(self, data: str) -> None:
        self._current.children.append(data)


def parse_html(html: str) -> Node:
    builder = _TreeBuilder()
    builder.feed(html)
    builder.close()
    return builder.root


# --- values ------------------------------------------------------------------------


def normalize(text: str) -> str:
    """Lowercase, without diacritics, whitespace collapsed: for comparing labels."""
    decomposed = unicodedata.normalize("NFKD", text)
    plain = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(plain.lower().split())


_EMPTY = {"", "-", "—", "n/a"}


def parse_date(text: str) -> date | None:
    """`16/11/2026` (bills) or `30.11.2026` (reading window); None if empty."""
    text = text.strip()
    if text in _EMPTY:
        return None
    for fmt in ("%d/%m/%Y", "%d.%m.%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise CasomesParseError(f"unexpected date {text!r}")


_NUMBER = re.compile(r"-?[\d.,]+")


def parse_amount(text: str) -> Decimal:
    """`186.96 lei` -> Decimal("186.96"). Also reads `1.234,56` and `1,234.56`."""
    text = text.strip()
    if normalize(text) in _EMPTY:
        return Decimal(0)
    match = _NUMBER.search(text.replace(" ", "").replace("\xa0", ""))
    if not match:
        raise CasomesParseError(f"unexpected amount {text!r}")
    number = match.group()
    if "," in number and "." in number:
        # The separator that comes last is the decimal one.
        if number.rfind(",") > number.rfind("."):
            number = number.replace(".", "").replace(",", ".")
        else:
            number = number.replace(",", "")
    elif "," in number:
        number = number.replace(",", ".")
    try:
        return Decimal(number)
    except InvalidOperation as err:
        raise CasomesParseError(f"unexpected amount {text!r}") from err


# --- data --------------------------------------------------------------------------


@dataclass(frozen=True)
class Invoice:
    """One row of the bills table."""

    number: str
    issue_date: date | None
    due_date: date | None
    amount: Decimal
    paid: Decimal
    status: str
    # Link to the bill's PDF. It changes on every page load (the id in it is
    # encrypted), so it isn't part of the bill's identity.
    pdf_url: str | None = field(default=None, compare=False, repr=False)

    @property
    def outstanding(self) -> Decimal:
        """What is left to pay. The portal shows part-paid bills as unpaid too."""
        return max(self.amount - self.paid, Decimal(0))

    @property
    def is_paid(self) -> bool:
        return self.outstanding == 0


@dataclass(frozen=True)
class Location:
    """One contract account (a place of consumption) and its bills."""

    contract_account: str
    partner_code: str | None
    holder: str | None
    address: str | None
    invoices: tuple[Invoice, ...]

    @property
    def latest_invoice(self) -> Invoice | None:
        dated = [i for i in self.invoices if i.issue_date is not None]
        if dated:
            return max(dated, key=lambda i: i.issue_date or date.min)
        # The portal lists the newest bill first.
        return self.invoices[0] if self.invoices else None

    @property
    def unpaid_invoices(self) -> tuple[Invoice, ...]:
        return tuple(i for i in self.invoices if not i.is_paid)

    @property
    def amount_due(self) -> Decimal:
        return sum((i.outstanding for i in self.invoices), Decimal(0))

    @property
    def next_due_date(self) -> date | None:
        """The earliest due date among unpaid bills (None if all are paid)."""
        dates = [i.due_date for i in self.unpaid_invoices if i.due_date is not None]
        return min(dates) if dates else None

    def overdue(self, today: date) -> bool:
        return any(i.due_date is not None and i.due_date < today for i in self.unpaid_invoices)

    @property
    def street(self) -> str | None:
        """The address without county and city: `CJ, CLUJ-NAPOCA, X, nr. 1` -> `X, nr. 1`."""
        if not self.address:
            return None
        parts = [p.strip() for p in self.address.split(",")]
        return ", ".join(parts[2:]) if len(parts) > 2 else self.address

    @property
    def device_name(self) -> str:
        return f"Apă {self.street or self.contract_account}"


@dataclass(frozen=True)
class ReadingWindow:
    """When the meter index can be sent through the portal for one location.

    Read only: this integration never sends an index.
    """

    contract_account: str
    location_id: str | None
    start: date | None
    end: date | None
    self_read_index: str | None

    def is_open(self, today: date) -> bool:
        return self.start is not None and self.end is not None and self.start <= today <= self.end


@dataclass(frozen=True)
class AccountData:
    """Everything read from the portal in one update."""

    locations: dict[str, Location]
    reading_windows: dict[str, ReadingWindow]
    # The newest bill with meter readings, by contract account (from the PDFs).
    bills: dict[str, BillDetails] = field(default_factory=dict)


# --- pages -------------------------------------------------------------------------


def is_login_page(html: str) -> bool:
    root = parse_html(html)
    return _login_form(root) is not None


def _login_form(root: Node) -> Node | None:
    for form in root.find_all("form"):
        if form.attrs.get("id") == "loginForm" or form.attrs.get("action", "").rstrip("/").endswith("/login"):
            return form
    return None


def parse_csrf_token(html: str) -> str:
    """The `_token` field of the login form."""
    form = _login_form(parse_html(html))
    if form is None:
        raise CasomesParseError("the login page has no login form")
    field = form.find("input", name="_token")
    if field is None or not field.attrs.get("value"):
        raise CasomesParseError("the login form has no _token field")
    return field.attrs["value"]


def _header_map(table: Node, required: dict[str, str], page: str) -> dict[str, int]:
    headers = [normalize(th.text()) for th in table.find_all("th")]
    columns: dict[str, int] = {}
    for key, label in required.items():
        if label not in headers:
            raise CasomesParseError(
                f"the {page} table has no {label!r} column (columns: {headers})"
            )
        columns[key] = headers.index(label)
    return columns


def _rows(table: Node, columns: dict[str, int]) -> Iterator[list[Node]]:
    """Data rows with enough cells; skips rows like "no bills" with one wide cell."""
    body = table.find("tbody") or table
    needed = max(columns.values()) + 1
    for tr in body.find_all("tr"):
        cells = tr.child_elements("td")
        if len(cells) >= needed:
            yield cells


_INVOICE_COLUMNS = {
    "number": "nr. factura",
    "issue_date": "data emitere",
    "due_date": "data scadenta",
    "amount": "valoare factura",
    "paid": "incasat",
    "status": "stare",
}

_LABELS = {
    "cont contract": "contract_account",
    "cod partener": "partner_code",
    "nume": "holder",
    "locatie": "address",
}


def _labelled_values(section: Node) -> dict[str, str]:
    """`<span><b>Cont contract:</b> 230000000001</span>` -> {"contract_account": "230000000001"}."""
    values: dict[str, str] = {}
    for span in section.find_all("span"):
        bold = span.find("b")
        if bold is None:
            continue
        key = _LABELS.get(normalize(bold.text()).rstrip(":").strip())
        if key is None or key in values:
            continue
        text = span.text()
        label = bold.text()
        values[key] = text[len(label):].strip() if text.startswith(label) else text
    return values


PDF_URL_PATTERN = re.compile(
    "^" + re.escape("https://mycas.casomes.ro/cont/facturi/") + r"[A-Za-z0-9=_%.-]+/download$"
)


def _pdf_link(cell: Node) -> str | None:
    """The bill's "download PDF" link, if the account has electronic bills."""
    for link in cell.find_all("a"):
        href = link.attrs.get("href", "")
        if PDF_URL_PATTERN.match(href):
            return href
    return None


def parse_invoices_page(html: str) -> list[Location]:
    """Read /cont/facturi: one section per location, each with its bills table."""
    root = parse_html(html)
    if _login_form(root) is not None:
        raise CasomesParseError("got the login page instead of the bills page")

    locations: list[Location] = []
    for section in root.find_all("section", cls="abonat-section"):
        values = _labelled_values(section)
        account = values.get("contract_account")
        if not account:
            raise CasomesParseError("a location on the bills page has no contract account")
        holder = values.get("holder")
        address = values.get("address")
        # "Locatie: NAME - CJ, CLUJ-NAPOCA, ..." repeats the holder's name.
        if address and holder and address.startswith(f"{holder} - "):
            address = address[len(holder) + 3 :]

        invoices: list[Invoice] = []
        table = section.find("table", cls="invoices-table")
        if table is not None:
            columns = _header_map(table, _INVOICE_COLUMNS, "bills")
            for cells in _rows(table, columns):
                number = cells[columns["number"]].text()
                if not number:
                    continue
                invoices.append(
                    Invoice(
                        pdf_url=next((u for c in cells if (u := _pdf_link(c))), None),
                        number=number,
                        issue_date=parse_date(cells[columns["issue_date"]].text()),
                        due_date=parse_date(cells[columns["due_date"]].text()),
                        amount=parse_amount(cells[columns["amount"]].text()),
                        paid=parse_amount(cells[columns["paid"]].text()),
                        status=cells[columns["status"]].text(),
                    )
                )
        locations.append(
            Location(
                contract_account=account,
                partner_code=values.get("partner_code"),
                holder=holder,
                address=address,
                invoices=tuple(invoices),
            )
        )
    return locations


_READING_COLUMNS = {
    "account": "cont contract",
    "location": "locatie",
    "index": "index autocitit",
    "window": "interval citire",
}
_WINDOW = re.compile(r"(\d{1,2}[./]\d{1,2}[./]\d{4})\s*=>\s*(\d{1,2}[./]\d{1,2}[./]\d{4})")


def parse_readings_page(html: str) -> dict[str, ReadingWindow]:
    """Read /cont/autocitire: the reading window of each location, by contract account."""
    root = parse_html(html)
    if _login_form(root) is not None:
        raise CasomesParseError("got the login page instead of the meter reading page")

    table = next(
        (
            t
            for t in root.find_all("table")
            if "interval citire" in [normalize(th.text()) for th in t.find_all("th")]
        ),
        None,
    )
    if table is None:
        return {}

    columns = _header_map(table, _READING_COLUMNS, "meter reading")
    windows: dict[str, ReadingWindow] = {}
    for cells in _rows(table, columns):
        account = cells[columns["account"]].text()
        if not account:
            continue
        location_lines = cells[columns["location"]].lines()
        location_id = location_lines[0] if location_lines and location_lines[0].isdigit() else None
        window_cell = cells[columns["window"]]
        start = end = None
        if match := _WINDOW.search(window_cell.text()):
            start, end = parse_date(match.group(1)), parse_date(match.group(2))
        index_text = cells[columns["index"]].text()
        windows[account] = ReadingWindow(
            contract_account=account,
            location_id=location_id,
            start=start,
            end=end,
            self_read_index=None if index_text in _EMPTY else index_text,
        )
    return windows
