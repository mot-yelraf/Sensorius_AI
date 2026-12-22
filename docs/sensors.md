# Sensors And Metrics

Sensorius supports local Raspberry Pi sensors, MQTT-discovered Nodus sensors,
optional WeeWX station ingest, Ecowitt and Universal Weather Node LAN polling, and AcuRite USB consoles. All readings are normalized into the same
database and dashboard model.

Each sensor defines a `measurements` list that determines the metric names
written to `readings` in `sensorius_data.db`. Timestamps are stored with an
epoch column for comparisons and localized in the UI using `[Time].TZ`.

## Sensor Sources

Local Raspberry Pi sensors:

- Detected by `sensorius.saiSensorFactory.find_sensors(...)` when the `board` runtime is
  available.
- Materialized under `sensor_settings/<sensor_id>/sensor.toml`.
- Read by `SensorController.data_collection`.

Remote Nodus sensors:

- Discovered from retained `nodus/<device_id>/meta`.
- Runtime data arrives on Nodus data topics.
- Local settings are shadow copies of device metadata and patches.

WeeWX station ingest:

- Optional archive or MQTT ingest.
- Materializes a station sensor config when enabled.
- Copies the WeeWX station model, station type, and driver into the station
  sensor config when a readable WeeWX config exists on the host.
- Adds station metrics to the same dashboard and DB paths.
- Continues deriving `Rain Last 24h` from interval `Rain`. The window query uses
  existing sensor/metric/epoch indexes and retains compatibility with older
  readings that have no epoch value.

Universal Weather Node ingest:

- Reads `GET /api/info` for node settings and units, and polls `GET /api/data`
  for the selected `rfSensors` entries every 60 seconds by default. Only sensors with a UWN `internalId`
  can be selected. Pair and manage the radio sensors in the node's **Mine** list.
- Displays `UWN-` followed by the last six characters of `internalId`, or the
  complete ID if shorter. The full ID remains in the station configuration.
- Shows a battery icon beside the dashboard connection indicator for radio
  sensors that report `batteryOk`. It uses the individual sensor's flag for
  green (OK) or red (LOW) and shows gray (UNKNOWN) when its status is unavailable
  or stale. The flag is runtime metadata.
- Converts incoming units to Celsius and Fahrenheit, hPa, mph, and inches as
  appropriate. Missing and stale groups are excluded from new measurements.
  Sensorius derives interval `Rain` from each sensor's UWN rain counter and
  saves the counter checkpoint in the same database transaction as the readings.
