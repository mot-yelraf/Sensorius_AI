# Operations

This guide covers day-to-day operation, health checks, backup, restart, and
troubleshooting for a deployed Sensorius system.

## Start And Stop

Manual start from the installed runtime directory:

```bash
cd /home/<user>/Sensorius
.venv/bin/python Sensorius.py
```

Sensorius permits one process per configured HTTP port. Starting it manually
while the system service or another manual instance is running exits
immediately with an `already running` message, before opening SQLite, MQTT,
sensor buses, or the HTTP listener. Stop the existing service before launching
an interactive debug instance.

On macOS, use `/Users/<user>/Sensorius`. On Windows, use the setup script's
deployed runtime path, normally `C:\Users\<user>\Sensorius`.

Default web UI:

```text
http://127.0.0.1:8000
```

## Trusted-LAN Operation

Sensorius assumes that clients able to reach its web UI are trusted. It does
not provide a complete login/session boundary around all settings, onboarding,
calibration, switch, and maintenance actions. `SAI_WEB_API_KEY` applies only to
selected protected routes.

Keep HTTP and MQTT behind host/network firewalls, do not configure public port
forwarding, and use a VPN for remote operation. If LAN clients do not need the
UI, set `SENSORIUS_HTTP_HOST=127.0.0.1` and restart Sensorius. Review firewall
and broker access after network, router, or service changes.

Health check:

```text
GET http://127.0.0.1:8000/healthz
```

For systemd service installs:

```bash
sudo systemctl status sensorius.service
sudo systemctl restart sensorius.service
```

For user systemd installs:

```bash
systemctl --user status sensorius.service
systemctl --user restart sensorius.service
```

On macOS setup-script installs, Sensorius and Mosquitto may be configured as
user LaunchAgents. Use the service path created by the setup script or the
Advanced Settings autostart panel to inspect or change autostart behavior.

## Runtime Health

Check these in order:

1. Web server responds at `/healthz`.
2. Dashboard loads at `/`.
3. MQTT broker is reachable from the Sensorius host.
4. Nodus devices publish retained `nodus/<device_id>/meta`.
5. `nodus/<device_id>/status/heartbeat` updates within the expected interval.
6. Sensor readings appear in the dashboard and graph API.
7. Switch state changes write to `sw_events` and update the dashboard.
8. Home Assistant or farmOS status endpoints are healthy when those integrations
   are enabled.

Useful web routes:

- `/healthz`: minimal service readiness.
- `/network-status`: network status payload.
- `/debug`: diagnostic HTML page.
- `/debug/switch-controllers`: switch controller snapshot.
- `/debug/automation-state`: Advanced automation state.
- `/debug/mqtt-retained-commands`: redacted scan for retained non-empty Nodus
  `/set` command payloads.
- `/farmos/status`: farmOS bridge state.
- `/weewx/status`: WeeWX ingest state.
- `/ecowitt/status`: Ecowitt configuration, reachability, last accepted
  reading, safe last error, and discovered sensor inventory.
- `/advanced/status`: Advanced Settings status.
  Its `runtime_health` block reports supervised-task issues, while
  `mqtt_ingest_health` reports callback counts, latency, and contention. Slow
  callback warnings identify only the MQTT topic and never include payloads.

Dashboard queries use indexed latest-packet and recent-trend lookups so older
history does not need to be scanned for each sensor refresh. Historical sensor
ID spelling and case-sensitive trend grouping are preserved. The two-second
dashboard JSON cache is checked before database work; its lifetime, inventory
cache lifetimes, and statistics cache lifetimes start after computation finishes.
These optimizations use existing SQLite indexes and require no schema migration.

Dashboard values normally refresh every 15 seconds. A failed response or a
request exceeding 12 seconds (including the JSON body) shows **Live updates
delayed** above the dashboard. Existing values remain visible while automatic
retries continue; the notice clears after a successful update. Expanding
metrics or changing their display uses the latest received values.

Both native desktop launch paths use the saved Sensorius Dashboard Theme's
panel palette color for the initial canvas: Fruit uses pale peach, Root pale
earth, Leaf Crop pale green, Flower lavender, and Leaf pale blue. Custom themes
use the selected image's panel palette color. This matches the dashboard cards
and settings rather than the darker fallback behind the background photograph. The existing `/healthz`
readiness response supplies this color in `X-Sensorius-Background`, keeping its
`ok` body and avoiding an extra startup request. Older servers or invalid color
headers fall back to the default Leaf pale blue. The dashboard loads its stylesheets before chart
libraries and downloads those libraries with ordered deferred execution. The
styled viewport can paint while chart downloads are pending; gauges and charts
initialize after their dependencies arrive. Slow CDN access can still delay
chart readiness. Server health checks and the existing prewarm grace remain in
place. The host browser gate verifies first paint with chart downloads held
pending, then releases the real libraries and checks gauge initialization.

