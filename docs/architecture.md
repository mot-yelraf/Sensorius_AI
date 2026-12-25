# Architecture

Sensorius is a cross-platform environmental sensing and automation hub. It can
run as a full Raspberry Pi controller with directly connected sensors and GPIO
relays, or as a macOS, Windows, or Linux hub that discovers and controls Nodus
devices over MQTT.

The runtime is intentionally conservative: most work is done with standard
library components, SQLite, FastAPI, Paho MQTT, and small supervised background
tasks so the same code can run on low-power Raspberry Pi deployments.

## Deployment Modes

Raspberry Pi full hub:

- Detects local I2C/UART sensors when the Pi sensor runtime is available.
- Materializes local `sensor_settings/<sensor_id>/sensor.toml` files from
  factory templates.
- Detects relay hardware and materializes host switch settings when a relay
  board is present.
- Runs the same MQTT ingest, web UI, database, Home Assistant, farmOS, and
  automation services as other platforms.

macOS, Windows, and non-Pi Linux hub:

- Skips local GPIO and direct sensor discovery.
- Runs the web UI, database, MQTT ingest, Nodus onboarding, Home Assistant
  bridge, farmOS export, WeeWX ingest, Ecowitt LAN, AcuRite USB, Davis Vue and Oregon Scientific USB acquisition,
  and automations for remote devices.
- Uses native Wi-Fi tooling during Nodus onboarding where supported by the
  setup scripts.

## Database archive and recovery

The supervised archive task in `sensorius/saiDatabaseArchive.py` stages completed
calendar days as SQLite files and rolls up Monday–Sunday ISO weeks. Each week
preserves readings, switch transitions with channel identity, and sensor events.
Publication verifies the rollup and flushes the weekly file before permitting
staging cleanup or pruning. Active retention verifies the stored row using its
database generation and row ID. A durable progress record tracks successful
maintenance so a normal restart can catch up incrementally.

`sensorius/saiArchiveSftp.py` runs a separate worker that verifies and copies
completed weekly files over SFTP or to a host-managed synced folder. `sensorius/saiArchiveGraph.py` merges live and archived rows in
time windows and bounds the Graphum response size. `sensorius/saiDatabaseRecovery.py`
provides weekly import and staged full-snapshot recovery.

## Primary Runtime Modules

- `Sensorius.py`: stable repository-root launcher and compatibility import
  alias.
- `sensorius/app.py`: application entrypoint and runtime wiring.
- `sensorius/saiRuntimeServices.py`: shared web-runtime service context and
  dashboard callback wiring, without task or storage initialization.
- `sensorius/saiTaskSupervisor.py`: supervised background task runner.
- `sensorius/saiWatchdog.py`: task heartbeat monitor and process-exit safety
  net.
- `sensorius/saiGarbageCollection.py`: lightweight GC loop for long-running
  deployments.
- `sensorius/saiWebServer.py`: FastAPI app construction,
  static/template mounting, and
  uvicorn launch.
- `sensorius/saiHtml.py`: dashboard/graph markup and escaped inert JSON
  configuration. Executable code is served from versioned
  `ui_static/js/dashboard_runtime.js` and `ui_static/js/graph_workspace.js`;
  dashboard cards, notifications, and graph workspace styles have corresponding
  static CSS assets. The dashboard module receives configuration and versioned
  pressure/rain helpers explicitly. The dashboard and Caelus entry points load
  the shared metric renderer with the app version in its URL so browsers fetch
  the matching wind-rose graphics after an update. The graph script retains its
  classic-script browser callbacks and loading position. DOM identifiers, style cascade order,
  refresh timers, and chart-library versions are preserved.
  Generated scripts and extracted dashboard/graph JavaScript contain no comments;
  explanations belong in Python comments or documentation. JSON escapes HTML
  delimiters so configuration values cannot terminate their script element.
- `sensorius/saiWebRoutes.py`: dashboard and system/sensor settings routes,
  plus registration of the extracted route groups.
  It supplies shared access, settings, device-resolution, and invalidation helpers.
