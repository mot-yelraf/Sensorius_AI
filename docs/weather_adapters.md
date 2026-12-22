# Weather device adapters

A weather device can be a gateway or console collecting an entire sensor family.
WeeWX commonly communicates with those aggregators; direct sensor access is also
possible with suitable drivers/extensions. Sensorius can ingest WeeWX's archive
or MQTT output, or acquire directly through a supported weather device adapter.
These are separate acquisition paths. WeeWX is not required for direct Ecowitt
AcuRite, Davis Vue or Oregon Scientific support.

## Review of Caelus and implementation in Sensorius

The Caelus review covered its observation contract, adapter selection, Ecowitt
HTTP normalizer, AcuRite report decoder/transports, console profiles, acquisition
freshness, fixtures, settings, and installer setup. The useful boundaries are:

- Keep vendor report parsing and device communication inside adapters.
- Describe capabilities independently from the sensors currently reporting.
- Separate connectivity, outdoor observation freshness, and battery health.
- Keep timestamps, source identity, units and rain-counter provenance explicit.
- Keep optional discovery/setup separate from acquisition; USB consoles need not
  implement LAN discovery.
- Put SQLite and derived weather calculations behind shared code.

Sensorius preserves its existing SQLite schema, sensor IDs and metric names
rather than importing Caelus's database layout or station-selection model.
Ecowitt, AcuRite, Davis Vue and Oregon Scientific run concurrently as distinct
station devices. There is one configured device per family per hub.
A console serial selects one device when several are attached; it does not enable
simultaneous acquisition from all attached consoles.

## Acquisition contract

`WeatherAdapter` is defined in `sensorius/weather_adapters/observations.py`:

- `async read() -> Observation | None` performs bounded acquisition without
  blocking the event loop. None means no new usable observation. Transport errors
  are recoverable by the existing supervisor; they must not stop the hub.
- `capabilities()` describes supported normalized fields/channels, not current
  availability. Newly supported channel metrics must retain unique stable labels.
- `status()` reports safe local diagnostics, including source connectivity,
  observation freshness and station battery health. It never probes hardware or
  performs network I/O. Unknown battery status remains `UNKNOWN`.

The hub services track reporting sessions with `StationReportingHealth` while
retaining the adapters' strict field freshness. USB service status can be
`degraded` during a bounded 60-second retry window; prolonged failures become
`offline`. Only confirmed online/offline transitions are written through
`saiDataLogger.log_sensor_event`. Reporting uptime uses a monotonic clock and
starts with the first healthy observation in this process or after recovery.
Ecowitt uses the same session/event tracking without adding USB retry grace.
Optional battery/inventory metadata does not determine Ecowitt reporting uptime.
AcuRite confirms USB access failure on the third consecutive failed sample and
rejects outdoor data after two consecutive invalid outdoor reports. A valid
access/report resets its corresponding counter. Zero RF signal and the existing
outdoor freshness limit (the greater of 120 seconds or twice the configured
retrieval interval) remain authoritative during tolerated failures.

An `Observation` has a source ID, aware observation/receipt timestamps converted
to UTC, finite numeric measurements and optional explicit rain policy/counter
provenance. Zero is valid. None, booleans, malformed and nonfinite measurements
are omitted. Device timestamps should be used when available; these adapters use
acquisition time because their live reports do not supply observation timestamps.

Metric names and storage units remain Sensorius's established contract:
`Temperature` is Celsius, `Temperature_F` Fahrenheit, `Rel-Humidity` percent,
pressure hPa, wind mph, direction degrees clockwise from north, and rain inches.
Station Pressure means uncorrected absolute pressure, retained under the existing
`Console Absolute Baro-Pressure` key for AcuRite. System altitude supplies the
separate corrected `Baro-Pressure` metric; absolute pressure is never overwritten. Adding a new metric also
requires a gauge definition and review of unit conversion, HA discovery, graphs
and automation use. Display preferences do not change stored units.

