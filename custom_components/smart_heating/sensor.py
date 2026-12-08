"""Sensor platform for the Smart Heating integration."""

from __future__ import annotations

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import SmartHeatingCoordinator
from .entity import SmartHeatingEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Smart Heating diagnostic sensors."""
    coordinator: SmartHeatingCoordinator = entry.runtime_data
    async_add_entities(
        [
            SmartHeatingReasonSensor(coordinator),
            SmartHeatingDemandingCountSensor(coordinator),
        ]
    )


class SmartHeatingReasonSensor(SmartHeatingEntity, SensorEntity):
    """The reason behind the current heating decision."""

    _attr_name = "Reason"
    _attr_icon = "mdi:cog"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: SmartHeatingCoordinator) -> None:
        """Initialize the reason sensor."""
        super().__init__(coordinator, "reason")

    @property
    def native_value(self) -> str:
        """Return the current decision reason."""
        return self.coordinator.data.reason.value


class SmartHeatingDemandingCountSensor(SmartHeatingEntity, SensorEntity):
    """The number of TRVs currently calling for heat."""

    _attr_name = "Demanding TRVs"
    _attr_icon = "mdi:radiator"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: SmartHeatingCoordinator) -> None:
        """Initialize the demanding count sensor."""
        super().__init__(coordinator, "demanding_trvs")

    @property
    def native_value(self) -> int:
        """Return the number of demanding TRVs."""
        return sum(
            1 for demanding in self.coordinator.data.demands.values() if demanding
        )
