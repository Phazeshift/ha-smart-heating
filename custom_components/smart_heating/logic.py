"""Pure decision logic for the Smart Heating integration."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from .const import (
    DEFAULT_FROST_PROTECTION,
    DEFAULT_FROST_SETPOINT,
    DEFAULT_HYSTERESIS,
    FROST_OVERRIDES_MASTER,
    HVAC_DEMAND_STATES,
)


class Reason(StrEnum):
    """Why the controller reached its decision."""

    HEATING = "heating"
    HEATING_FROST = "heating_frost"
    OFF_MASTER = "off_master"
    OFF_NOBODY_HOME = "off_nobody_home"
    OFF_NO_DEMAND = "off_no_demand"


class RelayAction(StrEnum):
    """The next action to take on the relay."""

    TURN_ON = "turn_on"
    TURN_OFF = "turn_off"
    WAIT = "wait"
    NONE = "none"


@dataclass(frozen=True)
class TrvReading:
    """A snapshot of a single TRV climate entity."""

    entity_id: str
    state: str | None = None
    hvac_action: str | None = None
    target_temperature: float | None = None
    current_temperature: float | None = None


@dataclass(frozen=True)
class PresenceReading:
    """A snapshot of a presence entity."""

    entity_id: str
    state: str | None = None


@dataclass(frozen=True)
class ControllerConfig:
    """Tunable settings for the decision logic."""

    hysteresis: float = DEFAULT_HYSTERESIS
    frost_protection: bool = DEFAULT_FROST_PROTECTION
    frost_setpoint: float = DEFAULT_FROST_SETPOINT
    frost_overrides_master: bool = FROST_OVERRIDES_MASTER


@dataclass(frozen=True)
class HeatingDecision:
    """The outcome of evaluating the controller inputs."""

    heating: bool
    reason: Reason
    master_enabled: bool
    any_home: bool
    any_demand: bool
    frost_active: bool
    demands: dict[str, bool] = field(default_factory=dict)
    frost_trvs: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class RelayPlan:
    """The scheduled action for the relay and how long to wait before it."""

    action: RelayAction
    wait: float = 0.0


def trv_demands_heat(trv: TrvReading, hysteresis: float) -> bool:
    """Return whether a single TRV is calling for heat."""
    if trv.state not in HVAC_DEMAND_STATES:
        return False
    if trv.hvac_action is not None:
        return trv.hvac_action == "heating"
    if trv.target_temperature is None or trv.current_temperature is None:
        return False
    return trv.target_temperature > trv.current_temperature + hysteresis


def evaluate(
    config: ControllerConfig,
    trvs: list[TrvReading],
    presence: list[PresenceReading],
    master_state: str | None,
) -> HeatingDecision:
    """Evaluate all inputs and decide whether the relay should be on."""
    master_enabled = master_state == "on"
    any_home = any(entity.state == "home" for entity in presence)
    demands = {
        trv.entity_id: trv_demands_heat(trv, config.hysteresis) for trv in trvs
    }
    any_demand = any(demands.values())
    frost_trvs = [
        trv.entity_id
        for trv in trvs
        if trv.current_temperature is not None
        and trv.current_temperature <= config.frost_setpoint
    ]
    frost_active = config.frost_protection and bool(frost_trvs)

    if frost_active and (config.frost_overrides_master or master_enabled):
        return HeatingDecision(
            heating=True,
            reason=Reason.HEATING_FROST,
            master_enabled=master_enabled,
            any_home=any_home,
            any_demand=any_demand,
            frost_active=True,
            demands=demands,
            frost_trvs=frost_trvs,
        )

    if not master_enabled:
        return HeatingDecision(
            heating=False,
            reason=Reason.OFF_MASTER,
            master_enabled=False,
            any_home=any_home,
            any_demand=any_demand,
            frost_active=frost_active,
            demands=demands,
            frost_trvs=frost_trvs,
        )

    if not any_home:
        return HeatingDecision(
            heating=False,
            reason=Reason.OFF_NOBODY_HOME,
            master_enabled=True,
            any_home=False,
            any_demand=any_demand,
            frost_active=frost_active,
            demands=demands,
            frost_trvs=frost_trvs,
        )

    if not any_demand:
        return HeatingDecision(
            heating=False,
            reason=Reason.OFF_NO_DEMAND,
            master_enabled=True,
            any_home=True,
            any_demand=False,
            frost_active=frost_active,
            demands=demands,
            frost_trvs=frost_trvs,
        )

    return HeatingDecision(
        heating=True,
        reason=Reason.HEATING,
        master_enabled=True,
        any_home=True,
        any_demand=True,
        frost_active=frost_active,
        demands=demands,
        frost_trvs=frost_trvs,
    )


def plan_relay_action(
    *,
    desired_on: bool,
    relay_on: bool,
    safety_override: bool,
    now: float,
    last_on: float | None,
    last_off: float | None,
    min_on_time: float,
    min_off_time: float,
    off_ready_at: float,
) -> RelayPlan:
    """Decide the next relay action, honouring short-cycle protection."""
    if desired_on == relay_on:
        return RelayPlan(RelayAction.NONE)

    if desired_on:
        if safety_override:
            return RelayPlan(RelayAction.TURN_ON)
        if last_off is not None and now < last_off + min_off_time:
            return RelayPlan(RelayAction.WAIT, last_off + min_off_time - now)
        return RelayPlan(RelayAction.TURN_ON)

    earliest = off_ready_at
    if last_on is not None:
        earliest = max(earliest, last_on + min_on_time)
    if now < earliest:
        return RelayPlan(RelayAction.WAIT, earliest - now)
    return RelayPlan(RelayAction.TURN_OFF)
