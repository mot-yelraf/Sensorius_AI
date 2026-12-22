# AcuRite USB consoles

In **General Settings > Add Device > Wireless Devices > AcuRite USB Console**,
choose the console family, optionally enter its USB serial, select a retrieval
interval (60–3600 seconds), and select **Enable**. **Test** requests one bounded
live-data retrieval with the entered values and reports success or failure in a
toast and the bottom-left status message. Testing does not save settings,
readings, or rain baselines. A valid decoded reply confirms retrieval; it does
not guarantee every outdoor RF field is available. **Save** applies the settings
and enabled state even if the console is currently unplugged. Clear **Enable**
and save to stop acquisition while retaining station settings and history.
Ecowitt and Nodus devices continue operating independently. Initial fields
become available as their report types are received.

Profiles cover 01536-RX/06056, 01025, 01035, 01036/01092/06006, 01525 and
02032/02033/01093/06037 families. Shared USB IDs do not identify the model; select
the actual console. The 01536 profile uses mode 4 automatically. For the other
listed families select **USB MODE / PC CONNECT MODE 4** on the console and recheck
after power loss. Sensorius never changes console modes or reads the archive.
Close PC Connect, WeeWX and any other process holding this console's USB handle.

These devices aggregate outdoor sensors over RF. Live fields include outdoor
temperature/RH, wind speed/direction, indoor temperature and uncorrected Station Pressure.
USB requests follow the configured retrieval interval, including retries; the
setting controls acquisition as well as saved snapshots. Changes apply without
a restart. Outdoor R1 reports contain either wind/rain or wind/temperature/RH;
repeated retrievals of one type cannot populate the other type's fields.
Fields expire individually after the greater of 120 seconds or twice
the configured interval. No live indoor humidity or measured gust is exposed by this adapter.
Unknown pressure calibration is rejected without discarding valid outdoor data.
See the [adapter contract](weather_adapters.md) for rain semantics and extension
instructions. All profiles need physical model/platform validation.

The [WeeWX AcuRite driver](https://github.com/weewx/weewx/blob/master/src/weewx/drivers/acurite.py)
is interface reference material, not a runtime dependency. Sensorius implements
the HID input-report requests independently: interface 0, report 1 with 10 bytes
and report 2 with 25 bytes. Unlike WeeWX's separate 18-second outdoor and
60-second console scheduling, Sensorius keeps device requests inside the
configured acquisition cadence. Archive report R3 is not requested; the upstream
driver notes firmware problems with archive access on some consoles.

## Connection status and reporting uptime

**Sensor Info** shows **USB Connection** in place of IP Address, using USB ID
`24c0:0003` and the reader's detected console identity (USB port/HID path or
serial identity). **USB Status** and **Sensor Reception** distinguish a connected
console from successful reception of its outdoor RF sensor. These details use
the existing reader snapshot and do not probe USB from a web request.

After a healthy observation, the reader tolerates two consecutive USB read/access
failures and marks the connection failed on the third. These are attempts on the
configured retrieval cycle, with no burst of immediate USB retries. Any
successful USB access resets that counter. One invalid outdoor report is
discarded; two consecutive invalid outdoor reports invalidate the outdoor data.
A valid outdoor report resets the invalid-report counter. The status endpoint
includes `usb_read_failures` and `invalid_outdoor_reports` for diagnosis.

