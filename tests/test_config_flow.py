"""Config flow tests for the Smart Heating integration."""

from __future__ import annotations

import pytest
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.smart_heating.const import (
    CONF_DRY_RUN,
    CONF_INVERT_RELAY,
    CONF_FROST_PROTECTION,
    CONF_FROST_SETPOINT,
    CONF_HYSTERESIS,
    CONF_MASTER_ENABLE,
    CONF_MIN_OFF_TIME,
    CONF_MIN_ON_TIME,
    CONF_OFF_DELAY,
    CONF_PRESENCE_ENTITIES,
    CONF_RELAY_SWITCH,
    CONF_TRV_ENTITIES,
    DOMAIN,
    DRY_RUN_UNIQUE_ID,
)

USER_INPUT = {
    CONF_TRV_ENTITIES: ["climate.trv1", "climate.trv2"],
    CONF_PRESENCE_ENTITIES: ["person.alice"],
    CONF_MASTER_ENABLE: "input_boolean.heating_enabled",
    CONF_RELAY_SWITCH: "switch.boiler",
    CONF_DRY_RUN: False,
    CONF_INVERT_RELAY: False,
    CONF_HYSTERESIS: 0.5,
    CONF_MIN_ON_TIME: 300,
    CONF_MIN_OFF_TIME: 300,
    CONF_OFF_DELAY: 60,
    CONF_FROST_PROTECTION: True,
    CONF_FROST_SETPOINT: 7.0,
}


async def test_user_flow_creates_entry(hass):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Smart Heating"
    assert result["data"] == USER_INPUT
    assert result["result"].unique_id == "switch.boiler"


async def test_user_flow_allows_dry_run_without_relay(hass):
    data = {**USER_INPUT, CONF_DRY_RUN: True}
    data.pop(CONF_RELAY_SWITCH)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], data
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == DRY_RUN_UNIQUE_ID
    assert result["data"][CONF_DRY_RUN] is True
    assert not result["data"].get(CONF_RELAY_SWITCH)


async def test_user_flow_requires_relay_without_dry_run(hass):
    data = {**USER_INPUT, CONF_DRY_RUN: False}
    data.pop(CONF_RELAY_SWITCH)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], data
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_RELAY_SWITCH: "relay_required"}


async def test_user_flow_duplicate_relay_aborts(hass):
    MockConfigEntry(
        domain=DOMAIN, unique_id="switch.boiler", data=USER_INPUT
    ).add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_options_flow_updates_entry(hass):
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id="switch.boiler", data=USER_INPUT
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"

    new_input = {**USER_INPUT, CONF_HYSTERESIS: 1.0, CONF_FROST_PROTECTION: False}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], new_input
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_HYSTERESIS] == 1.0
    assert entry.options[CONF_FROST_PROTECTION] is False
