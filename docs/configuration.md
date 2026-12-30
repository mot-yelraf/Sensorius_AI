# Configuration Guide

Sensorius uses two configuration layers:

- Process environment and `.env` values for runtime controls such as logging,
  HTTP binding, retention, watchdog, GC, and API keys.
- TOML settings files for system, sensor, switch, Nodus shadow, integration,
  display, automation, and calibration state.

Most user-facing settings are edited through the web UI. File-level edits are
still supported, but keep the path rules below in mind.

## Runtime Path Resolution

Bare settings roots are resolved by `sensorius.saiRuntimePaths.resolve_runtime_base_dir`.

- Outside pytest, `system_settings`, `sensor_settings`, `switch_settings`, and
  `automation_settings` resolve under the installed runtime directory, for example
  `/home/<user>/Sensorius/` on Linux or `/Users/<user>/Sensorius/` on macOS.
- Packaged deployments can set `SENSORIUS_RUNTIME_ROOT` to place all four
  settings trees under another writable directory without changing immutable
  application resources.
- Inside pytest, relative roots stay relative so tests can use temporary
  directories.
- Absolute paths are used unchanged.

For a normal macOS or Linux install, expect runtime state here:

```text
/Users/<user>/Sensorius/system_settings/<device_id>/settings.toml
/Users/<user>/Sensorius/sensor_settings/<sensor_id>/sensor.toml
/Users/<user>/Sensorius/switch_settings/<switch_id>/switch.toml
/Users/<user>/Sensorius/automation_settings/automations.toml
```

On Linux service installs the same layout is normally:

```text
/home/<user>/Sensorius/system_settings/<device_id>/settings.toml
/home/<user>/Sensorius/sensor_settings/<sensor_id>/sensor.toml
/home/<user>/Sensorius/switch_settings/<switch_id>/switch.toml
/home/<user>/Sensorius/automation_settings/automations.toml
```

On Windows installs, the equivalent runtime root is normally:

```text
C:\Users\<user>\Sensorius
```

The SQLite database defaults to `sensorius_data.db` in the process working
directory.

## Environment And `.env`

`sensorius/saiUtils.py` loads a project-root `.env` early at process startup.
Packaged deployments can set `SENSORIUS_ENV_FILE` to an absolute writable
`.env` path outside the application bundle. Environment variables supplied by
the service manager or shell still work. Some runtime panels in Advanced
Settings write selected values back to the selected `.env` file.

API keys:

- `SAI_WEB_API_KEY` protects selected web and OTA endpoints when configured.
  It is not full-site authentication and does not protect every mutating route.
- `SAI_PEER_API_KEY` is reserved for Sensorius-to-Sensorius peer flows.
- If keys are missing, Sensorius generates process values at startup. When
  running from a git checkout, it does not write generated keys back into the
  repository `.env` unless `SENSORIUS_ALLOW_REPO_ENV_WRITE=true`.

Common environment keys:

```env
SENSORIUS_LOG_LEVEL=DEBUG
SENSORIUS_FILE_LOG=false
SENSORIUS_LOG_FILE=logs/sensorius.log
SENSORIUS_HTTP_DEBUG=false
SENSORIUS_DEBUG_MODULES=Sensorius,saiSensor,saiMQTTIngest,saiHtml,saiSwitch,saiWebRoutes

SENSORIUS_HTTP_HOST=0.0.0.0
SENSORIUS_HTTP_PORT=8000
SENSORIUS_GUI=
SENSORIUS_OTA_TRUST_DIR=/home/<user>/Sensorius/ota_trust_keys

SENSORIUS_DB_RETENTION_DAYS=90

SENSORIUS_WATCHDOG_TIMEOUT_SEC=71
SENSORIUS_WATCHDOG_LOOP_INTERVAL_SEC=10.0
SENSORIUS_WATCHDOG_JITTER_SEC=0.8

SENSORIUS_GC_ENABLED=true
SENSORIUS_GC_INTERVAL_SEC=29
SENSORIUS_GC_JITTER_SEC=0.7
SENSORIUS_GC_MIN_SLEEP_SEC=1.0
SENSORIUS_GC_FULL_EVERY_N=10

SENSORIUS_TIME_SYNC_ENABLED=true
SENSORIUS_TIME_SYNC_INTERVAL_SEC=3600
SENSORIUS_TIME_SYNC_ACK_TIMEOUT_SEC=5
SENSORIUS_TIME_SYNC_RESULT_TIMEOUT_SEC=20

SENSORIUS_EMAIL_ENABLED=false
SENSORIUS_EMAIL_SMTP_HOST=smtp.gmail.com
SENSORIUS_EMAIL_SMTP_PORT=465
SENSORIUS_EMAIL_SECURITY=ssl
SENSORIUS_EMAIL_USERNAME=
SENSORIUS_EMAIL_APP_PASSWORD=
SENSORIUS_EMAIL_FROM=
SENSORIUS_EMAIL_TO=
SENSORIUS_EMAIL_REARM_COOLDOWN_SEC=600
SENSORIUS_EMAIL_FAILURE_COOLDOWN_SEC=600
SENSORIUS_EMAIL_MAX_PER_HOUR=10
SENSORIUS_EMAIL_MAX_PER_DAY=40
SENSORIUS_EMAIL_RETRY_LIMIT=3

SENSORIUS_AUTOSTART_SCOPE=user
SENSORIUS_AUTOSTART_ENABLED=false

SAI_WEB_API_KEY=
SAI_PEER_API_KEY=
```