`EcowittGatewayIngest.read()` implements the async contract with the existing LAN
transport and recovery path. Its `poll_once()` retains existing daily rain and
restart behavior. `AcuRiteUsbIngest.read()` wraps the bounded PC Connect reader in
`asyncio.to_thread`; its supervisor requests USB data at the configured retrieval
interval, including failed attempts, and persists each usable acquisition. Live
interval changes are checked during watchdog-friendly waits. The internal
USB reader owns per-field freshness and RF-loss invalidation. Shared
`persist_observation()` calls `saiDataLogger.log_readings`, preserving listeners,
Home Assistant, farmOS and history. AcuRite sensor offsets are loaded from sensor TOML and applied to fresh snapshots
before persistence; derived air metrics are then recalculated. Shared outdoor humidity/VPD calculations live
in `weather_adapters/metrics.py`. Missing AcuRite capability fields are written as
unavailable snapshots so previously cached temperature/RH cannot appear fresh
when only wind or console reports continue arriving. Historical values remain.

AcuRite's rolling tip counter is distinct from daily/lifetime rain. The first
counter establishes a baseline. Only a newer counter from the same console and
RF sensor can produce interval `Rain`; repeated counter timestamps cannot emit
the same rain twice. A plausible rollover from above 80 inches to below 2 inches
uses the 81.92-inch modulus. Other backwards changes rebaseline. The
`weather_rain_counters` SQLite table checkpoints the source, counter and sample
time in the same transaction as its readings. RF loss, disconnects and process
restarts retain this baseline. The next newer counter from the same source
accounts for rain across gaps of up to 24 hours. Longer gaps establish a new
baseline without assigning potentially older rainfall to the current 24-hour
window. Source changes also establish a new baseline. Missing reports remain
unavailable rather than zero; repeated counter timestamps cannot duplicate rain.
Several valid increments within one minute all contribute to AcuRite's rolling
sum. Other station families retain their existing deduplication behavior.

`Rain` is the increment since the previous valid counter, not the console's
midnight-reset Today total. `Rain Last 24h` sums recorded increments over a
rolling window. Rain recovered after a gap is recorded at the recovery sample;
its exact distribution within the gap is unknown. Previously discarded rain
cannot be reconstructed from existing readings. The first deployment creates
its baseline from the next valid counter and does not backfill console totals.

## Extending support

1. Implement bounded communication and normalization behind the contract. Reuse
   an existing gateway adapter if the new family shares its protocol; gateway
   compatibility does not imply support for every attached sensor channel.
2. Add setup validation and a device entry without embedding vendor parsing in
   routes, dashboard code or the logger. Keep existing device TOML settings as the
   source of configuration and use settings managers for writes.
3. Register the adapter service in `sensorius/app.py` and `RuntimeServices`.
   Preserve the current supervisor/watchdog lifecycle. For many future families,
   replace explicit registrations with a small factory/registry once there is a
   concrete need; avoid a second independent task scheduler.
4. Materialize station defaults using `ensure_station_settings` and preserve
   operator location/display choices. Define a stable device identity, then keep
   source/channel provenance separate for counters.
5. Add protocol fixtures, malformed/zero/missing-value tests, reconnect/freshness
   tests, persistence/listener tests, setup route checks and the host browser gate.
6. Update platform dependencies, packaged worker entrypoints and canonical docs.
   Keep native HID on macOS/Windows and least-privilege USB access on Linux.

