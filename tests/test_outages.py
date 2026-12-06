"""Reading the outage notices (real ones from notificari.casomes.ro) and matching addresses."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pytest

from homeassistant.util import dt as dt_util

from custom_components.casomes.bill import pdf_text
from custom_components.casomes.outages import (
    KIND_FAILURE,
    KIND_NOTICE,
    Notice,
    NoticeDetails,
    Place,
    locality_key,
    parse_notice,
    parse_notices_page,
    street_key,
)
from custom_components.casomes.parser import CasomesParseError

from .conftest import NOTICE_TEXTS, load_fixture, make_pdf, notice_url, without_notices

SEEN = date(2026, 12, 6)
TZ = ZoneInfo("Europe/Bucharest")


@pytest.fixture(autouse=True)
def romania() -> Iterator[None]:
    before = dt_util.get_default_time_zone()
    dt_util.set_default_time_zone(TZ)
    yield
    dt_util.set_default_time_zone(before)


def titles() -> dict[str, str]:
    return {n.url: n.title for n in parse_notices_page(load_fixture("notices.html"))}


def real(pdf_id: str) -> NoticeDetails:
    return parse_notice(
        load_fixture(NOTICE_TEXTS[pdf_id]), titles()[notice_url(pdf_id)], SEEN
    )


# --- the list ----------------------------------------------------------------------


def test_notices_page() -> None:
    notices = parse_notices_page(load_fixture("notices.html"))
    assert [n.url for n in notices] == [notice_url(i) for i in NOTICE_TEXTS]
    assert [n.kind for n in notices] == [KIND_FAILURE, KIND_FAILURE, KIND_NOTICE, KIND_NOTICE, KIND_NOTICE]
    assert notices[0].title == (
        "Anunț privind întreruperea furnizării apei ca urmare a unei avarii, "
        "Sâmbătă, 5 Decembrie, valabil pentru localitatea Gilău"
    )


def test_no_notices_is_fine() -> None:
    assert parse_notices_page(without_notices(load_fixture("notices.html"))) == []


def test_another_page_is_an_error() -> None:
    with pytest.raises(CasomesParseError):
        parse_notices_page("<html><body><form>Sign in</form></body></html>")


# --- one notice --------------------------------------------------------------------


def test_pipe_failure() -> None:
    gilau = real("6b1409f0aee8e")
    assert gilau.day == date(2026, 12, 5)
    assert (gilau.start, gilau.end) == (None, time(22, 0))
    assert gilau.localities == ("GILAU",)
    assert gilau.streets == (
        "Str. Nurcariei",
        "str. Capalna",
        "str. Orizontului",  # wrapped onto the next line after "str."
        "str. Padurii",
        "str. Taului",
        "str. 1 Decembrie 1918 (partial)",
    )
    campenesti = real("6b12d5eed3c6a")
    assert (campenesti.day, campenesti.end) == (date(2026, 12, 4), time(23, 0))
    assert campenesti.streets == ("Str. Saturn",)


def test_free_text_notices_have_no_times() -> None:
    """No water at the source: ongoing, for the whole locality."""
    finciu = real("6ac8be3fe797c")
    assert finciu == NoticeDetails(localities=("Finciu",))
    # Localities only in the text, in capitals.
    assert real("6b12b9e41963d").localities == ("RONA", "HUSIA")


def test_supply_hours_are_not_an_outage() -> None:
    """"apa se furnizeaza zilnic intre 19:00 - 22:00" is when water IS there."""
    dangau = real("6b1261d0f2b14")
    assert (dangau.day, dangau.start, dangau.end) == (None, None, None)
    assert dangau.localities == (
        "Dângău Mare",
        "Dângău Mic",
        "Bălcești",
        "Ileanda",
        "Bizusa",
        "Rus",
        "Fântanele",
        "Fildu de Sus",
    )


def test_through_a_pdf() -> None:
    text = load_fixture("notice_gilau.txt")
    title = titles()[notice_url("6b1409f0aee8e")]
    assert parse_notice(pdf_text(make_pdf(text)), title, SEEN) == parse_notice(text, title, SEEN)


def test_unreadable_pdf_falls_back_to_the_title() -> None:
    details = parse_notice("", titles()[notice_url("6b1409f0aee8e")], SEEN)
    assert details == NoticeDetails(day=date(2026, 12, 5), localities=("Gilău",))


def test_title_date_across_new_year() -> None:
    title = "Anunț privind întreruperea furnizării apei, Vineri, 1 Ianuarie, valabil pentru localitatea Gilău"
    assert parse_notice("", title, date(2026, 12, 30)).day == date(2027, 1, 1)
    assert parse_notice("", title.replace("1 Ianuarie", "30 Decembrie"), date(2027, 1, 2)).day == date(2026, 12, 30)


def test_starting_from_is_not_a_single_day() -> None:
    title = "Anunț furnizare apă după program începând cu 5 Decembrie în localitatea Rus"
    assert parse_notice("", title, SEEN).day is None


def test_planned_works_with_hours() -> None:
    text = (
        "BULETIN INFORMATIV\n"
        "Data efectuarii lucrarii: 10.12.2026\n"
        "Localitatea/Localitatile: CLUJ-NAPOCA\n"
        "Strada/lista strazilor afectate: B-dul 21 Decembrie 1989 nr. 1-20, Calea Turzii;\n"
        "Interval orar: 09:00 - 16:30\n"
    )
    details = parse_notice(text, "Anunț lucrări programate", SEEN)
    assert (details.day, details.start, details.end) == (date(2026, 12, 10), time(9), time(16, 30))
    assert details.streets == ("B-dul 21 Decembrie 1989 nr. 1-20", "Calea Turzii")


def test_whole_locality() -> None:
    text = load_fixture("notice_gilau.txt").replace(
        "Str. Nurcariei, str. Capalna, str.\nOrizontului, str. Padurii, str. Taului, str. 1 Decembrie 1918 (partial);",
        "toate strazile;",
    )
    assert parse_notice(text, "", SEEN).streets == ()


# --- matching ----------------------------------------------------------------------


def test_place_from_the_portal_address() -> None:
    assert Place.from_address("CJ, CLUJ-NAPOCA, ION RATIU, nr. 7") == Place("CLUJ-NAPOCA", "ION RATIU")
    assert Place.from_address("CJ, GILAU, nr. 12") == Place("GILAU", None)
    assert Place.from_address("CLUJ-NAPOCA") is None
    assert Place.from_address(None) is None


@pytest.mark.parametrize(
    ("a", "b", "same"),
    [
        ("mun. Cluj-Napoca", "CLUJ NAPOCA", True),
        ("Gilău", "GILAU", True),
        ("Dângău Mare", "Dângău Mic", False),
    ],
)
def test_locality_key(a: str, b: str, same: bool) -> None:
    assert (locality_key(a) == locality_key(b)) is same


def test_street_key() -> None:
    assert street_key("Str. Ion Ratiu nr. 3") == ("strada", "ion ratiu")
    assert street_key("ION RATIU") == (None, "ion ratiu")
    assert street_key("B-dul 21 Decembrie 1989") == ("bulevardul", "21 decembrie 1989")
    assert street_key("Bd. 21 Decembrie 1989") == ("bulevardul", "21 decembrie 1989")
    assert street_key("str. 1 Decembrie 1918 (partial)") == ("strada", "1 decembrie 1918")
    assert street_key("Str.") is None


def notice(details: NoticeDetails, *, seen: str = "2026-12-05 10:00", listed: bool = True) -> Notice:
    first_seen = datetime.fromisoformat(seen).replace(tzinfo=TZ)
    return Notice(
        url=notice_url("x"),
        title="t",
        kind=KIND_FAILURE,
        first_seen=first_seen,
        last_seen=first_seen,
        listed=listed,
        details=details,
    )


@pytest.mark.parametrize(
    ("place", "expected"),
    [
        (Place("Gilău", "Strada Padurii"), False),  # listed: affected
        (Place("GILAU", "PADURII"), False),  # the portal writes no street type
        (Place("Gilau", "1 Decembrie 1918"), True),  # "(partial)"
        (Place("Gilau", "Strada Lunga"), None),  # another street
        (Place("Gilau", "Calea Padurii"), None),  # same name, another street type
        (Place("Gilau"), True),  # any street in the locality
        (Place("Cluj-Napoca", "Strada Padurii"), None),  # another locality
    ],
)
def test_matches(place: Place, expected: bool | None) -> None:
    assert notice(real("6b1409f0aee8e")).matches(place) is expected


def test_whole_locality_matches_every_street() -> None:
    assert notice(real("6ac8be3fe797c")).matches(Place("FINCIU", "Strada Mare")) is False


def at(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=TZ)


def test_failure_window() -> None:
    """From when it was announced until the estimated restore time."""
    gilau = notice(real("6b1409f0aee8e"))
    assert gilau.window(at("2026-12-05 12:00")) == (at("2026-12-05 10:00"), at("2026-12-05 22:00"))
    assert gilau.is_active(at("2026-12-05 21:59"))
    assert not gilau.is_active(at("2026-12-05 22:00"))
    assert not gilau.is_active(at("2026-12-05 09:00"))
    # Taken off the list: over, whatever the estimate said.
    assert not notice(real("6b1409f0aee8e"), listed=False).is_active(at("2026-12-05 12:00"))


def test_failure_seen_after_its_day_started() -> None:
    gilau = notice(real("6b1409f0aee8e"), seen="2026-12-04 20:00")
    assert gilau.window(at("2026-12-04 20:00"))[0] == at("2026-12-05 00:00")
    assert gilau.is_upcoming(at("2026-12-04 20:00"))


def test_planned_window_over_midnight() -> None:
    details = NoticeDetails(day=date(2026, 12, 10), start=time(22), end=time(4), localities=("X",))
    assert notice(details).window(at("2026-12-05 12:00")) == (at("2026-12-10 22:00"), at("2026-12-11 04:00"))


def test_undated_notice_is_on_while_listed() -> None:
    finciu = notice(real("6ac8be3fe797c"))
    assert finciu.window(at("2026-12-20 12:00")) == (at("2026-12-05 10:00"), None)
    assert finciu.is_active(at("2026-12-20 12:00"))


def test_saved_and_loaded() -> None:
    for pdf_id in NOTICE_TEXTS:
        item = notice(real(pdf_id))
        assert Notice.from_json(item.to_json()) == item