Advanced Automation Notify messages use the guarded email delivery queue.
Successful ACTIVATED and CLEARED deliveries count toward the rolling hourly
and 24-hour caps. A failed SMTP attempt is retried up to
`SENSORIUS_EMAIL_RETRY_LIMIT` times before the failure cooldown begins.

`SENSORIUS_OTA_TRUST_DIR` contains cPyNodus III OTA public-key documents named
`<key_id>.json`. Sensorius uses them to verify signed `nodus-ota/v2`
manifests. Legacy cPyNodus II `nodus-ota/v1` packages do not require a key.

### HTTP Trust Boundary

`SENSORIUS_HTTP_HOST=0.0.0.0` exposes the UI through every network interface
permitted by the host firewall. This supports phones and workstations on the
local network, but Sensorius assumes that network is trusted. Do not expose the
service with public port forwarding or an Internet-facing reverse proxy.

For host-only access, set:

```env
SENSORIUS_HTTP_HOST=127.0.0.1
```

Use a firewall or isolated VLAN for LAN deployments and an authenticated VPN
for remote access. Protect MQTT independently with broker ACLs, credentials,
and TLS when it crosses a trusted boundary. Settings-manager secret
obfuscation is reversible and is not encryption; protect `.env`, runtime TOML
files, backups, and diagnostic exports as sensitive data.

The **General Settings > Notifications & Announcements > Notifications** form writes the email
keys to the project-root `.env`, which is restricted to the owning user. The
password field is never populated in HTML; leaving it blank preserves the
current app password. `ssl` uses implicit TLS (normally port 465), while
`starttls` upgrades a plain SMTP connection (normally port 587).

The form's **To** value accepts one or more comma-separated addresses and is
only for test delivery. Runtime recipients are stored on Notify actions in
`automation_settings/automations.toml`.
Notify actions send on the false-to-true edge of their automation conditions.

GUI behavior:

- Empty `SENSORIUS_GUI` means auto-detect.
- `1`, `true`, `yes`, or `on` forces GUI.
- `0`, `false`, `no`, or `off` forces headless mode.

Linux GUI hints used by setup scripts and GUI launch:

```env
WEBKIT_DISABLE_COMPOSITING_MODE=1
GDK_BACKEND=wayland,x11
SENSORIUS_GUI_Y=48
```

On Raspberry Pi OS Trixie, leave `DISPLAY` and `WAYLAND_DISPLAY` inherited from
the graphical desktop session. Do not force `DISPLAY=:0` or clear
`WAYLAND_DISPLAY` in `sensorius.service`; the backend service should remain
headless and the labwc autostart entry should launch the pywebview shell from
`/home/<user>/.config/labwc/autostart`.

## System Settings

System settings are stored in:

```text
system_settings/<device_id>/settings.toml
```

The **General Settings > Nodus Wifi Update** section is a fleet operation rather than
stored hub configuration. It reads the host's active SSID and saved password
from the operating system when available, displays them transiently, and never
writes them to this file. Sensorius sends edited values in non-retained Nodus
MQTT commands, clears the browser fields after submission or modal close, and
omits both values from logs and metadata shadows.

`sensorius.saiSettings` seeds the file from `system_settings/factory/settings.toml` when
missing, creates a `.bak` backup once per startup when possible, and writes
changes atomically.

