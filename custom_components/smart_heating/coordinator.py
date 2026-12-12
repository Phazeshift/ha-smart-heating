"""Coordinator for the Smart Heating integration."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from datetime import datetime
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import Event, HomeAssistant, State, callback
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
)
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .const import (
    ATTR_CURRENT_TEMPERATURE,
    ATTR_HVAC_ACTION,
    ATTR_TARGET_TEMPERATURE,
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
)
from .logic import (
    ControllerConfig,
    HeatingDecision,
    PresenceReading,
    Reason,
    RelayAction,
    TrvReading,
    evaluate,
    plan_relay_action,
)

_LOGGER = logging.getLogger(__name__)

# Wait this long for all configured inputs to appear before trusting the
# current (possibly partial) state, so a stale config can still fail safe.
_STARTUP_GRACE_SECONDS = 60


def _as_float(value: Any) -> float | None:
    """Coerce a value to float, returning None when not possible."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _get_float(data: dict[str, Any], key: str, default: float) -> float:
    """Read a float from config with a fallback default."""
    value = _as_float(data.get(key))
    return default if value is None else value


class SmartHeatingCoordinator(DataUpdateCoordinator[HeatingDecision]):
    """Evaluates heating demand and drives the relay."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize the coordinator."""
        super().__init__(hass, _LOGGER, name=DOMAIN, update_interval=None)
        self.entry = entry
        self.config_data: dict[str, Any] = {**entry.data, **entry.options}
        self._dry_run = bool(
            self.config_data.get(CONF_DRY_RUN, DEFAULT_DRY_RUN)
        )
        self._invert_relay = bool(
            self.config_data.get(CONF_INVERT_RELAY, DEFAULT_INVERT_RELAY)
        )
        self.controller_config = ControllerConfig(
            hysteresis=_get_float(
                self.config_data, CONF_HYSTERESIS, DEFAULT_HYSTERESIS
            ),
            frost_protection=bool(
                self.config_data.get(
                    CONF_FROST_PROTECTION, DEFAULT_FROST_PROTECTION
                )
            ),
            frost_setpoint=_get_float(
                self.config_data, CONF_FROST_SETPOINT, DEFAULT_FROST_SETPOINT
            ),
        )
        self._min_on_time = _get_float(
            self.config_data, CONF_MIN_ON_TIME, DEFAULT_MIN_ON_TIME
        )
        self._min_off_time = _get_float(
            self.config_data, CONF_MIN_OFF_TIME, DEFAULT_MIN_OFF_TIME
        )
        self._off_delay = _get_float(
            self.config_data, CONF_OFF_DELAY, DEFAULT_OFF_DELAY
        )
        self._unsubs: list[Callable[[], None]] = []
        self._tracked = self._collect_tracked_entities()
        self._last_on: float | None = None
        self._last_off: float | None = None
        self._off_pending_since: float | None = None
        self._cancel_timer: Callable[[], None] | None = None
        self._pending_tasks: set[asyncio.Task] = set()
        self._pending_service: str | None = None
        self._relay_unchanged_attempts = 0
        self._ready = False
        self._startup_grace_unsub: Callable[[], None] | None = None
        self.last_plan: RelayPlan | None = None

    def _collect_tracked_entities(self) -> set[str]:
        tracked: set[str] = set(self.config_data.get(CONF_TRV_ENTITIES, []))
        tracked.update(self.config_data.get(CONF_PRESENCE_ENTITIES, []))
        master = self.config_data.get(CONF_MASTER_ENABLE)
        if master:
            tracked.add(master)
        relay = self.config_data.get(CONF_RELAY_SWITCH)
        if relay and not self._dry_run:
            tracked.add(relay)
        return tracked

    @property
    def dry_run(self) -> bool:
        """Return whether the controller is running without actuation."""
        return self._dry_run

    @property
    def invert_relay(self) -> bool:
        """Return whether the relay polarity is inverted."""
        return self._invert_relay

    def _logical_on(self, physical_state: str) -> bool:
        """Map a physical switch state to the logical heating output."""
        return (physical_state == STATE_ON) ^ self._invert_relay

    def _relay_service(self, logical_on: bool) -> str:
        """Return the switch service that produces the logical state."""
        physical_on = logical_on ^ self._invert_relay
        return "turn_on" if physical_on else "turn_off"

    def _relay_domain(self) -> str:
        """Return the entity domain used to actuate the relay."""
        relay = self.config_data.get(CONF_RELAY_SWITCH)
        if relay and "." in relay:
            return relay.split(".", 1)[0]
        return "switch"

    async def async_start(self) -> None:
        """Compute the initial decision, start listening, and reconcile."""
        relay = self.config_data.get(CONF_RELAY_SWITCH)
        if relay and not self._dry_run:
            state = self.hass.states.get(relay)
            if (
                state is not None
                and state.state in (STATE_ON, STATE_OFF)
                and self._logical_on(state.state)
            ):
                now = time.monotonic()
                # Heating was already on before startup; assume safety timers
                # have elapsed so the current decision can take effect.
                self._last_on = now - self._min_on_time
                self._off_pending_since = now - self._off_delay
        decision = self._build_decision()
        self.async_set_updated_data(decision)
        if self._tracked:
            self._unsubs.append(
                async_track_state_change_event(
                    self.hass,
                    list(self._tracked),
                    self._handle_state_change,
                )
            )
        self._reconcile(decision)
        if not self._ready:
            self._startup_grace_unsub = async_call_later(
                self.hass,
                _STARTUP_GRACE_SECONDS,
                self._handle_startup_grace,
            )

    async def async_stop(self) -> None:
        """Stop listening and cancel any scheduled work."""
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        self._cancel_pending_timer()
        self._cancel_startup_grace()
        for task in list(self._pending_tasks):
            task.cancel()
        self._pending_tasks.clear()

    @callback
    def _handle_state_change(self, event: Event) -> None:
        """Recompute on any relevant state change and reconcile the relay."""
        self._track_relay_transition(event)
        self._reevaluate()

    @callback
    def _reevaluate(self) -> None:
        """Rebuild the decision and reconcile the relay."""
        decision = self._build_decision()
        self.async_set_updated_data(decision)
        self._reconcile(decision)

    @callback
    def _handle_timer(self, now: datetime) -> None:
        """Handle a scheduled re-evaluation."""
        self._cancel_timer = None
        self._reevaluate()

    @callback
    def _handle_startup_grace(self, now: datetime) -> None:
        """Start acting on the best available state after the startup grace."""
        self._startup_grace_unsub = None
        self._ready = True
        self._reevaluate()

    def _cancel_startup_grace(self) -> None:
        """Cancel the pending startup grace timer, if any."""
        if self._startup_grace_unsub is not None:
            self._startup_grace_unsub()
            self._startup_grace_unsub = None

    @callback
    def _track_relay_transition(self, event: Event) -> None:
        """Record when the logical heating output turns on or off."""
        relay = self.config_data.get(CONF_RELAY_SWITCH)
        if event.data.get("entity_id") != relay:
            return
        old_state = event.data.get("old_state")
        new_state = event.data.get("new_state")
        if new_state is None or new_state.state not in (STATE_ON, STATE_OFF):
            return
        if old_state is None or old_state.state != new_state.state:
            self._relay_unchanged_attempts = 0
        now = time.monotonic()
        new_on = self._logical_on(new_state.state)
        old_on = (
            self._logical_on(old_state.state)
            if old_state is not None
            and old_state.state in (STATE_ON, STATE_OFF)
            else None
        )
        if new_on and old_on is not True:
            self._last_on = now
        elif not new_on and old_on is not False:
            self._last_off = now

    def _inputs_ready(self) -> bool:
        """Return whether all configured input entities exist yet."""
        required = list(self.config_data.get(CONF_TRV_ENTITIES, []))
        required += list(self.config_data.get(CONF_PRESENCE_ENTITIES, []))
        master = self.config_data.get(CONF_MASTER_ENABLE)
        if master:
            required.append(master)
        return all(
            self.hass.states.get(entity_id) is not None
            for entity_id in required
        )

    def _build_decision(self) -> HeatingDecision:
        """Build readings from the current states and evaluate them."""
        trvs: list[TrvReading] = []
        for entity_id in self.config_data.get(CONF_TRV_ENTITIES, []):
            state = self.hass.states.get(entity_id)
            if state is None:
                trvs.append(TrvReading(entity_id=entity_id))
                continue
            attributes = state.attributes
            trvs.append(
                TrvReading(
                    entity_id=entity_id,
                    state=state.state,
                    hvac_action=attributes.get(ATTR_HVAC_ACTION),
                    target_temperature=_as_float(
                        attributes.get(ATTR_TARGET_TEMPERATURE)
                    ),
                    current_temperature=_as_float(
                        attributes.get(ATTR_CURRENT_TEMPERATURE)
                    ),
                )
            )

        presence: list[PresenceReading] = []
        for entity_id in self.config_data.get(CONF_PRESENCE_ENTITIES, []):
            state = self.hass.states.get(entity_id)
            presence.append(
                PresenceReading(
                    entity_id=entity_id,
                    state=state.state if state is not None else None,
                )
            )

        master_state: str | None = None
        master_entity_id = self.config_data.get(CONF_MASTER_ENABLE)
        if master_entity_id:
            master = self.hass.states.get(master_entity_id)
            master_state = master.state if master is not None else None

        return evaluate(
            self.controller_config, trvs, presence, master_state
        )

    def _reconcile(self, decision: HeatingDecision) -> None:
        """Apply short-cycle protection and drive the relay accordingly."""
        if self._dry_run:
            self._cancel_pending_timer()
            return
        relay = self.config_data.get(CONF_RELAY_SWITCH)
        if not relay:
            return
        state = self.hass.states.get(relay)
        if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            self._cancel_pending_timer()
            return
        if not self._ready:
            # Wait for every configured input before trusting partial state.
            # Once ready, a later disappearance must still be acted on.
            if not self._inputs_ready():
                self._cancel_pending_timer()
                return
            self._ready = True
            self._cancel_startup_grace()

        relay_on = self._logical_on(state.state)
        now = time.monotonic()
        desired_on = decision.heating

        if desired_on or not relay_on:
            self._off_pending_since = None
        elif self._off_pending_since is None:
            self._off_pending_since = now

        base = (
            self._off_pending_since
            if self._off_pending_since is not None
            else now
        )
        plan = plan_relay_action(
            desired_on=desired_on,
            relay_on=relay_on,
            safety_override=decision.reason is Reason.HEATING_FROST,
            now=now,
            last_on=self._last_on,
            last_off=self._last_off,
            min_on_time=self._min_on_time,
            min_off_time=self._min_off_time,
            off_ready_at=base + self._off_delay,
        )
        self.last_plan = plan

        self._cancel_pending_timer()
        domain = self._relay_domain()
        if plan.action is RelayAction.TURN_ON:
            service = self._relay_service(True)
            _LOGGER.info(
                "Turning heating output on (%s); calling %s.%s",
                decision.reason.value,
                domain,
                service,
            )
            self._schedule_relay(service)
        elif plan.action is RelayAction.TURN_OFF:
            service = self._relay_service(False)
            _LOGGER.info(
                "Turning heating output off (%s); calling %s.%s",
                decision.reason.value,
                domain,
                service,
            )
            self._schedule_relay(service)
        elif plan.action is RelayAction.WAIT:
            _LOGGER.debug(
                "Delaying relay %s for %.0fs (%s)",
                "on" if desired_on else "off",
                plan.wait,
                decision.reason.value,
            )
            self._cancel_timer = async_call_later(
                self.hass, plan.wait, self._handle_timer
            )

    def _schedule_relay(self, service: str) -> None:
        """Schedule a relay service call, avoiding duplicates."""
        if self._pending_service == service:
            return
        self._pending_service = service
        task = self.hass.async_create_task(self._async_set_relay(service))
        self._pending_tasks.add(task)
        task.add_done_callback(self._pending_tasks.discard)

    async def _async_set_relay(self, service: str) -> None:
        """Call the relay service."""
        relay = self.config_data.get(CONF_RELAY_SWITCH)
        domain = self._relay_domain()
        before = self.hass.states.get(relay) if relay else None
        try:
            if self._dry_run or not relay:
                return
            _LOGGER.debug("Calling %s.%s on %s", domain, service, relay)
            await self.hass.services.async_call(
                domain, service, {"entity_id": relay}, blocking=True
            )
        except Exception:
            _LOGGER.exception("%s.%s failed on %s", domain, service, relay)
        finally:
            self._pending_service = None
            if not self._dry_run and relay:
                self._handle_relay_result(relay, domain, service, before)

    def _handle_relay_result(
        self,
        relay: str,
        domain: str,
        service: str,
        before: State | None,
    ) -> None:
        """Log the actuation result and schedule a confirmation retry."""
        after = self.hass.states.get(relay)
        before_state = before.state if before is not None else None
        after_state = after.state if after is not None else None
        _LOGGER.debug(
            "Relay %s after %s.%s: %s -> %s",
            relay,
            domain,
            service,
            before_state,
            after_state,
        )
        if before_state is not None and before_state == after_state:
            self._relay_unchanged_attempts += 1
            if self._relay_unchanged_attempts == 3:
                _LOGGER.warning(
                    "Relay %s did not change after %s.%s (still %s); "
                    "check the entity and any automations driving it",
                    relay,
                    domain,
                    service,
                    after_state,
                )
        else:
            self._relay_unchanged_attempts = 0
        # Confirm the relay moved; retry/reconcile if it didn't.
        if self._cancel_timer is None:
            self._cancel_timer = async_call_later(
                self.hass, 5, self._handle_timer
            )

    def _cancel_pending_timer(self) -> None:
        """Cancel a scheduled re-evaluation, if any."""
        if self._cancel_timer is not None:
            self._cancel_timer()
            self._cancel_timer = None
