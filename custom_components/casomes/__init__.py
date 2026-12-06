"""The Compania de Apă Someș (myCAS) integration."""

from __future__ import annotations

from datetime import datetime
import logging

from homeassistant.const import CONF_EMAIL, CONF_PASSWORD, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .api import CasomesClient
from .const import CONF_OUTAGES, DOMAIN, update_interval
from .coordinator import (
    RETRY_INTERVAL,
    CasomesConfigEntry,
    CasomesCoordinator,
    CasomesData,
    async_release_outages,
    async_use_outages,
    bill_store,
    create_session,
    outage_store,
    portal_issue,
)

_LOGGER = logging.getLogger(__name__)

ACCOUNT_PLATFORMS = [Platform.BINARY_SENSOR, Platform.CALENDAR, Platform.SENSOR]
ADDRESS_PLATFORMS = [Platform.BINARY_SENSOR, Platform.CALENDAR]

# Until when an account that failed to start is left alone, and why it failed.
# Home Assistant retries a failed setup every 80 seconds or so; when the attempt had
# logged in, that would be a login every 80 seconds while the portal is broken.
DATA_SETUP_HOLD: HassKey[dict[str, tuple[datetime, str]]] = HassKey(f"{DOMAIN}_setup_hold")


def is_account(entry: CasomesConfigEntry) -> bool:
    """A myCAS account, or else an address watched for outages only."""
    return CONF_EMAIL in entry.data


def outages_enabled(entry: CasomesConfigEntry) -> bool:
    return not is_account(entry) or entry.options.get(CONF_OUTAGES, True)


async def async_setup_entry(hass: HomeAssistant, entry: CasomesConfigEntry) -> bool:
    """Set up an account or a watched address from a config entry."""
    account = None
    if is_account(entry):
        holds = hass.data.setdefault(DATA_SETUP_HOLD, {})
        if (hold := holds.get(entry.entry_id)) is not None and dt_util.utcnow() < hold[0]:
            until, reason = hold
            raise ConfigEntryNotReady(
                f"{reason}. Next try at {dt_util.as_local(until):%H:%M}, so the portal "
                "isn't asked to log in over and over"
            )
        client = CasomesClient(
            create_session(hass), entry.data[CONF_EMAIL], entry.data[CONF_PASSWORD]
        )
        account = CasomesCoordinator(hass, entry, client)
        try:
            await account.async_config_entry_first_refresh()
        except ConfigEntryNotReady:
            if client.logins:
                until = dt_util.utcnow() + RETRY_INTERVAL
                reason = str(account.last_exception)
                # A changed page already got its own warning and Repairs issue.
                changed = ir.async_get(hass).async_get_issue(DOMAIN, portal_issue(entry.entry_id))
                if entry.entry_id not in holds and changed is None:
                    _LOGGER.warning(
                        "%s: could not read the portal (%s). Next try at %s",
                        entry.title,
                        reason,
                        f"{dt_util.as_local(until):%H:%M}",
                    )
                holds[entry.entry_id] = (until, reason)
            raise
        holds.pop(entry.entry_id, None)

    outages = None
    if outages_enabled(entry):
        outages = await async_use_outages(hass, entry.entry_id)
        entry.async_on_unload(lambda: async_release_outages(hass, entry.entry_id))

    platforms = ACCOUNT_PLATFORMS if account else ADDRESS_PLATFORMS
    entry.runtime_data = CasomesData(account=account, outages=outages, platforms=platforms)
    await hass.config_entries.async_forward_entry_setups(entry, platforms)
    if account:
        entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    return True


async def _async_options_updated(hass: HomeAssistant, entry: CasomesConfigEntry) -> None:
    """Apply a new polling interval without reloading; reload to turn outages on or off."""
    data = entry.runtime_data
    if (data.outages is not None) != outages_enabled(entry):
        hass.config_entries.async_schedule_reload(entry.entry_id)
        return
    coordinator = data.account
    if coordinator is None:
        return
    new_interval = update_interval(entry.options)
    if coordinator.update_interval == new_interval:
        return
    coordinator.update_interval = new_interval
    _LOGGER.info(
        "%s: reading the portal every %d hours from now on",
        entry.title,
        new_interval.total_seconds() // 3600,
    )
    await coordinator.async_refresh()


async def async_unload_entry(hass: HomeAssistant, entry: CasomesConfigEntry) -> bool:
    """Unload a config entry."""
    # A "page changed" repair is raised again at the next setup if still true.
    ir.async_delete_issue(hass, DOMAIN, portal_issue(entry.entry_id))
    return await hass.config_entries.async_unload_platforms(
        entry, entry.runtime_data.platforms
    )


async def async_remove_entry(hass: HomeAssistant, entry: CasomesConfigEntry) -> None:
    """Forget what was saved for a removed entry."""
    await bill_store(hass, entry.entry_id).async_remove()
    hass.data.get(DATA_SETUP_HOLD, {}).pop(entry.entry_id, None)
    others = [e for e in hass.config_entries.async_entries(DOMAIN) if e.entry_id != entry.entry_id]
    if not others:
        await outage_store(hass).async_remove()
