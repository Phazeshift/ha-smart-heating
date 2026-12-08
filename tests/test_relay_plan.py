"""Tests for the Smart Heating relay planning logic."""

from __future__ import annotations

import unittest

from custom_components.smart_heating.logic import (
    RelayAction,
    plan_relay_action,
)


def plan(**overrides: object):
    base = {
        "desired_on": False,
        "relay_on": False,
        "safety_override": False,
        "now": 100.0,
        "last_on": None,
        "last_off": None,
        "min_on_time": 30.0,
        "min_off_time": 30.0,
        "off_ready_at": 100.0,
    }
    base.update(overrides)
    return plan_relay_action(**base)  # type: ignore[arg-type]


class RelayPlanTests(unittest.TestCase):
    def test_no_action_when_state_matches(self) -> None:
        self.assertIs(plan(desired_on=True, relay_on=True).action, RelayAction.NONE)
        self.assertIs(
            plan(desired_on=False, relay_on=False).action, RelayAction.NONE
        )

    def test_turn_on_allowed_without_history(self) -> None:
        self.assertIs(
            plan(desired_on=True, relay_on=False).action, RelayAction.TURN_ON
        )

    def test_turn_on_blocked_by_min_off(self) -> None:
        result = plan(
            desired_on=True, relay_on=False, now=100.0, last_off=80.0
        )
        self.assertIs(result.action, RelayAction.WAIT)
        self.assertAlmostEqual(result.wait, 10.0)

    def test_turn_on_allowed_after_min_off(self) -> None:
        result = plan(
            desired_on=True, relay_on=False, now=100.0, last_off=60.0
        )
        self.assertIs(result.action, RelayAction.TURN_ON)

    def test_safety_override_bypasses_min_off(self) -> None:
        result = plan(
            desired_on=True,
            relay_on=False,
            safety_override=True,
            now=100.0,
            last_off=95.0,
        )
        self.assertIs(result.action, RelayAction.TURN_ON)

    def test_turn_off_blocked_by_min_on(self) -> None:
        result = plan(
            desired_on=False,
            relay_on=True,
            now=100.0,
            last_on=90.0,
            off_ready_at=100.0,
        )
        self.assertIs(result.action, RelayAction.WAIT)
        self.assertAlmostEqual(result.wait, 20.0)

    def test_turn_off_blocked_by_off_delay(self) -> None:
        result = plan(
            desired_on=False,
            relay_on=True,
            now=100.0,
            last_on=None,
            off_ready_at=110.0,
        )
        self.assertIs(result.action, RelayAction.WAIT)
        self.assertAlmostEqual(result.wait, 10.0)

    def test_turn_off_uses_latest_constraint(self) -> None:
        result = plan(
            desired_on=False,
            relay_on=True,
            now=100.0,
            last_on=95.0,
            min_on_time=30.0,
            off_ready_at=110.0,
        )
        self.assertIs(result.action, RelayAction.WAIT)
        self.assertAlmostEqual(result.wait, 25.0)

    def test_turn_off_allowed_when_constraints_elapsed(self) -> None:
        result = plan(
            desired_on=False,
            relay_on=True,
            now=120.0,
            last_on=60.0,
            off_ready_at=110.0,
        )
        self.assertIs(result.action, RelayAction.TURN_OFF)


if __name__ == "__main__":
    unittest.main()
