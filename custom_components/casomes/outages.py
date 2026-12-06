"""Water outage notices from notificari.casomes.ro, matched to an address.

Compania de Apă Someș lists its outage notices at NOTICES_URL (the page
embedded in casomes.ro/anunturi): a title and a PDF per notice. It needs no
login. Most notices about a pipe failure (avarie) follow a template:

    Data efectuarii lucrarii: 05 Decembrie 2026
    Localitatea/Localitatile: GILAU
    Strada/lista strazilor afectate: Str. Nurcariei, str. Capalna, ... (partial);
    Ora estimata pentru reluarea serviciului: 22:00

Others are free text (no water at the source, water on a schedule). Only the
labelled fields above are trusted for dates and times: free text like "apa
se furnizeaza intre 19:00 - 22:00" gives the hours water *is* there, so it is
never read as an outage window. A notice without a date counts as ongoing
for its localities while it is listed.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
import re
from typing import Any
import unicodedata

from homeassistant.util import dt as dt_util

from .parser import CasomesParseError, Node, normalize, parse_html

NOTICES_HOST = "notificari.casomes.ro"
NOTICES_URL = "https://notificari.casomes.ro/blogs"
NOTICE_PDF_PATTERN = re.compile(
    "^" + re.escape("https://notificari.casomes.ro/storage/website/") + r"[A-Za-z0-9_-]+\.pdf$"
)

KIND_FAILURE = "failure"  # avarie: a pipe broke, usually announced after the water is off
KIND_PLANNED = "planned"  # lucrări programate
KIND_NOTICE = "notice"  # anything else (no water at the source, supply on a schedule, ...)

_MONTHS = {
    name: n
    for n, name in enumerate(
        (
            "ianuarie",
            "februarie",
            "martie",
            "aprilie",
            "mai",
            "iunie",
            "iulie",
            "august",
            "septembrie",
            "octombrie",
            "noiembrie",
            "decembrie",
        ),
        start=1,
    )
}
_MONTH = "|".join(_MONTHS)


# --- the list ----------------------------------------------------------------------


@dataclass(frozen=True)
class ListedNotice:
    """A notice as listed on NOTICES_URL."""

    url: str  # its PDF: also its identity
    title: str
    kind: str


def _kind(icon: str) -> str:
    name = normalize(icon.rsplit("/", 1)[-1])
    if "avari" in name:
        return KIND_FAILURE
    if "program" in name or "lucrar" in name:
        return KIND_PLANNED
    return KIND_NOTICE


def _card(node: Node) -> Node | None:
    parent = node.parent
    while parent is not None and "card" not in parent.classes:
        parent = parent.parent
    return parent


def parse_notices_page(html: str) -> list[ListedNotice]:
    """The notices on the page, newest first. An empty list means no outages."""
    root = parse_html(html)
    notices: dict[str, ListedNotice] = {}
    for link in root.find_all("a"):
        url = link.attrs.get("href", "")
        heading = link.find("h2")
        if heading is None or not NOTICE_PDF_PATTERN.match(url) or url in notices:
            continue
        card = _card(link)
        icon = card.find("img") if card else None
        notices[url] = ListedNotice(
            url=url, title=heading.text(), kind=_kind(icon.attrs.get("src", "") if icon else "")
        )
    if not notices and "anunt" not in normalize(root.text()):
        raise CasomesParseError("the notices page doesn't look like a list of notices")
    return list(notices.values())


# --- one notice --------------------------------------------------------------------


@dataclass(frozen=True)
class NoticeDetails:
    """What a notice's PDF (or, failing that, its title) says."""

    day: date | None = None
    start: time | None = None
    end: time | None = None  # estimated restore time
    localities: tuple[str, ...] = ()
    streets: tuple[str, ...] = ()  # empty: the whole locality