For comparable Web UI profiles, close other dashboard tabs on the tested hub
and run `testApparatus/profile_webui.py` with the same sample count and timeout
for each host. The profiler uses headless Chromium, reports progress, and
checks completion and success of the dashboard's live-update cycle. Its
navigation timeout includes waiting for server headers; failed navigation is
recorded and the corresponding modal scenarios are skipped. Review both load
and refresh errors alongside timing summaries. The profiler timeout does not
change the dashboard's own 12-second request deadline.

The `dashboard_scroll` scenario performs three timed, scripted down/up sweeps:
normal chart events, temporarily disabled chart hover events, and a normal repeat.
It records animation-frame gaps, scroll travel, chart/point counts, hover-hook
calls, visibility/focus, viewport size, and long tasks when supported. It waits
for initial micrograph requests to settle and rejects hidden-page samples.
`--scroll-pointer-move` adds synthetic mouse movement over charts under a fixed
screen position, allowing the hover-disabled control to exercise hover work.
It restores page-only chart
events and the original scroll position; it does not save settings. Use
`--scenarios dashboard_scroll --samples 3 --output-json /tmp/scroll-profile.json`.
`--renderer pywebview` opens and closes a temporary native window, so macOS uses
the Cocoa/WebKit backend. Linux uses GTK and the application's conservative GUI
environment defaults, preserving explicit operator overrides. On macOS,
launching the native profiler requires an app-bundled Python interpreter;
unbundled Python is rejected before opening a GUI to avoid application-association
prompts. Chromium remains the default.
For comparisons, match the native report's viewport and pixel scale using
`--viewport-width`, `--viewport-height`, and `--device-scale-factor` in Chromium.
Native engines without long-task or CDP counters report those values as unavailable.
These are scripted main-thread scrolling measurements, not wheel/momentum input
or compositor FPS tests. Profiling a remotely hosted page measures the browser
computer's renderer and the server's serving latency; it does not measure the
server's local display/GPU or its native Qt/GTK webview backend.

### Record actual native scrolling on the Pi

For the real wheel and scrollbar path, enable the opt-in recorder in the normal
GTK app window. It observes actual input and does not scroll the page or create
a second window. Keep pywebview at the existing 5.4 pin for the baseline test.
On a Raspberry Pi with a local GTK display, add or update these keys in
`/home/<user>/Sensorius/.env`, preserving the rest of that file:

```dotenv
SENSORIUS_GUI_SCROLL_PROFILE=1
SENSORIUS_GUI_SCROLL_PROFILE_SECONDS=600
SENSORIUS_GUI_SCROLL_PROFILE_PATH=/tmp/sensorius-native-scroll.jsonl
```

After deploying the diagnostic code, use the installation's normal restart
procedure. Do not launch another hub or another native window for this test.
The JSONL file is appended from the actual GUI process, so an attached desktop
and a desktop that owns its hub both use the same recorder. The native process
must restart to read the new environment values.

Wait for charts to finish loading, then record about 10 seconds idle, 20 seconds
of wheel scrolling with the pointer over the page background, 20 seconds over
metric graphs, and 20 seconds dragging the native vertical scrollbar. Leave a
few idle seconds between phases and note their wall-clock times. Scroll the
dashboard rather than the forecast synopsis's internal text area. The recorder
stops automatically after ten minutes, allowing the three Pis to be tested in
turn; remove the enable key or set it to `0`
before the next normal restart to disable future recordings.

The file records the actual pywebview and WebKitGTK versions, rendering flags,
wheel/scroll events, hover-coordinate-hook calls and time, JavaScript frame gaps,
GTK main-loop heartbeat gaps, and GTK after-paint gaps. Presentation intervals
are included only when GDK supplies completed presentation timestamps; missing
timestamps are not treated as compositor FPS. Samples include page visibility,
focus, pending graph loads, and JavaScript snapshot age. A stale JavaScript
sample alongside a responsive GTK heartbeat separates a WebProcess stall from
a stalled GTK loop. Hover-hook time excludes Chart.js's later tooltip drawing.
Input listeners are passive; rendering flags, settings and chart interaction
options remain as configured. Diagnostic instrumentation has some overhead and
is disabled by default.

The native GTK dashboard on Raspberry Pi automatically omits box shadows on
metric and switch tiles, including their decorative contents. This applies to
both Bookworm and Trixie and leaves backgrounds, rounded corners, graphs and
ordinary browser styling intact. The dashboard checks both the Pi host identity
and pywebview's GTK bridge; no rendering flags or dependency upgrades are needed.
Repeated automated tests on the Bookworm Pi 5 identified these shadows as a
major scroll repaint cost. Operator verification confirmed the scroll
sluggishness was resolved on Pi 5 with Bookworm, Pi 5 with Trixie, and Pi 4 with
Trixie. Refresh an existing native window
to load updated dashboard assets; a backend restart is needed to serve a new
application version.

Sensor Settings opens with its editable fields first. The dashboard requests
`/edit-sensor?embed=1&defer_details=1`; Sensor Info statistics and System
Calibration reference choices are fetched only when their panes are opened.
Direct `/edit-sensor` requests retain the eager response unless `defer_details=1`
is supplied. Historical counters still use the existing statistics query path,
so an Info pane on a large database may take longer than the settings form.