- `sensorius/saiWebOnboarding.py`: setup-network discovery, legacy bootstrap,
  resumable onboarding sessions, token validation, MQTT hello/config handling,
  and progress WebSockets. Session monitors and sockets remain per registration;
  Wi-Fi restoration, correlation, retries, and timing retain existing behavior.
- `sensorius/saiWebDevices.py`: device inventory, OTA, Wi-Fi updates, locations,
  halt, removal, and rediscovery routes. It receives runtime services and explicit
  access/cache/settings callbacks, and returns shared identity and paced config
  helpers used by sensor, switch, and calibration routes. Shared host locks still
  serialize commands to a physical device. Unexpected scan, folder-listing, and
  location-update errors are logged rather than exposed as raw exception text.
- `sensorius/saiNodusDeviceCommands.py`: ordered Nodus configuration batches and
  correlated restarts. Routes supply hostname resolution, the shared per-host lock,
  and a provider for the current MQTT transport. The service sends one key at a
  time, waits for acceptance and application, and stops a batch on failure. It
  preserves restart compatibility, timeouts, payload shapes, and non-retained
  command publication through ingest.
- `sensorius/saiWebContracts.py`: callback protocols shared by route groups,
  including keyword-only access checks, settings construction, device resolution,
  and asynchronous notifications/configuration operations. Runtime service fields
  name concrete implementations; small protocols cover notification binding and
  the command service's MQTT transport. These are static typing boundaries, with
  no runtime validation or additional device traffic.
- `sensorius/saiWebRouteState.py`: app-owned dashboard, inventory, sensor-list,
  switch-status, location, astronomical, and calibration-progress caches. Each
  registration exposes its independent state as `app.state.route_state`; dynamic
  switch-monitor tracking is also app-owned. Cache TTLs, size limits, refresh
  generation checks, and invalidation triggers retain their existing behavior.
- `sensorius/saiWebGraphs.py`: graph history queries, downsampling helper, and saved
  graph configuration routes, using the owning logger and settings instance.
- `sensorius/saiWebCalibration.py`: local/Nodus calibration routes, correlated
  command handling, calibration shadows, and shared sensor-pane presentation
  helpers. Device payloads, acknowledgement timing, and persistence stay compatible.
- `sensorius/saiWebSwitches.py`: switch settings, toggles, timers, overrides,
  history/status, WebSocket notifications, and automation editing/activation routes.
  Explicit callbacks and `RuntimeServices` supply its dependencies. The shared
  switch-controller contract and automation ownership rules are unchanged.
  These extracted groups preserve endpoint parameters, response shapes, and access
  rules; unexpected exception text is logged server-side instead of echoed in
  error responses. Templates and Python-generated HTML/JS remain unchanged.
- `sensorius/saiWebDiagnostics.py`: sensor/switch statistics endpoints and shared
  settings-pane builders, readiness/debug routes, network status, retained-command
  diagnostics, and Advanced status. It reads services from the supplied
  `RuntimeServices` context without importing route globals. Blocking network,
  settings, and platform probes run off the event loop. URLs, response shapes,
  and access rules remain compatible; live dashboard updates and integration or
  calibration status routes remain with their existing workflows.
- `sensorius/saiWebIntegrations.py`: Home Assistant, WeeWX, farmOS, and Ecowitt
  settings, status, and connection-test routes. The registrar uses the app's
  `RuntimeServices` context for MQTT ingest, data logging, farmOS, and Ecowitt.
  Lazy Ecowitt creation updates both that context and its app-state alias and
  shares the existing switch controller map and dashboard callback. Shared WeeWX
  settings/status helpers and dashboard invalidation are supplied by the caller.
  Existing URLs, settings formats, response shapes, and integration protocols
  remain unchanged. Integration failures return trusted validation messages or
  generic errors; unexpected exception details are logged only on the server.
- `sensorius/saiSettings.py`: system settings in
  `system_settings/<device_id>/settings.toml`.
- `sensorius/saiThemeManager.py`: custom theme manifests, safe palette
  definitions, uploaded-image validation and WebP generation, theme selection
  resolution, and custom asset lifecycle.
- `sensorius/saiSensorSettingsManager.py`: per-sensor settings in
  `sensor_settings/<sensor_id>/sensor.toml`.
