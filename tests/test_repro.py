"""Repro tests: boiler should turn off when all TRVs are off."""

from __future__ import annotations

import asyncio

from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.smart_heating.const import (
    CONF_FROST_PROTECTION,
    CONF_FROST_SETPOINT,
    CONF_MIN_OFF_TIME,
    CONF_MIN_ON_TIME,
    CONF_OFF_DELAY,
    CONF_RELAY_SWITCH,
    CONF_TRV_ENTITIES,
    DOMAIN,
)
from tests.test_init import (
    DEMAND_SENSOR,
    MASTER,
    PRESENCE,
    RELAY,
    REASON_SENSOR,
    TRV,
    FakeRelay,
    _entry_data,
    _setup,
)

FAST = {CONF_MIN_ON_TIME: 2, CONF_MIN_OFF_TIME: 0, CONF_OFF_DELAY: 2}


async def _wait_for(hass, entity_id: str, state: str, timeout: float = 15.0):
    """Poll until entity reaches state or timeout; return whether it did."""
    for _ in range(int(timeout * 4)):
        s = hass.states.get(entity_id)
        if s is not None and s.state == state:
            return True
        await asyncio.sleep(0.25)
        await hass.async_block_till_done()
    return False


async def test_frost_with_trv_mode_off(hass):
    """TRV mode 'off' in a cold room, frost on: does the boiler stay on?"""
    data = _entry_data(
        **{CONF_FROST_PROTECTION: True, CONF_FROST_SETPOINT: 7.0, **FAST}
    )
    await _setup(
        hass,
        data,
        trv_attrs={
            "hvac_action": "off",
            "current_temperature": 5.0,
            "temperature": 21.0,
        },
    )
    # _setup writes the TRV with climate mode "heat"; set mode off explicitly
    hass.states.async_set(
        TRV, "off", {"hvac_action": "off", "current_temperature": 5.0}
    )
    await hass.async_block_till_done()
    await hass.async_block_till_done()

    print(
        f"\n[frost mode-off] relay={hass.states.get(RELAY).state} "
        f"reason={hass.states.get(REASON_SENSOR).state} "
        f"demand={hass.states.get(DEMAND_SENSOR).state}"
    )
    assert hass.states.get(RELAY).state == STATE_ON


async def test_missing_trv_entity_sticks_relay(hass):
    """A configured TRV that no longer exists: is the relay stuck?"""
    data = _entry_data(**FAST)
    await _setup(hass, data)

    hass.states.async_set(MASTER, STATE_ON)
    await hass.async_block_till_done()
    await hass.async_block_till_done()
    assert hass.states.get(RELAY).state == STATE_ON

    # Simulate a stale config entry: the TRV entity disappears from HA
    hass.states.async_remove(TRV)
    await hass.async_block_till_done()

    # Give the controller plenty of time to actuate
    await asyncio.sleep(6)
    await hass.async_block_till_done()

    print(
        f"\n[missing entity] relay={hass.states.get(RELAY).state} "
        f"reason={hass.states.get(REASON_SENSOR).state} "
        f"demand={hass.states.get(DEMAND_SENSOR).state}"
    )
    assert hass.states.get(RELAY).state == STATE_OFF, "relay stuck on"


async def test_relay_unavailable_when_demand_drops(hass):
    """Relay briefly unavailable during the demand drop: does it recover?"""
    data = _entry_data(**FAST)
    await _setup(hass, data)

    hass.states.async_set(MASTER, STATE_ON)
    await hass.async_block_till_done()
    await hass.async_block_till_done()
    assert hass.states.get(RELAY).state == STATE_ON

    hass.states.async_set(RELAY, STATE_UNAVAILABLE)
    await hass.async_block_till_done()
    hass.states.async_set(TRV, "off", {"hvac_action": "off"})
    await hass.async_block_till_done()

    # Bring the relay back
    await asyncio.sleep(3)
    hass.states.async_set(RELAY, STATE_ON)
    await hass.async_block_till_done()

    turned_off = await _wait_for(hass, RELAY, STATE_OFF, timeout=12)
    print(f"\n[relay unavailable] turned_off={turned_off}")
    assert turned_off, "relay stuck on after recovery"


async def test_master_off_turns_relay_off(hass):
    """Master off while heating should turn the boiler off."""
    data = _entry_data(**FAST)
    await _setup(hass, data)

    hass.states.async_set(MASTER, STATE_ON)
    await hass.async_block_till_done()
    await hass.async_block_till_done()
    assert hass.states.get(RELAY).state == STATE_ON

    hass.states.async_set(MASTER, STATE_OFF)
    await hass.async_block_till_done()

    turned_off = await _wait_for(hass, RELAY, STATE_OFF)
    print(f"\n[master off] turned_off={turned_off} reason={hass.states.get(REASON_SENSOR).state}")
    assert turned_off, "relay stuck on"


async def test_nobody_home_turns_relay_off(hass):
    """Everyone leaving while heating should turn the boiler off."""
    data = _entry_data(**FAST)
    await _setup(hass, data)

    hass.states.async_set(MASTER, STATE_ON)
    await hass.async_block_till_done()
    await hass.async_block_till_done()
    assert hass.states.get(RELAY).state == STATE_ON

    hass.states.async_set(PRESENCE, "not_home")
    await hass.async_block_till_done()

    turned_off = await _wait_for(hass, RELAY, STATE_OFF)
    print(f"\n[nobody home] turned_off={turned_off} reason={hass.states.get(REASON_SENSOR).state}")
    assert turned_off, "relay stuck on"