- Sends the cycle and unit settings to `POST /api/settings` using HTTP Digest
  authentication with a one-time password. See the
  [Universal Weather Node setup](user_guide.md#universal-weather-node).

Ecowitt gateway ingest:

WH51 and WH52 probes paired with a supported Ecowitt gateway appear as individual
soil sensors. Select up to four per gateway. All selected probes share a retrieval
interval of 60–3600 seconds, with a 1800-second default. WH51 reports moisture.
WH52 also reports soil temperature and electrical conductivity through the
gateway's `ch_ec` live data. A probe keeps its settings and history when moved
to another channel on the same gateway.

AC1100 smart plugs paired with a GW1200 use a separate local IoT API and appear
as switches, with configurable labels and locations. Their 15–60 second status
queries are independent of weather polling. Commands are followed by status
confirmation; observed relay changes use the standard switch event history.
See the Ecowitt section in the [user guide](user_guide.md#ecowitt-gateway).

- Discovers GW1100, GW1200, GW2000 and GW3000 gateways, plus compatible Ecowitt gateways,
  and their registered sensors through the local generic HTTP API. GW1200
  support includes WH65/WS69-class traditional-rain arrays; the Ambient Weather
  WS-2000 outdoor array is sold as a WH65B and must use the same regional RF
  frequency as the gateway (915 MHz in North America).
- Uses `ecowitt-<outdoor_array_id>` as the station identity and marks the
  sensor settings as `TYPE = "station"`, `DEVICE = "ecowitt"`.
- Normalizes temperature, humidity, pressure, wind, rain, solar/light, UV,
  lightning, gateway indoor, air-quality, and supported additional channel
  arrays.
- Uses the units declared by each gateway response. Gateway-local units can
  differ from Ecowitt app display preferences; wind observations are normalized
  into Sensorius's canonical mph metrics. `Wind Direction` remains a separate
  degree metric used by the compass and wind-rose views; the combined card's
  current reading and statistics show wind speed, matching WeeWX behavior.
- Derives `Humidity` (absolute humidity in g/m³) and `Ambient VPD` (kPa) from
  the outdoor `Temperature` and `Rel-Humidity` observations before the complete
  reading set is written to SQLite.
- Uses distinct channel metric names such as `WH31 CH1 Temperature_F`,
  `Soil Moisture CH3`, `PM2.5 CH2`, and `Leaf Wetness CH1`.
- Stores Ecowitt rain day/week/month/year values as cumulative metrics and uses
  the selected traditional or piezo source's `0x7C` value directly as
  `Rain Last 24h`, converting its declared units to inches. This rolling total
  differs from `Rain Day`, which resets at the configured hour. Ecowitt totals
  are neither derived during ingestion nor recalculated for dashboard reads.
  A packet without a usable `0x7C` clears the current total to unavailable;
  older gateway firmware does not receive a derived substitute. Existing
  historical records remain intact, including totals derived by older releases.
- A restart-safe day-total delta is still written as interval `Rain` for graphs
  and existing consumers. The configured gateway reset
  hour is checked before subtracting counters, including when the new day's
  counter has already reached or exceeded the prior day's total.
- Makes observed Ecowitt metrics available behind the dashboard sensor-row
  expander. **Pick 6** initially shows the configured six-card summary, while
  **All** initially expands both standard weather metrics and supported
  channel-numbered metrics without requiring a Nodus metric schema.
- Shows **Battery Status** (`OK`, `LOW`, or `UNKNOWN`) for WS69 and Ambient
  WS-2000/WH65 arrays received through a GW1100/GW1200-compatible gateway.
  The gateway's `get_sensors_info` type-0 battery flag is `0 = OK`, `1 = LOW`.
  Status is refreshed at the configured Ecowitt polling interval; missing,
  invalid, unregistered, no-signal, disabled, offline, or stale reports show
  `UNKNOWN`. This is a low-battery flag, not remaining capacity or voltage.
- Displays battery status in Sensor Info Statistics, beside the dashboard
  Online indicator, and on the right of the Caelus Current Readings footer
  when that station is selected. Battery SVGs are green (OK), red (LOW), and
  gray (UNKNOWN). Caelus shows **Ok**, **Replace**, or **Unknown** beside the icon.
  Battery health is runtime metadata and is not stored as a weather measurement.
- Sensor Info uses the gateway IP address, including the reported Wi-Fi IP
  when the gateway is configured by hostname.
- Reports dashboard connection state from the supervised Ecowitt poller, with
  recent stored readings as a fallback when service state is unavailable.
- Retries outages automatically, with a bounded fresh-process fallback after
  repeated connection failures. Rain configuration refresh errors retain known
  configuration without blocking other measurements; interval-rain checkpoints
  and accepted-reading timestamps advance only after successful persistence.
  See [recovery diagnostics](operations.md) for status fields and limitations.
- Treats the GW1200/WH65B metric mapping as provisional until verified against
  physical Ambient Weather hardware. Expected fields are outdoor temperature
  and relative humidity, wind speed/direction/gust, traditional rain, solar
  radiation or light, and UV index. Unrecognized fields are ignored safely and
  can be added after a real gateway response is inspected.

## Common Metrics

Metric names are compatibility-sensitive because they are stored in SQLite
and referenced by automations. Dashboard and Graphum labels can be translated
for the viewer while stored metric names continue to identify the readings.

Common environmental metrics:

- `Temperature` - degrees C.
- `Rel-Humidity` - relative humidity percent.
- `Humidity` - absolute humidity, g/m3.
- `CO2` - ppm.
- `Ambient VPD` - kPa.
- `Plant VPD` - kPa.
- `Dew-Point` or `Dew Point` - degrees C, depending on sensor module.
- `Dewpoint Depression` or `Dew Point Deficit` - degrees C.
- `DewVPD Risk` - percent.
- `Baro-Pressure`, `Plant Baro-Pressure`, or legacy `Bar-Pressure` - hPa,
  normalized and displayed at `0.1 hPa` resolution.
- `Air Quality` - derived AQI.
- `Equivalent CO2` - SGP30 equivalent-CO2 estimate in ppm.
- `TVOC` - SGP30 total volatile organic compounds in ppb.
- `VOC Index` - SGP40 or SGP41 VOC gas index, 0 through 500.
- `NOx Index` - SGP41 NOx gas index, 0 through 500. SGP40 does not measure
  or derive this metric.

Statistics use circular averaging for `Wind Direction`, so values on opposite
sides of north average around north rather than south. Exactly opposed samples
with no defined resultant direction report no average.

Directly connected Sensorius sensors and current Nodus firmware publish one
canonical SI value for each convertible environmental measurement. The system
unit selection converts these values for presentation. Legacy Nodus metrics
such as `Temperature_F`, `Dew Point_F`, and their plant variants remain
accepted so existing devices, history, display selections, and automations
continue to work.

Current Nodus `Soil Temperature` and legacy `Soil Temp_C` both contain Celsius
readings. The dashboard resolves saved `Soil Temp_C` selections to `Soil Temperature`
and graphs and card statistics include history under either name. The selected
Imperial or Metric display units apply to both. Saved Fahrenheit selections
(`Temperature_F`, `Dew Point_F`, their plant variants, `Soil Temp_F`,
`Wind Chill_F`, and `Heat Index_F`) also
read equivalent current Celsius measurements. Conversely, current selections
can read older Fahrenheit packets. Graphs and card statistics convert mixed
history into the selected metric's native unit before display conversion;
temperature trend rates use scaling without the absolute-temperature offset.
Stored telemetry, MQTT payloads, automation identities and thresholds remain
unchanged. Distinct station channel metrics remain separate.

Soil metrics:

- `Soil Moisture` - corrected volumetric moisture percent.
- `Soil Moisture Deficit` - soil moisture deficit percent.
- `Soil Stress Index` - soil stress index percent.
- `Soil Temperature` (legacy `Soil Temp_C` or `Soil-Temp`) - degrees C.
- `Soil pH` - pH.
- `Soil EC` - mS/cm.
- `Soil Nitrogen`, `Soil Phosphorus`, and `Soil Potassium` - mg/kg readings
  from 7-in-1 soil probes.
- `Soil Fertility Index` - derived NPK sufficiency score, percent.

Legacy spellings such as `Soil-Moisture`, `SMD`, `SSI`, `Soil-Temp`,
`Soil-Temp_F`, `Soil-pH`, and `Soil-EC` remain accepted for existing settings,
history, and integrations.

WeeWX metrics are defined by `sensorius/sensor_modules/station_weewx.py`. The logger can
derive rolling `Rain Last 24h` from interval `Rain` readings. WeeWX MQTT
single-field replays are treated as incremental updates so repeated station
fields do not multiply interval rainfall totals.

WeeWX archive and MQTT ingest preserve `outTempBatteryStatus` as the numeric
`Battery Status` metric: `0` means OK, `1` means low, and `-1` means unknown.
The station title uses the same battery icons as Ecowitt: green for OK, red for
low, and gray for unknown or an offline station. Missing or invalid flags in a
complete MQTT packet clear the previous battery state; individual weather-field
updates preserve it. The flag describes outdoor sensor battery health, not a
remaining percentage or console voltage.

For the WeeWX MQTT extension, the default `obs_to_upload = all` includes the
battery observation when supplied by the driver. With `obs_to_upload = none`,
include `outTempBatteryStatus` in the extension's `inputs` section in
`/etc/weewx/weewx.conf`, preserving that published field name. Sensorius accepts
both JSON packets and individual `weather/outTempBatteryStatus` topics under
the configured WeeWX MQTT topic filter.

## Supported Local Sensor Modules

`AQISensor`:

- Hardware: BME680.
- Bus: I2C_1, GPIO2 SDA and GPIO3 SCL.
- Typical metrics: temperature, humidity, air quality, VPD, dew point,
  dew-risk, and pressure.

`CO2Sensor`:

- Hardware: SCD30 or SCD4x.
- Bus: I2C_1.
- Typical metrics: CO2, temperature, humidity, VPD, dew point, and dew-risk.

`SGPSensor`:

- Hardware: SGP30 at `0x58`, or SGP40/SGP41 at `0x59`.
- Bus: I2C_1 or I2C_0.
- Metrics: SGP30 publishes `Equivalent CO2` and `TVOC`; SGP40 publishes only
  `VOC Index`; SGP41 publishes `VOC Index` and `NOx Index`.
- The gas algorithms are serviced on a fixed one-second period, including the
  time spent inside the hardware driver. Sensorius emits the latest values to
  normal persistence at the one-minute sensor cadence.
- When another directly connected sensor provides valid `Temperature` and
  `Rel-Humidity` readings, Sensorius uses a same-location sensor first and
  supplies those values to the SGP humidity-compensation interface.

`VPDSensor`:

- Hardware: BME280.
- Bus: I2C_1.
- Typical metrics: temperature, humidity, ambient VPD, dew point, dew-risk,
  and pressure.

`AHTSensor`:

- Hardware: AHT10/AHTx0.
- Bus: I2C_1.
- Typical metrics: temperature, humidity, ambient VPD, dew point, and
  dew-risk.

`VPDPlantSensor`:

- Hardware: dual BME280.
- Ambient bus: I2C_1.
- Plant probe bus: I2C_0, GPIO0 SDA1 and GPIO1 SCL1.
- Typical metrics: ambient readings plus plant temperature, plant humidity,
  plant VPD, plant dew point, and plant pressure.

Soil sensor:

- Hardware: UART/Modbus soil sensor.
- Typical metrics: soil moisture, SMD, SSI, soil temperature, pH, EC, and
  optional 7-in-1 NPK fertility metrics.

## Calibration

Calibration data is stored in the sensor settings file:

- `[Calibration.Device]`: per-device offsets, including soil-specific offsets.
- `[Calibration.System]`: reference-sensor/system calibration metadata.

Local calibration updates are persisted and hot-reloaded into the running
sensor when supported. Remote Nodus calibration uses MQTT calibration commands,
acks, results, and correlated metadata patches.

## Display Settings

The `[Display]` section stores the selected dashboard metrics. The UI supports:

- Pick-six display mode.
- All-metric display mode.
- Per-metric display style overrides under `[Display.Style]`.

Gas gauges use the same scale bands and color palette as the Nodus web UI.
After direct hardware identification, Sensorius removes display metrics that
the installed SGP model cannot provide.

Do not rename stored metric keys casually. Existing database history,
automation rules, Home Assistant entities, and display settings can depend on
the exact strings.

## Weather station reporting statistics

Dashboard station titles for Ecowitt, AcuRite, Davis and Oregon Scientific show
the final six characters of station UUIDs longer than six characters. Full sensor
IDs remain unchanged in settings, MQTT and stored readings.

Ecowitt and directly connected USB weather stations report **Reporting uptime**
in Sensor Info even before any offline event has occurred. The session begins
with the first healthy observation after the hub process starts, and restarts
after a confirmed outage or USB reader reconfiguration. It does not measure the
station's boot time or infer continuous uptime from older database readings.
Recorded offline events use the existing SQLite liveness history; its historical
count remains available when the hub restarts.

The Signal strength row is shown when current outdoor RF information is
available: AcuRite reports levels 0–3 and supported Ecowitt array inventory
reports levels 0–4. Missing/stale signal information stays hidden. The scales
are vendor reception levels, not Wi-Fi RSSI, dBm, or comparable percentages.

USB stations show connection identity and USB/reception status in place of
network addressing. Ecowitt retains its gateway IP information. The USB readers
use an amber retry interval before confirming an outage; Ecowitt retains its
existing acquisition/freshness policy. See [AcuRite USB](acurite_usb.md#connection-status-and-reporting-uptime)
for the retry and uptime details.

## AcuRite USB stations

A PC Connect console aggregates its outdoor RF sensors as a station device.
AcuRite uses the shared logger/dashboard path with distinct console temperature
and Station Pressure fields. Outdoor temperature/RH offsets and system-altitude
pressure correction apply before persistence; Baro-Pressure is the corrected
sea-level metric. The raw pressure history key remains `Console Absolute Baro-Pressure`.
GPIO support is not required. See [AcuRite USB](acurite_usb.md)
for setup and [Weather adapters](weather_adapters.md) for units, freshness, rain
limitations and extension guidance. GW2000/GW3000 and AcuRite coverage is based on
protocol fixtures; physical hardware validation remains necessary.

## Davis Vue and Oregon Scientific USB stations

Direct weather-station acquisition also supports Davis Vantage Vue with a USB
serial datalogger and the Oregon Scientific WMR100 USB family (WMR100, WMR100N,
WMR88/A, WMR180/A, WMRS200). They run independently alongside Ecowitt and AcuRite,
without WeeWX or GPIO, on Raspberry Pi, Linux, macOS and Windows. Expand
**General Settings > Add Device > Wireless Devices** to configure them. All four
station types default to disabled. Set the **Enable** checkbox and save to apply
the desired acquisition state. See
[USB console support](weather_adapters.md#additional-usb-consoles) for exact
hardware requirements and protocol-fixture validation limits.

Davis VUE barometric-pressure gauges use the sea-level pressure range, independent
of the hub altitude. The separate absolute-pressure gauge uses the station-pressure
range adjusted for hub altitude. These display ranges do not change stored readings.

The AcuRite, Davis Vue and Oregon Scientific USB setup sections expose **Test**
when **Enable** is checked. Test retrieves fresh console data using the entered
values and reports the result in a toast without saving settings or readings.
Use **Save** separately to apply configuration; see
[USB console testing](weather_adapters.md#additional-usb-consoles).