- `sensorius/saiSwitchSettingsManager.py`: per-switch settings in
  `switch_settings/<switch_id>/switch.toml`.
- `sensorius/saiDataLogger.py`: SQLite persistence for readings, sensor
  liveness events,
  switch identities, switch events, biodynamic notes, plantings, calendar
  cache entries, and daily summaries.
  Schema initialization is cached per resolved database path so explicit test,
  archive, and recovery databases cannot inherit another database's state.
- `sensorius/saiFastStats.py`: optional live-statistics websocket
  broadcaster. It remains dormant without subscribers and performs database
  aggregation outside the asyncio event loop.
- `sensorius/saiBiodynamicCalendarApp.py`: integrated full-screen calendar
  routes, shared cache access, and paced background warming.
- `sensorius/biodynamic_calendar/`: canonical BD Calendar calculations, Astral
  payloads, and planting guidance shared by the dashboard, full-screen
  calendar, summaries, and automations.
- `sensorius/saiSensor.py`, `sensorius/saiSensorFactory.py`, and
  `sensorius/sensor_modules/`: local sensor runtime.
- `sensorius/saiSwitch.py`, `sensorius/saiSwitchFactory.py`, and
  `sensorius/saiAutomationManager.py`: local and remote switch control plus
  Advanced automations.
- `sensorius/saiAutomationEvaluation.py`: per-pass condition evaluation with
  explicit reading, clock, astronomy, and calendar providers. Calendar edge
  tracking shares the controller's existing in-memory maps. Switch AND groups
  retain short-circuit evaluation, while notification actors retain complete
  condition reports. Legacy BD toast requests are delivered by the controller.
  The controller separately applies evaluated switch actions, including delays,
  failed-command retries, ownership, previous-state reverts, and persistence.
  Rule storage, switch command paths, and Nodus MQTT payloads remain unchanged.
- `sensorius/saiMQTTClient.py`: outbound publisher for local sensors when
  publishing to a non-local broker.
- `sensorius/saiMQTTIngest.py`: MQTT discovery, Nodus topic registration,
  retained
  metadata processing, liveness, remote switch state cache, onboarding events,
  calibration events, and optional Nodus mirroring.
  Broker connection setup is moved off the asyncio event loop. Inbound callback
  timing and contention counters are exposed through Advanced status without
  recording payload contents.
- `sensorius/saiMQTTCommandLifecycle.py`: config/calibration reply correlation,
  pending switch requests, duplicate/conflicting command guards, failure cooldowns,
  receipt waits, and retained-command diagnostic redaction. Ingest delegates through
  its existing APIs and shared mutable state aliases. The component performs no
  MQTT I/O, settings writes, or task scheduling and needs no `RuntimeServices`
  changes. Transport remains in ingest; shadow writes use the persistence module.
- `sensorius/saiNodusMeta.py`: stateless metadata field normalization, primary and
  child sensor selection, legacy bootstrap conversion, and config/switch companion
  snapshot merging. Ingest retains schema/identity guards for companions, cache
  lookup and update order, subscriptions, runtime state, correlated patch
  application, and orchestration of settings shadow writes. Existing ingest helper entry points
  remain compatible. This extraction changes no wire payloads and adds no Nodus
  processing, call-depth requirements, subscriptions, or polling.
- `sensorius/saiNodusShadowPersistence.py`: system, sensor, and switch TOML shadow
  materialization plus calibration patch persistence. It consumes normalized
  descriptors without an MQTT client, preserving factory templates, nested
  calibration, display preferences, channel identity/pruning, partial metadata,
  and unchanged-value write avoidance. Ingest retains its compatibility writer
  entry point and owns discovery/cache updates, live-data seeding guards, and
  command correlation. No Nodus firmware changes or extra device calls are needed.
- `sensorius/saiNodusLiveness.py`: shared MQTT receipt and heartbeat state,
  availability normalization, and online/degraded/offline timing decisions.
  Ingest retains identity resolution, callback serialization, offline-event
  persistence, and notification delivery. Existing ingest state maps and helper
  entry points delegate to this component. This is a Sensorius-only boundary:
  it adds no Nodus firmware call depth, messages, subscriptions, or polling, and
  preserves heartbeat intervals and retained-message freshness rules.
