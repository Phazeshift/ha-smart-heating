"""Binary sensor platform for the Smart Heating integration."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import SmartHeatingCoordinator
from .entity import SmartHeatingEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Smart Heating binary sensors."""
    coordinator: SmartHeatingCoordinator = entry.runtime_data
    async_add_entities(
        [
            SmartHeatingPresenceSensor(coordinator),
            SmartHeatingEnabledSensor(coordinator),
            SmartHeatingDemandSensor(coordinator),
        ]
    )


class _SmartHeatingBinarySensor(SmartHeatingEntity, BinarySensorEntity):
    """Base class for Smart Heating binary sensors."""

    def __init__(self, coordinator: SmartHeatingCoordinator, key: str) -> None:
        """Initialize the binary sensor."""
        super().__init__(coordinator, key)


class SmartHeatingPresenceSensor(_SmartHeatingBinarySensor):
    """Whether anyone is currently home."""

    _attr_name = "Presence"
    _attr_device_class = BinarySensorDeviceClass.OCCUPANCY

    def __init__(self, coordinator: SmartHeatingCoordinator) -> None:
        """Initialize the presence sensor."""
        super().__init__(coordinator, "presence")

    @property
    def is_on(self) -> bool:
        """Return True when at least one presence entity is home."""
        return self.coordinator.data.any_home


class SmartHeatingEnabledSensor(_SmartHeatingBinarySensor):
    """Whether the master enable gate is on."""

    _attr_name = "Enabled"
    _attr_icon = "mdi:power"

    def __init__(self, coordinator: SmartHeatingCoordinator) -> None:
        """Initialize the enabled sensor."""
        super().__init__(coordinator, "enabled")

    @property
    def is_on(self) -> bool:
        """Return True when the master gate is enabled."""
        return self.coordinator.data.master_enabled

    @property
    def extra_state_attributes(self) -> dict[str, object]:
        """Expose whether the controller is in dry-run mode."""
        return {"dry_run": self.coordinator.dry_run}


class SmartHeatingDemandSensor(_SmartHeatingBinarySensor):
    """Whether any monitored TRV is calling for heat."""

    _attr_name = "Demand"
    _attr_icon = "mdi:radiator"

    def __init__(self, coordinator: SmartHeatingCoordinator) -> None:
        """Initialize the demand sensor."""
        super().__init__(coordinator, "demand")

    @property
    def is_on(self) -> bool:
        """Return True when at least one TRV demands heat."""
        return self.coordinator.data.any_demand

    @property
    def extra_state_attributes(self) -> dict[str, object]:
        """Expose per-TRV demand and frost details."""
        data = self.coordinator.data
        return {
            "demands": data.demands,
            "demanding": [
                entity_id
                for entity_id, demanding in data.demands.items()
                if demanding
            ],
            "frost_active": data.frost_active,
            "frost_trvs": data.frost_trvs,
            "reason": data.reason.value,
        }