Core factory sections:

```toml
[Network]
HOSTNAME = ""
HTTPPORT = 8000

[SensorNetwork]
BROKER = "localhost"
MQTTPORT = 1883
USE_TLS = false
NODUS_DEBUG_DATA_ONLY = false
REMOVED_NODUS_IDS = []
LEGACY_FIRMWARE_HOSTS = []
LEGACY_POLLER_SUNSET_DATE = "2026-06-30"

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

[FarmOS]
ENABLED = false
BASE_URL = ""
VERIFY_TLS = true
ACCESS_TOKEN = ""
CLIENT_ID = "farm"
CLIENT_SECRET = ""
USERNAME = ""
PASSWORD = ""
LOG_BUNDLE = "observation"
QUEUE_MAX = 1000
FLUSH_INTERVAL_SEC = 3.0
REQUEST_TIMEOUT_SEC = 10.0

[Notifications]
RULES_JSON = "[]"

[Time]
TZ = "America/Denver"
TZ_OFFSET = -25200
TZ_NAME = "MST"

[Astral]
AUTO_IP = true
LOCATION_NAME = ""
LATITUDE = ""
LONGITUDE = ""
ALTITUDE = ""
TIMEZONE = ""
SOURCE = ""
PROVIDER = ""

[WeatherForecast]
PROVIDER = "met_no"

[WeeWX]
ENABLED = false
AUTO_DISCOVER = false
DB_PATH = "/var/lib/weewx/weewx.sdb"
SENSOR_ID = "weewx-station"
POLL_INTERVAL_SEC = 60
MQTT_ENABLED = false
MQTT_TOPIC = "weewx/#"
UPDATE_PERIOD_SEC = 300

[Ecowitt]
ENABLED = false
GATEWAY_URL = ""
POLL_INTERVAL_SEC = 300
SOIL_INTERVAL_SEC = 1800
SOIL_SENSOR_IDS = []
SMART_PLUG_INTERVAL_SEC = 30
SMART_PLUGS_JSON = "[]"
GATEWAY_ID = ""
SENSOR_ID = ""
INVENTORY_JSON = "[]"
RAIN_SOURCE = ""
RAIN_RESET_HOUR = 0

[UWN]
ENABLED = false
NODE_URL = ""
SENSOR_INTERNAL_IDS = []
POLL_INTERVAL_SEC = 60

[Display]
language_mode = "system"
gauge_size = "Small"
display_style = "Gauge"
unit_system = "Imperial"
```

`[UWN]` stores one Universal Weather Node base URL, the full `internalId`
of each selected sensor, and the Sensorius polling interval in seconds.
The interval defaults to 60 and accepts whole numbers from 5 to 3600.
Update the URL, sensor selections, and interval in
**General Settings → Add Device → Wireless Devices → Universal Weather Node**.
The UWN admin password is not stored in TOML.

`SensorNetwork.REMOVED_NODUS_IDS` is maintained by the Remove Device workflow.
It prevents retained or newly arriving MQTT packets from recreating a Nodus
sensor/switch family while removal cleanup is running. Successful removal
clears that family's IDs so later MQTT discovery works normally. Failed or
interrupted removal retains the block for the current runtime; completing
removal or successfully onboarding the device clears it. Startup clears all
saved removal blocks, including those left by earlier versions.

Runtime notes:

- `Network.HOSTNAME` and `[Time]` values may be refreshed from live host state.
- The Time Sync Manager uses Python `zoneinfo`/IANA timezone rules and the
  configured `Time.TZ` value to detect Standard Time and Daylight Saving Time
  offset/name changes. When `Time.TZ_OFFSET` or `Time.TZ_NAME` changes, it
  updates the hub settings and sends one-key-at-a-time `Time.*` config updates
  to known Nodus hosts.
- `SENSORIUS_HTTP_HOST` and `SENSORIUS_HTTP_PORT` override web binding at
  process startup.
- `Network.HTTPPORT` is the persisted UI setting for the web port.
- Changing HTTP binding, MQTT broker wiring, or service/autostart settings may
  require a service restart.
- Home Assistant bridge creation is part of startup; restart Sensorius after
  enabling Home Assistant or changing HA broker/topic settings.
- WeeWX MQTT settings are applied live through the running MQTT ingest client
  when available. If MQTT ingest is not running, the settings apply when MQTT
  ingest starts.