_LABELS = {
    "day": r"data(?: efectuarii)?(?: lucrarii| lucrarilor| interventiei)?",
    "localities": r"localitatea\s*/\s*localitatile|localitatile|localitatea",
    "streets": r"strada\s*/\s*lista strazilor afectate|lista strazilor afectate"
    r"|strazi(?:le)? afectate|strada|strazile",
    "end": r"ora estimata (?:pentru |de )?reluare[a]?(?: a)?(?: serviciului)?|ora reluarii",
    "interval": r"interval(?:ul)? orar",
}
_LABEL_LINE = {
    key: re.compile(rf"^\s*(?:{pattern})\s*:", re.I) for key, pattern in _LABELS.items()
}
_TIME = r"(\d{1,2})[:.](\d{2})"
_WHOLE_LOCALITY = re.compile(r"toate strazile|intreaga localitate|integral")


def _label(line: str) -> str | None:
    plain = normalize(line)
    return next((key for key, regex in _LABEL_LINE.items() if regex.match(plain)), None)


def _fields(text: str) -> dict[str, str]:
    """Labelled fields, each value possibly running over several lines."""
    fields: dict[str, str] = {}
    lines = text.splitlines()
    n = 0
    while n < len(lines):
        key = _label(lines[n])
        if key is None or key in fields:
            n += 1
            continue
        value = lines[n].split(":", 1)[1].strip()
        n += 1
        # The street list wraps (even after "str."); it ends at the next label,
        # a blank line or ";".
        while key == "streets" and n < len(lines) and not value.rstrip().endswith(";"):
            if not lines[n].strip() or _label(lines[n]):
                break
            value = f"{value} {lines[n].strip()}"
            n += 1
        fields[key] = value.strip().rstrip(";.").strip()
    return fields


def _parse_time(text: str) -> time | None:
    match = re.search(_TIME, text)
    if not match:
        return None
    hour, minute = int(match.group(1)), int(match.group(2))
    if hour == 24 and minute == 0:
        return time(23, 59)
    return time(hour, minute) if hour < 24 and minute < 60 else None


def _parse_day(text: str, seen: date) -> date | None:
    """`05 Decembrie 2026`, `5 Decembrie` (year from when it was seen) or `05.12.2026`."""
    plain = normalize(text)
    if match := re.search(r"\b(\d{1,2})[./](\d{1,2})[./](\d{4})\b", plain):
        day, month, year = (int(g) for g in match.groups())
    elif match := re.search(rf"\b(\d{{1,2}})\s+({_MONTH})\b(?:\s+(\d{{4}}))?", plain):
        day, month = int(match.group(1)), _MONTHS[match.group(2)]
        if match.group(3):
            year = int(match.group(3))
        else:
            # A notice is about the coming days: December seen in January is last year's.
            year = seen.year
            if month - seen.month > 6:
                year -= 1
            elif seen.month - month > 6:
                year += 1
    else:
        return None
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _split_names(text: str) -> list[str]:
    parts = re.split(r"\s*[,;]\s*|\s+(?:si|și|şi)\s+", text.strip())
    return [p.strip(" .-–") for p in parts if p.strip(" .-–")]


_TITLE_LOCALITIES = re.compile(
    r"(?:localitatea|localitatile|loc\.)\s+(.+?)\s*(?:$|[.:(]|\s-\s)", re.I
)
# In free text, localities are written in capitals: "in localitatile RONA si HUSIA se ...".
_BODY_LOCALITIES = re.compile(
    r"localitat(?:ea|ile)\s+((?:[A-Z][A-Z-]*(?:\s*,\s*|\s+si\s+|\s+)?)+)"
)


def _title_localities(title: str) -> list[str]:
    plain = normalize(title)
    match = _TITLE_LOCALITIES.search(plain)
    if not match:
        return []
    # Take the same span from the title as written (normalize keeps word boundaries).
    words = len(match.group(1).split())
    start_word = len(plain[: match.start(1)].split())
    original = " ".join(title.split()[start_word : start_word + words])
    return _split_names(original)


def _body_localities(text: str) -> list[str]:
    plain = "".join(c for c in unicodedata.normalize("NFKD", text) if c.isascii())
    found: list[str] = []
    for match in _BODY_LOCALITIES.finditer(plain):
        names = re.sub(r"\s+", " ", match.group(1)).strip()
        found.extend(n for n in _split_names(names) if len(n) > 1)
    return found