An unchanged General Settings Display save keeps the dashboard open. Changes to
units, metric set, display style, gauge size, or row ordering reload the dashboard;
built-in background themes apply immediately. Switch finish changes update the
existing location cards without reloading. Profile initial startup separately
from these save-triggered reloads when comparing releases.

For Ecowitt troubleshooting, confirm the Sensorius host can reach the saved GW
URL over plain HTTP, the gateway remains on the same LAN address, and **Find
Sensors** succeeds in **General Settings > Add Device > Ecowitt Gateway**. A
successful HTTP response proves gateway reachability; a listed sensor may still
be temporarily absent from live data. Disable stops polling but intentionally
retains the `ecowitt-<gateway_mac>` settings and SQLite history.

Polling automatically retries connection and storage failures. After three
consecutive connection failures for an individual read endpoint (including its
query parameters), Sensorius also tries a fresh Python worker, with an
eight-second deadline and a 512 KiB response limit. Each poll still attempts the
direct connection and returns to it when it succeeds. HTTP error responses and
invalid payloads use normal poll retries. The worker never sends smart-plug
commands; a physical outage or denied LAN permission still requires correction.
Frozen executables without a Python runtime cannot use this fallback.

`/ecowitt/status` exposes `recovery_active`, the underlying `connection_error`,
and `rain_config_error`. A recovered gateway can report online while using the
worker. Rain metadata refresh failures retain the last known source/reset hour
and retry on the next poll without blocking other weather values. If no rain
source is known, rain metrics are omitted until configuration can be read.
`last_gateway_success` tracks valid gateway data; `last_accepted_reading` advances
only after a successful database write. The interval-rain checkpoint also
advances only after persistence, so temporary write failures do not consume
rainfall increments.

The official `get_livedata_info` request returns the complete live JSON object;
it does not document query parameters for requesting individual sections. To
profile response latency, size, and selected sections without starting the Web
UI profiler browser, run:

```bash
python testApparatus/profile_webui.py \
  --ecowitt-url http://<gateway-ip> \
  --ecowitt-only \
  --samples 5 \
  --ecowitt-sections common_list,rain,wh25 \
  --output-json /tmp/ecowitt-profile.json
```

`--ecowitt-sections` filters only the profiler's captured output. It does not
reduce the data requested from or transmitted by the gateway. Omit it, or use
`all`, to retain every returned section.

## Add Device Wi-Fi Authorization

On macOS, Add Device uses a manual Wi-Fi transition. Enter the destination
2.4 GHz home Wi-Fi SSID and the password for that exact SSID in the Add Device
pane, join `Nodus-<serial-number>` with the
macOS Wi-Fi menu, and then click Add. Sensorius confirms the setup AP through
its `192.168.4.x` interface address and `http://192.168.4.1:8000/itaot-meta`.
It does not run authorization-sensitive `networksetup` join or preferred-network
commands. Rejoin the home network in the macOS Wi-Fi menu if automatic
reconnection does not occur after the Nodus reboots. Ethernet is optional; for
a Wi-Fi-only Mac, use the loopback UI at `http://127.0.0.1:8000` and leave
Sensorius running while the Mac and Nodus return to the home LAN.

On Raspberry Pi, Add Device temporarily moves the Sensorius host from its normal
Wi-Fi network to the selected `Nodus-<serial-number>` setup network, posts
bootstrap data to the Nodus AP, and then
rejoins the normal network. Legacy `Nodus_Setup` and `Nodus-Setup` names remain
supported. The onboarding session is created before the Wi-Fi switch so the UI
can resume polling when the normal network returns. Failed AP connection paths
also attempt to restore the previously active SSID. Run Sensorius through
`sensorius.service`; a foreground process owned by an SSH session can exit when
the Wi-Fi transition closes that session. If logs show:

```text
org.freedesktop.NetworkManager.network-control request failed: not authorized
```

or the UI reports `network_control_not_authorized`, the `sensorius.service` user
cannot control NetworkManager.

Supported Linux and Raspberry Pi setup scripts install the required
NetworkManager polkit rule automatically when they create `sensorius.service`.
Use the checks below for older installs, hand-created services, or repairs.

Check the service user:

```bash
systemctl show sensorius.service -p User
```

Check that user's NetworkManager permissions:

```bash
sudo -u <user> nmcli -t -f PERMISSION,VALUE general permissions | grep 'org.freedesktop.NetworkManager.network-control\|org.freedesktop.NetworkManager.wifi.scan\|org.freedesktop.NetworkManager.settings.modify'
```

The `network-control` value must be `yes`, and at least one
`settings.modify.*` value must be `yes`. If `wifi.scan` is listed as `auth`,
the passive scanner may report authorization errors even though Add can still
attempt onboarding. Rerun the current setup script or install a local polkit
rule at
`/etc/polkit-1/rules.d/50-sensorius-networkmanager.rules`, replacing `<user>`
with the service user:

```javascript
polkit.addRule(function(action, subject) {
  var allowed = [
    "org.freedesktop.NetworkManager.network-control",
    "org.freedesktop.NetworkManager.wifi.scan",
    "org.freedesktop.NetworkManager.settings.modify.system",
    "org.freedesktop.NetworkManager.settings.modify.own",
    "org.freedesktop.NetworkManager.enable-disable-wifi"
  ];
  if (subject.user == "<user>" && allowed.indexOf(action.id) >= 0) {
    return polkit.Result.YES;
  }
});
```

Then reload the policy service and restart Sensorius:

```bash
sudo systemctl restart polkit.service
sudo systemctl restart sensorius.service
```

## Logs

OTA request failures, invalid System Status automation conditions, and test-email
failures return safe messages in the web UI. Internal exception details stay in
the Sensorius log; consult it when these messages do not explain the cause.

The optional `/ws/live` statistics broadcaster does not query SQLite until a
client subscribes. Its 24-hour aggregation runs in a worker thread so a large
readings database cannot block dashboard HTTP requests, MQTT ingest, sensor
collection, or automation tasks.

Console logging is enabled by default. File logging is controlled by:

```env
SENSORIUS_FILE_LOG=true
SENSORIUS_LOG_FILE=logs/sensorius.log
SENSORIUS_LOG_LEVEL=DEBUG
```

Debug module filtering is controlled by:

```env
SENSORIUS_DEBUG_MODULES=Sensorius,saiMQTTIngest,saiSwitch
```

Use `ALL` only for short diagnostic sessions. MQTT ingest and switch monitors
can be noisy on active systems.

## Backups

Before upgrades, broker migrations, storage work, or large settings changes,
back up:

```text
/home/<user>/Sensorius/system_settings/
/home/<user>/Sensorius/sensor_settings/
/home/<user>/Sensorius/switch_settings/
/home/<user>/Sensorius/sensorius_data.db
```

On macOS, use `/Users/<user>/Sensorius/...`. On Windows, use
`C:\Users\<user>\Sensorius\...`. If the database is in a different working
directory, back up that `sensorius_data.db` file instead. SQLite WAL files may
also exist during active runtime; stop the service before copying the database
for the cleanest backup.

### Automatic history archives

Enable **Auto-archive** in **General Settings → Advanced → Database**. With
the active database at `/home/<user>/Sensorius/sensorius_data.db`, Sensorius
stages daily files under `/home/<user>/Sensorius/database_archives/daily/`
and stores weekly files under
`/home/<user>/Sensorius/database_archives/weekly/`. The same folders are
created beside the database on macOS and Windows.

Daily files use `sensorius-YYYY-MM-DD.sqlite3`. Weekly files use
`sensorius-YYYY-Www.sqlite3` with the ISO week-year. For example, the
week spanning December 28, 2026 through January 3, 2027 is
`sensorius-2026-W53.sqlite3`, published when January 4 starts in the
pinned archive timezone. Startup catches up from available history.
A late record can revise a completed week. Sensorius removes staging
files only after verifying their weekly copy. If local archiving fails,
affected rows stay active beyond the configured retention window.

**Weekly Archive Destination** defaults to **Local only**. To copy completed
weekly files to cloud storage, select **Synced folder**. Open the dashboard at
`http://127.0.0.1:8000` on the Sensorius host, adjusting the port if needed,
and use **Choose Folder** when the host's native dialog is available. On a
remote dashboard or headless host, enter the folder's absolute path as seen by
the Sensorius host. Use an existing folder writable by
the Sensorius service account and managed by its cloud storage app. Select
**Save** to start copying completed weekly archives. Sensorius verifies each
copy and retries failures. The cloud storage app handles uploading the files.

To copy weekly files to a server or NAS, select **SFTP**, install the OpenSSH `sftp` client,
configure an SSH key or agent for the account running Sensorius, and verify
the remote host key in that account's `known_hosts`. Enter a destination such
as `sftp://backup@nas.example.com/sensorius` and select **Test SFTP**.
Use an existing directory dedicated to that hub. The server must allow
uploads, reads, renames, and test probe cleanup. **Save** applies the
configuration. The background worker retries transfers and verifies the
content before publishing each remote file.

### Recover archived history

On a replacement host, restore the hub's TOML settings first so the
`[DatabaseArchive]` hub identity and timezone match the files. Retrieve the
weekly files from the original host, the synced folder, or SFTP into a staging directory. Stop Sensorius before importing
so archive maintenance cannot publish a file for the same week during recovery:

```bash
python3 -m sensorius.saiDatabaseRecovery --database /home/<user>/Sensorius/sensorius_data.db import-week /home/<user>/staging/sensorius-2026-W53.sqlite3
```