- Ecowitt settings control weather polling from one GW1100, GW1200, or compatible
  Ecowitt LAN gateway, plus AC1100 discovery and control on GW1200. `SENSOR_ID` uses
  the outdoor array's discovered radio ID. `GATEWAY_ID` records the gateway MAC
  identity separately. `INVENTORY_JSON` is an informational
  snapshot of valid registered sensors. `RAIN_SOURCE` and `RAIN_RESET_HOUR` are
  discovered gateway metadata used to preserve rain-counter correctness.
  `WEATHER_SENSOR_IDS` holds the selected weather sensor RF IDs. A shared
  weather reading requires all of its possible registered sources to be selected.
  `SOIL_SENSOR_IDS` holds the selected WH51/WH52 RF IDs. The probes
  share `SOIL_INTERVAL_SEC` (60–3600 seconds, default 1800) and each keeps a
  separate device ID based on the probe's RF ID.
  `SMART_PLUG_INTERVAL_SEC` independently controls AC1100 status queries (15–60
  seconds, default 30). `SMART_PLUG_IDS` holds the selected plug IDs, and
  `SMART_PLUGS_JSON` stores the last discovered plug list.
  `SENSOR_ID_PAGES` records the gateway's advertised inventory page count.
  Disable stops weather, soil, and switch polling and blocks plug commands. Enable/disable and interval
  changes apply without a process restart. Saving discovery activates new plugs
  and their automation monitors immediately.
- Home Assistant and farmOS secrets are obfuscated at rest by `sensorius.saiSettings`.
  This is reversible obfuscation, not encryption.
- `[WeatherForecast].PROVIDER` accepts `met_no`, `open_meteo`, `us`, or `none`.
  `none` disables the dashboard forecast card.
- `[WeatherForecast].THEME` selects the full-screen weather scene: `pollinator`,
  `garden`, `island`, `river`, or `desert`. `pollinator` is the default. A
  selected custom Caelus image is stored as
  `custom:<theme_collection_id>:<image_id>`.
- `[WeatherForecast].METRIC_TILE_STYLE` independently selects the Caelus Weather
  Station metric finish: `Theme` (default), `Chrome`, `Brass`, or
  `Mahogany & Brass` (shown as **Brass & Mahogany**). It does not change the
  sensor’s `[Display].METRIC_TILE_STYLE` used by the Sensorius Dashboard.
- `[WeatherForecast].CURRENT_SENSOR_ID` selects the Sensorius/Nodus sensor whose
  latest logged values populate Current Readings. The panel follows that
  sensor's ordered `[Display].METRIC_1` through `METRIC_6` settings. An empty
  value leaves the Current Readings panel unbound. The Weather Station tiles
  below the Caelus map and Lunar Calendar show the selected sensor's metrics
  and use the same 24-hour statistics as Sensorius. For weather stations, both
  views use the station's current values and 24-hour readings to determine
  which metrics to display, with supported configured metrics first.
- `[WeatherForecast].FIRST_FROST` and `LAST_FROST` are optional annual
  `MM-DD` dates. Ponoma uses the pair for seasonal frost guidance when no
  usable Caelus overnight result is available. `GARDEN_SEASON_MODE` accepts
  `auto` or `neutral` to control local season cues in Ponoma.
- `[Display].background_theme` selects the Sensorius dashboard background:
  `leaf` (the default repeating SVG), `root`, `leaf_crop`, `flower`, or `fruit`.
  The four crop themes use greenhouse photography and pair metric and switch
  cards with high-contrast pale elemental palettes: Earth, Water, Air, and
  Fire, respectively. Custom dashboard selections use the same
  `custom:<theme_collection_id>:<image_id>` form.
- General Settings > Display > Sensorius Dashboard Order controls sensor and
  switch ordering independently. `[Display].sensor_row_order` and
  `[Display].switch_row_order` default to `location_device`: case-insensitive
  A–Z by location, then displayed device name (the sensor or switch device ID).
  Missing locations sort as `Unknown`. Switch devices remain grouped by location;
  their channel order is preserved. `existing` keeps saved sensor positions or
  the existing switch inventory order within location groups. The order dialog
  provides Move up / Move down controls for vertical dashboard rows (including
  the combined Switches row) and location-grouped switch cards. The same moves
  are available on the dashboard: row headings use up/down arrows and switch
  card titles use left/right arrows, with available directions highlighted blue
  and unavailable directions dimmed and disabled.
  Manual moves save immediately and select
  `existing` for the relevant ordering control; use Display's Save button for
  changes to automatic sorting. Manual switch card positions are stored as
  normalized location names in `[Display].switch_card_order`; temporarily hidden
  locations are retained after the visible cards. Alphabetical sensor ordering
  preserves the saved position of the combined Switches row.