- `sensorius/saiHomeAssistantMqtt.py`: Home Assistant discovery, state
  publishing,
  availability, and command routing.
- `sensorius/saiFarmOSBridge.py`: farmOS JSON:API export queue and flush
  worker.
- `sensorius/saiWeeWX.py`: optional WeeWX SQLite archive ingest.
- `sensorius/saiAcuRite.py`: supervised USB console acquisition through the normalized weather adapter contract.
- `sensorius/saiUsbWeather.py`: supervised Davis Vue and Oregon Scientific acquisition, settings, canonical metric conversion and rain baselines.
- `sensorius/weather_adapters/`: observation types, AcuRite/Davis/Oregon transports and decoders, shared weather metrics and diagnostics.
- `sensorius/saiWebWeatherDevices.py`: protected AcuRite, Davis Vue and Oregon Scientific setup/status routes.
- `sensorius/saiEcowitt.py`: read-only Ecowitt LAN discovery, status, and
  supervised live-data polling.
- `sensorius/sensor_modules/station_ecowitt.py`: pure Ecowitt inventory,
  channel, unit, and metric normalization.
- `sensorius/saiTimeSync.py`: timezone/DST synchronization for hub settings
  and known Nodus devices.
- `sensorius/saiWeatherForecast.py`: dashboard weather forecast provider
  and SQLite cache helpers.
- `sensorius/saiWeatherForecastApp.py`: native full-screen weather routes,
  canonical forecast presentation adapter, selected-sensor reading adapter,
  and environmental guidance.
- `sensorius/saiWeatherAstronomy.py`: observer-local Moon rendering data and
  solar/daylight calculations for the weather display.
- `sensorius/saiNodusOTA.py`: Nodus OTA package and job support used by web
  routes.

The dependency boundaries can be checked with:

```sh
python3 -m mypy --explicit-package-bases --follow-imports=silent sensorius/saiWebContracts.py sensorius/saiRuntimeServices.py sensorius/saiNodusDeviceCommands.py
python3 -m pytest testApparatus/test_web_dependency_types.py testApparatus/test_nodus_device_commands.py
```

The dependency test uses the optional developer installation of mypy to verify
real service compatibility and rejection of incorrect async/keyword signatures.
Mypy is not a runtime dependency. The scoped check covers these boundaries;
legacy route-body typing remains separate work.

## Startup Flow

1. `Sensorius.py` loads the installed `sensorius` package and delegates to
   `sensorius/app.py`, which configures logging, starts the async runtime in
   a thread, and optionally opens a pywebview shell when GUI mode is available.
2. `sensorius.saiSettings` loads or seeds `system_settings/<device_id>/settings.toml`,
   applies live hostname/time values, and may persist Astral IP geolocation
   when configured.
3. `TaskSupervisor`, `GCManager`, network helpers, and `sensorius.saiDataLogger` are
   created.
4. Local sensor configs are materialized only if the `board` runtime is
   available. Remote sensor settings are skipped by the local sensor builder.
5. Switch settings are enumerated. Local relay settings are materialized only
   when relay hardware is detected. Each switch is built through
   `build_switch_controller(...)`, which returns either `SwitchController` or
   `RemoteSwitchController`.
6. Startup supplies a `RuntimeServices` context to the web server. Routes,
   daily summaries, FastStats, and startup prewarm share its database, statistics,
   controller, and ingest instances. Statistics use the logger's database path,
   and `/stats` reuses the same statistics instance and cache.
   `app.state` service attributes and the logger, statistics, sensor-map, and
   switch-controller route-module aliases remain for legacy integrations and tests;
   handlers read controllers, sensors, logger, and ingest from their owning context,
   including calibration updates, device removal, and automation operations. They
   do not fall back to route globals or the process-wide MQTT ingest singleton.
   The dashboard renderer receives its sensor map explicitly, so registering a
   second app cannot redirect the first app's initial connection indicators.
   The unused route-module `app` alias has been removed. Remaining aliases should
   not gain new consumers; existing test consumers must migrate before removal.
   Importing routes does not construct a database logger. Standalone registration
   creates a context from explicitly supplied app-state services or fresh defaults.
   Runtime replacements must update the context; `RuntimeServices.attach(app)`
   refreshes its compatibility app-state aliases. Route registration also creates
   an independent `RouteState`; registering or invalidating one app cannot clear
   another app's route caches or calibration progress. Background task scheduling
   and shutdown behavior remain unchanged.
   Route registration injects the async dashboard callback into MQTT ingest,
   existing switch controllers, Ecowitt, SMTP failure notifications, and the
   system automation notification service (including an already-created actor).
   Controllers created later by automation routes or Ecowitt smart-plug activation
   receive the same callback. These event producers do not import web routes to
   publish notifications. MQTT callbacks still schedule delivery on the ingest
   event loop. The context does not start tasks or change shutdown ownership.