def parse_notice(text: str, title: str, seen: date) -> NoticeDetails:
    """Read a notice's PDF text. Pass "" when the PDF couldn't be read: the
    title alone gives the localities and, often, the day."""
    fields = _fields(text) if text else {}

    day = _parse_day(fields["day"], seen) if "day" in fields else None
    if day is None and "incepand" not in normalize(title):
        day = _parse_day(title, seen)
    start = end = None
    if "interval" in fields:
        times = re.findall(_TIME, fields["interval"])
        if len(times) >= 2:
            start = _parse_time(":".join(times[0]))
            end = _parse_time(":".join(times[1]))
    if "end" in fields:
        end = _parse_time(fields["end"]) or end
    if day is None:
        # Times without a day can't be placed.
        start = end = None

    if fields.get("localities"):
        localities = _split_names(fields["localities"])
    else:
        # The title's spelling (with diacritics) first; the body's capitals add the rest.
        by_key: dict[str, str] = {}
        for name in (*_title_localities(title), *_body_localities(text)):
            by_key.setdefault(locality_key(name), name)
        localities = list(by_key.values())

    streets: list[str] = []
    if (value := fields.get("streets")) and not _WHOLE_LOCALITY.search(normalize(value)):
        streets = [s for s in re.split(r"\s*[;,]\s*", value) if s.strip()]

    return NoticeDetails(
        day=day,
        start=start,
        end=end,
        localities=tuple(localities),
        streets=tuple(s.strip() for s in streets),
    )


# --- matching an address -----------------------------------------------------------

_LOCALITY_WORDS = frozenset(
    {"mun", "municipiul", "loc", "localitatea", "oras", "orasul", "com", "comuna", "sat", "satul", "jud"}
)
_STREET_TYPES = {
    "str": "strada",
    "strada": "strada",
    "bd": "bulevardul",
    "bdul": "bulevardul",
    "bld": "bulevardul",
    "bulevardul": "bulevardul",
    "cal": "calea",
    "calea": "calea",
    "al": "aleea",
    "aleea": "aleea",
    "p-ta": "piata",
    "pta": "piata",
    "piata": "piata",
    "sos": "soseaua",
    "soseaua": "soseaua",
    "spl": "splaiul",
    "splaiul": "splaiul",
    "intr": "intrarea",
    "intrarea": "intrarea",
    "pasajul": "pasajul",
}
_PARTIAL = re.compile(r"\(|partial")


def locality_key(name: str) -> str:
    """`mun. Cluj-Napoca` and `CLUJ NAPOCA` -> `cluj napoca`."""
    words = re.sub(r"[-.,]", " ", normalize(name)).split()
    return " ".join(w for w in words if w not in _LOCALITY_WORDS)


def street_key(name: str) -> tuple[str | None, str] | None:
    """`Str. Ion Ratiu nr. 7` -> ("strada", "ion ratiu"); `ION RATIU` -> (None, ...).

    The type is kept apart: `Calea Floresti` and `Strada Floresti` are
    different streets in Cluj-Napoca, but a name written without its type
    matches either.
    """
    plain = normalize(name)
    plain = re.sub(r"\(.*?\)|\(.*$", " ", plain)  # (partial), (intre nr. ...)
    plain = re.sub(r"\bnr\b.*$", " ", plain)
    plain = plain.replace("b-dul", "bd ").replace("p-ta", "pta ")
    words = re.sub(r"[-.,]", " ", plain).split()
    if not words:
        return None
    kind = _STREET_TYPES.get(words[0])
    if kind is not None:
        words = words[1:]
    return (kind, " ".join(words)) if words else None


def _same_street(a: tuple[str | None, str], b: tuple[str | None, str]) -> bool:
    return a[1] == b[1] and (a[0] is None or b[0] is None or a[0] == b[0])