- `[Display].metric_set` controls the initial dashboard row state globally.
  Both modes follow the order saved in **Sensor Settings > Display Metrics**.
  The first six cards use `[Display].METRIC_1` through `METRIC_6` and their
  corresponding `[Display.Style]` slots. Additional cards use
  `[Display].EXTRA_METRICS` and `EXTRA_METRIC_STYLES` on the hub.
  `Pick 6` initially hides the
  additional cards behind the sensor-row triangle without allocating their
  gauge or graph canvases. Expanding the row creates those visuals, and
  collapsing it releases them again. `All` initially expands them. The default
  is `Pick 6`.
- `[Display].language_mode` accepts `system`, `english`, or a bundled locale
  (`ar`, `de-DE`, `es-419`, `fr-CA`, `hi-IN`, `it-IT`, `ja-JP`, `nl-NL`,
  `pl-PL`, `pt-BR`, `uk-UA`, or `zh-Hans-CN`). In System mode, the
  dashboard and General Settings resolve the viewing browser or desktop
  webview's highest-priority valid `Accept-Language` preference. The interface
  language and regional formatting can differ, for example `fr-CA` wording
  with `fr-FR` dates and numbers. Unattended voice announcements use the hub's
  locale in System mode. A saved language applies to both the interface and
  localized speech. English forces US English. Existing installations default
  to System when the setting is absent.
- `[Display].unit_system` accepts `Imperial` or `Metric` and defaults to
  `Imperial`. It overrides sensor-reported units for dashboard presentation
  and also controls Caelus forecast values and the initial Windy map units,
  while preserving canonical readings, MQTT payloads, database history,
  automation thresholds, and integration data.
- `[Announcements].VOICE` defaults to `female` and can be set to `male`.
  A saved legacy value of `default` is treated as `female`. A saved `off`
  continues to pause announcements until you select and save a voice.
  **General Settings > Notifications & Announcements > Announcements** shows
  the hub's preferred voice and speech engine for the selection.
- `[Announcements].DIALECT` defaults to `display`, which follows the Display
  language and the hub locale in System mode. A speech dialect such as
  `en-GB`, `fr-FR`, or `id-ID` sets an independent announcement voice.
  The selector lists dialects supported by an installed speech engine on the
  hub. The override uses bundled translations when available and also supports
  reading custom messages written in the selected speech language.
- `[Display].biodynamic_calendar_theme` independently selects the full-screen
  Ponoma Calendar background and matching card palette. The default is
  `garden_tools`. With `auto`, the calendar's configured time zone determines
  the current month and its latitude determines the hemisphere. The theme changes
  at the start of March, June, September, and December. The four explicit
  seasonal choices (`spring`, `summer`, `autumn`, `winter`) and custom themes
  stay fixed until changed.

Custom theme metadata and processed images are runtime state under:

```text
/home/<user>/Sensorius/theme_settings/themes.json
/home/<user>/Sensorius/theme_assets/<theme_collection_id>/
```

The equivalent macOS root is `/Users/<user>/Sensorius/`. Uploaded WebP, JPEG,
and PNG files are validated, center-cropped to 16:9, converted to bounded WebP
assets, and served from the local `/theme-assets` route. Built-in themes remain
repository assets and cannot be edited or deleted through the UI.

## Sensor Settings

Sensor settings are stored in:

```text
sensor_settings/<sensor_id>/sensor.toml
```

Local Raspberry Pi sensors are detected and seeded from
`sensor_settings/factory/sensor.toml` when the Pi sensor runtime is available.
Remote Nodus sensors are seeded or updated from retained MQTT metadata and
patches. WeeWX can also materialize a station-style sensor config.

Direct SGP sensor device keys are `sgp30`, `sgp40`, and `sgp41`; automatic
discovery initially uses the family key `voc`. Once the driver identifies the
hardware, Sensorius persists only compatible gas display metrics: SGP30 uses
`Equivalent CO2` and `TVOC`, SGP40 uses `VOC Index`, and SGP41 uses `VOC Index`
plus `NOx Index`.

