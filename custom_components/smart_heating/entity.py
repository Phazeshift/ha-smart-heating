"""Base entity for the Smart Heating integration."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_RELAY_SWITCH, DOMAIN
from .coordinator import SmartHeatingCoordinator


class SmartHeatingEntity(CoordinatorEntity[SmartHeatingCoordinator]):
    """Common base for all Smart Heating entities."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: SmartHeatingCoordinator, key: str) -> None:
        """Initialize the entity and its device information."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.entry.entry_id)},
            name="Smart Heating",
            manufacturer="Smart Heating",
            model="Heating Controller",
        )

    @property
    def relay_entity_id(self) -> str | None:
        """Return the configured physical relay entity."""
        return self.coordinator.config_data.get(CONF_RELAY_SWITCH)
