"""Config flow for the Smart Heating integration."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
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
    DEFAULT_DRY_RUN,
    DEFAULT_INVERT_RELAY,
    DEFAULT_FROST_PROTECTION,
    DEFAULT_FROST_SETPOINT,
    DEFAULT_HYSTERESIS,
    DEFAULT_MIN_OFF_TIME,
    DEFAULT_MIN_ON_TIME,
    DEFAULT_OFF_DELAY,
    DOMAIN,
    DRY_RUN_UNIQUE_ID,
)


class _OptionalEntitySelector(selector.EntitySelector):
    """Entity selector that treats an empty or null value as unset."""

    def __call__(self, value: Any) -> Any:
        """Return None for an empty value, otherwise validate as usual."""
        if value in (None, ""):
            return None
        return super().__call__(value)


def _validate(user_input: dict[str, Any]) -> dict[str, str]:
    """Return validation errors for a submitted configuration."""
    dry_run = bool(user_input.get(CONF_DRY_RUN, DEFAULT_DRY_RUN))
    if not dry_run and not user_input.get(CONF_RELAY_SWITCH):
        return {CONF_RELAY_SWITCH: "relay_required"}
    return {}


def _build_schema(current: dict[str, Any]) -> vol.Schema:
    """Build the shared setup/options schema."""
    return vol.Schema(
        {
            vol.Required(
                CONF_TRV_ENTITIES,
                default=current.get(CONF_TRV_ENTITIES, []),
            ): selector.EntitySelector(
                selector.EntitySelectorConfig(
                    domain="climate",
                    multiple=True,
                )
            ),
            vol.Required(
                CONF_PRESENCE_ENTITIES,
                default=current.get(CONF_PRESENCE_ENTITIES, []),
            ): selector.EntitySelector(
                selector.EntitySelectorConfig(
                    domain=["person", "device_tracker"],
                    multiple=True,
                )
            ),
            vol.Required(
                CONF_MASTER_ENABLE,
                default=current.get(CONF_MASTER_ENABLE),
            ): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="input_boolean")
            ),
            vol.Optional(
                CONF_RELAY_SWITCH,
                default=current.get(CONF_RELAY_SWITCH),
            ): _OptionalEntitySelector(
                selector.EntitySelectorConfig(domain=["switch", "light"])
            ),
            vol.Optional(
                CONF_DRY_RUN,
                default=current.get(CONF_DRY_RUN, DEFAULT_DRY_RUN),
            ): selector.BooleanSelector(),
            vol.Optional(
                CONF_INVERT_RELAY,
                default=current.get(CONF_INVERT_RELAY, DEFAULT_INVERT_RELAY),
            ): selector.BooleanSelector(),
            vol.Optional(
                CONF_HYSTERESIS,
                default=current.get(CONF_HYSTERESIS, DEFAULT_HYSTERESIS),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0,
                    max=5,
                    step=0.1,
                    unit_of_measurement="°C",
                    mode=selector.NumberSelectorMode.BOX,
                )
            ),
            vol.Optional(
                CONF_MIN_ON_TIME,
                default=current.get(CONF_MIN_ON_TIME, DEFAULT_MIN_ON_TIME),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0,
                    max=3600,
                    step=30,
                    unit_of_measurement="s",
                    mode=selector.NumberSelectorMode.BOX,
                )
            ),
            vol.Optional(
                CONF_MIN_OFF_TIME,
                default=current.get(CONF_MIN_OFF_TIME, DEFAULT_MIN_OFF_TIME),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0,
                    max=3600,
                    step=30,
                    unit_of_measurement="s",
                    mode=selector.NumberSelectorMode.BOX,
                )
            ),
            vol.Optional(
                CONF_OFF_DELAY,
                default=current.get(CONF_OFF_DELAY, DEFAULT_OFF_DELAY),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0,
                    max=600,
                    step=10,
                    unit_of_measurement="s",
                    mode=selector.NumberSelectorMode.BOX,
                )
            ),
            vol.Optional(
                CONF_FROST_PROTECTION,
                default=current.get(
                    CONF_FROST_PROTECTION, DEFAULT_FROST_PROTECTION
                ),
            ): selector.BooleanSelector(),
            vol.Optional(
                CONF_FROST_SETPOINT,
                default=current.get(CONF_FROST_SETPOINT, DEFAULT_FROST_SETPOINT),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=-10,
                    max=20,
                    step=0.5,
                    unit_of_measurement="°C",
                    mode=selector.NumberSelectorMode.BOX,
                )
            ),
        }
    )


class SmartHeatingConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the Smart Heating config flow."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial user step."""
        if user_input is not None:
            errors = _validate(user_input)
            if errors:
                return self.async_show_form(
                    step_id="user",
                    data_schema=_build_schema(user_input),
                    errors=errors,
                )
            dry_run = bool(user_input.get(CONF_DRY_RUN, DEFAULT_DRY_RUN))
            unique_id = (
                DRY_RUN_UNIQUE_ID
                if dry_run
                else user_input[CONF_RELAY_SWITCH]
            )
            await self.async_set_unique_id(unique_id)
            self._abort_if_unique_id_configured()
            return self.async_create_entry(title="Smart Heating", data=user_input)

        return self.async_show_form(
            step_id="user",
            data_schema=_build_schema({}),
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow handler."""
        return SmartHeatingOptionsFlow()


class SmartHeatingOptionsFlow(OptionsFlow):
    """Handle Smart Heating options."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage the options."""
        if user_input is not None:
            errors = _validate(user_input)
            if errors:
                return self.async_show_form(
                    step_id="init",
                    data_schema=_build_schema(user_input),
                    errors=errors,
                )
            return self.async_create_entry(title="", data=user_input)

        current = {**self.config_entry.data, **self.config_entry.options}
        return self.async_show_form(
            step_id="init",
            data_schema=_build_schema(current),
        )
