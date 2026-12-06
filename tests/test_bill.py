"""Reading the meter readings from bill PDFs (the text fixture is an anonymized real bill)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from homeassistant.util import dt as dt_util

from custom_components.casomes.bill import BillDetails, parse_bill_text, pdf_text
from custom_components.casomes.parser import CasomesParseError
from custom_components.casomes.statistics import build_rows

from .conftest import bill_text, load_fixture, make_pdf

METER_LINE = "I26BA000001    31 41 10 13.10 - 10.11 Apa rece MC      10,00 7,080      70,80      7,79"


def test_real_bill() -> None:
    bill = parse_bill_text(load_fixture("factura.txt"))
    assert bill.invoice_number == "CPO0000001"
    assert bill.period_start == date(2026, 10, 13)
    assert bill.period_end == date(2026, 11, 10)
    assert bill.reading_type == "Citit"
    [meter] = bill.meters
    assert meter.meter == "I26BA000001"
    assert (meter.previous_index, meter.index, meter.consumption) == (
        Decimal(31),
        Decimal(41),
        Decimal(10),
    )
    assert (meter.period_start, meter.period_end) == (date(2026, 10, 13), date(2026, 11, 10))
    assert bill.current == meter
    assert bill.consumption == 10


def test_through_a_pdf() -> None:
    assert parse_bill_text(pdf_text(make_pdf(bill_text(1)))) == parse_bill_text(
        load_fixture("factura.txt")
    )


def test_index_that_doesnt_add_up_is_rejected() -> None:
    text = load_fixture("factura.txt").replace(METER_LINE[:30], "I26BA000001    31 41 9 13.10")
    with pytest.raises(CasomesParseError, match=r"31 -> 41.*9 m³"):
        parse_bill_text(text)


def test_meter_replaced_during_the_period() -> None:
    text = load_fixture("factura.txt").replace(
        METER_LINE,
        "OLD0000001    120 124 4 13.10 - 25.10 Apa rece MC 4,00\n"
        "I26BA000001    0 6 6 26.10 - 10.11 Apa rece MC 6,00",
    )
    bill = parse_bill_text(text)
    assert [m.meter for m in bill.meters] == ["OLD0000001", "I26BA000001"]
    assert bill.current is not None and bill.current.index == 6
    assert bill.consumption == 10


def test_period_across_new_year() -> None:
    text = (
        load_fixture("factura.txt")
        .replace("13.10 - 10.11", "12.12 - 12.01")
        .replace("13.10.2026 - 10.11.2026", "12.12.2026 - 12.01.2027")
    )
    [meter] = parse_bill_text(text).meters
    assert (meter.period_start, meter.period_end) == (date(2026, 12, 12), date(2027, 1, 12))


def test_years_from_issue_date_without_bill_period() -> None:
    text = load_fixture("factura.txt").replace("Perioada factura: 13.10.2026 - 10.11.2026", "")
    bill = parse_bill_text(text)
    assert bill.period_end is None
    assert bill.meters[0].period_end == date(2026, 11, 10)


def test_decimal_indexes() -> None:
    text = load_fixture("factura.txt").replace("    31 41 10 ", "    31,5 41,25 9,75 ")
    [meter] = parse_bill_text(text).meters
    assert (meter.previous_index, meter.index) == (Decimal("31.5"), Decimal("41.25"))


def test_bill_without_meter_lines() -> None:
    """E.g. a flat-rate (pausal) contract: the table exists but has no meter."""
    bill = parse_bill_text(load_fixture("factura.txt").replace(METER_LINE, "  Apa rece MC 10,00"))
    assert bill.meters == ()
    assert bill.current is None
    assert bill.consumption is None


def test_cost_sharing_bill() -> None:
    """A bill for consumption shared out by an annex has no meter reading on it."""
    text = load_fixture("factura.txt").replace(
        METER_LINE, "Consum aferent perioadei 01.04 - 30.04\nconform anexei\n      7,51      0,83"
    )
    bill = parse_bill_text(text)
    assert bill.meters == ()
    assert build_rows([parse_bill_text(load_fixture("factura.txt")), bill])[-1]["state"] == 41


def test_not_a_bill() -> None:
    with pytest.raises(CasomesParseError, match="no meter table"):
        parse_bill_text("Factura\nTotal factura curenta: 10")


def test_not_a_pdf() -> None:
    with pytest.raises(CasomesParseError, match="not a PDF"):
        pdf_text(b"<html>login</html>")
    with pytest.raises(CasomesParseError, match="could not read"):
        pdf_text(b"%PDF-1.4 broken")


def test_saved_and_loaded() -> None:
    bill = parse_bill_text(load_fixture("factura.txt"))
    assert BillDetails.from_json(bill.to_json()) == bill


@pytest.fixture
def romania() -> Iterator[None]:
    before = dt_util.get_default_time_zone()
    dt_util.set_default_time_zone(ZoneInfo("Europe/Bucharest"))
    yield
    dt_util.set_default_time_zone(before)


def test_statistics_rows(romania: None) -> None:
    bills = [parse_bill_text(bill_text(n)) for n in (1, 3, 2)]  # any order
    rows = build_rows(bills)
    # A starting point (bill 3's previous index), then one row per bill.
    assert [(r["state"], r["sum"]) for r in rows] == [(27, 0), (29, 2), (31, 4), (41, 14)]
    starts = [r["start"] for r in rows]
    assert starts == sorted(starts)
    assert all(s.tzinfo is UTC and s.minute == 0 and s.second == 0 for s in starts)
    # Midnight in Romania (UTC+2 in winter, UTC+3 in summer).
    assert starts[-1] == datetime(2026, 11, 9, 22, tzinfo=UTC)
    assert starts[0] == datetime(2026, 8, 13, 21, tzinfo=UTC)


def test_statistics_rows_without_readings() -> None:
    no_meter = parse_bill_text(
        load_fixture("factura.txt").replace(METER_LINE, "  Apa rece MC 10,00")
    )
    assert build_rows([no_meter]) == []
