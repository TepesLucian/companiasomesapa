"""The meter index as long-term statistics, dated by the actual readings.

Bills arrive weeks after the meter is read, and only once a month. A sensor's
own statistics would put each month's m³ on the day the bill was downloaded
and start only when the integration was installed. Instead, every bill's
reading is added to the recorder at its reading date, including the bills
from before the integration was set up. The result shows in a Statistics
graph card (the index, or m³ per month) and can be picked as a water source in
the Energy dashboard.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime, time
from decimal import Decimal
import logging

from homeassistant.components.recorder.models import (
    StatisticData,
    StatisticMeanType,
    StatisticMetaData,
)
from homeassistant.components.recorder.statistics import async_add_external_statistics
from homeassistant.const import UnitOfVolume
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import VolumeConverter

from .bill import BillDetails
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)


def statistic_id(account: str) -> str:
    return f"{DOMAIN}:water_{account}"


def _midnight(day: date) -> datetime:
    return dt_util.as_utc(datetime.combine(day, time(), tzinfo=dt_util.get_default_time_zone()))


def build_rows(bills: Iterable[BillDetails]) -> list[StatisticData]:
    """One row per reading: `state` is the index, `sum` the m³ used since the first bill.

    The first bill's previous index is added at its period start, so the
    first bill's consumption shows too.
    """
    dated = sorted(
        (b for b in bills if b.current is not None and b.current.period_end is not None),
        key=lambda b: b.current.period_end,  # type: ignore[union-attr]
    )
    rows: dict[datetime, StatisticData] = {}
    total = Decimal(0)
    for n, bill in enumerate(dated):
        meter = bill.current
        assert meter is not None and meter.period_end is not None
        first = bill.meters[0]
        if n == 0 and first.period_start is not None and first.period_start < meter.period_end:
            rows[_midnight(first.period_start)] = StatisticData(
                start=_midnight(first.period_start),
                state=float(first.previous_index),
                sum=0.0,
            )
        total += bill.consumption or Decimal(0)
        rows[_midnight(meter.period_end)] = StatisticData(
            start=_midnight(meter.period_end), state=float(meter.index), sum=float(total)
        )
    return [rows[start] for start in sorted(rows)]


def async_import(
    hass: HomeAssistant, account: str, name: str, bills: Iterable[BillDetails]
) -> int:
    """Add (or update) the readings of one location. Returns the number of rows."""
    if "recorder" not in hass.config.components:
        return 0
    rows = build_rows(bills)
    if not rows:
        return 0
    metadata = StatisticMetaData(
        mean_type=StatisticMeanType.NONE,
        has_sum=True,
        name=name,
        source=DOMAIN,
        statistic_id=statistic_id(account),
        unit_class=VolumeConverter.UNIT_CLASS,
        unit_of_measurement=UnitOfVolume.CUBIC_METERS,
    )
    async_add_external_statistics(hass, metadata, rows)
    _LOGGER.debug("Added %d meter readings to %s", len(rows), statistic_id(account))
    return len(rows)
