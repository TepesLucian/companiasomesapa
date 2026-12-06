"""Adding an account and logging in again."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from contextlib import nullcontext
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant import config_entries
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.casomes.const import DOMAIN

from .conftest import EMAIL, PASSWORD, FakePortal

AddEntry = Callable[..., Awaitable[MockConfigEntry]]


async def _start(hass: HomeAssistant, choice: str = "account"):
    """Open "Add integration" and pick an account or an address from the menu."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.MENU
    assert result["menu_options"] == ["account", "address"]
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": choice}
    )


async def test_add_account(hass: HomeAssistant, portal: FakePortal) -> None:
    result = await _start(hass)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_EMAIL: f"  {EMAIL} ", CONF_PASSWORD: PASSWORD}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == EMAIL
    assert result["data"] == {CONF_EMAIL: EMAIL, CONF_PASSWORD: PASSWORD}
    assert result["result"].unique_id == EMAIL


@pytest.mark.parametrize(
    ("setup", "error"),
    [
        ("wrong_password", "invalid_auth"),
        ("down", "cannot_connect"),
        ("crash", "unknown"),
    ],
)
async def test_errors_then_success(
    hass: HomeAssistant, portal: FakePortal, setup: str, error: str
) -> None:
    result = await _start(hass)
    if setup == "down":
        portal.exc = TimeoutError()
    password = "wrong" if setup == "wrong_password" else PASSWORD
    with patch(
        "custom_components.casomes.config_flow.CasomesClient.async_get_data",
        side_effect=RuntimeError("boom"),
    ) if setup == "crash" else nullcontext():
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_EMAIL: EMAIL, CONF_PASSWORD: password}
        )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}
    # The email is kept in the form, the password is not.
    suggested = {
        str(key): (key.description or {}).get("suggested_value")
        for key in result["data_schema"].schema
    }
    assert suggested == {CONF_EMAIL: EMAIL, CONF_PASSWORD: None}

    portal.exc = None
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_EMAIL: EMAIL, CONF_PASSWORD: PASSWORD}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_same_account_twice(
    hass: HomeAssistant, portal: FakePortal, add_entry: AddEntry
) -> None:
    await add_entry()
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_EMAIL: EMAIL.upper(), CONF_PASSWORD: PASSWORD}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reauth(hass: HomeAssistant, portal: FakePortal, add_entry: AddEntry) -> None:
    entry = await add_entry()
    portal.password = "new-password"
    result = await entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PASSWORD: "still-wrong"}
    )
    assert result["errors"] == {"base": "invalid_auth"}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PASSWORD: "new-password"}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_PASSWORD] == "new-password"

