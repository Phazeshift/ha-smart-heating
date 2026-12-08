"""Tests for the Smart Heating pure decision logic."""

from __future__ import annotations

import unittest

from custom_components.smart_heating.logic import (
    ControllerConfig,
    PresenceReading,
    Reason,
    TrvReading,
    evaluate,
    trv_demands_heat,
)


def make_trv(
    entity_id: str = "climate.trv",
    state: str = "heat",
    hvac_action: str | None = "heating",
    target: float | None = None,
    current: float | None = None,
) -> TrvReading:
    return TrvReading(
        entity_id=entity_id,
        state=state,
        hvac_action=hvac_action,
        target_temperature=target,
        current_temperature=current,
    )


def home(entity_id: str = "person.alice") -> PresenceReading:
    return PresenceReading(entity_id=entity_id, state="home")


def away(entity_id: str = "person.bob") -> PresenceReading:
    return PresenceReading(entity_id=entity_id, state="not_home")


class DemandRuleTests(unittest.TestCase):
    def test_hvac_action_heating_is_demand(self) -> None:
        self.assertTrue(trv_demands_heat(make_trv(), 0.5))

    def test_hvac_action_idle_not_demand_even_if_cold(self) -> None:
        trv = make_trv(hvac_action="idle", target=22.0, current=15.0)
        self.assertFalse(trv_demands_heat(trv, 0.5))

    def test_fallback_above_hysteresis_is_demand(self) -> None:
        trv = make_trv(hvac_action=None, target=21.0, current=20.4)
        self.assertTrue(trv_demands_heat(trv, 0.5))

    def test_fallback_within_hysteresis_not_demand(self) -> None:
        trv = make_trv(hvac_action=None, target=20.5, current=20.1)
        self.assertFalse(trv_demands_heat(trv, 0.5))

    def test_fallback_missing_temperatures_not_demand(self) -> None:
        trv = make_trv(hvac_action=None, target=None, current=20.0)
        self.assertFalse(trv_demands_heat(trv, 0.5))

    def test_non_heating_state_not_demand(self) -> None:
        self.assertFalse(trv_demands_heat(make_trv(state="off"), 0.5))

    def test_unavailable_state_not_demand(self) -> None:
        self.assertFalse(trv_demands_heat(make_trv(state="unavailable"), 0.5))


class DecisionTests(unittest.TestCase):
    def test_all_conditions_met_heating(self) -> None:
        result = evaluate(
            ControllerConfig(), [make_trv()], [home()], master_state="on"
        )
        self.assertTrue(result.heating)
        self.assertIs(result.reason, Reason.HEATING)
        self.assertTrue(result.master_enabled)
        self.assertTrue(result.any_home)
        self.assertTrue(result.any_demand)

    def test_master_off_forces_off(self) -> None:
        result = evaluate(
            ControllerConfig(), [make_trv()], [home()], master_state="off"
        )
        self.assertFalse(result.heating)
        self.assertIs(result.reason, Reason.OFF_MASTER)

    def test_master_unavailable_treated_off(self) -> None:
        result = evaluate(
            ControllerConfig(), [make_trv()], [home()], master_state=None
        )
        self.assertFalse(result.heating)
        self.assertIs(result.reason, Reason.OFF_MASTER)

    def test_nobody_home_forces_off(self) -> None:
        result = evaluate(
            ControllerConfig(), [make_trv()], [away()], master_state="on"
        )
        self.assertFalse(result.heating)
        self.assertIs(result.reason, Reason.OFF_NOBODY_HOME)

    def test_no_demand_forces_off(self) -> None:
        idle = make_trv(hvac_action="idle")
        result = evaluate(ControllerConfig(), [idle], [home()], master_state="on")
        self.assertFalse(result.heating)
        self.assertIs(result.reason, Reason.OFF_NO_DEMAND)

    def test_any_home_true_with_one_home(self) -> None:
        result = evaluate(
            ControllerConfig(),
            [make_trv()],
            [away(), home()],
            master_state="on",
        )
        self.assertTrue(result.heating)
        self.assertTrue(result.any_home)

    def test_per_trv_demands_reported(self) -> None:
        trvs = [
            make_trv(entity_id="climate.a", hvac_action="heating"),
            make_trv(entity_id="climate.b", hvac_action="idle"),
        ]
        result = evaluate(ControllerConfig(), trvs, [home()], master_state="on")
        self.assertEqual(
            result.demands, {"climate.a": True, "climate.b": False}
        )

    def test_multiple_trvs_one_demand_heats(self) -> None:
        trvs = [
            make_trv(entity_id="climate.a", hvac_action="idle"),
            make_trv(entity_id="climate.b", hvac_action="heating"),
        ]
        result = evaluate(ControllerConfig(), trvs, [home()], master_state="on")
        self.assertTrue(result.heating)


class FrostTests(unittest.TestCase):
    def test_frost_overrides_master_by_default(self) -> None:
        config = ControllerConfig(frost_protection=True, frost_setpoint=7.0)
        cold = make_trv(current=5.0)
        result = evaluate(config, [cold], [away()], master_state="off")
        self.assertTrue(result.heating)
        self.assertIs(result.reason, Reason.HEATING_FROST)
        self.assertTrue(result.frost_active)

    def test_frost_disabled_does_nothing(self) -> None:
        config = ControllerConfig(frost_protection=False)
        cold = make_trv(current=5.0)
        result = evaluate(config, [cold], [home()], master_state="off")
        self.assertFalse(result.heating)
        self.assertIs(result.reason, Reason.OFF_MASTER)
        self.assertFalse(result.frost_active)

    def test_frost_ignores_presence(self) -> None:
        config = ControllerConfig(frost_protection=True, frost_setpoint=7.0)
        cold = make_trv(current=4.0)
        result = evaluate(config, [cold], [away()], master_state="on")
        self.assertTrue(result.heating)
        self.assertIs(result.reason, Reason.HEATING_FROST)

    def test_frost_override_disabled_respects_master(self) -> None:
        config = ControllerConfig(
            frost_protection=True,
            frost_setpoint=7.0,
            frost_overrides_master=False,
        )
        cold = make_trv(current=5.0)
        result = evaluate(config, [cold], [home()], master_state="off")
        self.assertFalse(result.heating)
        self.assertIs(result.reason, Reason.OFF_MASTER)
        self.assertTrue(result.frost_active)

    def test_frost_inactive_without_current_temperature(self) -> None:
        config = ControllerConfig(frost_protection=True, frost_setpoint=7.0)
        trv = make_trv(current=None)
        result = evaluate(config, [trv], [home()], master_state="off")
        self.assertFalse(result.frost_active)

    def test_frost_boundary_equal_setpoint_is_active(self) -> None:
        config = ControllerConfig(frost_protection=True, frost_setpoint=7.0)
        cold = make_trv(current=7.0)
        result = evaluate(config, [cold], [home()], master_state="off")
        self.assertTrue(result.frost_active)
        self.assertIs(result.reason, Reason.HEATING_FROST)


if __name__ == "__main__":
    unittest.main()
