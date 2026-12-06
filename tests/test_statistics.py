"""The meter history in the recorder (needs the recorder set up before Home Assistant)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from itertools import pairwise

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from homeassistant.components.recorder import Recorder
from homeassistant.components.recorder.statistics import (
    list_statistic_ids,
    statistics_during_period,
)
from homeassistant.core import HomeAssistant

from custom_components.casomes.statistics import statistic_id

from .conftest import ACCOUNT, FakePortal

AddEntry = Callable[..., Awaitable[MockConfigEntry]]


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(recorder_mock: Recorder, enable_custom_integrations):
    """Like conftest's, but with the recorder set up before Home Assistant starts."""
    yield


async def _rows(recorder: Recorder, hass: HomeAssistant) -> list[dict]:
    stats = await recorder.async_add_executor_job(
        statistics_during_period,
        hass,
        datetime(2025, 1, 1, tzinfo=UTC),
        None,
        {statistic_id(ACCOUNT)},
        "hour",
        None,
        {"state", "sum"},
    )
    return stats[statistic_id(ACCOUNT)]


async def test_history_is_added_to_the_recorder(
    recorder_mock: Recorder,
    hass: HomeAssistant,
    portal: FakePortal,
    add_entry: AddEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    await hass.config.async_set_time_zone("Europe/Bucharest")
    freezer.move_to("2026-12-05 10:00:00+02:00")
    entry = await add_entry()
    await async_wait_recording_done(hass)

    rows = await _rows(recorder_mock, hass)
    # A starting point plus one row per bill, oldest first, back to bill 14.
    assert len(rows) == 15
    assert (rows[0]["state"], rows[0]["sum"]) == (5, 0)
    assert (rows[-1]["state"], rows[-1]["sum"]) == (41, 2 * 13 + 10)
    # Dated by the reading (midnight, Romanian time), not by the download.
    assert datetime.fromtimestamp(rows[-1]["start"], UTC) == datetime(
        2026, 11, 9, 22, tzinfo=UTC
    )
    assert all(b["start"] > a["start"] for a, b in pairwise(rows))

    [meta] = await recorder_mock.async_add_executor_job(
        list_statistic_ids, hass, {statistic_id(ACCOUNT)}
    )
    assert meta["name"] == "Apă STRADA EXEMPLU, nr. 1 contor"
    assert meta["source"] == "casomes"
    assert meta["statistics_unit_of_measurement"] == "m³"
    assert meta["has_sum"] is True

    # Reloading (a restart) doesn't add rows twice.
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    await async_wait_recording_done(hass)
    assert len(await _rows(recorder_mock, hass)) == 15
