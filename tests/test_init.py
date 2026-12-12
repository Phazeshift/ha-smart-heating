"""Setup and runtime behaviour tests for the Smart Heating integration."""

from __future__ import annotations

import pytest
from homeassistant.components.light import LightEntity
from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    MockEntityPlatform,
)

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

RELAY = "switch.boiler"
MASTER = "input_boolean.heating_enabled"
TRV = "climate.trv1"
PRESENCE = "person.alice"

OUTPUT = "switch.smart_heating_output"
PRESENCE_SENSOR = "binary_sensor.smart_heating_presence"
ENABLED_SENSOR = "binary_sensor.smart_heating_enabled"
DEMAND_SENSOR = "binary_sensor.smart_heating_demand"
REASON_SENSOR = "sensor.smart_heating_reason"
COUNT_SENSOR = "sensor.smart_heating_demanding_trvs"

DEFAULT_TRV_ATTRS = {
    "hvac_action": "heating",
    "current_temperature": 18.0,
    "temperature": 21.0,
}


class _FakeRelayBase:
    """Shared behaviour for a controllable fake relay."""

    _attr_should_poll = False

    def __init__(self, entity_id: str, state: str = STATE_OFF) -> None:
        """Initialize the fake relay."""
        self.entity_id = entity_id
        self._is_on = state == STATE_ON

    @property
    def is_on(self) -> bool:
        """Return the current relay state."""
        return self._is_on

    async def async_turn_on(self, **kwargs: object) -> None:
        """Turn the relay on."""
        self._is_on = True
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: object) -> None:
        """Turn the relay off."""
        self._is_on = False
        self.async_write_ha_state()


class FakeRelay(_FakeRelayBase, SwitchEntity):
    """A controllable switch entity used as the physical relay."""


class FakeLight(_FakeRelayBase, LightEntity):
    """A controllable light entity used as the physical relay."""


def _entry_data(**overrides: object) -> dict[str, object]:
    data: dict[str, object] = {
        CONF_TRV_ENTITIES: [TRV],
        CONF_PRESENCE_ENTITIES: [PRESENCE],
        CONF_MASTER_ENABLE: MASTER,
        CONF_RELAY_SWITCH: RELAY,
        CONF_DRY_RUN: False,
        CONF_INVERT_RELAY: False,
        CONF_HYSTERESIS: 0.5,
        CONF_MIN_ON_TIME: 0,
        CONF_MIN_OFF_TIME: 0,
        CONF_OFF_DELAY: 0,
        CONF_FROST_PROTECTION: False,
        CONF_FROST_SETPOINT: 7.0,
    }
    data.update(overrides)
    return data


async def _setup(
    hass,
    data: dict[str, object],
    trv_attrs: dict[str, object] | None = None,
    relay_state: str = STATE_OFF,
):
    """Set up an optional fake relay and the Smart Heating config entry."""
    assert await async_setup_component(hass, "switch", {})
    relay_entity_id = data.get(CONF_RELAY_SWITCH)
    relay = None
    platform = None
    if relay_entity_id:
        domain = str(relay_entity_id).split(".", 1)[0]
        if domain != "switch":
            assert await async_setup_component(hass, domain, {})
        platform = MockEntityPlatform(
            hass, domain=domain, platform_name="smart_heating_test"
        )
        relay_cls = FakeLight if domain == "light" else FakeRelay
        relay = relay_cls(str(relay_entity_id), relay_state)
        await platform.async_add_entities([relay])

    hass.states.async_set(MASTER, STATE_OFF)
    hass.states.async_set(PRESENCE, "home")
    hass.states.async_set(TRV, "heat", trv_attrs or DEFAULT_TRV_ATTRS)

    dry_run = bool(data.get(CONF_DRY_RUN))
    unique_id = (
        DRY_RUN_UNIQUE_ID
        if dry_run
        else str(data.get(CONF_RELAY_SWITCH) or DRY_RUN_UNIQUE_ID)
    )
    entry = MockConfigEntry(domain=DOMAIN, unique_id=unique_id, data=data)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry, relay, platform


async def test_setup_creates_entities(hass):
    entry, _relay, _platform = await _setup(hass, _entry_data())

    assert entry.state is ConfigEntryState.LOADED
    assert hass.states.get(OUTPUT).state == STATE_OFF
    assert hass.states.get(PRESENCE_SENSOR).state == STATE_ON
    assert hass.states.get(ENABLED_SENSOR).state == STATE_OFF
    assert hass.states.get(DEMAND_SENSOR).state == STATE_ON
    assert hass.states.get(REASON_SENSOR).state == "off_master"
    assert hass.states.get(COUNT_SENSOR).state == "1"


async def test_relay_turns_on_when_all_conditions_met(hass):
    await _setup(hass, _entry_data())

    hass.states.async_set(MASTER, STATE_ON)
    await hass.async_block_till_done()
    await hass.async_block_till_done()

    assert hass.states.get(RELAY).state == STATE_ON
    assert hass.states.get(OUTPUT).state == STATE_ON
    assert hass.states.get(REASON_SENSOR).state == "heating"


async def test_relay_turns_off_when_nobody_home(hass):
    await _setup(hass, _entry_data())

    hass.states.async_set(MASTER, STATE_ON)
    await hass.async_block_till_done()
    assert hass.states.get(RELAY).state == STATE_ON

    hass.states.async_set(PRESENCE, "not_home")
    await hass.async_block_till_done()

    assert hass.states.get(RELAY).state == STATE_OFF
    assert hass.states.get(REASON_SENSOR).state == "off_nobody_home"


