# Home Assistant Integration

Sensorius publishes MQTT discovery, state, availability, and switch command
topics for Home Assistant through `sensorius/saiHomeAssistantMqtt.py`.

## Runtime Flow

1. Configure `[SensorNetwork]` so Sensorius can connect to the Nodus broker.
2. Enable `[HomeAssistant]` before startup, or restart Sensorius after enabling
   it.
3. `sensorius.saiMQTTIngest` connects to the MQTT broker.
4. `rPiHomeAssistantBridge` waits for the HA MQTT connection.
5. The bridge installs command handlers and publishes retained discovery.
6. New database readings and switch events publish retained HA state updates.
7. HA switch commands route back through the shared switch controller path.

Home Assistant discovery is built from:

- Sensor settings plus metrics found in `readings`.
- Switch identities found in `switch_ids`.
- Runtime switch controllers when available.

## Settings

```toml
[HomeAssistant]
ENABLED = false
HA_USERNAME = ""
HA_PASSWORD = ""
HA_BROKER = ""
HA_MQTTPORT = 1883
USE_TLS = false
DISCOVERY_PREFIX = "homeassistant"
BASE_TOPIC = "sensorius"
PUBLISH_DISCOVERY_RETAIN = true
PUBLISH_STATE_RETAIN = true
PUBLISH_LEGACY_SENSOR_TOPIC = true
NODUS_PASSTHROUGH = false
MIRROR_NODUS = true
```

Key behavior:

- `ENABLED`: turns the bridge on.
- `HA_BROKER` and `HA_MQTTPORT`: broker used for HA publish and command
  traffic. If blank, Sensorius uses the primary broker.
- `HA_USERNAME` and `HA_PASSWORD`: optional broker auth. Password is obfuscated
  at rest.
- `DISCOVERY_PREFIX`: usually `homeassistant`.
- `BASE_TOPIC`: root for Sensorius state and command topics, usually
  `sensorius`.
- `PUBLISH_DISCOVERY_RETAIN`: retain discovery payloads so HA can restore
  entities after restart.
- `PUBLISH_STATE_RETAIN`: retain state payloads.
- `PUBLISH_LEGACY_SENSOR_TOPIC`: keeps legacy sensor topic behavior enabled.

When an existing Ecowitt device moves to its discovery ID, Sensorius republishes
its retained Home Assistant discovery config with its existing entity and device
identifiers. The config points to state and command topics for the new Sensorius ID.
- `NODUS_PASSTHROUGH`: keeps direct Nodus topic subscription behavior enabled.
- `MIRROR_NODUS`: mirrors Nodus traffic to the HA broker when configured.

## Topic Shape

Sensor state:

```text
<base_topic>/sensor/<sensor_id>/state
<base_topic>/sensor/<sensor_id>/availability
```

Switch state and commands:

```text
<base_topic>/switch/<switch_id>/<channel_id>/state
<base_topic>/switch/<switch_id>/<channel_id>/set
<base_topic>/switch/<switch_id>/availability
```

Nodus liveness maps to Home Assistant availability as follows: `online` and
`degraded` publish HA `online`; `offline` and `migration_required` publish HA
`offline`; `unknown` does not force a retained availability update.

Discovery:

```text
<discovery_prefix>/sensor/<node_id>/<object_id>/config
<discovery_prefix>/switch/<node_id>/<object_id>/config
```

## Metric Units

Sensor discovery payloads include `unit_of_measurement` for known Sensorius
metrics. The unit source is the normalized metric name used in the readings DB,
not the Home Assistant display name.

Common HA units:

- `CO2`: `ppm`
- `Temperature`, `Dew Point`: `°C`
- Legacy `Temperature_F`, `Dew Point_F`, and plant variants: `°F`
- `Rel-Humidity`: `%`
- `Humidity`: `g/m³` absolute humidity
- `Ambient VPD` and `Plant VPD`: `kPa`
- `Dew Point Deficit`: `°C`
- `DewVPD Risk`: `%`
- `Baro-Pressure`: `hPa`
- `Rain` and `Rain Last 24h`: `in`
- `Rain Rate`: `in/h`
- `Wind Speed`: `mph`
- `Wind Direction`: `°`
- `Wind Gust` and `Daily Maximum Wind`: `mph`
- `Rain Day`, `Rain Week`, `Rain Month`, `Rain Year`: `in`
- `Solar Radiation`: `W/m²`; Ecowitt lux readings remain `Light Intensity`
- `UV Index`: UV index

Ecowitt stations publish discovery for all normalized stored metrics, including
additional channels, independently of the dashboard Pick 6 selection. Dynamic
channel suffixes retain their canonical temperature, humidity, particulate,
leak, distance, or conductivity units.

If HA shows an old or incorrect unit after a Sensorius update, reload the MQTT
integration or delete the retained discovery config for that entity so HA reads
the current retained discovery payload.

## Operations

After enabling HA:

1. Restart Sensorius after enabling the bridge or changing HA broker/topic
   settings.
2. Verify Sensorius MQTT ingest is connected.
3. Confirm retained discovery exists under `homeassistant/.../config`.
4. Restart Home Assistant or reload MQTT entities if discovery was missed.

Use retained discovery and retained state unless there is a specific broker
policy reason not to.

## Troubleshooting

No entities:

- Confirm `HomeAssistant.ENABLED = true`.
- Confirm `DISCOVERY_PREFIX` matches Home Assistant's MQTT integration.
- Confirm broker credentials.
- Confirm retained discovery publish is enabled.
- Confirm there is at least one sensor reading or switch identity to publish.

Switch command does not work:

- Confirm HA is publishing to `<base>/switch/<switch_id>/<channel_id>/set`.
- Confirm Sensorius has a live switch controller or remote ingest mapping.
- Confirm the channel ID matches `SWITCH_N_CHANNEL_ID`.
- Confirm no enabled Advanced automation blocks manual toggles.

Duplicate entities:

- Review `BASE_TOPIC`, `DISCOVERY_PREFIX`, `PUBLISH_LEGACY_SENSOR_TOPIC`,
  `NODUS_PASSTHROUGH`, and `MIRROR_NODUS`.
- Avoid changing `BASE_TOPIC`, node ID, switch IDs, or channel IDs after HA has
  already discovered entities unless you intentionally want new entity IDs.

## Delayed Connections And Broker Restarts

A supervised connection monitor waits for Home Assistant MQTT readiness without
a fixed startup deadline. It installs command handlers and republishes discovery
after each successful connection, including connections established after the
hub has started. Separate HA broker reconnects restore HA subscriptions on the
HA client. Shared broker reconnects restore those subscriptions on the ingest
client. Existing discovery identifiers, topics, and retain settings are unchanged.