GW2000/GW3000 fixtures were ported from Caelus and are synthetic protocol-derived
examples, not physical-device captures. AcuRite R1/R2 fixtures are also synthetic.
USB models, native platform packaging and physical gateways still need field
verification. The [WeeWX AcuRite guide](https://weewx.com/docs/5.5/hardware/acurite/)
describes alternating packets, USB mode behavior and available measurements.

## Existing persistence follow-up

Python 3.13 checks with warnings treated as errors expose existing unclosed
SQLite connections in the shared logger's initialization and rolling-rain query
paths (`saiDataLogger._init_db` and `get_metric_sum_for_window`). SQLite's
connection context manager commits/rolls back but does not close the connection.
This integration keeps using the canonical logger; a separate, consistent
connection-lifecycle fix is preferable to adding adapter-specific database
access. Normal integration checks pass; USB/HID-only checks also pass with
warnings treated as errors.

## Additional USB consoles

Caelus's `davis.py`, `wmr100.py`, and `wmr100_usb.py` were reviewed and adapted
into Sensorius's weather adapters. Sensorius supervises their samplers itself;
it does not start Caelus's independent tasks or use Caelus storage/settings.

| Add Device section | Supported hardware | Connection |
| --- | --- | --- |
| Davis Vue USB Console | Legacy Vantage Vue console with a compatible USB serial datalogger; one enabled Vue ISS transmitter | Explicit local serial port and matching baud rate |
| Oregon Scientific USB Console | WMR100, WMR100N, WMR88, WMR88A, WMR180, WMR180A, WMRS200 | USB HID (`0fde:ca01`), optional USB serial selector |

These are protocol-fixture-tested integrations, not physical-device validation.
Other Davis console families and Oregon WMR200/WMR300 protocols are excluded.
A Vue console without a datalogger does not provide this USB serial interface.
Davis support reads live LOOP/LOOP2 packets, configuration and reception counters;
it does not change console time, calibration, pairing or archives. Outdoor Vue
fields remain unavailable until the received-packet counter advances, then expire
after the greater of 120 seconds or twice the configured interval without
progress. Oregon samples expire individually after
180 seconds. Indoor/pressure packets cannot refresh stale outdoor readings.

Open **General Settings > Add Device > Wireless Devices**, then expand the console
section. Davis requires a local port, for example `/dev/ttyUSB0` on Linux/Pi,
`/dev/cu.usbserial-123` on macOS, or `COM3` on Windows. Baud defaults to 19200.
Davis Enable is unavailable while the port is blank; clearing it unchecks Enable
and disables Test without saving the change.
Oregon requires selecting a supported model; leave the USB serial blank when
only one matching console is attached. Close competing readers first. All four
station types are disabled by default. The **Enable** checkbox shows the saved
state when the section opens. Select **Enable** and save to start acquisition
without restarting Sensorius; clear it and save to stop acquisition and release
USB ownership while retaining settings and history. Retrieval intervals are 60–3600 seconds. AcuRite and
Davis device requests follow their configured intervals, including retries.
Oregon continuously drains bounded USB report batches because the console pushes
a stream; its **Snapshot interval** controls saved snapshots rather than device
requests. Ecowitt gateway weather polls and WeeWX archive imports also use their
configured retrieval intervals. MQTT-backed weather reports arrive at the
publisher's cadence; the hub does not poll those devices for readings.

The USB console sections place the status message at the bottom left and
**Test** / **Save** on the right. **Enable** must be checked to use Test. Testing
uses the entered (possibly unsaved) connection values for one bounded live
retrieval and reports a success/failure toast; Save separately persists settings.
AcuRite uses its HID GET_REPORT path, Davis its live serial snapshot commands,
and Oregon its live HID stream acquisition. A decoded measurement is required
for success; cached status alone is insufficient. This tests console retrieval,
not whether every RF sensor is reporting.

Tests run off the event loop under the console's acquisition lock without
writing settings, readings or rain baselines. A temporary adapter prevents a
probe from consuming the saved console's cached observations. Oregon's active
USB handle is released before the probe and the temporary handle is closed
afterwards; normal acquisition then reconnects using the saved configuration.
Cancellation retains the lock until bounded worker cleanup completes. Test does
not change the scheduled retrieval interval or enable a previously disabled
saved configuration.

All host platforms use the existing PySerial/PyUSB dependencies. Oregon uses
native HIDAPI in a bounded worker on macOS/Windows; retain the operating system's
HID driver. Linux/Pi installers also install the narrow Oregon USB permission
rule alongside AcuRite's rule in `/etc/udev/rules.d/70-sensorius-acurite.rules`.
Existing Linux installations need that updated installer helper and a console
reconnect. Davis serial access requires the runtime user to have access to its
serial device (commonly the `dialout` group on Linux); it does not use that USB
rule. No installer or hardware changes are performed by saving console settings.

Readings use the existing logger, history, automation, Home Assistant and farmOS
listener paths. Each family has its own stable sensor ID. Oregon's raw rain
counter is not labeled daily rainfall. Davis retains console daily/monthly/yearly
and event totals. Interval `Rain` is emitted only between newer successful
counter samples of the same source, rain configuration and (for Davis) local day,
within twice the retrieval interval. Disconnects, resets, configuration changes,
backwards counters and process restarts rebaseline; no rain is invented for gaps
or counter rollovers. Baselines are in memory. System altitude supplies Oregon's
corrected pressure while preserving absolute station pressure; Davis's supplied
barometer and absolute pressure remain separate. Outdoor temperature and humidity
also feed the shared derived air metrics.