For Nodus metadata that omits `display_metrics`, the concrete `sensor.hardware`
value selects the same model-specific defaults. This keeps partial or legacy
SGP metadata from materializing gauges that the attached chip cannot provide.

Nodus shadows also contain Sensorius routing metadata:

```toml
[Nodus]
DEVICE_ID = "aht-lux-ykdvea"
CONFIG_FILE = "sensor_i2c_2.toml"
```

`DEVICE_ID` is the physical MQTT command target. `CONFIG_FILE` selects the
child sensor TOML on that Nodus. On a dual-sensor device, each child has its own
`sensor_settings/<sensor_id>/sensor.toml`, dashboard settings, history, and
calibration state while sharing device-level heartbeat, restart, and OTA
operations.

Important sections and keys:

- `[Sensor]`: type, device, serial number, sensor ID, location.
- `[Sensor].HARDWARE`: concrete remote Nodus sensor hardware family when
  advertised by retained metadata.
- `[Sensor].STATION_MODEL`, `[Sensor].STATION_TYPE`, and
  `[Sensor].STATION_DRIVER`: WeeWX station identity copied from the local
  WeeWX config when the station sensor is materialized or refreshed.
- `[Calibration]`: high-level calibration status.
- `[Calibration.System]`: reference-sensor calibration fields.
- `[Calibration.Device]`: per-device offsets, altitude, and soil probe
  calibration values.
- `[Display]`: selected metrics and metric display mode.
- `[Display.Style]`: per-metric display style overrides.

Every dashboard display style places a trend arrow beside the current value.
The arrow is derived automatically from database history and has no separate
setting. Ordinary metrics use a 19-minute least-squares trend. Barometric
pressure uses up to three hours and remains marked provisional until that full
span is available. The initial calculation uses qualifying readings already
stored in `sensorius_data.db`. Hovering over or focusing the arrow shows the
calculated rate per hour and actual history window.

Remote sensor settings are local shadows of device metadata and should not be
treated as independent truth when a Nodus device publishes a newer retained
`meta` or correlated `meta/patch`.

### Per-sensor metric tile finish

Sensor Settings > Metric Tile Style (beside Location) selects **Theme**,
**Chrome**, **Brass**, or **Mahogany & Brass** for every metric tile belonging to
that sensor. Theme preserves the active dashboard theme. The other finishes add
round raised metal bezels and matching metal faces for gauges, and recessed
graph panels with matching metal surrounds. Brass finishes use warm aged-gold
shading, brushed faces, bezel rivets, and graph-frame rivets at each corner
and three evenly spaced positions along each edge.
Mahogany & Brass adds a wood panel. Gauge and graph data colors and the existing
24-hour graph → 6-hour graph → gauge cycle remain unchanged.

The hub saves this local presentation preference as `[Display].METRIC_TILE_STYLE`
in `/home/<user>/Sensorius/sensor_settings/<sensor_id>/sensor.toml` on Linux or
`/Users/<user>/Sensorius/sensor_settings/<sensor_id>/sensor.toml` on macOS. Missing
or unsupported values use Theme. This preference is independent of
`[Display.Style]` initial per-metric views and is not sent to Nodus firmware.

## Switch Settings

Switch settings are stored in:

```text
switch_settings/<switch_id>/switch.toml
```

Local relay settings are created only when relay hardware is detected. Remote
Nodus switch settings are created from retained MQTT metadata.

Important `[Switch]` keys:

- `TYPE`: `pi`, `nodus`, `picow`, `pico2w`, `remote`, or `mqtt`.
- `DEVICE` and `DEVICE_SERIAL_NUM`: device classification and serial metadata.
- `SWITCH_DEVICE_ID`: stable switch controller ID.
- `SWITCH_LOCATION`: dashboard and automation grouping.
- `SWITCH_N_LABEL`: user-visible channel label.
- `SWITCH_N_CHANNEL_ID`: stable channel ID used for DB identity and MQTT.
- `SWITCH_N_LAST_STATE`: persisted startup/default state.
- `SWITCH_N_OVERRIDE_SCRIPT`: per-channel override flag.

Switch Settings > Switch Tile Style selects Theme (the compatibility default),
Chrome, Brass, or Mahogany & Brass. A location shares one switch card, so saving
the finish from any device writes `[Display].SWITCH_TILE_STYLE` through the
switch settings manager for all devices at that normalized location. The
presentation preference is local to the hub and is not sent to Nodus firmware.
The switch table, tile background, and event graph frame use the finish.
Location titles sit directly on the tile background in every finish. Tiles with
the same content use the same spacing across finishes.
Newly discovered switches at an already styled location inherit its appearance.