The command checks the archive and makes it available to Graphum beside the
active database. If the local copy for that week is damaged, move it out of the
weekly directory before importing the verified copy. Import all available weekly
files **before** restoring the active snapshot so future live records use IDs
beyond the restored archives.
The most recent offsite week may lag the hub if a transfer is pending. Weekly
files contain historical readings and events. A full SQLite snapshot captures
the rest of the database, including calendar records and database-backed
checkpoints. Back up the TOML settings separately.

### Create and restore a full snapshot

Run these commands from the Sensorius installation using its Python environment
and the same runtime settings directory as the service. Use the actual absolute
path to the active database.

```bash
python3 -m sensorius.saiDatabaseRecovery --database /home/<user>/Sensorius/sensorius_data.db snapshot /home/<user>/backups/sensorius-full.sqlite3
```

The snapshot command can run while Sensorius is collecting data. **Renew Database**
also creates a verified full snapshot before resetting the database. Its confirmation
page reports the saved file. You can restore an earlier full SQLite snapshot
created by the previous **Archive Database** action.

Stop Sensorius before replacing the active database:

```bash
python3 -m sensorius.saiDatabaseRecovery --database /home/<user>/Sensorius/sensorius_data.db restore /home/<user>/backups/sensorius-full.sqlite3
```

The restore command validates and migrates a staging copy and preserves any
previous database under `/home/<user>/Sensorius/database_recovery/`. Start
Sensorius again and confirm Graphum can read old history and new observations
appear. If recovery reports a damaged SQLite file family in the rollback folder,
preserve the main file and its sidecars together for inspection.

## Restart Requirements

Restart Sensorius after changes to:

- HTTP host or port.
- MQTT broker host, port, TLS, or auth that affects startup wiring.
- Home Assistant enablement or HA broker/discovery topic settings.
- Service/autostart scope.
- Local GPIO relay hardware settings.
- Python dependencies or deployed source files.
- Environment variables in `.env`.

A restart is usually not required for:

- Sensor display names and locations.
- Switch labels and locations after the web route completes.
- Advanced automation edits.
- farmOS enablement; the bridge is always registered and reads its enabled flag
  while running.
- WeeWX MQTT setting changes; Sensorius applies them live when MQTT ingest is
  running, otherwise they apply when MQTT ingest starts.
- Calibration values after the UI applies the update and reloads the runtime
  sensor where supported.

## MQTT Operations

Steady-state Nodus operation should be MQTT-first:

- Do not use periodic `/hayd` or `/itaot` polling for onboarded devices.
- Use retained compact `nodus/<device_id>/meta` for device and sensor
  discovery.
- Use retained `nodus/<device_id>/meta/switch` for switch channel topic maps
  when switch channels are present.
- Use `nodus/<device_id>/meta/patch` for accepted runtime changes.
- Use heartbeat and availability topics for liveness.
- Use non-retained `/set` commands unless a cleanup flow explicitly owns the
  retained command cleanup.
- Timezone/DST changes are handled by the Time Sync Manager. It updates the
  hub's `[Time]` settings from `Time.TZ` and sends `Time.*` updates to known
  Nodus hosts over MQTT.

When a Nodus device does not appear:

1. Confirm the broker configured in `[SensorNetwork]` is reachable.
2. Confirm the device is on the same network path as the broker.
3. Confirm retained `nodus/<device_id>/meta` exists.
4. For switch-capable devices, confirm retained `nodus/<device_id>/meta/switch`
   exists.
5. Check `/debug/mqtt-retained-commands` for stale retained `/set` commands
   that could replay after reconnect.
6. Confirm heartbeat updates are recent.
7. Use the web UI retry-discovery action if metadata arrived before Sensorius
   subscribed.

## Nodus OTA Operations

Nodus OTA uses MQTT only to prepare the device and report results. Package
bytes move over the temporary OTA HTTP service after the device reboots into
OTA mode.

Operational rules:

- Verified package targets are `pico2w` and `xesp32s3`.
- cPyNodus III packages use signed `nodus-ota/v2`. Sensorius verifies the
  detached RSA/SHA-256 signature with a key from
  `SENSORIUS_OTA_TRUST_DIR` before a job can start.
- Existing cPyNodus II packages remain unsigned `nodus-ota/v1` and continue to
  use their unchanged prepare and HTTP protocol.
- Signed cPyNodus III packages require an exact known installed version.
  Sensorius does not apply its legacy force-version option to v2 jobs.
- Store trusted public-key documents as `<key_id>.json` in the trust
  directory. Never place an OTA private signing key in Sensorius.
- Keep package `target.platform` aligned with retained Nodus `mcu` metadata.
  Sensorius rejects known target mismatches before transfer.
- Update only when device power, Wi-Fi, and broker connectivity are stable.
- Use low concurrency for constrained networks or mixed device groups.
- Nodus may take up to 150 seconds to reboot and expose OTA HTTP mode. During
  that interval the UI reports `Nodus OTA mode booting...`; routine HTTP probe
  failures are intentionally hidden. If the interval expires, Sensorius asks
  the device to abort OTA and return to normal operation when reachable.