In outdoor R1 reports, the channel/ID byte uses bits 7:6 for channel A/B/C,
bits 5:4 for the transmission sequence, and bits 3:0 for the high sensor-ID
bits. Sequence changes must not reject a report, change sensor identity, or
invalidate cached fields. The reserved channel encoding remains invalid.
The [rtl_433 5-in-1 decoder](https://github.com/merbanan/rtl_433/blob/master/src/devices/acurite.c)
documents this channel/sequence layout. AcuRite's
[PC Connect documentation](https://support.acurite.com/hc/en-us/articles/360021589213-PC-Connect-Frequently-Asked-Questions)
describes connection and update behavior, rather than a byte-level USB API.

Tolerated failures retain previously valid samples with their original timestamps;
they do not refresh outdoor sample age or use rejected report values. Reported
zero RF signal still invalidates outdoor data immediately, and outdoor samples
still expire after the greater of 120 seconds or twice the configured interval
without a valid report.

When a failure is confirmed by these rules, the dashboard indicator becomes
amber while acquisition retries. A failure lasting at least 60
seconds since the last healthy sample is confirmed offline at the next sampler
check and turns the indicator red. Recovery returns it to green. The retry
window affects health display and offline-event counting; rejected reports are
never used as readings. Rain counter checkpoints survive RF/USB loss and hub
restarts, independently of outdoor sample freshness. A newer counter from the
same source recovers accumulated rain across gaps up to 24 hours; longer gaps
and counter resets establish a new baseline. See the
[rain accounting contract](weather_adapters.md) for rollover and history limits.

**Reporting uptime** starts at the first healthy sample in the current hub
process and restarts after a confirmed outage. Brief retries preserve the
session. It is observed reporting time, not the console's power-on uptime; a
hub restart starts a new session. Offline events are recorded through the shared
SQLite event logger, so the count/history persists across hub restarts. Earlier
unrecorded outages cannot be reconstructed by this update.

When available, **Signal strength** displays the outdoor RF level on the
console's 0–3 scale. A reported zero means no reception. Missing or expired
signal information is hidden; the number is not a percentage or Wi-Fi RSSI.

## Sensor calibration and pressure

Open the AcuRite station's settings gear, then **Sensor Calibration**. Set the
outdoor Temperature and Rel-Humidity offsets and choose **Apply Device
Calibration**. Temperature offsets are shown in the selected °C/°F units and
stored as Celsius differences; RH offsets are percentage points, clamped to
0–100% after correction. Indoor console temperature is a separate measurement
and is not adjusted by the outdoor offset.

**System Altitude** is read-only here. Set it in General Settings > Astral.
The ingestion service reads the current altitude and sensor offsets before each
stored snapshot, so edits apply without a service restart. It mirrors valid
system altitude into `[Calibration.Device].ALTITUDE_METERS`; local offsets live
in `TEMP_OFFSET` and `RH_OFFSET` in the same sensor TOML section.

**Station Pressure** is the uncorrected pressure measured at the console's
altitude. Its historical storage key remains `Console Absolute Baro-Pressure`.
**Baro-Pressure** is the altitude-corrected sea-level value, calculated using the
same standard-atmosphere formula as the local pressure sensors. Without a valid
system altitude, Baro-Pressure stays unavailable; Station Pressure remains usable.
New station defaults display Baro-Pressure. Existing untouched default layouts
migrate that pressure slot; custom metric selections remain as configured.

Corrections apply before SQLite writes and listener delivery, so dashboard,
graph, automation, Home Assistant and farmOS consumers receive corrected values.
Fahrenheit, absolute humidity and VPD are recomputed from the corrected outdoor
readings. Previously stored history is retained unchanged; the console itself
receives no calibration commands.

Dashboard station headers shorten Ecowitt and AcuRite identities to the final
six characters, such as `ECOWITT-51804C` and `ACURITE-882C4F`. The full identity
remains the key for TOML settings, database history, API requests and controls.

## Platform setup

Raspberry Pi and other Linux hosts use PyUSB/libusb with USB ID `24c0:0003`.
Updated Debian/Raspberry Pi installers install `libusb-1.0-0` and create
`/etc/udev/rules.d/70-sensorius-acurite.rules`, granting `0660` access to the
installing user's primary group. Native Debian packages use the `sensorius`
service group. The runtime remains unprivileged. Unplug/reconnect the console
after rule installation. Never make all USB devices world-writable.

For an existing Linux source installation, the narrow helper can be run manually
(adjust the absolute installation path):

```sh
sudo sh /home/<user>/Sensorius/deploy_scripts/configure_acurite_usb.sh "$(id -gn)" 1
```

The last argument requests installation of libusb through apt. On a distribution
without apt, install libusb using its package manager and use argument `0`.
The helper requires udev; hosts without it need equivalent device permissions
managed by the operator. Service users must belong to the group in the rule.

macOS and Windows use the platform HID driver through `hidapi`, included in their
updated requirements. Reads run in a worker with a five-second timeout. No driver
replacement, Zadig or elevated runtime is required. Reinstall/update dependencies
with the platform installer before enabling USB on an existing installation.
Native desktop builds include the HID worker and its dedicated entrypoint.

Source installs normally store device configuration in
`/home/<user>/Sensorius/system_settings/<hub_id>/settings.toml` under `[AcuRite]`
on Linux, or `/Users/<user>/Sensorius/system_settings/<hub_id>/settings.toml` on
macOS. Keys are `ENABLED`, `MODEL`, `USB_SERIAL` and `POLL_INTERVAL_SEC`.
Missing sections default to disabled and the 01536 profile. A station ID is
`acurite-<console_identity_hash>`; its sensor TOML lives at
`/home/<user>/Sensorius/sensor_settings/<station_id>/sensor.toml`. USB serial is
preferred for selection; devices without serials use USB-port/HID-path identity,
so moving ports can create a new station. Existing station history is retained.