The canonical UI/action key is:

```text
<switch_id>::<channel_id>
```

For example:

```text
switch-sernum::S1-sernum
```

## Automations

System automations are stored in:

```text
automation_settings/automations.toml
```

At runtime this is under the Sensorius runtime directory, such as
`/Users/<user>/Sensorius/automation_settings/automations.toml` on
macOS or `/home/<user>/Sensorius/automation_settings/automations.toml`
on Linux.

Rules found only at the former `switch_settings/automations/automations.toml`
path remain visible and active with a **Legacy** marker. Opening one and
selecting **Save** writes that rule to the canonical system-level path.

`sensorius/saiAutomationManager.py` owns this file. The current schema uses:

- `[Meta]` for schema notes and version.
- `[Advanced]` for named rules with `enabled` and compact JSON `script_json`.
- `[Scripts]` for optional coarse global toggles.

Switch controller monitors evaluate enabled Advanced rules. Do not bypass the
manager with broad text replacement because rule IDs, switch keys, and compact
JSON payloads are compatibility-sensitive.

Automation action rows are absolute target states, not toggles. For paired
timer behavior, disable the rule, set the normal baseline switch states
manually, then configure action rows as the active timer-window states with
`revert_action` set to `previous_state`.

## Nodus Factory Defaults

Nodus provisioning templates live under:

- `system_settings/factory_nodus/settings.toml.def`
- `sensor_settings/factory_nodus/*.toml.def`
- `switch_settings/factory_nodus/switch.toml.def`

AP-mode onboarding reads the factory Nodus AP credentials from
`system_settings/factory_nodus/settings.toml.def`. After onboarding, Sensorius
sends runtime config over MQTT and expects Nodus to publish retained metadata.

## Database Retention

`sensorius.saiDataLogger` defaults to a 90-day retention window controlled by:

```env
SENSORIUS_DB_RETENTION_DAYS=90
```

The web UI accepts 30 to 365 days. Set the environment value to `0` to disable
pruning. Retention applies to `readings`, `sw_events`, and `sensor_events` and
runs in a supervised maintenance worker. Each batch deletes at most 500 rows
per table, yields between batches, and checks again after five minutes when
caught up. Normal ingestion does not run retention deletes or truncating WAL
checkpoints.

### Automatic database archives

Use **Advanced → Database** to configure the optional `[DatabaseArchive]`
section in the hub's system settings TOML.

| Key | Default | Purpose |
| --- | --- | --- |
| `ENABLED` | `false` | Stage completed days and publish verified weeks. |
| `TIMEZONE` | Hub timezone on first enablement | Pins calendar boundaries across DST and later timezone changes. |
| `HUB_ID` | Device ID | Identifies the archive owner across host replacements. |
| `DESTINATION` | `local` | Use `local`, `folder`, or `sftp` for completed weekly archives. Older settings with `SFTP_ENABLED = true` default to `sftp`. |
| `FOLDER_PATH` | Empty | Existing absolute path to a synced folder outside the managed archive directory. |
| `SFTP_URL` | Empty | Remote username, host, optional port, and absolute directory. |
| `SFTP_ENABLED` | `false` | Legacy SFTP flag, kept in sync when saving the destination. |

