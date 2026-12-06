"""Read the meter readings printed on a bill PDF.

The bill's "Determinarea cantitativa a serviciilor" table has one line per
water meter:

    Apom.seria   Index1  Index2  MC   Perioada       Denumirea ...
    I26BA000001  31      41      10   13.10 - 10.11  Apa rece MC 10,00 ...

i.e. meter serial, previous index, new index, m³ billed and the period. A
reading is only accepted when new - previous = m³, so a misread column can't
produce a wrong index.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
import io
import re
from typing import Any

from .parser import CasomesParseError, normalize, parse_date


@dataclass(frozen=True)
class MeterReading:
    """One meter line of a bill."""

    meter: str
    previous_index: Decimal
    index: Decimal
    consumption: Decimal
    period_start: date | None
    period_end: date | None


@dataclass(frozen=True)
class BillDetails:
    """What a bill PDF says about the water used."""

    invoice_number: str | None
    period_start: date | None
    period_end: date | None
    reading_type: str | None  # "Citit" (read by CAS), or e.g. estimated / self-read
    meters: tuple[MeterReading, ...]

    @property
    def current(self) -> MeterReading | None:
        """The meter in place at the end of the period (the last line)."""
        return self.meters[-1] if self.meters else None

    @property
    def consumption(self) -> Decimal | None:
        if not self.meters:
            return None
        return sum((m.consumption for m in self.meters), Decimal(0))

    def to_json(self) -> dict[str, Any]:
        def plain(value: Any) -> Any:
            if isinstance(value, Decimal):
                return str(value)
            if isinstance(value, date):
                return value.isoformat()
            if isinstance(value, list | tuple):
                return [plain(v) for v in value]
            if isinstance(value, dict):
                return {k: plain(v) for k, v in value.items()}
            return value

        return plain(asdict(self))

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> BillDetails:
        def day(value: str | None) -> date | None:
            return date.fromisoformat(value) if value else None

        return cls(
            invoice_number=data["invoice_number"],
            period_start=day(data["period_start"]),
            period_end=day(data["period_end"]),
            reading_type=data["reading_type"],
            meters=tuple(
                MeterReading(
                    meter=m["meter"],
                    previous_index=Decimal(m["previous_index"]),
                    index=Decimal(m["index"]),
                    consumption=Decimal(m["consumption"]),
                    period_start=day(m["period_start"]),
                    period_end=day(m["period_end"]),
                )
                for m in data["meters"]
            ),
        )


def pdf_text(data: bytes) -> str:
    """The text of a PDF. Slow-ish and blocking: run it in an executor."""
    if not data.startswith(b"%PDF"):
        raise CasomesParseError("the download is not a PDF")
    from pypdf import PdfReader  # only needed here, and heavy
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(data))
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    except (PdfReadError, ValueError, KeyError) as err:
        raise CasomesParseError(f"could not read the PDF ({err})") from err


_NUM = r"-?\d+(?:[.,]\d+)?"
_METER_LINE = re.compile(
    rf"^\s*(?P<meter>[A-Z0-9][A-Z0-9/-]{{4,}})\s+(?P<old>{_NUM})\s+(?P<new>{_NUM})\s+"
    rf"(?P<mc>{_NUM})\s+(?P<start>\d{{1,2}}\.\d{{1,2}})(?:\.\d{{4}})?\s*-\s*"
    rf"(?P<end>\d{{1,2}}\.\d{{1,2}})(?:\.\d{{4}})?\b"
)
_LABEL = re.compile(r"^\s*(?P<label>[^:\n]{3,40}):\s*(?P<value>.*?)\s*$", re.M)
_TABLE_START = re.compile(r"apom\.?\s*seria", re.I)
_TABLE_END = re.compile(r"total\s+factura", re.I)
_PERIOD = re.compile(r"(\d{1,2}\.\d{1,2}\.\d{4})\s*-\s*(\d{1,2}\.\d{1,2}\.\d{4})")


def _number(text: str) -> Decimal:
    try:
        return Decimal(text.replace(",", "."))
    except InvalidOperation as err:
        raise CasomesParseError(f"unexpected number {text!r} on the bill") from err


def _labels(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for match in _LABEL.finditer(text):
        values.setdefault(normalize(match.group("label")), match.group("value"))
    return values


def _with_year(day_month: str, anchor: date | None) -> date | None:
    """`13.10` -> a date in the year that puts it on or before `anchor`."""
    if anchor is None:
        return None
    day, month = (int(p) for p in day_month.split("."))
    try:
        candidate = date(anchor.year, month, day)
        if candidate > anchor:
            candidate = date(anchor.year - 1, month, day)
    except ValueError as err:
        raise CasomesParseError(f"unexpected date {day_month!r} on the bill") from err
    return candidate


def parse_bill_text(text: str) -> BillDetails:
    """Read a bill's meter lines, period and reading type from its PDF text."""
    if not _TABLE_START.search(text):
        raise CasomesParseError("the bill has no meter table (Apom.seria)")

    labels = _labels(text)
    period_start = period_end = None
    if period := _PERIOD.search(labels.get("perioada factura", "")):
        period_start, period_end = parse_date(period.group(1)), parse_date(period.group(2))
    issued = parse_date(labels.get("data emiterii", "")) if "data emiterii" in labels else None
    anchor = period_end or issued

    # Only look at the meter table: from its header to the totals.
    table = text[_TABLE_START.search(text).start() :]  # type: ignore[union-attr]
    if end := _TABLE_END.search(table):
        table = table[: end.start()]

    meters: list[MeterReading] = []
    for line in table.splitlines():
        match = _METER_LINE.match(line)
        if not match:
            continue
        previous, index, consumption = (
            _number(match.group("old")),
            _number(match.group("new")),
            _number(match.group("mc")),
        )
        if abs(index - previous - consumption) > Decimal("0.01"):
            raise CasomesParseError(
                f"a meter line reads index {previous} -> {index}, which doesn't match "
                f"the {consumption} m³ billed"
            )
        meters.append(
            MeterReading(
                meter=match.group("meter"),
                previous_index=previous,
                index=index,
                consumption=consumption,
                period_start=_with_year(match.group("start"), anchor),
                period_end=_with_year(match.group("end"), anchor),
            )
        )

    number = labels.get("numar")
    reading_type = labels.get("consumul de apa") or None
    return BillDetails(
        invoice_number=number.split()[0] if number else None,
        period_start=period_start,
        period_end=period_end,
        reading_type=reading_type,
        meters=tuple(meters),
    )