- Each file has three total transfer attempts. A device update is stopped and
  aborted after the third file failure or after the 30-minute device limit.
- A job is complete only after a fresh, package-matched completion result or
  fresh metadata confirms the exact target firmware version.
- For Pico 2 W, avoid large single-file compiled `.mpy` updates. Command-line
  OTA testing showed a Nodus-side memory allocation failure when transferring
  `app.mpy` larger than about 50 KB. Split the change into smaller files or use
  a smaller/uncompiled app file until the firmware OTA apply path supports
  larger compiled modules.

## Switch Operations

Manual toggles, HA commands, MQTT commands, and automations should all travel
through the shared switch controller path.

Operational rules:

- Use stable channel labels once automations or HA entities depend on them.
- Keep `SWITCH_N_CHANNEL_ID` stable for a physical channel.
- Do not write switch events directly to `readings`; use `sw_events` through
  `sensorius.saiDataLogger.log_switch_event`.
- Manual UI toggles are blocked when an enabled Advanced automation owns the
  same switch key.
- For timer rules that should return to a normal state, disable the automation,
  set the normal switch states manually, then save action rows as the active
  timer-window states with `To previous state` restore behavior.
- Test critical automations with harmless loads before connecting equipment.

## Home Assistant Operations

Expected flow:

1. Configure the MQTT broker in `[SensorNetwork]`.
2. Enable `[HomeAssistant]` and set HA broker settings.
3. Start or restart Sensorius.
4. Let MQTT ingest connect.
5. Let the HA bridge publish retained discovery.
6. Let HA observe state and send switch commands through MQTT.

If entities do not appear, verify:

- `HomeAssistant.ENABLED = true`.
- `DISCOVERY_PREFIX` matches the HA MQTT integration, usually `homeassistant`.
- Discovery retain is enabled.
- HA broker credentials are correct.
- Sensorius has readings or switch identity rows to advertise.

## farmOS Operations

Use the FarmOS settings panel to configure URL, TLS verification, and auth.
Run the built-in test before enabling continuous export.

Operational rules:

- farmOS export only sends newly written readings while enabled.
- The queue is in memory and bounded by `FarmOS.QUEUE_MAX`.
- Repeated failures should be diagnosed through `/farmos/status`.
- A full service restart clears the in-memory queue.

## Database Operations

**General Settings > Advanced > Database** shows human-readable database size
and free disk space on all platforms, including Raspberry Pi. On wide screens,
the storage figures come first, followed by the retention field and **Renew Database**.
Database size includes the main database and any active SQLite
WAL, shared-memory, and journal files; archives are excluded. Free space is
measured on the filesystem containing the active database. Values refresh when
opening Advanced or Database and every 30 seconds while Database is visible.
Failed measurements display **Unavailable** rather than zero.

The database uses SQLite WAL mode and additive migrations. `sensorius.saiDataLogger`
creates core telemetry tables and indexes at startup; `sensorius.saiWeatherForecast`
creates the forecast cache table on first forecast use.

The full-screen weather display is served by the main Sensorius process at
`/weather-forecast`. Its namespaced read-only endpoints are
`/api/weather-forecast-app/forecast`,
`/api/weather-forecast-app/astronomy`, and
`/api/weather-forecast-app/current-readings`. It requires no additional
service, port, database, or restart after changing its provider, theme, or
selected sensor.

Key tables:

- `readings`: sensor metric samples.
- `sensor_events`: sensor liveness and related event rows.
- `switch_ids`: switch/channel identity records.
- `sw_events`: switch state transitions.
- `biodynamic_notes`: calendar note text.
- `biodynamic_daily_summaries`: generated daily summaries.
- `biodynamic_plantings`: planting plans used by the integrated calendar.
- `biodynamic_calendar_cache`: versioned month and daily-guidance payloads.
- `weather_forecast`: cached dashboard forecast payloads, created by the
  weather forecast helper when forecasts are used. The forecast cache is warmed
  in the background during web-app startup so the first Caelus view normally
  avoids waiting for the remote provider.

Biodynamic month and daily-guidance payloads used by the full-screen calendar,
daily summaries, and transition automations are cached in the
`biodynamic_calendar_cache` SQLite table. The cache is disposable and rebuilds
when missing or when location/calculation versions change. Sensorius does not
launch, probe, or depend on a separately installed Biodynamic Calendar app.

After startup settles, the integrated calendar warms the current month,
current-day Astral/guidance data, nearby months, and future planning months in
a single paced background worker. Primary monitoring and control startup does
not wait for this work. Operators can tune it with:

- `SENSORIUS_BIODYNAMIC_PREWARM_ENABLED`
- `SENSORIUS_BIODYNAMIC_PREWARM_DELAY_SEC`
- `SENSORIUS_BIODYNAMIC_PREWARM_PAUSE_SEC`
- `SENSORIUS_BIODYNAMIC_PREWARM_PAST_MONTHS`
- `SENSORIUS_BIODYNAMIC_PREWARM_FUTURE_MONTHS`
- `SENSORIUS_BIODYNAMIC_SUMMARY_PREWARM_DAYS` (default `45`, bounded to `62`)