@dataclass(frozen=True)
class Place:
    """An address to look for in the notices."""

    locality: str
    street: str | None = None

    @classmethod
    def from_address(cls, address: str | None) -> Place | None:
        """From the portal's `CJ, CLUJ-NAPOCA, ION RATIU, nr. 7`."""
        if not address:
            return None
        parts = [p.strip() for p in address.split(",") if p.strip()]
        if len(parts) < 2:
            return None
        streets = [
            p for p in parts[2:] if not re.match(r"^(nr|bl|sc|et|ap)\b", normalize(p))
        ]
        return cls(locality=parts[1], street=streets[0] if streets else None)


# --- a notice, as remembered -------------------------------------------------------


@dataclass(frozen=True)
class Notice:
    """A notice as kept between checks (in .storage)."""

    url: str
    title: str
    kind: str
    first_seen: datetime
    last_seen: datetime
    listed: bool
    details: NoticeDetails
    error: str | None = None  # why the PDF couldn't be read (the title was used)
    retry: bool = False  # download failed: try again

    def window(self, now: datetime) -> tuple[datetime, datetime | None]:
        """When the water is off (local time). The end is None while an
        undated notice is still listed."""
        d = self.details
        tz = dt_util.get_default_time_zone()
        if d.day is None:
            return dt_util.as_local(self.first_seen), (
                None if self.listed else dt_util.as_local(self.last_seen)
            )
        day_start = datetime.combine(d.day, time(0), tz)
        end = (
            datetime.combine(d.day, d.end, tz)
            if d.end is not None
            else day_start + timedelta(days=1)
        )
        if d.start is not None:
            start = datetime.combine(d.day, d.start, tz)
            if end <= start:
                end += timedelta(days=1)
        else:
            # A failure is announced on the day: it started at the latest when it was announced.
            seen = dt_util.as_local(self.first_seen)
            start = seen if day_start <= seen < end else day_start
        return start, end

    def is_active(self, now: datetime) -> bool:
        start, end = self.window(now)
        return self.listed and start <= now and (end is None or now < end)

    def is_upcoming(self, now: datetime) -> bool:
        return self.listed and self.window(now)[0] > now

    def matches(self, place: Place) -> bool | None:
        """None: not about this place. Else whether it affects the street only
        partly (or may not affect it at all, for a place without a street)."""
        ours = locality_key(place.locality)
        if not ours or ours not in {locality_key(n) for n in self.details.localities}:
            return None
        if not self.details.streets:
            return False
        street = street_key(place.street) if place.street else None
        if street is None:
            # A locality-wide watch: any street there.
            return True
        for listed in self.details.streets:
            key = street_key(listed)
            if key is not None and _same_street(key, street):
                return bool(_PARTIAL.search(normalize(listed)))
        return None

    def to_json(self) -> dict[str, Any]:
        d = self.details
        return {
            "url": self.url,
            "title": self.title,
            "kind": self.kind,
            "first_seen": self.first_seen.isoformat(),
            "last_seen": self.last_seen.isoformat(),
            "listed": self.listed,
            "day": d.day.isoformat() if d.day else None,
            "start": d.start.isoformat("minutes") if d.start else None,
            "end": d.end.isoformat("minutes") if d.end else None,
            "localities": list(d.localities),
            "streets": list(d.streets),
            "error": self.error,
            "retry": self.retry,
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Notice:
        def clock(value: str | None) -> time | None:
            return time.fromisoformat(value) if value else None

        return cls(
            url=data["url"],
            title=data["title"],
            kind=data["kind"],
            first_seen=datetime.fromisoformat(data["first_seen"]),
            last_seen=datetime.fromisoformat(data["last_seen"]),
            listed=data["listed"],
            details=NoticeDetails(
                day=date.fromisoformat(data["day"]) if data["day"] else None,
                start=clock(data["start"]),
                end=clock(data["end"]),
                localities=tuple(data["localities"]),
                streets=tuple(data["streets"]),
            ),
            error=data.get("error"),
            retry=data.get("retry", False),
        )

    def seen_again(self, listed: ListedNotice, now: datetime) -> Notice:
        return replace(self, title=listed.title, kind=listed.kind, last_seen=now, listed=True)
