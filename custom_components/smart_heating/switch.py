"""Switch platform for the Smart Heating integration."""

from __future__ import annotations

import logging

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_track_state_change_event

from .coordinator import SmartHeatingCoordinator
from .entity import SmartHeatingEntity

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Smart Heating output switch."""
    coordinator: SmartHeatingCoordinator = entry.runtime_data
    async_add_entities([SmartHeatingRelaySwitch(coordinator)])


class SmartHeatingRelaySwitch(SmartHeatingEntity, SwitchEntity):
    """Read-only mirror of the heating output (physical relay or dry run)."""

    _attr_name = "Output"
    _attr_icon = "mdi:radiator"

    def __init__(self, coordinator: SmartHeatingCoordinator) -> None:
        """Initialize the output switch."""
        super().__init__(coordinator, "output")

    async def async_added_to_hass(self) -> None:
        """Mirror relay changes directly so the state is always accurate."""
        await super().async_added_to_hass()
        relay = self.relay_entity_id
        if relay and not self.coordinator.dry_run:
            self.async_on_remove(
                async_track_state_change_event(
                    self.hass, [relay], self._handle_relay_change
                )
            )

    @callback
    def _handle_relay_change(self, event: Event) -> None:
        """Write state when the physical relay changes."""
        self.async_write_ha_state()

    @property
    def is_on(self) -> bool | None:
        """Return the current output state."""
        if self.coordinator.dry_run:
            return self.coordinator.data.heating
        relay = self.relay_entity_id
        if relay is None:
            return None
        state = self.hass.states.get(relay)
        if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return None
        return (state.state == STATE_ON) ^ self.coordinator.invert_relay

    @property
    def available(self) -> bool:
        """Return whether the output can be represented."""
        if not super().available:
            return False
        return self.coordinator.dry_run or self.relay_entity_id is not None

    @property
    def extra_state_attributes(self) -> dict[str, object]:
        """Expose the control mode and the configured relay."""
        attrs: dict[str, object] = {
            "dry_run": self.coordinator.dry_run,
            "invert_relay": self.coordinator.invert_relay,
        }
        if self.relay_entity_id:
            attrs["relay"] = self.relay_entity_id
        return attrs

    async def async_turn_on(self, **kwargs: object) -> None:
        """Ignore direct requests; the output is controller-owned."""
        _LOGGER.warning(
            "Smart Heating output is read-only; use the master switch or the relay"
        )

    async def async_turn_off(self, **kwargs: object) -> None:
        """Ignore direct requests; the output is controller-owned."""
        _LOGGER.warning(
            "Smart Heating output is read-only; use the master switch or the relay"
        )