Month navigation does not generate a daily summary merely because a future
month is displayed. Detailed guidance is generated when a day is selected and
then reused from SQLite. Guidance revisions refresh old summaries as they are
requested or warmed. Print staging requests guidance for the displayed month
in one call using the cached calendar intervals and current planting records.
If the request fails, the report uses any guidance already loaded in the
browser and the available calendar-day details.

### Raspberry Pi Report Printer

Inspect the local CUPS state with:

```bash
lpstat -t
lpstat -e
driverless --std-ipp-uris
```

A healthy Sensorius Pi has one enabled default printer whose device URI begins
with `ipp://` or `ipps://`. A disabled `implicitclass://` destination with
`No destination host name supplied by cups-browsed` is a broken discovery
proxy, not a BD Calendar report failure.

Use the deployed helper for normal repair rather than editing
`/etc/cups/printers.conf`:

```bash
sudo /home/<user>/Sensorius/scripts/setup_rpi_printer.sh --user <user>
```

The helper queries printer capabilities before changing CUPS, creates a
permanent IPP Everywhere queue, sets the user and system defaults, and verifies
the stored device URI. It holds existing jobs on a queue before repairing it
and leaves any proxy that still owns jobs in place. Review those jobs before
canceling or releasing them:

```bash
lpstat -W not-completed -o
sudo cancel <job-id>
lp -i <job-id> -H resume
```

When multiple reachable printers or unrelated proxy queues exist, the helper
does not disable `cups-browsed` automatically. Use `--uri` to identify the
intended physical printer, and use `--keep-cups-browsed` when its other remote
queues are required.

Retention is controlled by:

```env
SENSORIUS_DB_RETENTION_DAYS=90
```

Set to `0` to disable pruning.
Pruning applies to `readings`, `sw_events`, and `sensor_events`.
The web UI retention selector accepts 30 to 365 days. Retention runs in its
own supervised worker with batches of up to 500 rows per table. It yields
between batches and never truncates the WAL from the ingestion path.

### Automatic Database Recovery

