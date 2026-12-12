# Smart Heating

A Home Assistant custom integration that coordinates a central heating relay
based on the demand of multiple TRVs (thermostatic radiator valves), the
home/away status of presence devices, and a master enable flag.

The integration does not talk to hardware directly. It orchestrates existing
Home Assistant entities and drives the physical heating relay accordingly.

## Features

- Monitors any number of TRV `climate` entities and derives a per-valve heat
  demand.
- Uses the TRV `hvac_action` attribute when available, and falls back to a
  target-versus-current temperature comparison with hysteresis.
- Presence detection from `person` and/or `device_tracker` entities.
- Master enable gate via an `input_boolean`.
- Frost protection that overrides the master gate when a monitored TRV reports
  a temperature at or below the configured frost setpoint.
- Short-cycle protection for the relay (`min_on_time`, `min_off_time`, and a
  demand-off delay).
- Read-only output switch plus diagnostic binary sensors and sensors.
- Dry-run mode to verify the logic without a relay, or without actuating a
  configured relay.
- Works with `switch` or `light` relays, including optional inversion for
  active-low boiler inputs.

## Requirements

- Home Assistant 2024.6.0 or newer.
- The TRVs, presence entities, and master boolean must already exist in Home
  Assistant. A relay `switch` or `light` entity is optional when dry run is
  enabled.

## Installation

### HACS (custom repository)

1. In HACS, open the three-dot menu and choose **Custom repositories**.
2. Add `https://github.com/Phazeshift/ha-smart-heating` as an **Integration**.
3. Install **Smart Heating** from HACS and restart Home Assistant.

### Manual

Copy `custom_components/smart_heating` into your Home Assistant
`config/custom_components/` directory and restart Home Assistant.

## Configuration

Add the integration from **Settings > Devices & Services > Add Integration >
Smart Heating**.

| Option | Description |
| --- | --- |
| TRV climate entities | The `climate` entities to monitor. |
| Presence entities | `person` and/or `device_tracker` entities used for home/away. |
| Master enable boolean | `input_boolean` gate; off disables automatic heating. |
| Heating relay entity | The `switch` or `light` entity that drives the heating system. Required unless dry run is enabled. |
| Dry run | Compute and display the desired output without actuating any relay. |
| Invert relay logic | Treat the relay's physical `off` as heating on (for active-low boiler inputs). |
| Temperature hysteresis | Fallback comparison margin in °C. |
| Minimum on time | Minimum relay on duration before it may turn off (seconds). |
| Minimum off time | Minimum relay off duration before it may turn on (seconds). |
| Demand-off delay | How long demand must stay off before the relay turns off (seconds). |
| Frost protection | Enable the low-temperature safety override. |
| Frost protection setpoint | Temperature at or below which frost protection engages (°C). |

All options can be changed later via the integration's **Configure** button.

### Dry run mode

Enable **Dry run** to verify the controller without touching the heating
system. The relay switch is optional in this mode: the integration still reads
all inputs and exposes the demand, presence, reason, and output state, but it
never calls the relay. If a relay is configured while dry run is enabled it is
ignored, so changes to the desired output cannot operate it.

The output switch reports the desired state and exposes `dry_run: true` (also
shown on the dashboard), making it safe to test against real TRVs before going
live.

### Inverting the relay

Some boiler inputs are active-low: the boiler heats while the entity is `off`
and stops while it is `on`. Enable **Invert relay logic** to drive such a boiler
directly. The controller keeps working in logical terms (heating on/off), calls
the opposite `switch`/`light` service, and the output switch continues to show
the logical heating state. The output attributes expose `invert_relay` so the
physical polarity is always visible.

The relay may be a `switch` or a `light` entity, so a boiler exposed as a light
(e.g. `light.garage_boiler`) can be driven directly without a helper.

## Control logic

```
heating = master_enabled AND anyone_home AND any_trv_demand
```

Evaluation precedent:

1. **Frost protection** — if enabled and any monitored TRV is at/below the frost
   setpoint, the relay is forced on. This overrides the master gate and ignores
   presence, but still honours the minimum on time when turning off.
2. **Master off** — the relay is off.
3. **Nobody home** — the relay is off.
4. **No TRV demand** — the relay is off.
5. Otherwise the relay is on.

A TRV demands heat when its state is heating-capable and either its
`hvac_action` is `heating`, or (when `hvac_action` is unavailable) its target
temperature exceeds the current temperature plus the hysteresis margin.

If a configured input entity is missing or removed, the controller waits up to
60 seconds after startup for it to appear, then fails safe: the missing input
counts as no demand and the relay is turned off.

## Entities

| Entity | Description |
| --- | --- |
| `switch.smart_heating_output` | Read-only mirror of the logical heating output (the physical relay, inverted when configured). |
| `binary_sensor.smart_heating_presence` | Whether anyone is home. |
| `binary_sensor.smart_heating_enabled` | Whether the master gate is on. |
| `binary_sensor.smart_heating_demand` | Whether any TRV demands heat (per-TRV detail in attributes). |
| `sensor.smart_heating_reason` | The reason for the current decision. |
| `sensor.smart_heating_demanding_trvs` | Number of TRVs currently demanding heat. |

## Dashboard

A ready-made Lovelace dashboard is included in `dashboard/smart_heating.yaml`.
It shows the current state and reason, per-TRV demand, presence, the master
gate, and a 24-hour activity graph. It is read-only: the output switch is owned
by the controller, and heating is toggled through your master boolean.

Storage mode (the default):

1. Create a new dashboard and open its raw configuration editor.
2. Paste the contents of `dashboard/smart_heating.yaml`.
3. Save.

YAML mode:

1. Copy `dashboard/smart_heating.yaml` into your Home Assistant config directory.
2. Register it in `configuration.yaml`:

```yaml
lovelace:
  dashboards:
    smart-heating:
      mode: yaml
      title: Smart Heating
      icon: mdi:radiator
      show_in_sidebar: true
      filename: dashboard/smart_heating.yaml
```

Entity IDs assume the default device name "Smart Heating"; adjust them if you
renamed the entities.

## Development

Install the test dependencies and run the suite:

```
pip install -r requirements_test.txt
python -m pytest
```

The pure decision logic (`tests/test_logic.py`, `tests/test_relay_plan.py`) has
no Home Assistant dependency, so it can also be run standalone with `unittest`.
The remaining tests exercise the config flow, setup, entities, and relay
actuation using `pytest-homeassistant-custom-component`.

## License

MIT