7. Local MQTT publisher tasks are created only for local sensors and only when
   `SensorNetwork.BROKER` is configured as a non-local broker. If the broker is
   unset, `localhost`, or this host, local publisher tasks are skipped.
8. `sensorius.saiMQTTIngest` starts when `SensorNetwork.BROKER` is set. It subscribes to
   Nodus, optional mirrored base-topic, calibration, onboarding, and optional
   WeeWX topics.
9. If Home Assistant is enabled, the HA bridge waits for MQTT connection,
   installs command handlers, and publishes retained discovery.
10. Always-on services are registered: WeeWX archive ingest, farmOS bridge,
    Time Sync Manager, watchdog, GC, local sensor data collection, and switch
    monitor loops. A lightweight loop-lag monitor is also started.
11. `WebServerController` registers FastAPI routes and runs uvicorn. The web
    server can run with zero local sensors. After startup settles, the
    integrated calendar begins its delayed single-worker cache warm without
    holding up monitoring or control readiness.

The integrated calendar service is also the runtime source for biodynamic
transition automations. It reads versioned month payloads from the shared
Sensorius SQLite database and keeps only the current transition in memory until
that window ends. This avoids recalculating or cloning a complete calendar
month in every switch monitor loop.

Process-local calendar payload caches are bounded, synchronized, and return
defensive copies. User-authored note and planting failures are surfaced as
service-unavailable responses; failures to write disposable calculated cache
entries do not discard an otherwise valid fresh calculation.

## Data Flow

Local sensors:

- `SensorController.data_collection` reads a concrete sensor module.
- `sensorius.saiDataLogger.log_readings` writes metric rows to `readings`.
- In-memory latest-value caches are updated for dashboard and fast stats.
- `sensorius.saiStats` adds cached 24-hour min/avg/max values and least-squares
  trends to dashboard payloads. Ordinary trends use 19 minutes of readings;
  barometric pressure uses up to three hours.
- Readings listeners notify Home Assistant and farmOS when those integrations
  are enabled.
- System automation monitors evaluate Notify actors. SMTP delivery runs on a
  daemon worker thread so it does not block switch monitoring.

Remote Nodus sensors:

- Nodus publishes retained compact `nodus/<device_id>/meta`, retained
  `nodus/<device_id>/meta/switch` when switch channels are present, runtime
  data, heartbeat, availability, calibration, and patch topics.
- `sensorius.saiMQTTIngest` uses retained metadata to register sensor and switch topics
  and seed or update local shadow settings.
- Remote switch commands are paced per channel and publish to a single
  channel-scoped `config/set` target until the correlated Nodus response clears
  the in-flight command.
- Sensor payloads are normalized and written through `sensorius.saiDataLogger`, the same
  path as local readings.

WeeWX:

- Archive polling and MQTT ingest are optional.
- `sensorius/saiWeeWX.py` polls a configured SQLite archive database.
- `sensorius/saiMQTTIngest.py` handles configured WeeWX MQTT publications.
- Both paths use `sensorius/sensor_modules/station_weewx.py` helpers and normalize
  station data into the same sensor settings and database paths as other
  sensors.

Ecowitt:

- The always-registered Ecowitt service supervises separate weather, soil,
  and switch polling while `[Ecowitt].ENABLED` is true.
- Repeated read-endpoint connection failures can use a bounded fresh Python
  worker, while each poll continues trying the direct connection. Smart-plug
  commands remain on their existing controller path. Optional rain metadata
  failures retain known configuration and do not stop other measurements.