Sensorius attempts best-effort SQLite recovery from its existing database
initialization, connection, and ingestion recovery paths. Corruption observed
while listing historical sensor IDs is reported without attempting recovery
from that query. The dashboard displays one dismissible warning for serious
database faults detected during the current run. See
[Database faults and recovery](user_guide.md#database-faults-and-recovery)
for offline checks and repair steps.

The recovery flow preserves the damaged DB family before changing live files:

```text
/home/<user>/Sensorius/database_recovery/sensorius_data-YYYYMMDD-HHMMSS/
```

On macOS, use `/Users/<user>/Sensorius/database_recovery/...`. The recovery
workspace contains copied files such as `sensorius_data.db`,
`sensorius_data.db-wal`, and `sensorius_data.db-shm`. If Sensorius replaces the
live DB, it also moves the damaged live files into the same directory with a
`.damaged` suffix.

When the `sqlite3` command-line tool is available, Sensorius first tries
SQLite's `.recover` command and validates the recovered database with
`PRAGMA integrity_check`. The temporary recovery import disables SQLite defensive
mode for that CLI connection so older `.recover` output can recreate internal
tables such as `sqlite_sequence`. Normal runtime connections keep their existing
settings. If salvage fails, Sensorius rebuilds an empty database
by default so collection and switch events can resume while the damaged files
remain available for inspection.

Recovery controls:

```env
SENSORIUS_DB_AUTO_RECOVER=1
SENSORIUS_DB_AUTO_REBUILD_ON_RECOVERY_FAIL=1
SENSORIUS_DB_RECOVERY_MIN_INTERVAL_SEC=300
SENSORIUS_DB_RECOVERY_TIMEOUT_SEC=300
SENSORIUS_SQLITE3_BIN=sqlite3
```

Set `SENSORIUS_DB_AUTO_RECOVER=0` to disable automatic recovery. Set
`SENSORIUS_DB_AUTO_REBUILD_ON_RECOVERY_FAIL=0` if you prefer Sensorius to leave
a damaged live DB in place when `.recover` cannot produce a valid replacement.

## Upgrade Checklist

1. Stop Sensorius.
2. Back up settings directories and database.
3. For existing installs, prefer `deploy_scripts/deploy_sai.sh --apply` from
   the source checkout. It preserves `sensorius_data.db*`, `system_settings/`,
   `sensor_settings/`, `switch_settings/`, `automation_settings/`,
   `theme_settings/`, and `theme_assets/` while updating only allowlisted
   application code, UI resources, runtime data, and factory templates. Once
   the replacement `sensorius/` package and root launcher are present,
   deployment also removes
   legacy root `sai*.py`, `sensor_modules/`, and transitional `src/sensorius/`
   source. Protected
   legacy bytecode may be left with a non-fatal notice; it is not imported
   after its root source modules are removed.
4. Use `install.sh` or platform setup scripts only when doing a first install,
   repair install, or intentional package/broker/service reconfiguration.
5. Review the deploy dependency report. Apply mode reconciles changed Python
   requirements in the environment used by the active process or configured
   service, including virtual environments outside the deployment directory.
   If it reports missing system-level I2C access or tooling, use `install.sh`
   or the appropriate platform setup script for repair.
   Apply mode also refreshes the per-user application launcher using that
   runtime interpreter: `/Users/<user>/Applications/Sensorius.app` on macOS,
   or `/home/<user>/.local/share/applications/ai.sensorius.Sensorius.desktop`
   on Linux. This step creates the icon without starting the application and
   still runs with `--skip-deps`. Dry-run mode only reports the planned refresh.
6. Start or restart manually managed instances. Service-managed instances are
   restarted only when the deployment inventory entry has a post-deploy
   restart command.
7. Verify `/healthz`, dashboard load, MQTT ingest, switch controls, and any
   enabled integrations.
8. Run targeted tests from the source checkout before deploying when practical.

## Troubleshooting Quick Reference

Sensor missing:

- Check power, wiring, and Pi I2C/UART only for local sensors.
- Check retained MQTT metadata and heartbeat for Nodus sensors.
- Confirm `sensor_settings/<sensor_id>/sensor.toml` exists in the runtime root.

Switch will not toggle:

- Confirm the switch is online.
- Confirm no enabled Advanced automation owns the switch key.
- Confirm the label and channel ID match the switch settings.
- For Nodus switches, verify command, state, and event topics.

Graphs have gaps:

- Confirm the sensor was online.
- Check service restart history.
- Check database retention.
- Verify the process can write to `sensorius_data.db`.

Watchdog exits:

- Review the timeout snapshot in logs.
- Identify whether one task or many tasks stopped feeding.
- Increase watchdog values only after understanding the blocked task.

## Isolated Graph Benchmark And Regression Checks

Run from the installed checkout, for example `/home/<user>/Sensorius/`:

```sh
python3 -m testApparatus.profile_graph_history --rows 250000 --cache-kib 8192 65536
```

This generates temporary synthetic history and reports query latency, sampled
point count, and peak Python allocations. It never opens the live readings
database. SQLite/native cache memory is not included in the Python allocation
measurement. Use target-device memory monitoring alongside the benchmark before
changing `SENSORIUS_DB_CACHE_KIB`; its default remains 64 MiB per connection.
Graph requests execute in FastAPI workers, use indexed epoch ranges, stream
bounded min/max samples, and continue to include legacy rows without epochs.

Run the regression and syntax checks from the same checkout:

```sh
python3 -m pytest -q
python3 -m pytest testApparatus/test_compile_python.py -q
npm run validate:pr
```

The host Playwright gate exercises actual rendered dashboard/calendar markup
and interaction using an isolated fixture. Most tests substitute runtime services
and Chart/Gauge implementations. The asset smoke tests additionally load pinned
real Chart/Gauge libraries from test-only npm dependencies, check desktop/mobile
canvas drawing and live refresh, and parse generated/extracted JavaScript to reject
comments and syntax errors. They require no CDN connection. The gate does not
validate live brokers, physical sensors, or external integrations. Python route tests separately
verify graph responses and event-loop responsiveness. The Paho lifecycle test
uses the installed library in a separate interpreter with simulated connection
failures; its internal socket pair requires local socket binding permission.

### Dashboard Sun/Moon loading

Sun/Moon and sensor-status refresh starts when the dashboard markup is ready,
without waiting for images to finish loading. This lets a warming astronomy
payload recover even while a Moon texture request is delayed, including in
the desktop webview. Caelus loads its daily position chart through
`/api/sky-positions`, which shares the dashboard's cached calculations.

### Blinka GPIO chip numbering on Bookworm

The pinned Adafruit-Blinka 8.58.1 selects only the final digit of GPIO chip
numbers, so `/dev/gpiochip15` is incorrectly opened as `/dev/gpiochip5`.
Bookworm setup and apply-mode deployment backport the upstream full-suffix
parsing fix before dependency verification (and again after any installation).
Other Blinka versions and dry-run deployments are left unchanged.
The repair retains the original as `lgpio_pin.py.sensorius-gpio-backup` beside
the installed file, for example
`/home/<user>/py311/lib/python3.11/site-packages/adafruit_blinka/microcontroller/generic_linux/lgpio_pin.py.sensorius-gpio-backup`.
It does not renumber devices, alter GPIO permissions, or change pin states.

## AcuRite USB diagnostics

`GET /acurite/status` reports configured family, enabled state, USB connectivity,
RF freshness, battery health and actionable errors without probing USB from the
request. Setup uses `POST /acurite/save` and `POST /acurite/disable` through the
existing protected-access policy. Changes apply on the next sample without a
service restart. Check mode 4, exclusive USB access and Linux group permissions
when reports are unavailable. See [AcuRite USB](acurite_usb.md). Physical hardware
and native installed application behavior still require platform verification.
