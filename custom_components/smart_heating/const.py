"""Constants for the Smart Heating integration."""

from __future__ import annotations

DOMAIN = "smart_heating"
DRY_RUN_UNIQUE_ID = f"{DOMAIN}_dry_run"

CONF_TRV_ENTITIES = "trv_entities"
CONF_PRESENCE_ENTITIES = "presence_entities"
CONF_MASTER_ENABLE = "master_enable"
CONF_RELAY_SWITCH = "relay_switch"
CONF_DRY_RUN = "dry_run"
CONF_INVERT_RELAY = "invert_relay"
CONF_HYSTERESIS = "hysteresis"
CONF_MIN_ON_TIME = "min_on_time"
CONF_MIN_OFF_TIME = "min_off_time"
CONF_OFF_DELAY = "off_delay"
CONF_FROST_PROTECTION = "frost_protection"
CONF_FROST_SETPOINT = "frost_setpoint"

DEFAULT_DRY_RUN = False
DEFAULT_INVERT_RELAY = False
DEFAULT_HYSTERESIS = 0.5
DEFAULT_MIN_ON_TIME = 300
DEFAULT_MIN_OFF_TIME = 300
DEFAULT_OFF_DELAY = 60
DEFAULT_FROST_PROTECTION = False
DEFAULT_FROST_SETPOINT = 7.0

FROST_OVERRIDES_MASTER = True

HVAC_DEMAND_STATES = ("heat", "auto", "heat_cool")

ATTR_HVAC_ACTION = "hvac_action"
ATTR_TARGET_TEMPERATURE = "temperature"
ATTR_CURRENT_TEMPERATURE = "current_temperature"