- Discovery reads both inventory pages and materializes a `TYPE = "station"`,
  `DEVICE = "ecowitt"` sensor under the outdoor array's radio ID. The gateway MAC
  remains the separate controller association.
- Selected WH51 and WH52 probes share a retrieval interval and a live gateway
  snapshot. The current inventory maps each radio ID to its channel, and the
  radio ID ties each probe to its settings and reading history.
- At startup, the Ecowitt identity migration copies device settings, moves SQLite
  history and rain checkpoints, updates saved automation and graph references,
  then removes the previous settings entries. Existing switch channels keep their
  channel IDs. Conflicting destination IDs stop the migration before writing.
- The parser supports the main weather array, indoor gateway readings, both
  rain families, and additional temperature/humidity, soil, leaf, PM2.5, leak,
  lightning, LDS, CO2/air-quality, and EC channels.
- The configured rain priority selects one authoritative rain family. Day-total
  deltas become interval `Rain`; cumulative counters are never written as the
  interval metric.
- Normalized values enter `saiDataLogger.log_readings`, preserving dashboard,
  graph, statistics, forecast, farmOS, automation, and Home Assistant paths.

Weather forecast:

- `sensorius/saiWeatherAlerts.py` runs as the supervised **NWS Weather Alerts**
  task, independently of connected browsers. Only the `us` forecast provider
  enables it. NWS validates the Astral point before the hub polls active
  weather warnings, watches, Frost Advisories, and Heat Advisories every
  60 seconds. The `weather_alert_state` SQLite
  table stores CAP/VTEC event identities, per-automation/actor receipts, and
  pending dashboard Alert messages with separate durable dismissal state.
  Automation monitors read the in-memory snapshot; they never fetch NWS.
- `/api/weather-alerts` serves the shared snapshot without upstream requests.
  Dashboard and Caelus poll it every 15 seconds, filter expired events, and
  update warning presentation without reloading the page. Pending weather Alerts
  are replayed by this endpoint; `POST /api/weather-alerts/{alert_id}/dismiss`
  records dismissal for all dashboards, independently of the trigger receipt.

- `sensorius/saiWeatherForecast.py` resolves the dashboard forecast location from Astral
  settings or Astral auto-detection.
- The selected `[WeatherForecast].PROVIDER` controls the forecast source:
  MET Norway Location Forecast, Open-Meteo, US National Weather Service, or
  no forecast.
- Missing precipitation probabilities are filled by timestamp without changing
  the selected forecast source. NWS hourly gaps use the NWS grid-data product;
  MET Norway uses the same period and missing-probability estimates as standalone
  Caelus (5%, 55%, or 85% based on precipitation amount), without mixing providers.
- Forecast payloads are cached in SQLite in `weather_forecast` and reused for
  up to five minutes. Open dashboards poll that shared cache every five minutes,
  so the forecast card and its current-condition background update without a
  page reload. If the selected provider fails, the dashboard can continue to
  show the latest cached forecast for that provider marked as stale.
- `/weather-forecast` is a Sensorius-owned full-screen application. It reuses
  the same forecast cache and Astral location as the dashboard rather than
  starting a separate Caelus process.
- The selected `[WeatherForecast].CURRENT_SENSOR_ID` is resolved through
  `saiDataLogger`; `SensorSettingsManager` supplies the selected sensor's
  ordered Display Metrics and the shared gauge configuration supplies units.
  This keeps Current Readings compatible with Nodus, WeeWX, and future weather
  station sensor types without a weather-specific metric requirement.

Switches:

- `SwitchController` handles local GPIO relays.
- `RemoteSwitchController` uses the same public interface while resolving
  state and commands through `sensorius.saiMQTTIngest`.
- Switch state changes must be written through `sensorius.saiDataLogger.log_switch_event`.
- `switch_ids` stores switch identity metadata and `sw_events` stores state
  transitions.

Automations:

- Advanced automation rules are stored in
  `automation_settings/automations.toml`.
- Each switch controller monitor evaluates enabled rules every few seconds.
- Evaluation prefers live sensor data, then cached values, then DB-backed
  fallback behavior where implemented.