With auto-archiving enabled, the same retention cutoff applies after each
record's weekly copy has been verified. Failure to write an archive delays
pruning of its records. Synced folder and SFTP copies run separately from
local publication and retention. See the setup and recovery commands in
[Operations](operations.md#backups).

`SENSORIUS_DB_CACHE_KIB` sets the page-cache budget for each data-logger SQLite
connection. The default remains `65536` (64 MiB); allocation grows with use.
Values below 512 are clamped to 512 KiB. Benchmark the target hub before
lowering this value; see the isolated graph benchmark in `docs/operations.md`.

## Configuration Change Checklist

Use this sequence for changes with runtime impact:

1. Back up `system_settings/`, `sensor_settings/`, `switch_settings/`, and
   `sensorius_data.db`.
2. Change settings through the web UI or the appropriate settings manager.
3. Restart the service only when startup wiring changes, such as HTTP binding,
   broker host/port, service/autostart mode, or local hardware config.
4. Verify `GET /healthz`.
5. Confirm MQTT ingest, Nodus metadata, Home Assistant discovery, or farmOS
   status as appropriate for the change.

Barometric pressure gauges in Sensorius and Caelus use the altitude entered in
General Settings (`[Astral].ALTITUDE`, metres) to center raw/absolute pressure
ranges on standard atmospheric pressure at that elevation, with at least 50 hPa
of weather margin on either side. Metric bounds round outward to 10 hPa; Imperial bounds round
outward to 0.1 inHg. Dashboard refreshes update the range after altitude changes. Blank or
invalid altitude retains the broad default range for raw pressure.

Sea-level-corrected readings (Ecowitt relative pressure, WeeWX barometer, and
BME/VPD/AQI sensors with altitude calibration) instead use a sea-level range:
960–1070 hPa or 28.4–31.4 inHg. Explicit absolute-pressure metrics always use
site altitude. Gauge scaling does not change measurements, history, MQTT, or
calibration values.

For Nodus sensors, calibration altitude comes from the device's TOML via
retained MQTT metadata (`sensor.calibration.Device.ALTITUDE_METERS`, or the
corresponding child in `sensors`). Sensorius mirrors explicit values, including
zero, into its sensor settings shadow. Missing fields in older firmware do not
overwrite an existing mirrored altitude. Sensorius does not infer calibration
from pressure readings or substitute the hub altitude for device calibration.
An open dashboard receives updated calibration context with its regular JSON
refresh and updates gauge limits, tick labels, and color bands without a page
reload. The calibration form's "System Altitude" comes from General Settings;
it is not confirmation that the remote device's altitude has been mirrored.

### Units at configuration input boundaries

The Units preference controls temperature calibration and automation editing, and
altitude presentation in General Settings. `[Astral].ALTITUDE` and device
`ALTITUDE_METERS` remain meters; calibration temperature offsets remain Celsius
differences. Legacy automation thresholds retain the unit of their metric,
including Fahrenheit for `Temperature_F`. Existing TOML needs no migration.

HTTP forms bind the units displayed when opened to each submission. The altitude
form sends `astral_altitude_unit` (`m` or `ft`); requests without this field retain
meter semantics. An unchanged altitude preserves its stored representation.
See the user guide and automation documentation for threshold versus delta rules.

## AcuRite USB device

The hub TOML `[AcuRite]` section defaults to `ENABLED = false`, `MODEL = "01536"`,
`USB_SERIAL = ""`, and `POLL_INTERVAL_SEC = 60` (60–3600). Missing sections retain
these compatibility defaults. Add Device validates console profile/serial/interval
and saves them together through the system settings manager. Station sensor TOML
uses `TYPE = "station"`, `DEVICE = "acurite_usb"`; user location and display
choices survive reconnects. See [AcuRite USB](acurite_usb.md) for absolute paths.

AcuRite sensor calibration uses `[Calibration.Device]` in its sensor TOML:
`TEMP_OFFSET` (Celsius difference), `RH_OFFSET` (percentage points), and
`ALTITUDE_METERS` (mirrored from system `[Astral].ALTITUDE`, not edited per sensor).
Missing offsets default to zero. Changes affect future stored snapshots. See
[AcuRite calibration](acurite_usb.md#sensor-calibration-and-pressure).

## Davis Vue and Oregon Scientific USB devices

**General Settings > Add Device > Wireless Devices** saves each console through
the system settings manager. Defaults keep both disabled on existing hubs:

```toml
[DavisVue]
ENABLED = false
PORT = ""
BAUD_RATE = 19200
POLL_INTERVAL_SEC = 60

[OregonScientific]
ENABLED = false
MODEL = "WMR100"
USB_SERIAL = ""
POLL_INTERVAL_SEC = 60
```

The device settings remain the source of truth in
`/home/<user>/Sensorius/system_settings/<device_id>/settings.toml` on Linux/Pi or
`/Users/<user>/Sensorius/system_settings/<device_id>/settings.toml` on macOS.
`SENSOR_ID` is populated after acquisition; matching sensor TOML files are created
under `/home/<user>/Sensorius/sensor_settings/<sensor_id>/sensor.toml` (Linux/Pi)
or `/Users/<user>/Sensorius/sensor_settings/<sensor_id>/sensor.toml` (macOS).
Missing sections use compatibility defaults. See
[USB console support](weather_adapters.md#additional-usb-consoles) for models,
serial permissions, freshness and rain limitations.
