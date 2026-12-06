"""Reading the portal's pages (fixtures are anonymized copies of real pages)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from custom_components.casomes.parser import (
    CasomesParseError,
    Location,
    is_login_page,
    parse_amount,
    parse_csrf_token,
    parse_date,
    parse_invoices_page,
    parse_readings_page,
)

from .conftest import ACCOUNT, CSRF, load_fixture, with_paid, with_second_location


def test_bills_page() -> None:
    [loc] = parse_invoices_page(load_fixture("facturi.html"))
    assert loc.contract_account == ACCOUNT
    assert loc.partner_code == "1000000001"
    assert loc.holder == "POPESCU ION"
    # The holder's name, repeated before the address on the page, is dropped.
    assert loc.address == "CJ, CLUJ-NAPOCA, STRADA EXEMPLU, nr. 1"
    assert loc.street == "STRADA EXEMPLU, nr. 1"
    assert len(loc.invoices) == 14

    latest = loc.latest_invoice
    assert latest is not None
    assert latest.number == "CPO0000001"
    assert latest.issue_date == date(2026, 11, 16)
    assert latest.due_date == date(2026, 12, 1)
    assert latest.amount == Decimal("186.96")
    assert latest.paid == Decimal("186.96")
    assert latest.status == "Incasat"
    assert latest.is_paid

    oldest = loc.invoices[-1]
    assert (oldest.number, oldest.issue_date, oldest.amount) == (
        "CPO0000014",
        date(2025, 10, 20),
        Decimal("437.96"),
    )

    assert loc.amount_due == 0
    assert loc.unpaid_invoices == ()
    assert loc.next_due_date is None
    assert not loc.overdue(date(2030, 1, 1))


def test_unpaid_and_part_paid_bills() -> None:
    html = with_paid(load_fixture("facturi.html"), 0, "0.00 lei")
    html = with_paid(html, 1, "100.00 lei")  # bill 2: 186.48, part paid
    [loc] = parse_invoices_page(html)

    assert [i.number for i in loc.unpaid_invoices] == ["CPO0000001", "CPO0000002"]
    assert loc.amount_due == Decimal("186.96") + Decimal("86.48")
    # The earliest due date among the unpaid bills.
    assert loc.next_due_date == date(2026, 11, 3)
    assert loc.overdue(date(2026, 11, 4))
    assert not loc.overdue(date(2026, 11, 3))


def test_dash_in_paid_column_means_nothing_paid() -> None:
    [loc] = parse_invoices_page(with_paid(load_fixture("facturi.html"), 0, "-"))
    assert loc.amount_due == Decimal("186.96")


def test_two_locations() -> None:
    locs = parse_invoices_page(with_second_location(load_fixture("facturi.html")))
    assert [loc.contract_account for loc in locs] == [ACCOUNT, "230000000002"]
    assert locs[1].street == "STRADA A DOUA, nr. 2"
    assert len(locs[1].invoices) == 14


def test_location_without_bills() -> None:
    html = """
    <section class="abonat-section">
      <span><b>Cont contract:</b> 230000000009</span>
      <span><b>Nume:</b> X</span>
    </section>"""
    [loc] = parse_invoices_page(html)
    assert loc.invoices == ()
    assert loc.latest_invoice is None
    assert loc.amount_due == 0


def test_renamed_column_is_an_error_not_a_wrong_value() -> None:
    html = load_fixture("facturi.html").replace("<th>Data scadenta</th>", "<th>Scadenta</th>")
    with pytest.raises(CasomesParseError, match="data scadenta"):
        parse_invoices_page(html)


def test_location_without_account_is_an_error() -> None:
    html = load_fixture("facturi.html").replace("Cont contract:", "Contract:")
    with pytest.raises(CasomesParseError, match="contract account"):
        parse_invoices_page(html)


def test_login_page_instead_of_bills_is_an_error() -> None:
    with pytest.raises(CasomesParseError, match="login page"):
        parse_invoices_page(load_fixture("login.html"))
    with pytest.raises(CasomesParseError, match="login page"):
        parse_readings_page(load_fixture("login.html"))


def test_reading_window() -> None:
    windows = parse_readings_page(load_fixture("autocitire.html"))
    window = windows[ACCOUNT]
    assert window.location_id == "5000000001"
    assert window.start == date(2026, 11, 30)
    assert window.end == date(2026, 12, 9)
    assert window.self_read_index is None
    assert not window.is_open(date(2026, 11, 29))
    assert window.is_open(date(2026, 11, 30))
    assert window.is_open(date(2026, 12, 9))
    assert not window.is_open(date(2026, 12, 10))


def test_reading_window_with_index_sent_and_no_interval() -> None:
    html = (
        load_fixture("autocitire.html")
        .replace("<div>-</div>", "<div>1234</div>")
        .replace("30.11.2026 =&gt; 09.12.2026", "")
    )
    window = parse_readings_page(html)[ACCOUNT]
    assert window.self_read_index == "1234"
    assert window.start is None and window.end is None
    assert not window.is_open(date(2026, 12, 1))


def test_reading_page_without_table() -> None:
    assert parse_readings_page("<div class='card'>Nu aveti locatii</div>") == {}


def test_login_page() -> None:
    assert is_login_page(load_fixture("login.html"))
    assert not is_login_page(load_fixture("facturi.html"))
    assert parse_csrf_token(load_fixture("login.html")) == CSRF
    with pytest.raises(CasomesParseError):
        parse_csrf_token(load_fixture("facturi.html"))


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("186.96 lei", Decimal("186.96")),
        ("1.234,56 lei", Decimal("1234.56")),
        ("1,234.56 lei", Decimal("1234.56")),
        ("12,5 lei", Decimal("12.5")),
        ("0 lei", Decimal(0)),
        ("-", Decimal(0)),
        ("", Decimal(0)),
    ],
)
def test_amounts(text: str, expected: Decimal) -> None:
    assert parse_amount(text) == expected


def test_bad_amount() -> None:
    with pytest.raises(CasomesParseError):
        parse_amount("lei")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("16/11/2026", date(2026, 11, 16)),
        ("30.11.2026", date(2026, 11, 30)),
        ("-", None),
        ("", None),
    ],
)
def test_dates(text: str, expected: date | None) -> None:
    assert parse_date(text) == expected


def test_bad_date() -> None:
    with pytest.raises(CasomesParseError):
        parse_date("mâine")


def test_street_fallbacks() -> None:
    def loc(address: str | None) -> Location:
        return Location("1", None, None, address, ())

    assert loc(None).street is None
    assert loc("STRADA X").street == "STRADA X"