- Manual UI toggles are blocked while an enabled Advanced automation owns the
  target switch key.

Home Assistant:

- `sensorius.saiHomeAssistantMqtt.rPiHomeAssistantBridge` publishes retained discovery
  from known sensor metrics and switch identities.
- New readings and switch events trigger retained state and availability
  publishes.
- Commands on `<base>/switch/<switch_id>/<channel_id>/set` are routed back to
  the shared switch controller path.

farmOS:

- `sensorius.saiFarmOSBridge` listens for newly written sensor readings.
- Readings are queued in memory, bounded by `FarmOS.QUEUE_MAX`, and flushed to
  farmOS JSON:API with `httpx`.
- Failed writes are retried by pushing the item back onto the queue.

Time sync:

- `sensorius.saiTimeSync.TimeSyncService` derives current `Time.TZ_OFFSET` and
  `Time.TZ_NAME` from `Time.TZ` or `Astral.TIMEZONE` using Python `zoneinfo`.
- When local hub time values change, the service persists them and sends
  paced `Time.*` config updates to known Nodus MQTT targets.

## Runtime State And Paths

The source checkout is not always the writable runtime root. Bare settings roots
are resolved by `sensorius.saiRuntimePaths.resolve_runtime_base_dir(...)`.

- Outside pytest, bare `sensor_settings`, `switch_settings`, and
  `system_settings` resolve under `/Users/<user>/Sensorius/` on macOS and
  `/home/<user>/Sensorius/` on Linux.
- In pytest, relative settings roots remain inside the test working directory
  to preserve test isolation.
- Absolute paths are used as-is.

Canonical runtime files:

- `/Users/<user>/Sensorius/system_settings/<device_id>/settings.toml`
- `/Users/<user>/Sensorius/sensor_settings/<sensor_id>/sensor.toml`
- `/Users/<user>/Sensorius/switch_settings/<switch_id>/switch.toml`
- `/Users/<user>/Sensorius/automation_settings/automations.toml`
- `sensorius_data.db` in the process working directory unless an explicit DB
  path is passed to `sensorius.saiDataLogger`.

Factory templates remain in the repository and deployed runtime tree under:

- `system_settings/factory/`
- `system_settings/factory_nodus/`
- `sensor_settings/factory/`
- `sensor_settings/factory_nodus/`
- `switch_settings/factory/`
- `switch_settings/factory_nodus/`

## Identity And Compatibility Rules

- Remote Nodus retained `meta` is the authoritative steady-state discovery
  input.
- AP/bootstrap HTTP endpoints are limited to onboarding and diagnostics.
- Ongoing Nodus health should come from MQTT heartbeat and availability topics,
  not periodic `/hayd` or `/itaot` polling.
- UI, automation, and DB switch keys use the form
  `<switch_id>::<channel_id>` when a channel ID exists.
- MQTT topic shapes, Home Assistant entity IDs, retained discovery payloads,
  and stored DB keys are compatibility-sensitive.

## Extension Boundaries

Use these ownership boundaries when extending the system:

- Add sensor hardware behavior in `sensorius/sensor_modules/` and wire detection through
  `sensorius/saiSensorFactory.py`.
- Add switch hardware behavior in `sensorius/saiSwitchFactory.py` while preserving the
  `SwitchController` public interface.
- Put substantial route behavior in supporting modules and keep
  `sensorius/saiWebRoutes.py` handlers thin where practical.
- Add settings through the appropriate manager and factory template, with
  idempotent migration or defaulting for existing installations.
- Route all sensor readings and switch events through `sensorius.saiDataLogger`.
- Treat MQTT discovery, Home Assistant discovery, switch identity, and DB
  migrations as high-risk compatibility surfaces.

## Recovery And Persistence Boundaries

Sensor and switch settings managers serialize complete saves and their single-key
read/modify/write methods across instances using their existing process locks.
Full-document saves still express replacement intent (switches) or merge intent
(sensors); callers changing individual fields should use the mutation methods
rather than later saving an independently held stale document.

Reading batches validate SQLite-bindable values before insertion. Reading,
sensor-event, and switch-event transactions roll back on failure before releasing
the writer lock. Failed batches do not publish successful cache/listener updates.
Retention runs as bounded supervised maintenance outside the ingestion path.
Task crash backoff resets after sustained execution, not at every heartbeat.