async def test_relay_turns_off_without_demand(hass):
    await _setup(hass, _entry_data())

    hass.states.async_set(MASTER, STATE_ON)
    await hass.async_block_till_done()
    assert hass.states.get(RELAY).state == STATE_ON

    hass.states.async_set(
        TRV,
        "heat",
        {"hvac_action": "idle", "current_temperature": 21.0, "temperature": 21.0},
    )
    await hass.async_block_till_done()

    assert hass.states.get(RELAY).state == STATE_OFF
    assert hass.states.get(REASON_SENSOR).state == "off_no_demand"


async def test_frost_protection_overrides_master(hass):
    data = _entry_data(
        **{CONF_FROST_PROTECTION: True, CONF_FROST_SETPOINT: 7.0}
    )
    await _setup(
        hass,
        data,
        trv_attrs={
            "hvac_action": "idle",
            "current_temperature": 5.0,
            "temperature": 19.0,
        },
    )

    assert hass.states.get(RELAY).state == STATE_ON
    assert hass.states.get(REASON_SENSOR).state == "heating_frost"


async def test_dry_run_without_relay_tracks_desired_state(hass):
    data = _entry_data(**{CONF_DRY_RUN: True})
    data.pop(CONF_RELAY_SWITCH)
    _entry, relay, _platform = await _setup(hass, data)

    assert relay is None
    assert hass.states.get(RELAY) is None
    assert hass.states.get(OUTPUT).state == STATE_OFF
    assert hass.states.get(OUTPUT).attributes["dry_run"] is True
    assert hass.states.get(REASON_SENSOR).state == "off_master"

    hass.states.async_set(MASTER, STATE_ON)
    await hass.async_block_till_done()

    assert hass.states.get(OUTPUT).state == STATE_ON
    assert hass.states.get(REASON_SENSOR).state == "heating"


async def test_dry_run_does_not_drive_configured_relay(hass):
    data = _entry_data(**{CONF_DRY_RUN: True})
    _entry, relay, _platform = await _setup(hass, data)

    assert hass.states.get(RELAY).state == STATE_OFF
    assert relay is not None
    assert relay.is_on is False

    hass.states.async_set(MASTER, STATE_ON)
    await hass.async_block_till_done()

    assert hass.states.get(OUTPUT).state == STATE_ON
    assert hass.states.get(OUTPUT).attributes["dry_run"] is True
    assert hass.states.get(REASON_SENSOR).state == "heating"
    assert hass.states.get(RELAY).state == STATE_OFF
    assert relay.is_on is False


async def test_relay_on_at_startup_turns_off_when_no_demand(hass):
    """A relay left on across restart should not be stuck by safety timers."""
    data = _entry_data(**{CONF_MIN_ON_TIME: 300, CONF_OFF_DELAY: 60})
    hass.states.async_set(MASTER, STATE_OFF)
    hass.states.async_set(PRESENCE, "home")
    hass.states.async_set(TRV, "off", {"hvac_action": "off"})

    assert await async_setup_component(hass, "switch", {})
    platform = MockEntityPlatform(
        hass, domain="switch", platform_name="smart_heating_test"
    )
    relay = FakeRelay(RELAY, STATE_ON)
    await platform.async_add_entities([relay])

    entry = MockConfigEntry(domain=DOMAIN, unique_id=RELAY, data=data)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert hass.states.get(REASON_SENSOR).state == "off_master"
    assert hass.states.get(RELAY).state == STATE_OFF


async def test_inverted_relay_logic(hass):
    """Inverting the relay treats a physical off switch as heating on."""
    data = _entry_data(**{CONF_INVERT_RELAY: True})
    await _setup(hass, data, relay_state=STATE_ON)

    assert hass.states.get(RELAY).state == STATE_ON
    assert hass.states.get(OUTPUT).state == STATE_OFF
    assert hass.states.get(OUTPUT).attributes["invert_relay"] is True

    hass.states.async_set(MASTER, STATE_ON)
    await hass.async_block_till_done()
    await hass.async_block_till_done()

    assert hass.states.get(REASON_SENSOR).state == "heating"
    assert hass.states.get(RELAY).state == STATE_OFF
    assert hass.states.get(OUTPUT).state == STATE_ON

    hass.states.async_set(MASTER, STATE_OFF)
    await hass.async_block_till_done()
    await hass.async_block_till_done()

    assert hass.states.get(REASON_SENSOR).state == "off_master"
    assert hass.states.get(RELAY).state == STATE_ON
    assert hass.states.get(OUTPUT).state == STATE_OFF


async def test_light_relay_with_inversion(hass):
    """A light-domain relay is actuated with light services."""
    light = "light.garage_boiler"
    data = _entry_data(
        **{CONF_RELAY_SWITCH: light, CONF_INVERT_RELAY: True}
    )
    await _setup(hass, data, relay_state=STATE_ON)

    assert hass.states.get(light).state == STATE_ON
    assert hass.states.get(OUTPUT).state == STATE_OFF

    hass.states.async_set(MASTER, STATE_ON)
    await hass.async_block_till_done()
    await hass.async_block_till_done()

    assert hass.states.get(REASON_SENSOR).state == "heating"
    assert hass.states.get(light).state == STATE_OFF
    assert hass.states.get(OUTPUT).state == STATE_ON


async def test_output_switch_is_read_only(hass):
    await _setup(hass, _entry_data())

    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": OUTPUT}, blocking=True
    )
    await hass.async_block_till_done()

    assert hass.states.get(RELAY).state == STATE_OFF


async def test_unload_entry(hass):
    entry, _relay, _platform = await _setup(hass, _entry_data())

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.NOT_LOADED
    output_state = hass.states.get(OUTPUT)
    assert output_state is None or output_state.state == "unavailable"