## Dashboard rendering and assets

The dashboard renderer emits HTML and inert configuration. It does not assemble
the dashboard or graph application JavaScript from Python string fragments.

### Loading and ownership

- `sensorius/saiHtml.py` renders metric cards, controls, graph workspace markup,
  and two `application/json` elements: `dashboard-config` and `graph-config`.
- `ui_static/js/dashboard_runtime.js` exports `initializeDashboard`. The small
  module bootstrap supplies parsed configuration and the versioned pressure/rain
  helpers. Its state remains private to the page; existing `window` callbacks
  remain available to controls, settings dialogs, and other assets.
- `ui_static/js/graph_workspace.js` remains a classic script at the original
  graph initialization position. It reads `graph-config` and preserves the
  existing Graphum callbacks and chart lifecycle.
- `dashboard_cards.css`, `dashboard_notifications.css`, and
  `graph_workspace.css` replace the corresponding inline style blocks at their
  original cascade positions. Existing `app.css` and other styles remain in place.
- All extracted asset URLs include the application version. Changing the version
  causes browsers to request the new assets along with the new configuration.

The configuration retains the same gauge definitions, current readings,
statistics, metric/display selections, canvas dimensions, astronomy/calendar
payloads, weather settings, platform flag, row order, timezone, and switch map.
Shared `json_safe` normalization represents non-finite numbers as missing values.
HTML delimiters are escaped before JSON is placed inside script elements, so a
sensor label or other value containing `</script>` cannot terminate the element.

### Behavior preserved during extraction

The dashboard module still registers its load handler before the browser's load
event. Initial gauge setup, lazy overflow metrics, graph creation/destruction,
15-second live refresh, 12-second dashboard request timeout, recovery notices,
minute graph/status refresh, and WebSocket updates retain their existing order.
The graph workspace retains its classic-script scope and native browser callbacks.
No chart libraries, runtime package versions, metric identifiers, or wire APIs are
changed by this extraction.

Dashboard line plots reapply the Chart.js pixel ratio before drawing the plot
and its background bands. This restores full-size rendering on the next draw
if the canvas loses its drawing transform while keeping its high-DPI dimensions.
Gauge.js dials repaint on canvas context restoration even when the reading is
stationary.

### Comments and fragment boundaries

Do not add JavaScript comments to generated output or these application assets.
This includes line comments, block comments, and HTML-style JavaScript comments.
Explain renderer logic with Python comments outside emitted strings; explain
browser behavior in documentation. URLs and regular expressions containing slash
characters are data/syntax, not comments.

Remaining Python-rendered fragments are joined with no separator. A Python source
newline does not create a JavaScript newline. Fragments can split string literals;
blindly inserting newlines between fragments is unsafe. The extraction preserved
JavaScript token structure and verified the formatting against its parsed AST.

### Verification

Run `npm run validate:pr` from the checkout. The asset tests parse executable
inline scripts and extracted JavaScript with Acorn and reject comments. They use
pinned, test-only npm copies of the existing Gauge.js/Chart.js libraries to verify
painted metric canvases, live refresh, and full-screen Graphum on desktop and phone
widths without depending on CDN access. The annotation plugin's test dependency
peer override matches the Chart/plugin combination already loaded in production;
it does not change the production versions. Other browser tests retain their
lightweight chart stubs.

Python tests cover configuration escaping, non-finite values, markup, and asset
contracts. `testApparatus/webui_contract_helpers.py` reads referenced local assets
for static assertions only; it is not used by the application or browser fixture.
Device/broker behavior still requires deployment verification.

## Weather device acquisition

Ecowitt gateways and AcuRite, Davis Vue and Oregon Scientific USB consoles implement a normalized asynchronous
weather observation boundary. Persistence and dashboard metrics remain shared,
while station identities, transport and rain policies remain independent. See
[Weather adapters](weather_adapters.md) for the Caelus review, contract and steps
for adding a station family. WeeWX ingest remains an independent archive/MQTT
source; WeeWX can communicate with aggregating consoles/gateways or use direct
sensor extensions.
