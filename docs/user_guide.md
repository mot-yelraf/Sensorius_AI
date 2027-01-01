<p align="center">
  <img src="../ui_static/01-sensorius-overview-v5.png" alt="Sensorius system overview" width="1200">
</p>

## Table of Contents

<!-- pdf-contents:start -->

- [Dashboard Overview](#dashboard-overview)
- [General Settings](#general-settings)
  - [Astral](#astral)
  - [Display](#display)
    - [Sensorius Dashboard Order](#sensorius-dashboard-order)
    - [Sensorius Dashboard Theme](#sensorius-dashboard-theme)
    - [Caelus Theme](#caelus-theme)
    - [Ponoma Calendar Theme](#biodynamic-calendar-theme)
  - [Network Settings](#network-settings)
  - [Nodus Wifi Update](#nodus-wifi-update)
  - [Notifications & Announcements](#notifications-announcements)
    - [Notifications](#notifications)
    - [Announcements](#voice-announcements)
  - [Weather Forecast](#weather-forecast)
- [Automations](#automations-pane)
  - [Automation Library](#automation-library)
  - [Your First Useful Setup](#your-first-useful-setup)
  - [Edit Conditions And Actions](#automation-definition)
    - [Announce Actions](#announce-actions)
- [Edit Locations](#edit-locations-pane)
- [Add Device](#add-device-pane)
  - [Nodus Device](#nodus-device)
  - [Wireless Devices](#weather-station)
    - [Ecowitt Gateway](#ecowitt-gateway)
    - [Universal Weather Node](#universal-weather-node)
    - [AcuRite USB Console](#acurite-usb-console)
    - [Davis Vue USB Console](#davis-vue-usb-console)
    - [Oregon Scientific USB Console](#oregon-scientific-usb-console)
- [Device Maintenance](#device-maintenance-pane)
  - [Update Device](#update-device-pane)
  - [Halt Device](#halt-devices)
  - [Remove Device](#remove-devices)
- [Integrations](#integrations-pane)
  - [FarmOS](#farmos)
  - [Home Assistant](#home-assistant)
  - [WeeWX](#weewx)
- [Advanced](#advanced-pane)
  - [Database](#database)
  - [Debug](#debug)
  - [Start-up](#start-up)
- [Sensor Settings](#sensor-settings)
- [Switch Settings](#switch-settings)
- [Sensorius Graphum](#sensorius-graphum)
- [Severe Weather (US NWS)](#severe-weather-us-nws)
- [Caelus Weather Forecast](#caelus-weather-forecast)
- [Ponoma Features](#ponoma-features)
- [Mobile Operations](#mobile-operations)
  - [Mobile Caelus](#mobile-caelus)
- [Good Operating Habits](#good-operating-habits)
- [Opening Sensorius](#opening-sensorius)
- [Where Sensorius Gets Its Information](#where-sensorius-gets-its-information)
- [Troubleshooting](#troubleshooting)
  - [Database faults and recovery](#database-faults-and-recovery)

<!-- pdf-contents:end -->

<!-- pdf-page-break -->

# Sensorius User Guide

Sensorius Automatio Instrumentorum, also called Sensorius AI or Sensorius, is an environmental sensing and automation hub for gardens, greenhouses, grow rooms, small farms, and other places where environmental conditions matter. It gives you live readings, historical graphs, switch control, calibration tools, fully integrated Caelus Weather Forecast, Maria Thun-inspired Biodynamic Calendar, and optional integrations with Home Assistant, WeeWX, and farmOS.

Sensorius can run as a Raspberry Pi hub with directly connected sensors and relays, as well as Wi-Fi Nodus sensors and switches that communicate via a lightweight, open-standard communications protocal, MQTT (Message Queuing Telemetry Transport), as well as Ecowitt Gateways (GW1100/GW1200/GW2000/GW3000) and supported AcuRite PC Connect, Davis Vantage Vue USB datalogger, and Oregon Scientific WMR100-family USB consoles.

Sensorius can also run on macOS, Windows, or Linux as a hub for Wi-Fi Nodus sensors and switches, as well as Ecowitt Gateways (GW1100/GW1200/GW2000/GW3000) and supported AcuRite PC Connect, Davis Vantage Vue USB datalogger, and Oregon Scientific WMR100-family USB consoles. These devices appear together on the same dashboard.

On all supported platforms, [Universal Weather Node](#universal-weather-node)
brings compatible sub-GHz wireless weather sensors into Sensorius.

<!-- pdf-keep-together:start -->
<a id="dashboard-overview"></a>

## Dashboard Overview

The dashboard is the main operating view. It is where you check current conditions, see switch state, open settings, and review quick trends.

![Sensorius dashboard showing the location selector, settings gear, Graphum, announcement megaphone, landscape theme button, at-a-glance tiles, and CO2-DEMO01 sensor gauges](<../assets/screenshots/dashboard-overview.png>)
<!-- pdf-keep-together:end -->

Sensor names, locations, metrics, switch channels, forecast source, selected
theme, and displayed values vary by installation.

The clock appears above the Sensorius image. A row below the image shows the
General Settings gear, Graphum icon, announcement megaphone, Theme icon, and
magnifier
from left to right. The location selector sits over the image, just above its
printed title and uses the same theme color as the clock and dashboard buttons.
Use it to filter Sensor Groups and Switch Tiles by location.
Choose **All Locations** to show every device.

The dashboard presents:
### Interface Icons

- <img src="../ui_static/icons/dashboard-settings.svg" alt="Settings icon" width="16"> The
  **Settings icon (gear)** below the **Sensorius image** opens General Settings.
  Other gear icons open settings for the associated sensor or switch, or open
  the timer control for a Switch Tile.
- <img src="../assets/icons/dashboard-graph.svg" alt="Graph icon" width="16"> The
  **Graph icon**—a blue line graph on horizontal and vertical axes—opens
  the full-screen **Sensorius Graphum** workspace.
- <img src="../ui_static/icons/dashboard-megaphone.svg" alt="Megaphone icon" width="16"> The
  **megaphone** plays enabled announcements through the hub. It is greyed
  out when there are no enabled Announce actions or a legacy voice setting has paused them.
- <img src="../ui_static/icons/dashboard-theme.svg" alt="Theme icon" width="16"> The
  **Theme** button (landscape image) opens the dashboard theme preview.
- The **Magnify dashboard** button turns on a rectangular 2× lens. Move the
  pointer over the dashboard, or touch and drag across it on a phone or tablet.
  The lens follows your finger as you scroll. Select the button again or press
  **Esc** to close the lens. Ponoma, Moon Phase, and Caelus have their own
  magnifier beside the close button.

Sensorius uses the following expand and collapse controls throughout the
interface:

- A **right-pointing triangle (▶)** means that additional content is collapsed;
  select it to expand the content.
- A **down-pointing triangle (▼)** means that the content is expanded; select it
  to collapse the content.
- On desktop, General Settings sections, integration blocks, and other expandable
  panes use these same right/down disclosure triangles. Phone settings use the
  menu navigation described below. Menu sections start collapsed after Sensorius
  restarts, including Add Device, theme subsections, and Graphum selectors.
- A dashboard Sensor Group shows a disclosure triangle only when it has more
  than six Sensor Tiles. The first six Sensor Tiles remain visible when the
  group is collapsed.
- Sensorius Graphum uses **+** to expand a sensor or switch selector and **−**
  to collapse it. Collapsing a selector does not clear its checked items.

The side-by-side **up/down arrows** beside a Sensor Group or **Switches** heading
move that row up or down. Available arrows are blue; unavailable directions are
dimmed and disabled. The Switches row starts below the sensor
groups and can be moved among them. Row positions are saved in the hub’s system
settings and restored when the dashboard is reloaded. Expand and collapse controls change only what is
visible; they do not change sensor settings, switch state, or saved selections.
Reordering sensor groups does not move the Sensorius AI graphic from the
top of the dashboard. Tap or click that graphic to refresh the app, including
when using an iPhone Home Screen web app.

Dashboard data comes from the latest values in the live runtime cache and from the local database. If a device is offline, the latest stored reading may still be visible, but the online/offline state comes from live device status, MQTT heartbeat or availability messages, and recent packets.

- Buttons for General Settings, the full-screen graph, sensor settings, switch settings, and calendar views.
- Weather, biodynamic, and astronomy information in the top row of tiles.
- A **Sensor Group** for each sensor, containing that sensor's **Sensor Tiles**.
- **Switch Tiles** with live channel state and recent events.

### At a Glance Tiles

The default left-to-right order is **Biodynamic Calendar**, **Moon Phase**,
and **Weather Forecast**.

Use the small stacked arrows beside each tile’s title to arrange these tiles:

- The upper **left arrow (←)** moves the tile one position to the left.
- The lower **right arrow (→)** moves the tile one position to the right.
- Each click swaps the tile with its neighbor immediately, without reloading
  the dashboard. At either end, the unavailable direction is dimmed and disabled.

The arrows use contrasting colors to remain visible as tile backgrounds change.
Your arrangement is remembered in the current browser for this hub and restored
when you reload the dashboard. Other browsers keep their own arrangement. On a
narrow screen, the same order runs from top to bottom.

Select the refresh symbol or the surrounding Sensorius AI image to reload the
current dashboard view.

1. The **Maria Thun-inspired Biodynamic Calendar Tile**.

   This tile summarizes the current observer-local biodynamic period. It shows
   the date, local sunrise and sunset, Moon zodiac sign, associated element and plant
   part, and the current sign's time window. Select **PONOMA** to open the
   biodynamic calendar, planting planner, daily guidance, notes, and reports.

2. The **Lunar Calendar Tile**.

   The date beneath **Moon Phase** shows the current day at the configured
   Astral location.

   When an eclipse visible from the configured Astral location overlaps the
   next 24 hours, the Moon Phase tile adds an eclipse line with the eclipse
   type, local date, and locally visible start and end times. The line remains
   hidden when no visible eclipse falls in that window. An open dashboard
   refreshes this eclipse line at each configured-location midnight; reloading
   the dashboard refreshes it immediately.

   Select **Lunar Calendar** on the dashboard's **Lunar Calendar Tile** to open
   the observer-local phase timeline: four previous phases, the live Moon
   and its current details, four upcoming phases with dates, and today's local
   solar and lunar events. An **Upcoming eclipse** line identifies the next
   locally visible eclipse in the coming twelve months, including its local
   date and visibility window. Its lower timeline runs from today's sunrise to
   the next sunrise, with sunrise and sunset on the Sun row and chronologically
   interlaced moonrise and moonset markers on the Moon row. The header centers
   the current month and day in the station's time zone. Beside the close
   button, use **Local** for the sky orientation at the hub's configured
   Astral location or **Ref** for a north-up reference view. The selection
   applies to the live Moon, the phase timeline, and the daily Moon disks in
   the **29 Day Sun & Moon Graph** below the calendar. The graph uses the same
   Moon orientation and illumination for the live observation date and the
   dates shown in the phase timeline. For other dates, it shows the Moon's
   orientation near lunar transit. On narrow screens, swipe horizontally on
   the graph to read every date.

   Sun and Moon data may briefly show a loading indicator while astronomy
   calculations finish. The dashboard automatically retries warming or failed
   requests; refreshing the page is normally unnecessary.

3. The **Caelus Weather Forecast Tile**.

   The observer-local date appears beneath **24 Hour Forecast**. The Live or
   Cached provider status is centered in the bottom row of the forecast panel,
   below the precipitation details.

   The **Caelus Weather Forecast Tile** keeps its day-wide forecast summary,
   while its details include the maximum forecast precipitation chance,
   labeled as rain or snow from the forecast conditions. Its background
   reflects the current three-hour forecast window. Clear conditions use a
   sunny daytime sky or a starry night; cloudy conditions use gray daytime or
   nighttime skies; and precipitation adds rain streaks to the corresponding
   gray sky. This tile appearance is independent of the theme selected for the
   full-screen Caelus display. Day artwork begins 30 minutes before the
   configured Astral sunrise to represent daybreak; night artwork begins 30
   minutes after sunset to include dusk. The station timezone is used, and the
   boundary is checked once per minute.

### Sensor Groups And Sensor Tiles

Each Sensor Group shows the sensor ID or name, its location, and the Sensor Tiles
selected for that sensor. Each Sensor Tile represents one sensor metric and its
current reading. The 24-hour Sensor Tile micrographs use consistent three-hour
local AM/PM ticks, with a month/day marker at midnight. The 24-hour Min and Max
timestamps also use local AM/PM time. Metric names come from the sensor's
settings and the measurements that the device reports. Common metrics include
temperature, relative humidity, absolute humidity, CO2, VPD, dew point,
barometric pressure, soil moisture, soil temperature, soil pH, soil EC, soil
nutrients, light, and PPFD.

Each Sensor Tile can appear as:

- **Gauge**: shows the current value against a colored range with a 270° sweep.
- **6Hr Graph**: shows the last six hours inside the Sensor Tile.
- **24Hr Graph**: shows the last 24 hours inside the Sensor Tile.

Newly onboarded Nodus sensors use **24Hr Graph** for their per-metric display styles. A full day is long enough to show the daily diurnal patterns for heating, cooling, humidity, irrigation, and lighting cycle without opening the full-screen graph, so it is the most useful general-purpose trend view. **General Settings > Display Style** is the system-wide fallback where no per-metric style is supplied; its factory value is **Gauge**. Blank per-metric styles on directly connected local sensors also currently resolve to **Gauge**.

Click a Sensor Tile to cycle **24Hr Graph → 6Hr Graph → Gauge → 24Hr Graph**. This is a convenient temporary view change for the current page. To make the choice persistent, open **Sensor Settings > Sensor Settings**, choose **Gauge**, **6Hr Graph**, or **24Hr Graph** for that metric slot, and click **Save**. **General Settings > Display Style** supplies the fallback when a sensor has no saved style.

The current value comes from the latest reading for that metric. A trend arrow
beside it uses recent stored readings rather than comparing only the last two
values. Most metrics use a least-squares fit across the latest 19 minutes.
Barometric pressure uses up to three hours and identifies a shorter result as
provisional. Existing database history populates these windows immediately
after startup; Sensorius does not need to collect a new in-memory window. The
arrow remains in a learning state until at least six samples cover five
minutes.

Pointing up indicates a significant increase, slightly upward indicates a
moderate increase, right indicates neutral, slightly downward indicates a
moderate decrease, and down indicates a significant decrease. Intermediate
rates produce intermediate angles, and the arrow moves smoothly when the
dashboard refreshes. Hover over or focus the arrow to see its rate per hour,
actual history window, and provisional state.

Trend strength is normalized to the metric's gauge span so unlike units share
the same visual language. Pressure uses a narrower meteorological scale. The
arrow communicates direction and relative strength, not whether the change is
good or bad. The small history graph comes from `/graph-data`, which reads
stored samples from the local database for that sensor and metric.

The solid line is the stored reading series. The dashed line is the arithmetic average of the visible graph window, repeated across the window as a reference line; it is not another sensor reading or an automation set point. Hover anywhere within a six-hour or 24-hour tile plot to see the stored reading nearest that time; the average line has no tooltip. The Min, Avg, and Max values below each Sensor Tile are calculated from the last 24 hours. Min and Max include their exact timestamps so you can correlate an extreme with a switch event, weather change, irrigation cycle, or equipment problem. Consequently, a six-hour Sensor Tile can show a 24-hour minimum or maximum that lies outside the six hours drawn in that Sensor Tile.

#### Graph Background Colors And Thresholds

Colored backgrounds use that metric's gauge zones. The colors are metric-specific, not one universal alarm scale. For example:

- Temperature moves from blue for the coldest range, through light blue and green, to yellow and red for hotter ranges.
- Relative humidity uses brown and yellow for dry ranges, light blue for the middle range, and progressively darker blue for wetter ranges.
- CO2 uses green for its central configured range, yellow on either side, and red at the configured extremes.
- AQI progresses from green through yellow, orange, red, purple, and maroon as the index rises.
- VPD uses several moisture-demand bands. The Sensor Tile uses the metric's gauge zones; the full-screen VPD graph uses its dedicated VPD background bands, so its palette is not identical to every Sensor Tile.
- A single-color background, such as barometric pressure's light blue or a light metric's yellow, identifies the metric's scale and does not by itself indicate an alarm.

The boundaries come from Sensorius's gauge-zone configuration for each metric. Changing a zone boundary in that configuration changes where the corresponding background color begins and ends. The standard UI currently exposes gauge size and display style, but not gauge-zone boundary editing. An automation's **Threshold** and **Hysteresis** control when its rule runs; they do not change graph or gauge colors.

#### Rain Gauge Colors And Historical Limits

Rain accumulation gauges use light blue (`#add8e6`) from 0–20% of the scale,
medium blue (`#66b2ff`) from 20–60%, and dark blue (`#0033cc`) from 60–100%.
These bands indicate increasing rain amounts, not alarm thresholds.

**Rain and location:** Check the hub's coordinates in **General Settings >
Astral**. Sensorius uses those coordinates for all rain-gauge climate scales
on that hub. A sensor's location label (for example, Greenhouse or Garden)
does not select a different climate location. GeoIP provides an approximate
location; enter the site's latitude and longitude manually when that estimate
does not represent where the rain gauge is installed. Changing the hub's
coordinates updates the historical scale, not the measured rainfall or stored
sensor readings.

Using the hub's Astral latitude/longitude and timezone (manual or GeoIP),
Sensorius retrieves daily rainfall from [Open-Meteo's Historical Weather
API](https://open-meteo.com/en/docs/historical-weather-api), using ERA5 for the
period from January 1, 1991 through the latest available data (normally five
days behind today, or earlier if the latest days are not yet published). The gauge maximum is the wettest corresponding period:

| Gauge | Historical period used for maximum |
| --- | --- |
| Rain, Rain Last 24h, Rain Day | Wettest local calendar day |
| Rain Week | Wettest seven consecutive days, including across year boundaries |
| Rain Month | Wettest complete calendar month |
| Rain Year | Wettest complete calendar year |

Daily history approximates the rolling 24-hour gauge; it is not a historical
rolling hourly record. `Rain` retains its existing station/interval meaning.
The historical series is gridded outdoor rainfall, excludes snowfall, and is
not a record measured by your own station. It works independently of the
selected forecast provider. Rain Event and Rain Total get the same blue bands
but retain their fixed limits; Rain Rate retains its existing scale.

Limits and ticks follow the selected mm/in display units. A completely dry
baseline uses a minimum 1 mm span. The needle stops at the scale maximum if a
reading exceeds it; the full measured value remains visible numerically.
Min/Avg/Max statistics still describe the sensor's last 24 hours, not climate
history.

Historical data loads in the background, using default limits while loading
or unavailable. Scales update without a page reload or extra text inside the
tiles, preserving their original height. A compact location-specific cache
survives restarts; on Linux its default path is `/home/<user>/Sensorius/weather_cache/rain_climate.json`
(`/Users/<user>/Sensorius/weather_cache/rain_climate.json` on macOS).
The cache is checked hourly and refreshed when the historical end date advances.
Only complete months and years contribute to their respective maxima; daily
and seven-day maxima include recent complete days. Changing the hub location
invalidates the active scale. Missing or incomplete history retries later;
a previously cached summary for the same location remains usable during a
refresh failure, otherwise the existing default limits apply.

#### Metric Ordering

The system-wide **Metric Set** in **General Settings > Display** controls the
initial Sensor Group state. **Pick 6** shows the first six cards in the order
saved in **Sensor Settings > Display Metrics**. Use the disclosure triangle
beside the connection indicator to reveal the rest. **All** starts the same
layout expanded. Collapsing a row releases the extra gauge and graph canvases.
Factory defaults depend on the sensor type and typically put its primary
measurement first, such as CO2 on a CO2 sensor.

Weather station tiles are based on each station's current values and its own
24-hour readings. Supported selections keep their configured order and display
styles. The same rule applies to the Weather Station tiles in Caelus.

#### Sensor Names, Raspberry Pi Buses, And Locations

A directly connected Raspberry Pi sensor ID has the form `<kind>-<bus>-<hostname>`, for example `avpd-i2c-1-sensorius-demo`. The kind identifies the sensor family, the bus segment identifies the Linux I2C interface used during discovery, and the final segment identifies the hub. `i2c-1` is the normal sensor bus on GPIO2/GPIO3. `i2c-0` is the secondary bus on GPIO0/GPIO1 used for supported plant-probe arrangements. A dual-bus APVPD device is represented by one sensor ID using its primary `i2c-1` descriptor even though its plant probe also uses `i2c-0`.

The technical sensor or switch ID remains the stable identity used by settings, database history, MQTT, and switch keys. **Location** is the friendly, editable place name used to group and filter dashboard Sensor Groups and Switch Tiles and to make automation selectors understandable. A Sensor Group or switch-device heading shows both: use the ID when diagnosing wiring, topics, or stored settings, and use the location when operating the system. Renaming a location does not rename the device or disconnect its history.

### Switch Tiles

Switch Tiles show local Raspberry Pi relay channels and remote Nodus switch channels through the same interface. Each Switch Tile represents one channel and has a label, current state, and recent state changes. Sensorius groups switches by location. When multiple devices share a location, the title identifies the first device and shows its settings gear. Each additional device has a centered, full-width divider with its ID, settings gear, and location above its channel labels, styled to match the title. Manual toggles send commands through the shared switch controller. For Nodus switches, commands are sent through MQTT and Sensorius waits for state to return from the device.

The State control is a compact On/Off slider: black with its thumb on the left for Off, green with its thumb on the right for On. Click or tap anywhere on it, or focus it and press Space or Enter, to toggle. While a command is pending, it keeps the last device-reported state, displays the requested On/Off state separately, and blocks repeated clicks until matching device confirmation or a timeout. A rejection or missing confirmation is shown below the slider without changing the last confirmed state. Unconfirmed Ecowitt plugs show **Unknown** until a state report arrives. If an enabled Advanced automation owns a switch channel, Sensorius blocks manual toggles for that channel so the automation remains in control.

Switch state history comes from `sensorius.saiDataLogger.log_switch_event`, not from synthetic sensor readings. This is why switch events can be overlaid on historical graphs.

Each switch channel also has an auto-off timer. Open the timer control with its gear, enter `0` to disable it or 30-9999 seconds, and click **Ok**. The dashboard accepts values in 30-second steps. The setting is runtime state, not persistent switch configuration, so it must be set again after Sensorius restarts. When a manually controlled channel turns on, the countdown starts; at expiry Sensorius sends one Off command and records a timer-originated switch event. Turning the channel off clears the active countdown. Automation-originated state changes do not start the manual auto-off countdown, and an enabled Advanced automation must be disabled before a manual dashboard toggle is allowed.

The Events column shows a compact switch transition graph, using green vertical lines for On events and black vertical lines for Off events, like the switch overlays in the full-screen graph. The plot stays compact, with On/Off color labels beside it and three date/time ticks below it for the start, midpoint, and current time. Each graph starts at **24hr**. Click or tap the graph to cycle **24hr → 6hr → 1hr → 24hr**; each channel keeps its own view while the dashboard remains open. The time axis runs from the selected number of hours ago on the left to Now on the right, and includes every stored transition within that period. The text below the graph always shows the latest recorded state, its date/time, and `manual` or `auto - <rule name>` when recorded, even if that event is outside the selected window. Events without a recorded origin show `origin unavailable`. The color legend appears only in this guide. Hover to see the nearest event's date/time and origin in a tooltip; keyboard users can focus the graph, press Left/Right to inspect event tooltips, and Enter or Space to cycle views. Times use local 12-hour AM/PM display in your browser. A blank graph means no state changes were recorded in that window, not that the switch was Off throughout. If no recorded event is available, the text shows **No recorded state**. A history request failure is shown in the footer tooltip when a previous event is available, or in the footer text otherwise. The graph refreshes persisted history every minute and includes live state updates as commands and device reports arrive. Those same persisted events can be selected as vertical overlays in the full-screen graph.

<a id="general-settings"></a>

## General Settings

General Settings contains hub-level settings, notifications, system-wide
automations, device onboarding, integrations, locations, firmware updates, and
maintenance tools.

On phones, General, Sensor, and Switch Settings open with a list of menu items.
Tap a row with a **›** to open its view. Sections that expand on desktop become
another menu level on mobile, including theme selections inside Display.
Use **< Back** at the top to return one level; entered values stay in the form.
Back does not save changes. **Save** stays with its original section, and the
Display Save button remains available while choosing a theme. The **×** closes
the dialog. Opening settings again starts at the menu.

Phone settings use a screen-width view while open. Closing the dialog restores
the dashboard's existing scaling. Desktop settings keep their side menus and
expand/collapse sections.
Settings switch to the compact layout when the window is at most 700 CSS pixels
wide. Before phone scaling is enabled, a valid screen width of at most 700 CSS
pixels also selects it when the browser reports a coarse (touch-style) pointer.
A small or unavailable screen-width report alone does not select phone settings
in a wide desktop window, including the Raspberry Pi pywebview desktop.

### General Settings Pane

The main pane contains six expandable sections. Open one to review or change
its settings. Each section-level **Save** submits and writes only the controls
inside that section; values in the other expandable sections are left unchanged.

<a id="astral"></a>

#### Astral

![Astral section open](<../assets/screenshots/system-settings-astral.png>)

The **Astral** section sets the physical location used for sunrise, sunset,
moon, biodynamic, weather, and location-aware automation calculations:

- **Latitude**: leave both Latitude and Longitude empty, then select **Save**,
  to detect the location automatically.
- **Longitude**: Latitude and Longitude must both be supplied when entering a
  location manually.
- Enter either coordinate in decimal degrees or use the degrees, minutes,
  seconds, and direction controls below it. The two formats update together.
  The degrees, minutes, and seconds display rounds to the nearest whole second.
- **Altitude (m)**: altitude in meters. Valid values range from -500 to 10000.
- **Save**: writes the Astral location. Changing it causes dependent calendar
  and astronomy information to be recalculated.

<a id="display"></a>

#### Display

![Display section open with Fruit, Desert Bloom, and Spring themes selected](<../assets/screenshots/system-settings-display.png>)

The **Display** section supplies system-wide presentation defaults. In
**Language & Region**, choose **System**, **English**, or one of the bundled
languages, then select **Save**. System follows each viewer's browser or desktop
webview for display and the hub's locale for unattended voice announcements.
A saved language applies to the interface and localized announcements for the
whole installation. The language preference applies to
dashboard controls, readings and statistics, Graphum, the Biodynamic Calendar’s
title, legends, Summary and Astral details, Caelus’s tile headings and Today’s
Forecast, and General Settings navigation and display controls. Caelus
generates a translated overview from the provider’s hourly data for non-English
viewers. The English view can show the original National Weather Service
forecast narrative.

Bundled interface translations are available in these languages.

<table aria-label="Bundled interface languages">
  <tbody>
    <tr>
      <td>Arabic</td>
      <td>Brazilian Portuguese</td>
      <td>Canadian French</td>
      <td>Dutch</td>
    </tr>
    <tr>
      <td>German</td>
      <td>Hindi</td>
      <td>Italian</td>
      <td>Japanese</td>
    </tr>
    <tr>
      <td>Latin American Spanish</td>
      <td>Polish</td>
      <td>Simplified Chinese</td>
      <td>Ukrainian</td>
    </tr>
  </tbody>
</table>

Arabic uses a right-to-left layout.
Unsupported languages and untranslated messages use English wording. Regional
formats can still apply to English wording. The hub's timezone and **Units**
settings control the observation context and measurement units.

On desktop, the first row shows **Language & Region**, **Units**, **Metric
Set**, and **Display Style**. **Gauge Size** appears directly below **Display
Style** when **Gauge** is selected. Each of the three theme areas has its own
disclosure marker so its thumbnail choices can be expanded or collapsed without
moving the section's **Save** button.

<a id="sensorius-dashboard-order"></a>**Sensorius Dashboard Order**, above the theme sections, controls sensor and
switch ordering independently. Both default to **Location, then device name
(A–Z)**. Select **Keep existing order** to use saved positions instead, then
select **Save** to apply the sorting choice.

![Display settings with Dashboard Order expanded](<../assets/screenshots/system-settings-display-order.png>)

Use **Move up** and **Move down** in this dialog to arrange dashboard rows,
including the combined Switches row, or the location-grouped switch cards.
Manual moves save immediately and select **Keep existing order** for that row
type. On the dashboard, use the sensor or Switches heading's **up/down arrows** for
vertical rows, or the **left/right arrows** in a switch tile's title for switch
cards. Available arrows are blue; unavailable directions are dimmed and disabled.

- **Units**: chooses **Imperial** or **Metric** presentation throughout the
  dashboard, historical graphs, and Caelus weather forecast. Sensorius converts
  temperatures, pressure, speed, rainfall, rain rate, and distance when the
  source unit has a supported equivalent. For example, Imperial displays use
  °F, inHg, mph, inches, and miles; Metric displays use °C, hPa, km/h,
  millimeters, and kilometers. Unitless values and measurements without an
  applicable conversion, such as relative humidity, VPD, CO2, and light, keep
  their native units. This setting changes labels, values, graph scales, and
  display zones only. It does not rewrite sensor readings, database history,
  MQTT payloads, sensor configuration, metric identities, or automation
  thresholds. Calibration temperature offsets, General Settings altitude, and
  temperature automation inputs also display in the selected units; saving converts
  edited values back to the existing storage units. Changing Units does not change
  when a saved rule triggers. Open forms keep the units printed beside their fields
  until reopened. Directly connected sensors and current Nodus firmware provide
  canonical SI readings; older Nodus devices that still publish Fahrenheit-
  suffixed metrics remain supported.
- **Metric Set**: applies to every Sensor Group on the Sensorius dashboard.
  **Pick 6** initially shows the six saved metric slots as Sensor Tiles; the
  Sensor Group's disclosure triangle reveals every additional known metric.
  **All** starts with those additional Sensor Tiles expanded. Neither option
  changes sensor settings. Additional metrics use the system **Display Style**.
- **Display Style**: default metric display when a sensor has no saved
  per-metric style. Options are **Gauge**, **6Hr Graph**, and **24Hr Graph**.
- **Gauge Size**: dashboard gauge size. Options are **Small** and **Large**.
- <a id="sensorius-dashboard-theme"></a>**Sensorius Dashboard Theme**: five thumbnails select the **Default** leaf
  pattern or the greenhouse **Root**, **Leaf**, **Flower**, and **Fruit** scenes.
  The greenhouse themes use pale colors for metric and switch cards: beige for
  **Root**, light green for **Leaf**, periwinkle for **Flower**, and peach for
  **Fruit**, while retaining dark, high-contrast text.
  The **Theme** button below the Sensorius image hides the
  dashboard tiles for an unobstructed temporary preview. Choose a theme from
  the bottom toolbar, then select **Save** to keep it and return to the dashboard.
  Saving from either selector keeps the Display selection and card palette in sync.
  Switching from a custom theme to a built-in theme restores its background and palette.
  **Return to Dashboard** leaves the saved theme unchanged. Select **Custom Theme**
  to create a named local collection containing one to five individually named background images. The
  theme section surfaces, selection outline, and Custom Theme action use the
  active dashboard palette; the Display **Save** button retains its standard
  blue action color.
- <a id="caelus-theme"></a>**Caelus Theme**: five thumbnails select the default **Pollinator** pattern,
  **Mountain Garden**, **Sunny Beach**, **Forest River**, or **Desert Bloom**
  for the full-screen forecast. Pollinator uses lighter slate-blue tiles, and
  Mountain Garden uses lighter teal tiles. Its **Custom Theme** button adds custom forecast
  backgrounds through the same creator. **Caelus Metric Tile Style** selects
  **Theme**, **Chrome**, **Brass**, or **Brass & Mahogany** for the Weather Station
  tiles below Caelus’s map. These tiles show metrics for the
  Current Readings sensor, with supported Display Metrics first.
  Caelus shows six tiles per row on desktop and three on phones.
  Select the station heading to expand beyond the first row.
  The tiles include units, trend arrows, and 24-hour Min/Avg/Max values with
  extrema timestamps, matching the Sensorius Dashboard. Graphs use the same
  metric color bands and average line; Wind Direction graphs use the same
  wind rose and show wind-speed values and statistics. Initial views follow
  the sensor’s display styles; selecting a tile cycles **Gauge → 24Hr Graph →
  6Hr Graph → Gauge**. Their finish is independent of that sensor’s metric tile
  style on the Sensorius Dashboard.
  Tile widths, canvas dimensions, padding, and spacing follow the Sensorius
  dashboard’s **Gauge Size** setting. Tiles wrap to fit the available width.
  Select the pill-shaped station heading to expand from one visible row to all
  metrics, or collapse back to one row. The row adjusts to the window width,
  and the selection is remembered for that station in the current browser tab.
- <a id="biodynamic-calendar-theme"></a>**Ponoma Calendar Theme**: independently selects the full-screen calendar
  background and matching card palette. The five themes are **Garden Tools**,
  **Spring**, **Summer**, **Autumn**, and **Winter**. Summer tiles use pale yellow,
  and Autumn tiles use pale orange. **Garden Tools** is the default. **Automatic seasonal rotation** is optional and changes
  at the start of March, June, September, and December in the calendar’s time
  zone. Ponoma uses the latitude under **General Settings > Astral** to choose
  the hemisphere. December shows Winter in the north and Summer in the south.
  Manual choices and custom themes stay fixed until you change them.
  The theme viewers in Caelus and the Biodynamic Calendar also offer **Save**
  to keep the previewed selection, including calendar **Automatic rotation**.
  Returning or pressing Escape without saving restores the previous theme.
- **Custom Theme images**: accept WebP, JPEG, or PNG files up to 5 MB each.
  A 16:9 image at 1920 × 1080 is recommended; the minimum accepted size is
  320 × 180. Sensorius center-crops, removes image metadata, converts uploads
  to WebP, and creates a thumbnail. Every image requires a display name and one
  of the predefined pale palettes. In the creator, the image selector, preview,
  and palette selector share one row; the image name and the Add/Remove image
  actions appear beneath it. The creator uses the active dashboard theme colors.
  Built-in themes remain read-only; custom collections can be deleted from their
  theme section.

  ![Custom Theme creator with one named image and the Pale Fruit palette](<../assets/screenshots/system-settings-custom-theme.png>)

  Select **Add Image** to append another image editor. The Add Image action
  follows the final row, while every removable row keeps **Remove Image** at
  the right edge.

  ![Custom Theme creator with two named images and different pale palettes](<../assets/screenshots/system-settings-custom-theme-images.png>)
- **Save**: writes the display defaults. Reload the dashboard to see changes
  that are not applied immediately.

<a id="network-settings"></a>

#### Network Settings

![Network Settings section showing the Community/Location Name field](<../assets/screenshots/system-settings-overview.png>)

The **Network Settings** section contains the hub and primary MQTT connection
settings:

- **Hostname**: read-only host name for this Sensorius hub. It comes from the active system settings and host runtime.
- **HTTP Port**: web UI port. Valid range is 1 to 65535. The default is usually 8000. Changing it may require a restart or opening the new URL.
- **TLS Enable**: MQTT TLS setting for the Sensorius sensor network. Options are **No** and **Yes**. Use Yes only when the broker is configured for TLS.
- **MQTT Port**: MQTT broker port. Valid range is 1 to 65535. Common values are 1883 without TLS and 8883 with TLS.
- **Sensorius Hub**: MQTT broker hostname or IP used by Sensorius and Nodus devices.
- **Time Zone**: IANA timezone name, such as `America/Denver`. It controls dashboard time labels, graph time labels, Astral timing, and calendar day boundaries.
- **Community/Location Name**: optional friendly community or locality shown as the large location heading in Caelus, such as `Silver City`. It does not change the Astral coordinates, timezone, or any sensor/switch location. Leaving it blank uses the default Caelus station label.
- **Circled ×**: closes General Settings and returns to the dashboard.
- **Save**: writes the values in this section.

<a id="nodus-wifi-update"></a>

#### Nodus Wifi Update

![Nodus Wifi Update section open](<../assets/screenshots/system-settings-nodus-wifi-update.png>)

Open the **Nodus Wifi Update** section in the main **General Settings** pane to
send a replacement network name and password to connected Nodus devices before
changing the router.

##### Before You Begin

- Keep the router on its existing Wi-Fi credentials until Sensorius finishes
  the update and reports the result for every expected Nodus.
- Power on every Nodus you intend to update and confirm that each one appears
  as **online**. An offline Nodus cannot receive the new credentials.
- Have the router administration password available. Also be prepared to
  reconnect the Sensorius host computer to the replacement Wi-Fi network after
  the router restarts.

##### Update Procedure

1. Open **General Settings**, then expand **Nodus Wifi Update**.
2. Wait for the device scan to finish. Check that every Nodus you expect to
   update is listed as **online**. Resolve missing or offline devices before
   continuing.
3. Review the **SSID** and **Password** fields. Sensorius attempts to populate
   them with the host computer's current Wi-Fi credentials when the operating
   system permits access. The password is masked; select **Show** to inspect it
   and **Hide** to mask it again. Enter the credentials manually if either
   field could not be read.
4. Replace the SSID, password, or both with the credentials the router will use
   after the change. These values are case-sensitive.
5. Select **Update**, review the confirmation list, and confirm the update.
   **Do not change or restart the router yet.**
6. Sensorius sends the SSID and password one setting at a time to every
   eligible Nodus, waiting for each setting to be acknowledged and saved. It
   completes this staging pass before sending restart commands. Only devices
   that confirm both settings are restarted.
7. Review every per-device result:
   - **Restarting** means the new credentials were saved and the restart
     command was accepted.
   - **Failed** means the credentials were not confirmed.
   - **Restart failed** means the credentials were saved, but Sensorius could
     not confirm the restart command.
   - **Skipped** or **unavailable** means the device was not eligible for the
     update, commonly because it was offline.
8. When all expected devices report **Restarting**, sign in to the router,
   change its SSID and password to the same values, and allow it to reboot.
9. Reconnect the Sensorius host computer to the replacement Wi-Fi network. A
   host using a wired Ethernet connection may remain reachable throughout the
   change.
10. Reopen the Sensorius dashboard and verify that every Nodus returns online.
    A Nodus may enter AP mode while the router is unavailable and can take one
    AP restart cycle, typically about 5 to 10 minutes, to rejoin.

If the results are mixed, do not assume the fleet update is complete.
Successful devices have already received the new credentials and may be
restarting, while failed or skipped devices still use the old credentials.
Retry any device that remains reachable, or recover it through Nodus AP mode,
before completing the network cutover. After the router change, a Nodus that
does not return online must be connected to and corrected through AP mode.

The host credentials are loaded transiently into the form. Both fields are
cleared immediately after submission or when the settings window closes.
Sensorius does not save either value in hub settings, the database, browser
storage, logs, or metadata shadows. The credential-read response and the
non-retained MQTT command necessarily carry the values in transit; enable MQTT
TLS and protect access to the Sensorius web UI.

<a id="notifications-announcements"></a>

#### Notifications & Announcements

Expand **Notifications** for email settings or **Announcements** for voice
settings. Both sections start collapsed and have their own **Save** button.

<a id="notifications"></a>

##### Notifications

![Notifications section open](<../assets/screenshots/system-settings-notifications.png>)

Enable **Email Notifications** and save the SMTP settings before creating a
**Notify** action. The automation editor shows **Notify** only while email
notifications are enabled. Disabling email notifications hides that actor and
prevents automated email delivery, but does not remove saved automations.

The section configures the SMTP server, port, TLS mode, username, App Password,
sender address, and enabled state. **To** accepts one or more comma-separated
addresses used only by **Send Test Email**. Automation recipients are set on
individual **Notify** actions under **General Settings > Automations**. Email
connection values are saved in the protected project-root `.env` file.

##### Configure Gmail for Sensorius

Sensorius sends Gmail messages through Google's authenticated SMTP service. Do
not enter the normal password for the Google Account. Google requires an App
Password for this type of connection, and App Passwords are available only
after 2-Step Verification is enabled.

1. Sign in to the Google Account that Sensorius will use to send notifications.
   Using a dedicated account for the hub can make access and alert history
   easier to manage.
2. Open the Google Account **Security** page and enable **2-Step Verification**
   if it is not already enabled. Complete Google's enrollment and verification
   prompts.
3. Open Google's [App Passwords page](https://myaccount.google.com/apppasswords).
   Sign in again if prompted.
4. Enter a descriptive app name such as `Sensorius Hub` and select **Create**.
5. Copy the generated 16-character App Password immediately. Google displays
   it only once. Sensorius accepts it with or without the spaces shown by
   Google.
6. In Sensorius, open **General Settings > Notifications & Announcements > Notifications** and
   enter:

   - **SMTP Server**: `smtp.gmail.com`
   - **Port**: `465`
   - **Security**: **SSL/TLS**
   - **Username**: the complete Gmail address, such as `hub@example.com`
   - **Password**: the generated Google App Password, not the account password
   - **From**: normally the same complete Gmail address
   - **Email Notifications**: **Enabled**

7. Enter one test recipient, or multiple comma-separated recipients, in **To**, then select **Send Test Email**. This tests the values currently displayed, so
   they do not have to be saved first. Check the recipient inbox and spam
   folder if Sensorius reports success but the message is not visible.
8. After the test succeeds, select **Save**. On later edits, leave **Password**
   blank to retain the stored App Password.

Port `587` with **STARTTLS** is also supported. Keep the port and security mode
paired: use port `465` with **SSL/TLS**, or port `587` with **STARTTLS**.
Google documents the SMTP host, authentication, and TLS requirements in its
[Gmail client settings](https://support.google.com/mail/answer/7104828), and
explains App Password creation and restrictions in
[Google Account Help](https://support.google.com/accounts/answer/185833).

If **App Passwords** is unavailable, confirm that 2-Step Verification is fully
enabled. Google may also hide App Passwords for work or school accounts managed
by an organization, accounts enrolled in Advanced Protection, or accounts
whose 2-Step Verification is configured only with security keys. For a managed
Google Workspace account, ask the administrator whether authenticated SMTP and
App Passwords are permitted. Google revokes existing App Passwords when the
main Google Account password changes; create and save a new App Password if
email delivery stops afterward. Revoke the Sensorius App Password from the
Google Account when the hub is retired or no longer uses that account.

<a id="voice-announcements"></a>

##### Announcements

Choose **Female** or **Male** in **General Settings > Notifications & Announcements > Announcements**
and select **Save**. The hub shows its preferred voice and speech engine beside the selector.
**Speech language and dialect** follows the Display language by default. Choose an
available dialect to use a different language or pronunciation for announcements.
Green entries in the dialect menu use macOS say for the selected voice.
**Preview voice** plays through your browser. **Test host audio** plays through
the Sensorius hub's default audio output. See [Announce Actions](#announce-actions)
for voice engines, playback behavior, and how to build an announcement.

<a id="weather-forecast"></a>

#### Weather Forecast

Hourly conditions use the same MET Norway symbol and Open-Meteo weather-code
mappings as standalone Caelus; NWS conditions retain the provider's wording.
The full-screen Today card covers the remaining local day, and each daily glyph
represents the most common hourly condition (ties use the first encountered).
Daily summaries describe early skies and the prevailing precipitation period,
including snow/sleet and thunderstorms. Nine bundled SVG weather glyphs work offline without an emoji font. Hourly
clear and partly cloudy forecasts use moon artwork at night, selected from
provider daylight flags or MET day/night symbols. When those are absent,
Sensorius calculates solar position at the forecast timestamp and station
coordinates, including polar day/night. Incomplete offline records without
location or time retain daytime artwork. Daily glyphs use daytime artwork.
The icons use Twemoji artwork, with a composed partly cloudy night variant;
forecast condition selection remains aligned with Caelus.
MET amounts and probabilities come from the same shortest available forecast
period, preserving six- and twelve-hour precipitation totals. When MET omits a
probability, Caelus's estimate is used: 5% for no precipitation, 55% below 1 mm,
and 85% at or above 1 mm.

Both forecast tiles include a forecast synopsis. Open-Meteo and MET Norway
summaries are assembled from hourly conditions, temperature range, maximum wind,
and peak precipitation chance, using the selected display units. NWS supplies
its own period narrative when available; the period name is shown and its text
keeps the provider’s original units. If that optional text is unavailable,
Sensorius builds the same hourly summary used for the other providers.

The Caelus forecast card also shows temperature, humidity, and wind ranges and
hourly humidity and wind alongside precipitation chances. Both cards retain
their existing footprint; focus or scroll the synopsis to read longer text.
Missing provider values appear as dashes rather than a zero forecast.

The full-screen forecast is titled **Living Weather**, with the Caelus icon and
“Created by Peace Hill Studios” beneath the title. The Biodynamic Calendar
includes this credit in the central calendar icon. The settings menu displays
the Peace Hill Studios image at the bottom.

![Weather Forecast section open](<../assets/screenshots/system-settings-weather-forecast.png>)

Fields and selectors:

- **Forecast Provider**: selects the forecast source used by the dashboard and
  Caelus. Options are **MET Norway**, **US · National Weather Service**,
  **Open-Meteo**, and **Disabled**.
- **Current Readings Sensor**: selects any live sensor in the sensor directory.
  Directly connected Raspberry Pi sensors remain selectable while their first
  reading is being collected after startup. If the directory is briefly empty,
  the selector retries automatically and refreshes whenever Integrations is
  activated or reopened.
  Caelus displays that sensor's configured Display Metrics in their saved
  order. A WeeWX station can therefore supply outdoor temperature, humidity,
  rain, wind direction, and barometric pressure.
- **Typical first frost** and **Typical last frost** are optional recurring
  `MM-DD` dates. Enter both to set an inclusive frost season. The range can
  cross New Year.
- **Garden seasons** uses local meteorological seasons outside the tropics by
  default. Choose **No seasonal labels** to keep daylight and frost guidance
  without the seasonal cues.
- **Save** stores these preferences for Ponoma and Caelus.

Ponoma uses fresh Caelus hourly temperatures for the selected evening from
6 p.m. through 6 a.m. the following day in the garden's time zone. Temperatures
follow **General Settings > Display > Units** in Ponoma’s daily guidance and print
reports. A forecast of 32 °F (0 °C) or lower triggers an air-freeze warning.
Temperatures above freezing through 35.6 °F (2 °C) warrant a ground-frost caution. One cold hour can trigger a warning.
A message indicating no air freeze requires hourly coverage of the night. When
Caelus coverage is unavailable, stale, or for a different location, Ponoma uses
the typical frost season or reports that overnight frost risk is unknown.

Forecast placement, astronomy, sunrise, and sunset use the latitude,
longitude, and timezone under **General Settings > Astral**. The Current
Readings panel follows the selected sensor's configured **Display Metrics**.
When that sensor reports temperature or relative humidity, the dashboard's
24-hour forecast tile shows the live reading before the forecast range. The
temperature reading and range use the selected system display units.

<a id="automations-pane"></a>

### Automations Pane

Open **General Settings > Automations** to create and manage rules for the whole
hub. Start with **Library** to choose a garden-crop starter, supply your own
sensor bindings and targets, and import a disabled rule. Open the saved copy to
adjust its conditions and actions, then enable it when you are ready. No switch
is required for dashboard alerts or email notifications.

![Saved Automations with grouped, disabled Library copies and the Library button](<../assets/screenshots/system-automations-list.png>)

<a id="automation-library"></a>

#### Start With The Automation Library

![Automation Library top-level pane with crop filters and an expanded starter bundle](<../assets/screenshots/system-automation-library.png>)

The Library contains twelve generic crop profiles across the environment and
crop-type combinations, plus Oyster Mushroom and Cannabis post-harvest recipes
with editable targets.
Choose the sensors, thresholds, hysteresis, and dates for your setup.

1. Select **Library** beside **New**.
2. Filter by **Environment** (**Indoor**, **Outdoor**, or **Greenhouse**),
   **Crop type** (**Root**, **Leaf**, **Flower**, or **Fruit**), **Crop**, and
   **Stage** (**Seedling**, **Immature**, **Mature**, or **Ready to Harvest**).
   Use the corresponding **All** choice to broaden a filter.
3. Expand a crop/stage bundle. Select individual starters or **Select bundle**
   for the whole bundle. Your selections remain checked as you change filters,
   so you can collect rules for several crops or stages before reviewing them.
4. Select **Review Selected**. Up to 100 rules can be imported together.

Each generic bundle offers low and high alerts for **Temperature**, **Relative humidity**,
**VPD**, and **Soil moisture**, plus **Favorable BD tending period** and
**Stage start reminder**. Choose only the rules for which you have suitable
sensors or calendar data. Every imported action initially uses **Alert**, which
shows a dashboard notification; importing does not operate equipment or send email.

For oysters, select **Indoor → Fruit → Oyster Mushroom**. Choose **Bag
Incubation**, **Pinning**, or **Fruiting**. The pinning and fruiting bundles
include low/high air VPD alerts and reminders to turn on equipment. Bind the
sensor alerts and enter your schedule for daily reminders. See the
[Oyster Mushroom recipe](automations.md#oyster-mushroom) for stage targets.

For post-harvest monitoring, select **Indoor → Flower → Cannabis**, then
**Drying** and **Curing**. Enter the drying start time once and bind temperature
and RH sensors. The [drying and curing recipe](automations.md#cannabis-drying-and-curing)
uses 18–21°C throughout and moves from 40% to 60% RH after 48 hours.

##### Bind Sensors And Review Your Selection

![Library review showing the destination group, sensor binding, dates, threshold, and hysteresis](<../assets/screenshots/system-automation-library-review.png>)

In **Review Selected**, complete the following before **Import Selected**:

- **Destination group**: choose an existing Saved Automations group. If you need
  a new group, create it in Saved Automations before returning to the Library.
- **Planting name** and **Variety (optional)**: identify the plants this copy
  serves. Saved names combine that identity, the stage, and the starter title.
- **Shared sensor bindings**: select one compatible sensor/metric for all
  selected alerts using that measurement, such as temperature. You can then
  override **Sensor / metric** on individual entries to use another sensor.
- **Threshold** and **Hysteresis (same units)**: enter your own values for each
  sensor alert. Read the displayed units. Temperature entries follow the
  selected display units and are converted to the sensor's native units when
  imported. Changing a sensor binding resets hysteresis and clears the threshold
  or restores the recipe preset in the new units.
- **Stage start** and **Stage end (exclusive)**: optionally restrict an unlinked
  sensor or BD alert to a date window. Enter both dates, with the end after the
  start. The window includes the start date and excludes the end date in the
  hub timezone. Blank dates leave an unlinked alert applicable whenever enabled.
- **BD Calendar planting**: optionally link an existing, compatible planting.
  Set its environment and **Automation stage windows** in the Calendar planting
  editor first. The Library copies the selected stage's dates and makes those
  date fields read-only during review. Edit the planting to change linked dates.
- **Remove selection** drops an unwanted starter; **Back to Library** returns
  to browsing so you can change the selection.

A linked planting must match the crop classification and environment and have a
valid window for the selected stage. **Stage start reminder** always requires a
window; it becomes a one-time Calendar Date/Time event at the stage's start.
**Favorable BD tending period** watches transitions into the selected Root, Leaf,
Flower, or Fruit period and uses the hub's configured calendar location. When a
window is supplied, sensor and BD alerts are limited to that window.

Select **Import Selected** to save the selection together as **disabled** rules.
Existing rules remain in place. If an import fails, review the displayed error
and retry the unchanged selection; retrying the same import does not create
duplicate copies. The success message reports the number imported.

Imported rules are independent copies. Later Library catalog updates or changes
to planting dates do not rewrite them. Open the saved rules to review new dates
or targets yourself. Stage dates do not enable rules or replace rules from an
earlier stage. The Calendar planting shows its linked saved rules and their
enabled state, which helps you find the copies to review.

#### Organize Your Saved Automations

**Saved Automations** starts with **Indoor**, **Outdoor**, **Greenhouse**, and
**Other** groups. Each header shows its automation count; groups start collapsed.
Expand a header to see its rules and their **Enabled** or **Disabled** state.
Select a rule's name to edit it.

- **Library** opens the crop starters described below. **New** opens a blank
  definition when you need a rule outside the Library catalog.
- **Export** (light green) saves every saved automation and group as readable,
  indented `.json`. **Import** (green) validates a selected export, shows a
  confirmation count, then adds disabled copies without replacing existing rules.
  Desktop windows use native Save/Open dialogs. Review sensor/switch bindings,
  dates, and recipients before enabling imported copies. See
  [export/import format and limits](automations.md#export-and-import-saved-automations).
- **Add Group** asks for a unique name. Select a group header, then **Remove
  Group** to remove an empty group after confirmation. Move its rules elsewhere
  first; at least one group must remain.
- The menu beside a group header offers **Up** and **Down** to reorder groups.
  The menu beside a rule's state offers **Up**, **Down**, and the current group
  names to reorder that rule or move it to another group.
- **Saved Automations** returns from the editor or Library to this list.
  **Remove** in the editor asks for confirmation before deleting the open rule.
- **Duplicate** in the editor copies the saved conditions and actions into an
  unnamed draft with **Enable: No**. Give it a new name and review its sensors,
  dates, and actors before saving it as a separate rule.

Grouping and order are saved across reloads. They organize the list without
changing which rules run or their evaluation priority. Older rules appear in
**Other** by default; a new blank rule uses **Other** when available, otherwise
the first remaining group.

<a id="your-first-useful-setup"></a>

#### Your First Useful Setup

Start with monitoring, then add control if you have a suitable switch. The
numbers below explain behavior; choose targets for your own equipment and plants.

##### Confirm The Location And Fresh Readings

1. Add your device through [Add Device](#add-device-pane) if needed. Under
   **General Settings > Edit Locations**, name its place, such as **Greenhouse
   1** or **West Bed**. For control, assign the associated switch to that location.
2. Select the location on the dashboard. Check the intended metric, units, and
   whether its value is plausible. In **Sensorius Graphum**, inspect the latest
   timestamp across a normal reporting interval to confirm new readings arrive.
   For network devices, **Sensor Info** also reports packet timing and counts
   where supported. A steady reading can be fresh; a visible old value can be stale.
3. For email, open **General Settings > Notifications & Announcements > Notifications** and use **Send Test
   Email** first. You can use dashboard **Alert** actions without configuring email.

##### Import And Test A Monitoring Rule

1. Open **Automations > Library** and select your environment, crop, and stage.
   Choose **Temperature high alert**, then **Review Selected**.
2. Pick the destination group, enter a recognizable planting name, and bind the
   temperature sensor. For a temporary test, enter a threshold just below the
   fresh reading and **Hysteresis: 0**. For example, if it reads 22°C, enter
   21°C; if it reads 72°F, enter 71°F. Leave dates blank for this unlinked test.
3. Select **Import Selected**, expand the destination group, and open the new
   disabled rule. Confirm the sensor, comparison, threshold, and **Alert** actor.
   For email, choose **Notify** and enter **To**; add an action if you want both.
4. Read it back: **"When this sensor's temperature exceeds my test threshold,
   show an alert (or email me). Do not operate a switch."** Set **Enable: Yes**
   and select **Save**. Keep the dashboard open to see an Alert and wait for the
   next evaluation. Confirm that the message identifies the expected sensor.
5. Set **Enable: No** and save after the test. Replace the temporary threshold
   with your real target and review any stage dates before enabling it again.

For frost monitoring, follow the same path with **Temperature low alert**. A
threshold of 2°C (35.6°F) and hysteresis of zero means **"Warn when this sensor
is below 2°C (35.6°F)."** A Notify action sends a **CLEARED** email when the
condition stops matching. Verify delivery with a temporary threshold before
relying on the real frost target. Dashboard alerts require an open dashboard
to be seen; Notify uses the configured email service.

##### Adapt A Library Alert To Operate Equipment

With the imported rule disabled, test the intended switch channel manually with
a harmless load and verify which equipment it operates. For the On examples
below, finish the manual test with the equipment **Off**. Open the saved Library
copy, then change its **Actors** and conditions as needed.

**Ventilation:** start with **Temperature high alert**. Set `>`, a threshold of
28°C (82.4°F), and hysteresis of 1°C (1.8°F). Replace Alert with the ventilation
fan channel, **Set State: On**, **Restore Action: To previous state**, and
**Delay Action (secs): 0**. This means **"Turn the fan On above 29°C (84.2°F),
keep it On until temperature reaches 27°C (80.6°F) or lower, then restore Off."**
Keep or remove any stage date condition deliberately. Save disabled, review,
then enable and observe the fan's reported state and switch events.

**Irrigation:** start with **Soil moisture low alert** and a calibrated metric
where lower percentages mean drier soil. Set `<`, **Threshold: 30**, and
**Hysteresis: 5** percentage points. Add **Time of Day** in the same condition
group, such as 06:00 to 06:10 on your chosen days. Select the pump or valve,
**Set State: On**, **Restore Action: To previous state**, and zero delay. This
means **"During the watering window, turn irrigation On below 25%; restore Off
at 35% or when the window ends, whichever happens first."** Other soil scales
need their own units, comparison direction, and targets. Save disabled, verify
the channel and dates, then enable for a short observed trial and confirm Off
at the end.

All actions share the same conditions. If you retain Alert or add Notify beside
a switch action, they respond to that rule's full condition result. Use **New**
for a completely custom rule, or **Duplicate** when a saved copy is a better
starting point than the Library.

<a id="automation-definition"></a>

#### Edit Conditions And Actions

![Saved Library rule in the automation editor with a stage window and sensor threshold](<../assets/screenshots/system-automation-definition.png>)

Library copies and blank **New** rules use the same editor. A starter does not
limit what you can change: edit or remove its rows, add conditions and actions,
change the target sensor or switch, or choose another notification method. Keep
**Enable: No** while making and testing changes.

Top-level fields:

- **Automation Name**: friendly name shown in the saved automation list.
- **Enable**: **Yes** activates the automation, **No** saves it but does not run it.
- **Add Condition**: adds another condition row.
- **Add Action**: adds another action row.
- **Save**: saves the automation.

Condition **Type** options:

- **Sensor**: compares a sensor metric to a threshold.
- **Time of Day**: active only inside a daily time window.
- **Timer**: active for a repeated duration, such as 5 minutes every hour.
- **Astral**: uses sunrise or sunset timing from Astral location.
- **Calendar**: selects a one-time date/time, BD transition, lunar or seasonal event, or an active stage date range.
- **Severe Weather**: active NWS warnings, watches, Frost Advisories, and Heat Advisories at the Astral location.
- **System Status**: checks disk space, database write failures, sensor availability, or MQTT connectivity.
- **Or**: separates groups of conditions. Conditions within a group are AND; groups separated by OR are OR.

Conditions next to one another are AND: all must match. Insert **Or** to start
another group; any complete group can satisfy the rule. For example, a stage
window AND dry soil AND a watering time window confines irrigation to all three.
If you add an OR branch, repeat the date or time limits there if they must also
apply to that branch. Grouping rules in Saved Automations does not combine their
conditions or coordinate their switch actions.

##### Sensor Conditions

- **Sensor**: sensor to watch. Options are dashboard-visible sensors.
- **Metric**: metric from the selected sensor.
- **Operator**: comparison operator. Options are `>`, `<`, `==`, and `!=`.
- **Threshold**: numeric value used by the comparison.
- **Hysteresis**: buffer around the threshold to reduce rapid on/off cycling.
  For `>`, a threshold of 28 with hysteresis 1 activates above 29 and clears at
  27 or below; for `<`, a threshold of 30 with hysteresis 5 activates below 25
  and clears at 35 or above. Enter hysteresis as a difference in the displayed
  units, not an absolute temperature. Use zero when you want the direct comparison.

##### Time-of-Day Conditions

- **Start Time**: beginning of the active window.
- **Stop Time**: end of the active window.
- **Days**: weekdays when the condition can be true. Options are Mon through Sun.

##### Astral Conditions

- **Event**: sunrise/sunset mode. Options are **sunrise to sunset**, **sunset to sunrise**, **sunrise**, and **sunset**.
- **Offset (minutes)**: shifts the event by -120 to 120 minutes. Negative starts before the event; positive starts after.
- **Days**: weekdays when the Astral rule can run.

##### Timer Conditions

- **Every**: repeat interval. Options are 5 minutes, 15 minutes, 30 minutes, 1 hour, 3 hours, 6 hours, 12 hours, and 24 hours.
- **Duration**: active duration in minutes, from 1 to the selected Every interval minus 1 minute.

##### Calendar Conditions

Select **Calendar**, then choose **Date/Time**, **BD Transitions**,
**Lunar Events**, **Season**, or **Stage Date Range** in the selector to its right.
The remaining controls select the event, scheduled date/time, or stage dates:

- **Date/Time**: select a one-time date and time in the timezone shown above
  the field. This produces a generic Sensorius Calendar alert or event email.
  It needs no sensor, location, or ephemeris data. Nonexistent or repeated
  daylight-saving times are rejected; choose another time. A past event is not
  replayed when Sensorius starts.
- **Stage Date Range**: enter **Stage start** and **Stage end (exclusive)**.
  Both dates are required; the start must precede the end. This is an active
  window in the rule's timezone, not a one-time reminder. Library sensor and BD
  starters include it when you supply a stage window. You can edit or remove it
  in the saved copy without changing the Calendar planting.
- **BD Transitions**: **All**, **Earth/Root**, **Water/Leaf**, **Air/Flower**, or
  **Fire/Fruit**. The selection refers to the incoming element and plant part.
- **Lunar Events**: **All** or one of **New Moon**, **Waxing Crescent**,
  **First Quarter**, **Waxing Gibbous**, **Full Moon**, **Waning Gibbous**,
  **Last Quarter**, or **Waning Crescent**.

- **Season**: **All**, **Imbolc**, **Spring Equinox / Ostara**, **Spring Equilux**,
  **Beltane**, **Summer Solstice / Litha**, **Lughnasadh / Lammas**,
  **Autumn Equilux**, **Autumn Equinox / Mabon**, **Samhain**, or
  **Winter Solstice / Yule**. Solstices/equinoxes fire at their calculated times;
  traditional cross-quarter festivals fire at local midnight on their observed
  dates. Names and festival dates follow the configured hemisphere. Equilux
  fires at sunrise on the local date closest to twelve hours of daylight; it is
  omitted where no twelve-hour crossing occurs. See [Calendar behavior](automations.md)
  for exact dates and conventions.

Calendar conditions have no offsets. Event conditions trigger once when the event occurs,
at the next automation evaluation. Lunar events use calculated phase milestone
instants; crescent and gibbous milestones are halfway between the main quarter
phases. For calculated BD, lunar, and seasonal events, resolve the Astral location/timezone
and enable local calendar ephemeris data first. Date/Time and Stage Date Range
do not require those astronomical data. Startup establishes a baseline without replaying old events.

Choose **Alert** for a persistent dashboard notification, **Notify** for an
event email, or **Announce** for speech on the hub. BD alerts and emails show
the transition time and From/To
descriptions; BD alerts retain their established colors. Lunar event messages
also include phase details, illumination, local location and time,
moonrise/moonset, and sunrise/sunset. Event-based Calendar Notify sends one event email with no
CLEARED follow-up; Stage Date Range is a window condition rather than an event. Lunar emails also embed a Lunar Calendar PNG showing the
phase, surrounding phase dates, and local Sun/Moon times. The graphic uses
**Local View**, orienting the illuminated edge and lunar surface for your configured
location at each phase's event time. The full report remains available as plain
text. Older BD Transitions rules open as Calendar →
BD Transitions → All. See [Calendar behavior](automations.md) for timing and
compatibility details.

##### Severe Weather And System Status Conditions

**Severe Weather** matches active NWS warnings, watches, Frost Advisories, and
Heat Advisories for the Astral location. Check that location and the
[Severe Weather](#severe-weather-us-nws) setup before using the condition.

For **System Status**, choose:

- **Low disk space** and **Free space below (GiB)**.
- **Database write errors** and the number of **Consecutive failures**.
- **Sensor offline** and **Offline longer than (minutes)**, with a specific
  available MQTT sensor or **All**.
- **MQTT disconnected** and **Offline longer than (minutes)**, with a specific
  available MQTT device or **All**.

Use **Alert**, **Notify**, or **Announce** to surface these conditions. They
can be combined with the same AND/OR logic as other conditions.

##### Actions

- **Actors**: Choose **Alert** for a dashboard notification, **Announce** for
  speech, or a switch channel to operate it. **Notify** is available when email
  notifications are enabled. Switch entries are shown as
  `<switch_id>:<switch_label>` and use the stable channel ID behind the scenes.
- **Set State**: shown for a switch actor; selects **On** or **Off**.
- **Restore Action**: shown for a switch actor. **To previous state** returns the switch to its previous state when the rule is no longer true. **Leave at set state** leaves the switch where the action put it.
- **Delay Action (secs)**: shown for a switch actor; waits 0 to 60 seconds after the rule becomes true before applying the action.
- **To**: shown for the **Notify** actor. Enter the recipient for this automation. Sensorius sends a **TRIGGERED** email when the automation becomes true and a **CLEARED** email when it becomes false. Each message lists the AND/OR condition groups and their results, current sensor values where applicable, and all configured actions. Delivery uses the global rolling hourly and 24-hour email limits and retries a failed SMTP attempt up to three times. If every attempt fails, connected dashboards display an error toast that remains visible until clicked. Sensorius records the state only after successful email delivery, preventing duplicate messages after a restart while still detecting a changed state after downtime.

Switch actions set absolute states, not toggle or invert commands. All actions
in one automation share the same condition groups. **To previous state** is
captured when an action actually changes a switch; if the switch is already at
the requested state, there is no new previous state for that action to restore.

To alternate two switch channels in one timer automation:

1. Disable the automation.
2. Put the channels in their normal baseline state manually. For example, set Green **On** and Yellow **Off**.
3. In the automation action rows, choose the state wanted during the timer window. For example, set Green **Off** and Yellow **On**.
4. Set **Restore Action** to **To previous state** for both rows.
5. Save and enable the automation.

With that setup, the timer window applies the action states, and the end of the
window restores the manually set baseline state.

For critical loads, test automations with harmless equipment first. A short
delay and hysteresis can prevent relay chatter when readings hover near a
threshold.

If the Astral fields are wrong, biodynamic timing, sunrise/sunset automations, and weather forecast placement may also be wrong.

##### Announce Actions

An **Announce** action speaks through the Sensorius hub's default audio output,
even when the dashboard is closed. A rule can announce on its own or alongside
switch, Alert, and Notify actions.

1. Open **General Settings > Notifications & Announcements > Announcements**, select
   **Female** or **Male**, and select **Save**. Use **Preview voice** to hear the selected voice in your
   browser and **Test host audio** to check the hub's speaker.
2. Open **Automations**, add an action, and select **Announce** under **Actors**.
   Use **Add item** under **What to announce** to build the message. Use the
   up and down arrows to set the speaking order and **×** to remove an item.
   Each action can contain up to 16 items.
3. Set the conditions, save, and enable the rule. For a daily example, import
   **Daily 8 AM announcement** from the **Automation Library**. It starts
   disabled and already contains the local date and time followed by
   “This is a test announcement.” Edit the time or message in the saved copy.

| Item | What it speaks |
| --- | --- |
| **Message** | The text you enter. |
| **Trigger details** | The condition, reading, or event that made the rule true, captured when it fired. For manual playback, it identifies the announcement as manually played. |
| **Sensor reading** | A selected metric from a selected sensor, in the hub's display units. Add one item per metric. A missing or stale reading is identified aloud. |
| **Switch state** | The current local state or last reported remote state of a selected channel. A command awaiting confirmation can still show the previous reported state. |
| **Local date and time**, **Location** | The current date and time in the configured Astral timezone, or the hub timezone if no Astral timezone is set, and the configured location name. |
| **Sunrise**, **Sunset**, **Daylight duration**, **Moon phase** | The selected Sun or Moon information. Sunrise, sunset, and daylight duration use the configured Astral location. |
| **Biodynamic calendar**, **Next lunar event**, **Next seasonal event** | The current biodynamic segment or the next available lunar or seasonal event. |
| **Today's forecast**, **Hourly forecast**, **Daily forecast**, **Severe weather alerts** | The selected forecast periods or active severe-weather headlines. Choose up to 24 hours or six future days. |
| **System status** | Free disk space, consecutive database write failures, sensor availability, or MQTT liveness. |

Sensor readings are considered stale after five minutes, or three configured
WeeWX update periods if that is longer.

**When it speaks.** A condition-based announcement plays once when its full rule
becomes true. It can speak again after the rule becomes false and then true
again. A condition that is already true at startup establishes a quiet baseline.
Matching calendar and severe-weather events can announce once per occurrence.
For a daily schedule, set **Time of Day** to **8:00 AM–8:01 AM** and select the
days you want. The hub checks its system clock, and playback is queued when it
enters the window. Equal start and stop times at 8:00 AM create an empty window.
Use **Calendar → Date/Time** for a single scheduled announcement.

**Manual playback.** Select the dashboard megaphone to play all enabled Announce
actions in saved group, rule, and action order. Manual playback uses current
data and leaves the automation's trigger state and schedule in place. The hub
plays one announcement at a time and inserts a 50 ms pause between items.
Playback errors are recorded in the hub log.

**Speech engines.** macOS tries its built-in `say` command and can fall back to
eSpeak NG. Windows, Linux, and Raspberry Pi use eSpeak NG. Sensorius runs
eSpeak NG at 150 words per minute. The Linux and Pi installers also supply
`aplay` for audio output, and Sensorius tries `paplay` first where it is available.
On Raspberry Pi, host playback starts with a quiet
tone to wake the audio output before speech. The language selected in
**Display > Language & Region** is used for sensor readings, sensor-only
trigger details, typed messages, and voice tests. Built-in sensor phrases are
localized offline. Custom messages use the text you enter. Other generated
items, including official severe-weather headlines, still use English speech.
See [voice announcement dependencies](setup.md#voice-announcement-dependencies)
for platform setup.

##### Before You Leave A Control Rule Enabled

For the On examples above, **To previous state** provides the return to Off.
Saving an enabled rule, or enabling a disabled rule with this restore setting,
first prepares the switch at the opposite state: Off for an On action. That
preparation operates the switch and must be confirmed by the device. If the
conditions already match, the action can then turn it On immediately.
An enabled automation owns its switch channel; disable it before manual tests.

These are Sensorius-controlled rules, including when the switch is on Nodus.
Sensorius must be running and able to communicate to apply changes. After
recovery, it checks the current conditions: if the On window has ended, the
saved Off restoration remains pending until Nodus reports Off. It does not
need to observe the exact end-of-window transition. A time window is not an
independent Nodus shutdown timer, and missed one-time Calendar events are not
replayed. **Leave at set state** would deliberately leave the switch On when
the condition ends, so it does not provide the return to Off in these examples.

##### Where Rules Are Saved

Automation rules are stored at
`/Users/<user>/Sensorius/automation_settings/automations.toml` on macOS or
`/home/<user>/Sensorius/automation_settings/automations.toml` on Linux. Use the
settings editor to change them. Rules found only in the former location show a
**Legacy - open and Save** marker; saving migrates that individual rule. See
[System Automations](automations.md) for persistence and compatibility details.

<a id="edit-locations-pane"></a>

### Edit Locations Pane

![Edit Locations pane](<../assets/screenshots/system-settings-edit-locations.png>)

The Edit Locations pane lists sensors and switches together.

Fields:

- **Device row label**: shows whether the row is a sensor or switch and shows its ID. Data comes from sensor and switch settings managers.
- **Location input**: updates that device's location. Sensor rows write to `sensor_settings/<sensor_id>/sensor.toml`; switch rows write to `switch_settings/<switch_id>/switch.toml`.
- **Save**: writes all non-empty location changes.

Locations should describe places people recognize: Greenhouse 1, West Bed, Seedling Bench, Main Pump, Hoop House, or Barn Weather Station.
After a location change is saved, Sensorius reloads the dashboard so existing
Sensor Group headings, the grouping of Switch Tiles, and the location filter
use the new value.

<a id="add-device-pane"></a>

### Add Device Pane

Use Add Device to onboard a factory-bootstrapped Nodus device or connect a
weather station. The pane contains **Nodus Device** and **Wireless Devices**.
Expand **Wireless Devices** for **Ecowitt Gateway**, **Universal Weather Node**, **AcuRite USB Console**,
**Davis Vue USB Console**, and **Oregon Scientific USB Console**. Each station
section expands and collapses independently.

The header shows whether the station is receiving fresh observations, waiting for data,
offline, or disabled. Disabling a station retains its historical readings.
Sensorius updates the labels when you enter **Add Device** or save a station.
See [USB console support](weather_adapters.md#additional-usb-consoles)
for supported hardware and configuration.
The descriptions below follow the same order.

<a id="nodus-device"></a>

#### Nodus Device

Use the instructions for the platform running Sensorius. Opening the dashboard
in a browser on another computer does not change the hub's onboarding method.

##### Nodus on Linux and Raspberry Pi

![Add Device Nodus pane: Linux/Raspberry Pi platform preview](<../assets/screenshots/system-settings-add-device-linux-rpi.png>)

On Linux and Raspberry Pi, Sensorius scans for the Nodus setup access point,
joins it, sends the bootstrap configuration, and restores the previous network.
A failed scan leaves Add disabled; confirm that the Nodus AP is broadcasting,
then use Retry. For Raspberry Pi deployments that onboard over Wi-Fi, use a
2.4 GHz network path. If the router combines 2.4 GHz and 5 GHz under one SSID,
ethernet on the Raspberry Pi is usually the most reliable setup. If Add Device
reports `network_control_not_authorized`, the Linux/Raspberry Pi service install
did not grant NetworkManager control; use the Operations guide to repair the
service authorization.

Sensorius reads the active Wi-Fi profile on the host from NetworkManager. The
profile can have a different name from the network SSID. If Add Device reports
missing Wi-Fi credentials, connect the host to the 2.4 GHz network the Nodus
should join and make sure NetworkManager has its password saved before trying
again.
When retrying a protected Nodus setup network, Sensorius can also reuse a saved
NetworkManager setup profile if its SSID and password match.

Before switching Wi-Fi, the page creates a resumable onboarding session. A
browser connected through the Pi's Wi-Fi may be temporarily unreachable while
the Pi joins the Nodus AP; progress polling resumes after the Pi restores its
previous network. Run Sensorius through `sensorius.service`, not a foreground
SSH process, during this transition.

##### Nodus on macOS

![Add Device pane on macOS with device setup expanded](<../assets/screenshots/system-settings-add-device-macos.png>)

macOS requires administrator authorization when an application changes Wi-Fi
networks programmatically and may request the administrator username and
password multiple times during one onboarding attempt. Even after the user
authorizes those changes, macOS can report stale or incomplete Wi-Fi state.
That makes automatic switching less predictable and less user-friendly than a
single manual network selection, so Sensorius deliberately leaves the Wi-Fi
change to the user.

Enter the exact 2.4 GHz home Wi-Fi SSID and the password for that SSID in Add
Device before changing networks. The SSID matters even when a router uses the
same password for separate 2.4 GHz and 5 GHz networks; select the 2.4 GHz
network because Nodus cannot join a 5 GHz-only SSID. Join the
`Nodus-<serial-number>` setup network in macOS Wi-Fi, then return to Sensorius
and click Add. A previously used Nodus may appear under Known Networks; a new
one may appear under Other.

Sensorius verifies the manual join using the `192.168.4.x` Wi-Fi address and
the Nodus `/itaot-meta` endpoint. It does not use `networksetup` to join,
inspect, or restore Wi-Fi because current macOS versions can report error
`-3900` or stale association state after a successful graphical join. After
bootstrap, rejoin the home network in macOS Wi-Fi if it does not reconnect
automatically. Ethernet is not required: when Wi-Fi is the Mac's only network
connection, keep Sensorius open at `http://127.0.0.1:8000`; the Nodus AP
disappears after bootstrap and macOS can then reconnect to the home network.
Sensorius waits for the MQTT handshake and the Nodus retries its broker
connection until the Mac is reachable. If the AP disappears before its HTTP
response reaches Sensorius, Add Device reports that the response was lost and
continues waiting for the correlated MQTT hello instead of immediately
declaring failure.

##### Shared Nodus Fields and Status

- **Scanning for Nodus_Setup**: Sensorius scans for the Nodus setup access point.
- **Connected to Nodus setup AP**: confirms Sensorius or the host joined the Nodus setup network.
- **Bootstrap sent to Nodus**: confirms Wi-Fi and broker bootstrap information was sent.
- **Sensorius rejoined your Wi-Fi**: confirms the hub returned to the normal network.
- **Waiting for Nodus to reboot and connect**: waits for the Nodus device to reboot, join Wi-Fi, connect to MQTT, and send its hello/config result.
- **Retry**: retries the current onboarding session.
- **Add**: starts onboarding after the platform-specific setup steps are complete.

The legacy `Nodus_Setup` and `Nodus-Setup` names remain supported. When
onboarding reaches Device Online, Sensorius automatically reloads the dashboard
so the newly discovered Sensor Group, Sensor Tiles, and Switch Tiles appear
without a manual browser refresh.

<a id="weather-station"></a>

#### Wireless Devices

The AcuRite, Davis Vue, and Oregon Scientific USB sections have a status message
at the bottom left and **Test** / **Save** buttons on the right. Select **Enable**
to make **Test** available. Test requests fresh data using the entered settings
and shows a success or failure toast. It does not save settings or readings;
select **Save** separately to apply the configuration and start acquisition. A
new USB console appears on the dashboard after its first valid report identifies
the station. A successful test confirms a decoded console reply, while outdoor
sensor freshness is reported separately.

<a id="ecowitt-gateway"></a>

##### Ecowitt Gateway

![Add Device Ecowitt Gateway pane](<../assets/screenshots/system-settings-add-device-ecowitt.png>)

Ecowitt Gateway pairs discovery results with their settings in two columns on
wider screens. Narrow screens stack each pair.

- **GW1100 / GW1200 / GW2000 / GW3000 URL**: the gateway base address, such as
  `http://192.168.1.100` or a local hostname. Do not include a path,
  credentials, query, or fragment.
- **Find Devices** queries the gateway for registered sensors and their reporting
  status. It checks all inventory pages advertised by the gateway, or the first
  two pages on older firmware. GW1200 gateways also list registered AC1100 smart
  plugs, including offline plugs.
- **Discovered GW Sensors** has a weather row and a soil row. Each places
  discovered devices beside its retrieval interval. Both intervals range from
  60 through 3600 seconds. The soil interval defaults to 1800 seconds.
- **Discovered Switches** pairs the AC1100 list, including offline plugs, with
  the shared **Switch Query Interval**. The interval ranges from 15 through 60
  seconds and defaults to 30. AC1100 support requires a GW1200.
- Use the checkboxes to choose any combination of discovered weather sensors,
  WH51 or WH52 soil probes, and smart plugs. Sensorius checks devices on first
  discovery and remembers your choices after you save. Use Sensorius or another
  Nodus for additional soil sensors or smart plugs.
- Select **Enable** and choose **Save Gateway** to revalidate the gateway and
  apply the selections.
  Sensorius uses the ID reported by each Ecowitt device. For example, an outdoor
  array with ID `12924` appears as `Ecowitt-12924`.
- Clear **Enable** and choose **Save Gateway** to stop polling and block plug commands.

The gateway can report some weather measurements, such as outdoor temperature or
wind, as a single value shared among multiple registered sensors. Sensorius
stores a shared value when all of its possible registered sources are selected.
Built-in gateway readings are also collected.

After you save, Sensorius adds the selected weather station, soil probes, and
smart plugs to the dashboard and starts a background retrieval of the latest
weather and soil readings and plug status. Ecowitt returns the latest data it
has received from each sensor. A sensor that has yet to report can supply its
first reading on a later poll.

Pair the soil probes with the Ecowitt gateway before choosing **Find Devices**.
Each saved probe gets its own dashboard row and reading history. WH51 reports
soil moisture. WH52 reports soil moisture, temperature, and electrical
conductivity. Sensorius stores these as `Soil Moisture` (%), `Soil Temp_C` (°C),
and `Soil EC` (mS/cm). When the gateway supplies a probe voltage, Sensorius
also stores `Battery Voltage` (V) in that probe's history. The upright battery
gauge fills from empty at 1.20 V to full at 1.60 V. The gauge and row-title icon
use the same colors, from green through light green, light orange, orange, and
red as voltage drops. The row icon is gray when the latest reading lacks a voltage.
WH52 identification requires gateway firmware that
provides the `ch_ec` live-data block. If a probe is offline at discovery, its
model can update once the gateway reports its measurements. Saving the probe
selection starts new soil readings under the individual probe IDs. Historical
soil channel readings remain in the weather station's history.
[Ecowitt LAN live-data documentation](https://doctest.ecowitt.net/gw-http-api/live-data)

On upgrade, Sensorius migrates known Ecowitt device settings, active database
history, and saved automation and graph references. If a legacy weather station
has no saved outdoor array ID, run **Find Devices** and **Save Gateway** once the
array appears in discovery. A gateway supplying only gateway measurements keeps
its gateway identity. Home Assistant discovery retains existing entity IDs and
updates their state and command topics. Existing database backups and exported
archives are snapshots of their original IDs.

Configure the Ecowitt gateway on the same trusted LAN first. A DHCP reservation
is recommended. For an Ambient Weather WS-2000 outdoor array, use a North
American 915 MHz GW1200 and confirm that the gateway has registered the
WH65/WS69-class array in the Ecowitt app before adding it to Sensorius. The
WS-2000 console and GW1200 receive the outdoor array independently; Sensorius
connects to the GW1200, not to the Ambient console. Sensorius accepts metric or
imperial gateway display units and normalizes stored metric semantics. The
local API's unit tags are authoritative;
gateway-local unit settings can differ from Ecowitt app display preferences.
Sensorius normalizes wind speed into its canonical mph metric, while wind
direction drives the compass and 6/24-hour wind roses. As with WeeWX, that
combined Sensor Tile's current reading and statistics show wind speed. Weather ingestion
is read-only; Sensorius does not change Wi-Fi, sensor registration, calibration,
rain settings, MQTT, firmware, weather-service configuration, or gateway units.

Pair each AC1100 with the GW1200 using Ecowitt first, then choose **Find Devices**,
check the plugs you want to use, and select **Save Gateway**. Selected plugs appear
in the normal dashboard switch cards. Clearing a plug and saving stops status
polling and commands for that plug while keeping its settings and event history.
The card uses the plug's discovery ID, for example `Ecowitt-2257`.

Open the switch settings gear to set its location and **Switch name** (default
**Plug**). As with Nodus and Raspberry Pi switches, the title shows the device ID.
The **Switch** column and the automation picker show the saved switch name.
Renaming the plug keeps its channel ID and event history, so automations saved
with that channel ID still target the same plug. Manual toggles are blocked
while an enabled automation owns the plug.

Sensorius does not send a relay command at startup. Until a successful status
query, the dashboard shows **Unknown / Awaiting status**. After a user or
Sensorius automation command, status is queried every two seconds, up to five
attempts. The dashboard waits for a relay status even if the command reply is
empty or the first status query fails. Only confirmed relay states enter the
event list. Periodic queries also record observed changes made using the plug
button or Ecowitt app. Changes that happen entirely between queries cannot be
recovered. Offline plugs retain their last confirmed state and reject commands.
A command confirmation failure is reported instead of assuming the relay changed.

Plug definitions persist at
`/home/<user>/Sensorius/switch_settings/ecowitt-<plug-id>/switch.toml`
on Linux or `/Users/<user>/Sensorius/switch_settings/ecowitt-<plug-id>/switch.toml`
on macOS. Discovery preserves user labels, locations, and channel identities.
Existing saved plugs survive rediscovery; an unpaired plug becomes unavailable.
This integration has simulated API coverage; physical GW1200/AC1100 verification
is still required.

GW1200 support is tested against Ecowitt's generic LAN API schema. Because the
Ambient-branded WH65B hardware response has not yet been captured, verify the
outdoor temperature, humidity, wind, traditional rain, solar/light, and UV
readings after installation. Report any missing or mislabeled value together
with the gateway firmware version; do not include Wi-Fi credentials or weather
service keys. The read-only `/ecowitt/status` response includes `live_metrics`,
the normalized metric names accepted during the most recent discovery or poll.

<a id="universal-weather-node"></a>

##### Universal Weather Node

Universal Weather Node (UWN) brings compatible sub-GHz radio sensors into
Sensorius. Use it for devices such as an outdoor weather array, a rain gauge,
or a soil moisture probe. UWN receives the radio packets and makes each
sensor's readings available to Sensorius over HTTP on the local network.

| Device | Connection to Sensorius |
|---|---|
| Nodus sensor or switch | Connects to Wi-Fi and exchanges readings or switch commands through MQTT. |
| UWN-connected sensor | Transmits weather readings over sub-GHz radio to the UWN. Sensorius reads those measurements from the UWN over the LAN. |

For 915 MHz installations in the U.S. and Canada, use a UWN with a 915 MHz
antenna. In the UWN web interface, choose **USA / Canada — 915 MHz** under
**Settings → Sources → Wireless receiver → Region (radio band)**. Match the
sensor's region and protocol to the receiver. The firmware documents 915 MHz
reception for compatible Fine Offset / Ecowitt models and Davis Vantage Pro2 /
Vue transmitters. Davis uses its own receiver mode. Check the model and mode
details before combining sensors on one node. [UWN wireless sensor compatibility](https://github.com/franzenhof/universal-weather-node/blob/main/docs/wireless-sensors.md#usa--canada-915-mhz-experimental)

1. In UWN, confirm that each sensor is reporting, then mark it **Mine**. This
   gives each sensor the stable `internalId` Sensorius uses during discovery.
2. In Sensorius, open **General Settings → Add Device → Wireless Devices →
   Universal Weather Node**. Enter the node's LAN URL, such as
   `http://weathernode.local`, and choose **Find UWN Sensors**.
3. Select the sensors to import and set **Data Retrieval Interval**. Sensorius
   fetches readings every 60 seconds by default. Check **Enable UWN Polling**
   and choose **Save UWN Sensors**. Each selected sensor gets its own dashboard
   row, and Sensorius requests the latest readings in the background. The row
   shows measurements once a supported reading arrives. Historical readings
   use the same sensor ID.

Sensorius displays each sensor as `UWN-<ID>`. It uses the full UWN `internalId`
when it has six or fewer characters and the last six characters for longer
IDs. For example, `L12ABCD` appears as `UWN-12ABCD`. The ID stays the same if the
radio address changes and the sensor is re-bound to its existing entry in UWN.

After discovery, expand **Node Settings** below the setup grid to change the
node's measurement cycle or units. The measurement cycle controls when UWN
evaluates its values for the REST API and other outputs. Wireless sensors
transmit on their own schedules. Enter the node's `admin` password and choose
**Apply Node Settings** to save firmware settings.
The password is used for that request only. Sensorius can poll without it.
To pause collection, clear **Enable UWN Polling** and save. Historical readings
remain available.

<a id="acurite-usb-console"></a>

##### AcuRite USB Console

![Add Device AcuRite USB Console pane](<../assets/screenshots/system-settings-add-device-acurite.png>)

Open **General Settings > Add Device > Wireless Devices > AcuRite USB Console**. Choose your console
family, optionally enter its USB serial, select the retrieval interval, select
**Enable**, and choose **Save**. Supported profiles include 01536-RX/06056, 01025, 01035,
01036/01092/06006, 01525 and 02032/02033/01093/06037. Select mode 4 on consoles
with a USB mode setting; the 01536 family uses it automatically. Connect the console
to the Sensorius host and close other applications reading its USB interface,
including WeeWX or PC Connect. Recheck a manually selected USB mode after power
loss; Sensorius does not change the console mode. Leave the USB serial number
blank for one console, or specify it when multiple consoles are attached.

USB requests follow the configured retrieval interval. Alternating weather fields
may need two retrievals to arrive; the same interval also controls saved snapshots.
USB consoles appear as separate stations on the Sensorius dashboard after their
first readings are saved. The dashboard adds the metrics on its next live update,
normally within 15 seconds. Sensorius and Caelus show the final six characters
of long weather station UUIDs and keep the complete IDs in settings and history.
For example, `ACURITE-B6A529FFB882C4F` displays as `ACURITE-882C4F`.
**Disable** retains console settings and history. Use the current platform
installer for USB dependencies and permissions. See [AcuRite USB](acurite_usb.md)
for setup, supported fields and physical-validation limitations.

<a id="davis-vue-usb-console"></a>

##### Davis Vue USB Console

Open **General Settings > Add Device > Wireless Devices > Davis Vue USB Console**.
Use a Vantage Vue console with a compatible USB serial datalogger and one Vue
ISS transmitter. Enter the USB datalogger’s serial port, match the console baud
rate, set the retrieval interval, and select **Enable** and **Save**. Enable is
unavailable until the serial port contains a nonblank value. Clearing the port
unchecks Enable and disables Test without changing saved settings.
Leave the console’s setup screens and close WeatherLink, WeeWX, and other serial
readers. Outdoor readings appear after reception progress is verified.

<a id="oregon-scientific-usb-console"></a>

##### Oregon Scientific USB Console

Open **General Settings > Add Device > Wireless Devices > Oregon Scientific USB
Console**. Connect a supported WMR100-family console and close WeeWX or other
USB readers. Select the console model, set the snapshot interval, and select
**Enable** and **Save**. Leave the USB serial number blank for one
console, or specify it when several are attached.

USB reports arrive continuously; the snapshot interval controls saved weather
snapshots. Sensorius uses native HID on macOS and Windows and libusb on Linux
and Raspberry Pi. WMR200, WMR300, and other Oregon protocols are not supported.

<a id="halt-or-remove-device-pane"></a>
<a id="device-maintenance-pane"></a>

### Device Maintenance Pane

In **General Settings**, open **Device Maintenance** to update, halt, or
remove devices. Expand the section for the action you want to take. For
**Halt Device** and **Remove Device**, select at least one device and check
the acknowledgement to enable the action.

<a id="update-device-pane"></a>

#### Update Device

![Update Device expanded in the Device Maintenance pane](<../assets/screenshots/system-settings-update-device.png>)

Use Update Device for Nodus over-the-air (OTA) firmware packages.

OTA has been verified for Nodus packages targeting `pico2w` and `xesp32s3`.
Packages must declare the correct target platform; Sensorius blocks updates
when the package target does not match known device metadata. For Pico 2 W,
avoid large single-file compiled updates: command-line OTA testing showed a
Nodus-side memory allocation failure while transferring an `app.mpy` larger
than about 50 KB.

cPyNodus III package folders use signed `nodus-ota/v2`. Sensorius displays
them as authenticated only after verifying `manifest.sig` with an
operator-installed trusted public key. Existing cPyNodus II `nodus-ota/v1`
package folders remain supported without a cPyNodus II firmware change.

Future Sensorius releases may accept zip uploads, but the current OTA workflow
expects the package folder produced by `cPyNodus_II` or `cPyNodus_III`.

Fields and controls:

- **Package Folder**: local OTA package folder produced by `cPyNodus_II` or
  `cPyNodus_III`, selected from the Sensorius host.
- **Package summary**: package inspection status, protocol, authentication
  state, and signing key ID after selection or inspection.
- **Package Path**: absolute path to a package on the Sensorius host.
- **Inspect Package**: reads package metadata and validates that Sensorius can use it.
- **Concurrent Updates**: number of devices to update at once. Options are numeric values from 1 to 4.
- **Device list**: Nodus devices available for update.
- **Refresh Devices**: reloads the device list.
- **Job panel**: active update status and progress.
- **Job history**: recent update result information.
- **Cancel Job**: cancels an active update job when available.
- **Update Devices**: starts an OTA update for selected devices after a valid package and target selection are available.

Only update devices when power and network are stable.

After prepare, `Nodus OTA mode booting...` may remain visible for up to 150
seconds while the device reboots and reconnects. Routine connection failures
during this interval are expected and are not shown. Sensorius makes up to
three attempts per file and stops one device update after 30 minutes. If OTA
mode does not start or those limits are exhausted, Sensorius requests OTA abort
and reports a concise recovery message.

<a id="halt-devices"></a>

#### Halt Device

![Halt Device expanded in the Device Maintenance pane](<../assets/screenshots/system-settings-halt-device.png>)

**Halt Device** lists Nodus devices that support halting. **Halt Selected** stops the
application and syncs its filesystem while holding current relay outputs. Wait
for each device to confirm it has halted before unplugging it. If a device goes
offline, times out, or reports an error, do not assume the halt completed.
Halt preserves Sensorius settings and history. Power cycle or reset the Nodus
to resume operation.

<a id="remove-devices"></a>

#### Remove Device

![Remove Device expanded in the Device Maintenance pane](<../assets/screenshots/system-settings-remove-device.png>)

Use **Remove Device** when a sensor or switch should no longer appear in Sensorius.

1. Expand **Remove Device** and select the devices to remove. Discovered
   devices and devices with saved settings appear first. Devices known only
   through saved history, and any additional last-seen times, follow without
   clearing your selection.
2. Check **I understand this deletes settings and data**.
3. Click **Remove Selected** and follow the progress in the toast. It shows
   which step is running. For a remote device, Sensorius waits for the MQTT
   broker to acknowledge clearing retained entries before deleting settings
   and history. If the broker cannot confirm the cleanup, check its connection
   and retry. Removing a Nodus device also removes the sensors, switches, and
   switch channels linked to it in discovery or saved records.

A device that remains connected may reappear after removal. Disconnect it or
change its connection settings if it should remain absent. To use it again,
reconnect it or follow **Add Device**.

Before removing a device, update any automations, Home Assistant dashboards, farmOS expectations, or written operating procedures that depend on it.

<a id="integrations-pane"></a>

### Integrations Pane

General Settings presents Home Assistant, WeeWX, and FarmOS under the
**Integrations** menu item. Each integration is an independently expandable
block. Scroll the right pane vertically when the expanded blocks exceed the
available height.

<a id="farmos"></a>

#### FarmOS

![FarmOS integration pane](<../assets/screenshots/system-integrations-farmos.png>)

Fields and selectors:

- **Enabled**: turns farmOS export on or off. Options are **No** and **Yes**.
- **Verify TLS**: verifies the farmOS HTTPS certificate. Options are **Yes** and **No**. Leave Yes unless you are testing a private certificate.
- **Base URL**: farmOS site URL, such as `https://farmos.example.com`.
- **Log Bundle**: farmOS log bundle name. Default is `observation`.
- **Access Token (optional)**: static token, if you use token-based auth.
- **Client ID**: OAuth client ID. Default is `farm`.
- **Client Secret**: OAuth client secret.
- **Username**: farmOS username for password-based auth.
- **Password**: farmOS password for password-based auth.
- **Show** buttons: temporarily reveal hidden secret fields in the browser.
- **Test Connection**: calls the farmOS test endpoint and reports success or the last error.
- **Save**: writes the `[FarmOS]` settings.

farmOS export listens for new readings written by Sensorius. Check the FarmOS status if exports stop; it reports enabled state, queue depth, token state, and last error.

<a id="home-assistant"></a>

#### Home Assistant

![Home Assistant integration pane](<../assets/screenshots/system-integrations-home-assistant.png>)

Fields and selectors:

- **Enabled**: turns Home Assistant integration on or off. Options are **No** and **Yes**.
- **Broker**: Home Assistant MQTT broker hostname or IP.
- **TLS Enable**: whether to use TLS for the Home Assistant broker. Options are **No** and **Yes**.
- **Port**: broker port, from 1 to 65535.
- **Username**: MQTT username if required.
- **Password**: MQTT password if required. Stored through Sensorius secret obfuscation.
- **Show**: temporarily reveals the password in the browser.
- **Save**: writes the `[HomeAssistant]` settings.

Expected flow: configure the broker, enable the integration, let Sensorius publish retained discovery topics, then let Home Assistant observe sensors and switches through MQTT.

<a id="weewx"></a>

#### WeeWX

![WeeWX integration pane](<../assets/screenshots/system-integrations-weewx.png>)

Fields and selectors:

- **MQTT Interface**: enables or disables WeeWX MQTT ingest. Options are **Disabled** and **Enabled**.
- **Runtime state**: shows whether Sensorius is receiving WeeWX data, the latest sample, age, and offline timing.
- **WeeWX Database**: read-only database path, normally `/var/lib/weewx/weewx.sdb` for a WeeWX host.
- **Sensorius Sensor ID**: sensor ID Sensorius uses for WeeWX readings. Default is `weewx-station`.
- **MQTT Topic Filter**: MQTT subscription filter for WeeWX messages. Default is `weewx/#`.
- **Update Period Seconds**: expected update period, from 15 to 3600 seconds.
- **Sensorius Broker**: read-only broker host and port used by Sensorius.
- **Save**: writes the `[WeeWX]` settings and creates WeeWX sensor settings if needed.

When WeeWX runs on the same host and `/etc/weewx/weewx.conf` or
`/home/weewx/weewx.conf` is readable, Sensorius records the active station
model in the WeeWX station sensor settings. The Sensor Settings **Sensor Info**
pane shows it as `Station: <model>`.

The WeeWX station title also shows outdoor sensor battery status when WeeWX
supplies `outTempBatteryStatus`: green means OK, red means low, and gray means
unknown or offline. This is a status flag, not a remaining battery percentage.
Sensorius accepts the flag in MQTT JSON packets or individual field topics,
and from the local WeeWX archive when archive ingest is enabled.

If the MQTT topic changes, Sensorius applies the subscription update live when
MQTT ingest is running. If MQTT ingest is not running, the saved setting applies
when MQTT ingest starts.

<a id="advanced-pane"></a>

### Advanced Pane

![Advanced settings pane](<../assets/screenshots/system-settings-advanced.png>)

Advanced settings affect startup, logging, and stored data. Change them only when you understand the impact.

<a id="database"></a>

#### Database

- **Auto-archive** turns on daily and weekly SQLite archives. At midnight,
  Sensorius backs up the day that just ended. At midnight ending Sunday, it
  combines the completed Monday–Sunday week, verifies the result, and removes
  the covered daily files. Weekly archives stay on the hub until you remove them.
- **Maximum Days of Data (30-365)** sets how much history stays in the active
  database. With auto-archiving enabled, expired records stay active if their
  weekly archive cannot be verified.
- **Weekly Archive Destination** offers three choices. **Local only** keeps
  weekly files on the hub. **Synced folder** copies them to a folder managed by
  your cloud storage app. Use **Choose Folder** on the Sensorius host when the
  picker is available, or enter the folder's absolute path on that host.
  **SFTP** copies weekly files to a server or NAS. Enter a URL such as
  `sftp://backup@server/sensorius` and use **Test SFTP** beside the path to check
  the service account's connection. Select **Save** to apply your settings.
- **Renew Database** creates a full SQLite rollback snapshot and starts an empty
  active database. Weekly archives stay available in Graphum. With auto-archiving
  enabled, Sensorius also preserves the current day's recorded history in staging.

On wide screens, the top row shows storage information, retention, and
**Renew Database**. Auto-archive and the weekly destination appear in the
second row, along with the latest weekly file and copy status. For offsite recovery or full snapshot restore, see
[Database backups and recovery](operations.md#backups).

<a id="debug"></a>

#### Debug

- **SENSORIUS_FILE_LOG**: enables file logging when checked.
- **SENSORIUS_LOG_LEVEL**: logging detail. Options are **DEBUG**, **INFO**, **WARNING**, **ERROR**, and **CRITICAL**.
- **SENSORIUS_DEBUG_MODULES**: module-specific debug checkboxes. Options are loaded from the app's advanced status endpoint.
- **Save**: writes only the Debug section.

<a id="start-up"></a>

#### Start-up

- **Auto-start Sensorius on login**: creates or removes an auto-start entry for Sensorius.
- **Auto-start scope**: **User-level (default)** starts for the current user. **System-level** is for system service style installs and may require elevated permissions outside the web UI.
- **Save**: writes only the Start-up section.
- **Restart System**: the red button at the bottom left restarts the Sensorius service, then reloads the dashboard when a new app instance responds. It is enabled only when the running instance belongs to an enabled automatic service: a system or user systemd service on Linux, a launchd service on macOS, or a Sensorius boot/login scheduled task on Windows. A manual launch or a Windows Startup-folder entry alone does not enable it. The operating system must allow the service account to restart its service/task; permission failures are shown in the pane. This restarts Sensorius, not the computer.

<a id="sensor-settings"></a>

## Sensor Settings

Open Sensor Settings from the gear in a Sensor Group heading when you need to
organize a sensor, choose which Sensor Tiles appear on the dashboard, calibrate
readings, or check device health.

### Sensor Settings Pane

![Sensor Settings with Location and Metric Tile Style above Display Metrics](<../assets/screenshots/sensor-settings-display-metrics.png>)

Fields and selectors:

- **Location**: the practical place where the sensor is installed, such as Greenhouse, Seed Rack, Bed 2, Propagation Tent, or North Field. This is saved in that sensor's `sensor.toml` and is also used by the dashboard, location editor, and automation selector labels.
- **Metric Tile Style**: to the right of Location, choose **Theme**, **Chrome**, **Brass**, or **Mahogany & Brass** for all tiles on this sensor. Theme keeps the current appearance; the other finishes add round metal gauge bezels with matching metal faces and inset graph panels, with a wood panel for Mahogany & Brass. Gauge zones, graph data colors, and the **24Hr Graph → 6Hr Graph → Gauge** click cycle stay the same. The sensor row title uses the same finish. Click **Save** to keep the choice.
- **Display Metrics**: drag a card by its handle, or focus the handle and use the arrow keys. Its **Gauge**, **6Hr Graph**, or **24Hr Graph** style moves with it. Desktop shows six cards per row. The first six cards form the Pick 6 summary.
- **Circled ×**: closes Sensor Settings and returns to the dashboard.
- **Restart Device**: appears for devices that support remote restart, such as supported Nodus devices. It sends a restart request to the device.
- **Save**: saves the layout in the sensor's `sensor.toml`. For Nodus sensors,
  Sensorius sends changed values for the first six metrics and styles one at a
  time and waits for each confirmation. A toast follows the current stage of
  any Sensor Settings save and shows the field and total during Nodus writes.
  Nodus owns those six slots. Any
  additional cards use the hub's saved order and styles. Weather stations keep
  their entire layout on Sensorius.

Use clear location names. They are visible to nontechnical users and make later automation rules easier to understand.

Metric slot order is authoritative in **Pick 6** mode: Metric 1 is the leftmost Sensor Tile and Metric 6 is the rightmost. Display Style 1 applies to Metric 1, Display Style 2 to Metric 2, and so on. Saving these fields is the supported way to make a dashboard order or display style persistent.

<a id="tile-style-examples"></a>

### Tile Style Examples

The four finishes use the same readings, gauge zones, and graph colors:

- **Theme** follows the selected dashboard theme.
- **Chrome** adds a silver metal background and raised metal bezels around gauges and inset graph panels.
- **Brass** uses warm gold metal, matching gauge faces, and rivets around the gauge and graph bezels.
- **Mahogany & Brass** combines a dark wood background with brass trim and contrasting cream text. Sensor gauges use brass faces; switch tables and event graphs have brass frames.

Automation-enabled switch state cells use a darker version of the selected metal face: silver for Chrome and brass for Brass or Mahogany & Brass. Theme keeps its light green automation highlight.

Click or tap a highlighted **State** cell to see every automation with an action
for that switch channel, including disabled automations. Select an automation
to open its settings. When the cell is unhighlighted, use **On/Off** to control
the switch manually.

Theme, Chrome, and Brass are sensor tiles;
Mahogany & Brass is a switch location card. Click an image to see it at full size.

<table>
  <thead>
    <tr>
      <th width="25%" scope="col" valign="top" style="text-align:center;border-bottom:0;">Theme</th>
      <th width="25%" scope="col" valign="top" style="text-align:center;border-bottom:0;">Chrome</th>
      <th width="25%" scope="col" valign="top" style="text-align:center;border-bottom:0;">Brass</th>
      <th width="25%" scope="col" valign="top" style="text-align:center;border-bottom:0;">Mahogany &amp; Brass</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td width="25%" valign="top" style="vertical-align:top;border-top:0;"><a href="../assets/screenshots/metric-tile-style-theme.png"><img src="../assets/screenshots/metric-tile-style-theme.png" alt="Live Theme temperature graph tile" width="100%" style="display:block;margin:0 auto;"></a></td>
      <td width="25%" valign="top" style="vertical-align:top;border-top:0;"><a href="../assets/screenshots/metric-tile-style-chrome.png"><img src="../assets/screenshots/metric-tile-style-chrome.png" alt="Live Chrome pressure gauge with a silver metal face and round bezel" width="100%" style="display:block;margin:0 auto;"></a></td>
      <td width="25%" valign="top" style="vertical-align:top;border-top:0;"><a href="../assets/screenshots/metric-tile-style-brass.png"><img src="../assets/screenshots/metric-tile-style-brass.png" alt="Live Brass light intensity graph with an inset panel and riveted gold frame" width="100%" style="display:block;margin:0 auto;"></a></td>
      <td width="25%" valign="top" style="vertical-align:top;border-top:0;"><a href="../assets/screenshots/switch-tile-style-mahogany-brass.png"><img src="../assets/screenshots/switch-tile-style-mahogany-brass.png" alt="Live Mahogany and Brass switch card with a wood background and brass table and event graph frames" width="100%" style="display:block;margin:0 auto;"></a></td>
    </tr>
  </tbody>
</table>

### Sensor Calibration Pane

![Sensor calibration pane](<../assets/screenshots/sensor-settings-device-calibration.png>)

The Sensor Calibration pane adjusts the selected physical device. It is meant for cases where one sensor is consistently high or low compared with a trusted reference.

Common fields and controls:

- **Sensor ID**: the Sensorius identifier for this sensor.
- **Device**: device type or label from local settings or Nodus metadata.
- **Location**: the sensor location from Sensor Settings.
- **Ambient Temperature Offset (C)**: correction added to the ambient temperature channel on APVPD-style devices.
- **Ambient RH Offset (%)**: correction added to the ambient relative humidity channel on APVPD-style devices.
- **Altitude Calibration / Offsets** shows the numeric offsets available for the sensor. Each metric name appears above its offset in a two-, three-, or four-column row.
- **Calibrate Plant Sensor**: runs the APVPD plant-sensor calibration routine when the device supports it.
- **Calibrate pH 4.0 / 7.0 / 10.0**: soil-sensor pH buffer calibration buttons. Use the matching buffer solution and wait for the probe to stabilize before applying.
- **Soil Offsets** shows manual offsets for soil moisture, temperature, pH and electrical conductivity in four columns.
- **Derived Soil Metrics** lets you tune the moisture thresholds, temperature
  thresholds and weights, and supported 7-in-1 nutrient targets and weights.
  With compatible Nodus firmware, each probe shows its latest readings above
  the thresholds, weights and targets. Saving a metric group sends changed
  fields to Nodus one at a time. If a save stops partway through, reopen Calibration to check which fields
  were saved. Use the existing **Soil Offsets** controls to correct probe readings.
- **Apply Device Calibration**: saves the device calibration. For Nodus devices, the command is sent to the device and the local settings shadow is updated.

![Soil sensor calibration pane with offsets and the moisture deficit, stress, and fertility settings expanded](<../assets/screenshots/sensor-settings-soil-calibration.png>)

Temperature corrections follow the selected Units, including ambient, plant
system-calibration results, and soil temperature offsets. An offset is a temperature
difference: **+1.8°F correction equals +1°C**, without adding or subtracting 32.
System-calibration previews convert readings and correction statistics for display;
the computed corrections remain Celsius when applied. The automatic plant
calibration routine continues to run in the device's native units.

**System Altitude** displays feet or meters and is read-only in calibration. Edit
it in General Settings > Astral, then apply device calibration. Sensorius stores
altitude in meters and sends meters to Nodus. Device-native Nodus calibration and
automation screens continue to use their own units; Sensorius' display preference
does not change the firmware.

For an AcuRite USB station, Sensor Calibration provides outdoor **Temperature**
and **Rel-Humidity** offsets plus read-only **System Altitude**. Corrections
apply before storage, including Fahrenheit and derived humidity/VPD metrics.
Altitude changes in General Settings apply at the next stored snapshot.
**Station Pressure** is the uncorrected local pressure; **Baro-Pressure** is the
altitude-corrected sea-level value. Existing history stays unchanged. See
[AcuRite calibration](acurite_usb.md#sensor-calibration-and-pressure).

Calibration data comes from the sensor's `Calibration` section, Nodus metadata, and device-specific calibration endpoints. Apply small changes, then watch the dashboard and graphs to confirm the readings now track your trusted reference.

### System Calibration Pane

![System calibration pane](<../assets/screenshots/sensor-settings-system-calibration.png>)

System Calibration compares multiple temperature/RH sensors to a reference sensor over recent history.

Fields and selectors:

- **Choose reference sensor**: the trusted sensor used as the baseline. Options come from sensors that report temperature and relative humidity.
- **Cal Range (hours)**: the history window used for comparison. Options are numeric values from 24 to 72 hours.
- **Use**: checkbox for each candidate sensor. Checked sensors are included in the preview and apply step.
- **Sensor ID**: candidate sensor name.
- **Delta Temp (C)**: previewed temperature correction needed to align with the reference.
- **Delta RH (%)**: previewed relative-humidity correction needed to align with the reference.
- **Preview Calibration**: calculates corrections from stored readings without applying them.
- **Apply Calibration**: applies the previewed corrections. It is disabled until a valid preview is available.

This tool reads historical samples from the SQLite database. It works best when sensors have been near each other long enough to collect comparable data.

Reference sensor choices load when you open **System Calibration**. If loading fails, reopen that pane to retry.

For the best calibration results:

1. Make sure the Nodus sensors have been added to Sensorius.
2. If possible, place a trusted temperature and relative-humidity gauge with the Nodus sensors. A gauge that records 24-hour minimum, average, and maximum values is especially useful.
3. Before deploying the Nodus sensors to their final locations, place them together in an area that experiences meaningful variation, ideally about 10 C of temperature change and 10 percentage points of relative-humidity change within 24 hours.
4. Allow Sensorius to collect temperature and relative-humidity data from the Nodus sensors for at least 24 hours and up to 72 hours.
5. After at least 24 hours, compare each Nodus sensor's 24-hour minimum, average, and maximum values with the trusted gauge. If you do not have a trusted gauge, compare the temperature and relative-humidity graphs and choose the Nodus sensor that appears to provide the best representation as the reference.
6. Select the reference sensor, check each additional sensor that you want to calibrate, and click **Preview Calibration**. Review the corrections, then click **Apply Calibration**.

### Sensor Info Pane

![Sensor information pane](<../assets/screenshots/sensor-settings-device-info.png>)

The Sensor Info pane is a health and diagnostics view. Statistics load when you open this pane, so opening Sensor Settings does not wait for historical counters. A loading message appears until they are available; **Clear** becomes available after loading. If loading fails, reopen Sensor Info to retry.

Fields shown:

- **IP Address**: the last known device IP address from Nodus metadata or runtime network information. Local sensors may show Unknown.
- **Broker**: MQTT broker the remote device is using, when known.
- **Broker Status**: remote broker connection status, when reported.
- **Last 24hr offline events**: offline transitions recorded during the last 24 hours.
- **Uptime since last offline event**: time since the latest offline event, or since you cleared local counters.
- **Last offline event time**: timestamp of the last offline event.
- **Last packet received**: age or timestamp of the most recent packet from the sensor.
- **Data packets received**: packet count known to Sensorius.
- **Clear**: clears the browser-side display baseline for these counters. It does not delete historical database rows.

Use this pane when a sensor appears stale, missing, or unstable.

<a id="switch-settings"></a>

## Switch Settings

Switches control things such as pumps, fans, lights, valves, heaters, vents, and other relay-driven equipment. A switch may be a local Raspberry Pi relay board or a remote Nodus switch. Sensorius presents both through the same dashboard and settings screens.

Switch state changes are stored as switch events. These events are available for dashboard state, recent-event lists, full-screen graph overlays, and automation review.

Open Switch Settings from the gear in a switch-device heading when you need to
label its Switch Tiles, set the switch location, or check switch health. Create
and edit rules separately under **General Settings > Automations**.

### Switch Settings Pane

![Switch Settings with channel labels and the Mahogany & Brass Switch Tile Style selected](<../assets/screenshots/switch-settings-channels.png>)

Fields and controls:

- **Location**: where the switch device or relay box is installed. This is saved in `switch_settings/<switch_id>/switch.toml` and is shown on the dashboard and location editor.
- **Channel label for switch_N**: friendly label for each channel, such as Exhaust Fan, Irrigation Pump, Heat Mat, North Vent, or Lights. Labels are saved in switch settings.
- **Switch Tile Style**: choose **Theme**, **Chrome**, **Brass**, or **Mahogany & Brass** for the shared location card. See [Tile Style Examples](#tile-style-examples) for the four finishes. The finish changes the background, table frame, and event graph frame. The location title sits directly on the tile background. The Switches row title uses the common finish when all visible location cards agree; mixed finishes use Theme. Saving from any switch applies the finish to all switches at that location immediately. A location change reloads the dashboard to regroup cards. Switching, timers, automation ownership, and event colors stay the same.
- **Dashboard timer gear**: opens the channel's manual auto-off timer. Use `0` to disable it or 30-9999 seconds; the dashboard rounds entries to a 30-second step. The value lasts only until Sensorius restarts.
- **Circled ×**: closes Switch Settings and returns to the dashboard.
- **Restart Device**: appears for supported remote switches and sends a restart request.
- **Save**: writes only the Switch Settings pane values. Switch Info is not
  submitted. For remote Nodus switches, Sensorius also sends a settings update
  over MQTT when needed.

Keep labels stable for operator clarity, but the internal switch address is the
stable `<switch_id>::<channel_id>` key.

### Switch Info Pane

![Switch information pane](<../assets/screenshots/switch-settings-device-info.png>)

The Switch Info pane shows:

- **IP Address**: last known IP address for a remote switch.
- **Broker**: MQTT broker reported by the switch.
- **Broker Status**: remote broker connection status.
- **Last 24hr offline events**: offline transitions during the last 24 hours.
- **Uptime since last offline event**: time since the latest offline event or local clear baseline.
- **Last offline event time**: timestamp of the last offline event.
- **Last packet received**: age or timestamp of the most recent packet.
- **Switch current state, age**: per-channel state and how long that state has been known.
- **Clear**: clears the browser-side display baseline for statistics.

Use this pane when commands do not seem to reach a switch or when a remote relay appears to drop offline.

<a id="sensorius-graphum"></a>

## Sensorius Graphum

Open **Sensorius Graphum** when you want to compare readings over time,
investigate spikes, or see whether a switch action changed the environment.

![Fruit-themed Sensorius Graphum with the selector pane open and a selected Ambient VPD history](<../assets/screenshots/graph-fullscreen-selectors.png>)

The full-screen graph displays up to four selected observations. The first selected metric uses the left axis, and additional metrics use the right axis. A switch channel counts as an observation and appears as ON/OFF transition markers. When average data is available, a purple dashed line labeled **Average** includes the arithmetic-average value for the selected visible window. The same value appears as a bold purple **Avg** tick at the line's height on its value axis. VPD graphs show VPD range coloring, and some metrics show gauge-zone background bands. These colored bands come from metric display zones, not automation thresholds.

Graphum combines active data, local weekly archives, and any daily files still
in staging. Existing archives remain readable after auto-archiving is disabled.
With archives available, select **1 year** or use **Custom** to look back across
multiple years. A custom window can span up to 3,660 days. Archived sensors and
switches remain selectable after removal from the dashboard. If a requested
portion of history is missing or unreadable, Graphum shows a warning.

Hover near a solid data line to see its recorded reading closest in time, even
between sample points. The tooltip follows the closest visible data line.

On the dashboard and in Caelus, a **Wind Direction** Sensor Tile displays a wind
rose in **6Hr Graph** or **24Hr Graph** mode. Sixteen sectors show how frequently
wind arrived from each compass direction.
Seven stacked bands show wind speed in **0–5**, **5–10**, **10–15**, **15–20**,
**20–30**, **30–40**, and **40+ km/h** ranges, progressing from green for low
speeds to red for high speeds. The legend alternates between four entries on the
top row and three centered in the gaps below. With Imperial display units, the
legend shows the same speed boundaries rounded to whole mph.
The Sensor Tile title changes to **6hr Wind-Rose** or **24hr Wind-Rose** for the
selected graph window and returns to **Wind Direction (deg)** in compass mode.

Each sector points to the direction the wind came from. Its length shows that
direction's share of the observations in the selected 6-hour or 24-hour window.
The rings divide the plotted radius into equal steps. The most frequent
direction reaches the outer ring in each time window.
The center label gives the dominant direction and its share of all observations.

The large wind-speed value below the rose is the latest reading and may
change as live station data arrives. The **Min**, **Avg**, and **Max** row is
intentionally fixed to the trailing 24 hours in both wind-rose views; it does
not change to a 6-hour summary when the 6-hour rose is selected.

Switch event overlays appear as vertical lines. The legend shows which colors mean ON and OFF for each selected switch channel.

### Sensorius Graphum Controls

The graph button opens the full-screen workspace directly. On phones in portrait
or landscape, the chart spans the screen width at the top, followed by Time Range
and then Sensor Metrics and Switch selections. Scroll down to reach the controls;
all available time ranges are shown without a separate clipped selector pane.
Closing Graphum restores the dashboard's existing scaling.

On desktop, the controls remain in the scrollable left pane:

- **Time range**: select **1Hr**, **3Hr**, **6Hr**, **12Hr**, **24Hr**,
  **3Day**, **7Day**, **14Day**, **30Day**, **60Day**, or **90Day**. Available
  longer ranges depend on the configured database-retention period. Select
  **Custom** to enter an exact start and end date and time.
- **Astral**: select **None**, **Sun**, **Moon**, or **Sun & Moon** to control
  the optional Astral position panel shown with the graph.
- **Sensors & metrics**: select the **+** beside a sensor to expand it, then
  check one or more metrics. Each device location appears to the right of its
  stable device ID. Select **−** to collapse the sensor without changing its
  checked metrics.
- **Switches**: expand a switch and check a channel to overlay its ON/OFF
  transitions on the selected metric history. The switch location appears to
  the right of its stable device ID. A switch overlay accompanies at least one
  sensor metric; it does not form a graph by itself.
- **Selection count**: sensor metrics and switch channels share a maximum of
  four selections. At **4 / 4**, unchecked boxes are disabled. Clear any checked
  item to free a slot.

Checked items also appear as labeled chips above the chart, so the active graph
can be confirmed without reopening a collapsed group. Every selection or time
change redraws the graph automatically; there is no separate **Graph It** step.
The first selected metric uses the left value axis and subsequent metrics use
separate right-side axes. Switch channels appear as colored transition markers.

While the workspace is open, new sensor readings trigger a refresh through the
dashboard's live-update path, switch events trigger an immediate refresh, and a
15-second fallback refresh keeps the graph current if a live notification is
missed. Hidden or closed graphs do not poll, and a newer refresh cancels any
older graph request still in progress. Graph selections are temporary and are
not saved as named graph sets. Select **×** in the upper-right to close the
workspace and return to the dashboard.

Use switch overlays to answer practical questions: whether a fan cooled the greenhouse, whether irrigation raised soil moisture, or whether lights changed VPD.

<a id="severe-weather-us-nws"></a>

## Severe Weather (US NWS)

When **US · National Weather Service** is selected, Sensorius checks the Astral
location against NWS coverage and polls for official warnings, watches, Frost
Advisories, and Heat Advisories.
During an active event, the dashboard forecast content and **Caelus
Forecast** button turn orange. Caelus replaces the daily forecast statement
with the event type, start/end times, expected duration, affected area and
NWS instructions. Normal presentation returns at cancellation or expiry.

To act on these events, create an automation with the **Severe Weather**
condition and choose any existing actor. **Alert** displays the detailed
message; **Notify** emails it when email is enabled. Each automation/actor
triggers only once per event, including across NWS updates and hub restarts.
You can dismiss an Alert toast without it appearing again for that event.
The orange forecast indication remains until all qualifying events end.
See [Severe Weather automation behavior](automations.md#severe-weather)
for delay, reversion, and delivery details.

<!-- pdf-keep-together:start -->

<a id="caelus-weather-forecast"></a>

## Caelus Weather Forecast

Select **Caelus Forecast** on the dashboard forecast tile to open the integrated
Caelus full-screen weather display at
`http://<sensorius-host>:8000/weather-forecast`. Select the circled **×** in the
upper-right to close the forecast and return to the Sensorius dashboard.
Select **Theme** beside the **Living Weather** heading to hide the
forecast tiles and preview the five scenery choices from the bottom toolbar.
Select **Return to Forecast** to restore the saved Caelus theme.

[![Caelus desktop app showing Current Readings, the forecast, Sun &amp; Moon, the Weather in motion radar map, and the first row of station metrics](../assets/screenshots/weather-forecast-overview.png)](../assets/screenshots/weather-forecast-overview.png)

*Caelus app on desktop. See [Mobile Caelus](#mobile-caelus) for the phone views.*

<!-- pdf-keep-together:end -->

The weather display uses the existing Sensorius Astral latitude, longitude,
timezone, and optional Community/Location Name. Its top row presents the selected sensor's latest current
readings, the canonical Sensorius forecast, and the **Sun & Moon** tile dated
for the station's local day. The Current Readings icon follows the current
hourly forecast. Sun & Moon shows the daylight duration in hours and minutes,
for example **09h 47m of daylight**. The chart draws smooth Sun and Moon paths over a
light upper half and a dark lower half. Sunrise, solar noon, and sunset
appear above the chart, with moonrise and moonset below. Colored ticks mark
each event on the time axis. **Next seasonal event** shows the next equinox or
solstice and the next local spring or autumn equilux, when available. The
equilux is the local date when sunrise-to-sunset daylight is closest to 12 hours.
The tile also shows up to three solar or lunar eclipses visible from the
configured Astral location during the next twelve months. The Windy radar map spans the full
row below those panels. The display also provides
theme-matched six-day details. It reuses the Sensorius forecast and does not
maintain a separate settings file or readings database.

For an Ecowitt or WeeWX station with outdoor temperature readings, **Feels Like**
and **Wind Chill** appear beneath the primary current reading. Hourly forecasts
also show **FL** and **WC** beneath each temperature. Values follow Metric or
Imperial display units. Feels Like uses the Steadman shade approximation with
outdoor temperature, RH from 0–100%, and nonnegative station wind speed; it does
not account for direct sunlight or adjust wind for sensor height. Wind Chill
uses the NWS formula only at temperatures at or below 50°F (10°C) with wind
above 3 mph (4.83 km/h). Missing or invalid inputs and inapplicable Wind Chill
show **—**. Gateway and indoor temperature readings do not qualify. These
estimates are calculated for the Caelus display without adding stored readings.

The forecast tile is headed **Forecast for Wednesday, September 9 2026**, for
example, using the forecast's local date. The condition and large icon use
the hourly forecast for the current hour when it is available. The expected
ranges appear under **Forecast from Now until Midnight**. The **Historical Min, Max, Avg** section
appears beneath them, with temperature, RH, wind, and rain in the same
column order. These are statistics for the same calendar date at the hub's
Astral location, using Open-Meteo/ERA5 historical data independently of the
selected forecast provider. Temperature, RH, and wind are averages of daily
means; rain is the average daily rainfall total, including dry days, **not a
rain probability**. Min and Max use daily lows and highs for temperature, RH,
and wind, and daily totals for rain. Each extreme includes its occurrence year;
ties show the earliest year. Existing averages-only caches are rebuilt automatically. Units follow the selected Metric or Imperial display.

The date follows the hub's timezone. History starts in 1991 and extends through
the latest available data, allowing for ERA5's roughly five-day publication
delay; unpublished trailing days are excluded. Each calendar date uses its available daily samples, including recent
years; February 29 uses only leap years. The label shows the actual year range and hub-local date, for example
**Historical Min, Max, Avg 1991–2026 for 18-Sep**,
and its tooltip gives the exact historical cutoff and sample count. These are
regional climate estimates, not readings from the selected station. The source link and tooltip
explain the baseline. Dashes mean history is still loading or unavailable, never zero.
Retrieval is non-blocking. The cache is checked hourly and refreshed as the
historical end date advances; a compact calendar-day cache survives restarts
at `/home/<user>/Sensorius/weather_cache/weather_climate.json` on Linux or
`/Users/<user>/Sensorius/weather_cache/weather_climate.json` on macOS. Updating
the hub's location invalidates the active history. The displayed date and
statistics refresh automatically, including after the hourly forecast refresh.

The **Weather in motion** tile starts on radar and switches layers every 13
seconds while the map is in view. It cycles through radar, satellite, wind,
rain and thunder, and temperature, then returns to radar. The center of the
tile header lists the layers in order and highlights the current one. Rotation
pauses while the map is active, offscreen, or in a background tab.

The Windy map is initially interaction-locked so the mouse wheel continues to
scroll the Caelus page. Select **Click to interact with map** below the tile
title to enable zoom and pan. Move the pointer outside the tile or press Escape
to lock the map again.

To view Windy's short-term radar nowcast, select **Click to interact with
map** while radar is showing, then use the timeline at the bottom of the map.
Select a time in the red future portion, or select **Play** to animate the
observed radar history through the current frame and into the forecast. The
future portion is a movement-based radar nowcast for approximately the next
hour; move the timeline back to review the observed radar history.

Each layer change loads a fresh map. **Reload** refreshes the current layer.
When radar reloads or returns in the rotation, activate the map and select the
future portion of the timeline again to return to the nowcast.

The **Current Readings** and **Sun & Moon** headings show the current month and
day in the station's timezone. Current Readings displays the selected sensor's
configured **Display Metrics** in their saved order, including their standard
Sensorius units, and identifies the source by its sensor ID. For weather
stations, Current Readings uses up to six reported metrics when none of the
saved selections have reported data. Ecowitt IDs use the same short form as
the Sensorius dashboard. This allows a
weather station, a Nodus environmental sensor, or a WeeWX station with fewer
metrics to use the same full-screen view without requiring weather-only metric
names. **Last Reading** shows the latest measurement date and time in the
station's timezone. For Ecowitt, WeeWX, AcuRite, and USB weather stations,
**Battery Status** shows **Ok**, **Replace**, or **Unknown** beside the battery icon.
While Caelus remains open, Current Readings follows the selected sensor's
collection interval (normally 60 seconds for Nodus and the configured polling
interval, 300 seconds by default, for Ecowitt). Today's Forecast refreshes at
the top of each hour, while Sunlight refreshes every 300 seconds.

The hourly strip presents the next 24 hours as one-hour forecasts, with eight
hours visible at a time. Use the narrow left and right controls to move the
window one hour; each control disappears when its edge is reached. Hourly and
daily forecasts show rain or snow chance percentages, while condition icons
identify rain or snow when the provider predicts a precipitation type.
**Looking Ahead** shows each day's date, weather icon, temperature minimum–maximum,
relative humidity minimum–maximum, wind minimum–maximum, and rain or snow chance
directly in the daily tiles. Temperature and wind follow the selected display
units. These details fit within the existing forecast card.

<!-- pdf-keep-together:start -->

<a id="biodynamic-calendar-features"></a>
<a id="ponoma-features"></a>

## Ponoma Features

Open Ponoma with the **PONOMA** button on the Sensorius dashboard. The Moon
Attributes and Planetary Aspects titles show the month and day of the astronomy
snapshot.

![Ponoma in the Autumn theme, showing the biodynamic calendar, Moon Attributes, Planetary Aspects, and selected-day tools](<../assets/screenshots/biodynamic-calendar-overview.png>)

<!-- pdf-keep-together:end -->

- A Maria Thun biodynamic calendar that shows the Moon's zodiac sign, element, and plant focus for each day.
- Moon Attributes panel with lunar direction, distance, declination, and eclipse information.
- Planetary Aspects panel with current major aspects and planet zodiac placements from Skyfield.
- Sensorius-managed Astral location and timezone.
- Twelve-Month Overview.
- Planting records with crop details.
- Notes and print reports.
- Sensorius SQLite storage for notes, summaries, planting records, and cache entries.
- A **Theme** button in the header that hides the calendar panels and previews
  Garden Tools, Spring, Summer, Autumn, and Winter from a bottom toolbar, with
  Automatic rotation available as a separate control.
  **Return to Calendar** restores the saved calendar theme.

Ponoma fields and controls:

- **Location**: comes from the Astral and Time sections in Sensorius General Settings. Change it there to invalidate and rebuild calendar data.
- **Previous / Next month arrows**: move the main month calendar.
- **Calendar day cells**: taller cells show centered botanical icons matching the standalone Biodynamic Calendar: garlic for Root, kale for Leaf, sunflower for Flower, grapes for Fruit, and sleeping Zs for Rest. Select a day. The selected day drives the Daily Summary, selected facts, notes, and planting context.
- **Twelve-Month Overview**: shows a longer planning range assembled from the shared background cache.
- **Selected Day header**: shows the selected date with its local sunrise and sunset times on the right, followed by its hours of daylight.
- Calendar time ranges follow your regional clock format. In US English, a window that spans the full calendar day reads **12:00 AM to 12:00 AM**.
- **Daily Summary**: puts lunar node and perigee cautions first, then shows
  recommended activities for the active focus windows in the calendar's
  timezone. Full Rest days still show scheduled planting work. Plant guidance
  lists sowing, transplanting, and expected harvests due that day before
  upcoming reminders. It shows each matching focus window and labels inferred
  planting stages as estimates. Check ripeness before harvesting.
- **Midnight rollover**: on the next automatic refresh (normally within one minute), the calendar returns to the current month and selects the new current day in the configured calendar timezone, even if another day was selected. The selected facts, Daily Summary, notes, and planting context update together. Sleeping devices or suspended tabs update when refreshes resume.
- **Plantings**:

  - **Plant**: crop or plant name, such as Tomato.
  - **Variety**: cultivar or variety name.
  - **Focus**: biodynamic plant focus. Options are Auto, Root, Leaf, Flower, and Fruit. Auto lets the app infer the focus from crop information when possible.
  - **Start**: start method. Options are Seed and Transplant.
  - **Start Date**: planned or actual seeding/transplant date.
  - **Harvest**: expected harvest date.
  - **Days to Maturity**: optional number from 1 to 730 days.
  - **Location**: bed, greenhouse, field, tray, or other practical planting location.
  - **Plant Type**: descriptive crop class, such as fruiting vegetable.
  - **Attributes**: free-form notes for spacing, succession, hardening, trellis, harvest window, or other crop details.
  - **Automation stage windows**: optional environment and start/end dates for Seedling, Immature, Mature, and Ready to Harvest. Windows must not overlap; end dates are exclusive. Library imports copy these dates into disabled starting-point rules. Later changes do not rewrite existing automations.
  - **Linked automations**: shows saved library imports associated with this planting, including their group and enabled state.
  - **Save Planting**: stores or updates the planting record.
  - **Clear**: clears the planting form.
  - **Edit / Delete** in the planting list: updates or removes an existing planting record.

- **Your Notes**: free-form note for the selected day.
- **Save Note**: stores the note for that date.
- **Print**: prints the selected calendar/report view.

### Printing Calendar Reports

On the Raspberry Pi desktop shell, **Report** uses the Pi's default CUPS
printer. Raspberry Pi deployment offers to configure a permanent driverless
network-printer queue. If the printer was connected later, an administrator
can rerun `/home/<user>/Sensorius/scripts/setup_rpi_printer.sh` once; ordinary
report users do not need to configure the printer for every report.

When the calendar is opened from another computer or mobile device, printing
uses that device's browser and printers instead of the Raspberry Pi printer.
Saving as PDF also occurs on the device displaying the print dialog.

Before relying on local Pi printing, confirm that its print dialog shows one
enabled default destination. If duplicate entries or a disabled destination
appear, use the printer troubleshooting section in the Operations guide.

Daily summaries come from Sensorius' biodynamic summary storage and are
generated on demand when a day is selected. Browsing future months does not
generate summaries for their default day. Monthly print reports use the same
guidance and display language as the on-screen calendar. For the current day,
the summary may include a **24hr Forecast** section if weather forecast data
is enabled in General Settings.

<a id="mobile-operations"></a>

## Mobile Operations

Open Sensorius in your phone's browser or from its Home Screen shortcut, using
the same hub address you normally use. The examples below show an iPhone;
device names, available metrics, settings, and time ranges depend on your
installation. The screenshots show selected views, not every available option.
Tap an image to open it at full size.

On Android, open the dashboard in Chrome, open the browser menu, and choose
**Add to Home screen** (or **Install app**, when offered). Confirm the name and
icon before adding it. Sensorius supplies its logo in standard and adaptive
Android icon formats. If an existing shortcut still shows an old or generic
icon, remove that shortcut and add it again after reloading the dashboard.
Installation options depend on the browser and connection: a local HTTP hub
may be offered as a shortcut rather than a standalone installed app. This does
not add offline operation; the phone still needs access to the running hub.

### Mobile Dashboard

<p align="center">
  <a href="../assets/screenshots/sai_mobile_dashboard.png"><img src="../assets/screenshots/sai_mobile_dashboard.png" alt="Mobile dashboard with four navigation icons, three At a Glance tiles across, and sensor metrics in rows of three" width="280"></a>
</p>

The three **At a Glance** tiles share one row. Each sensor group displays its
metrics in rows of three.

- Tap the **Sensorius AI image** at the top to refresh the app. Save any pending
  settings changes before refreshing.
- Below the image, tap the **gear** to open General Settings, the **graph icon**
  to open Sensorius Graphum, the **megaphone** to play announcements, or the
  **Theme** button to preview themes. A gear beside a sensor or switch opens
  settings for that device.
- Swipe up to see sensor groups and switch tiles farther down the dashboard.
  Use the location selector near the bottom of the Sensorius image to narrow
  the display, or choose **All Locations** to restore the complete view.
- Tap a sensor group's **disclosure triangle** to reveal or hide its additional
  metrics. Tap a Sensor Tile to cycle its available graph and gauge views;
  save a preferred display style in Sensor Settings to make it persistent.
- Use the named buttons on the overview tiles to open Caelus Forecast, the
  Biodynamic Calendar, or the Lunar Calendar. The 29-day graph sits below the
  Lunar Calendar. Use each view's close or return control to come back.

<!-- pdf-keep-together:start -->

<a id="mobile-caelus"></a>

### Mobile Caelus

Tap **Caelus Forecast** on the dashboard to open the app. Scroll below
**Weather in motion** to see the station metrics. Tap the station heading to
expand the three-column grid.

<table width="100%" style="table-layout: fixed;">
  <tr>
    <td width="50%" align="center"><a href="../assets/screenshots/weather-forecast-mobile.png"><img src="../assets/screenshots/weather-forecast-mobile.png" alt="Caelus app on a phone showing the Living Weather header and Current Readings" width="240"></a><br><strong>Current Readings</strong></td>
    <td width="50%" align="center"><a href="../assets/screenshots/weather-forecast-mobile-metrics.png"><img src="../assets/screenshots/weather-forecast-mobile-metrics.png" alt="Caelus station metrics showing three cards per row on a phone" width="240"></a><br><strong>Station metrics</strong></td>
  </tr>
</table>

<!-- pdf-keep-together:end -->

### Mobile Settings

The following row illustrates **Settings → General Settings → Display →
Sensorius Dashboard Theme**. The same menu-and-Back navigation is used for
Sensor Settings and Switch Settings, with options appropriate to each device.

<table width="100%" style="table-layout: fixed;">
  <tr>
    <td width="25%" align="center"><a href="../assets/screenshots/sai_mobile_settings_1.png"><img src="../assets/screenshots/sai_mobile_settings_1.png" alt="Mobile settings menu with General Settings, Automations, device management, Integrations, and Advanced" width="100%"></a><br><strong>1. Settings menu</strong></td>
    <td width="25%" align="center"><a href="../assets/screenshots/sai_mobile_settings_2.png"><img src="../assets/screenshots/sai_mobile_settings_2.png" alt="General Settings submenu with Astral, Display, Network Settings, Nodus Wifi Update, Notifications &amp; Announcements, and Weather Forecast" width="100%"></a><br><strong>2. General Settings</strong></td>
    <td width="25%" align="center"><a href="../assets/screenshots/sai_mobile_settings_4.png"><img src="../assets/screenshots/sai_mobile_settings_4.png" alt="Display settings with units, metric set, display style, theme submenus, and Save" width="100%"></a><br><strong>3. Display</strong></td>
    <td width="25%" align="center"><a href="../assets/screenshots/sai_mobile_settings_5.png"><img src="../assets/screenshots/sai_mobile_settings_5.png" alt="Sensorius Dashboard Theme choices with Back and Save controls" width="100%"></a><br><strong>4. Theme selection</strong></td>
  </tr>
</table>

1. Tap a settings gear, then tap the desired **menu row with a ›**. Some rows
   open entry fields immediately; others open another menu. Only the selected
   view is displayed, so the previous menu is no longer beside or above it.
2. Continue through any submenus. For example, choose **General Settings**,
   then **Display** to change units, the metric set, or the display style.
   Choose **Sensorius Dashboard Theme** within Display to see its theme choices.
   Other entries lead to automations, device management, integrations, and
   advanced settings; use the relevant sections of this guide for those controls.
3. Swipe up within the view to reach fields, choices, and buttons below the
   visible area. Tap a drop-down to see its available values. If the phone's
   keyboard covers a control, finish the entry and dismiss the keyboard.
4. Tap the section's **Save** button to apply its changes. Save remains with
   the section being edited; the Display Save button is also available inside
   a theme selection view. Save each section you change before moving on.
5. Tap **< Back** at the top to return **one level**. From the theme choices,
   Back returns to Display; subsequent taps return to General Settings and then
   the settings menu. Back is navigation, not Save.
6. Tap the **circled ×** to close settings and return to the dashboard. Closing
   is not Save either. Reopening settings starts at its menu.

### Mobile Graphum

Graphum uses the full screen width in both orientations. Its scroll order is
**chart → Time range and Astral → Sensors & metrics → Switches**. The landscape
example shows the chart area; its selectors are farther down the same view.

<table width="100%" style="table-layout: fixed;">
  <tr>
    <td width="25%" align="center"><a href="../assets/screenshots/sai_mobile_portrait_graph.png"><img src="../assets/screenshots/sai_mobile_portrait_graph.png" alt="Portrait Graphum chart with Time range controls below it" width="100%"></a><br><strong>Portrait chart</strong></td>
    <td width="50%" align="center"><a href="../assets/screenshots/sai_mobile_landscape_graph.png"><img src="../assets/screenshots/sai_mobile_landscape_graph.png" alt="Landscape Graphum chart spanning the phone screen" width="100%"></a><br><strong>Landscape chart</strong></td>
    <td width="25%" align="center"><a href="../assets/screenshots/sai_mobile_graph_selectors.png"><img src="../assets/screenshots/sai_mobile_graph_selectors.png" alt="Graphum scrolled down to expandable sensor metric and switch selectors" width="100%"></a><br><strong>Selectors below the chart</strong></td>
  </tr>
</table>

1. Open Graphum using the dashboard's **graph icon**. Swipe up past the chart
   to reach the controls, including in landscape. The chart and controls scroll
   together rather than covering each other.
2. Choose a **Time range**. Options run from **1Hr** through longer day ranges;
   the longest available ranges depend on database retention, so your choices
   may differ from the screenshot. Choose **Custom** to enter both a start and
   an end date and time. Use **Astral** to add Sun, Moon, or Sun & Moon positions,
   or select **None** to omit that panel.
3. Under **Sensors & metrics**, tap a device's **+** to reveal its metrics,
   then check the measurements to graph. Tap **−** to collapse the list without
   clearing its checked metrics. Scroll farther down for other devices.
4. To compare switching with sensor history, expand a device under **Switches**
   and check a channel. Switch selections add ON/OFF transition markers to a
   sensor graph. Metrics and switch channels share a limit of **four selections**;
   uncheck an item to make room when the counter reaches four.
5. The chart updates automatically when selections or the time range change.
   Swipe down to return to the chart and check the selection labels above it.
   Rotate the phone for a wider landscape graph; you do not need to select the
   metrics again.
6. Tap the **circled ×** at the top to return to the dashboard. The dashboard
   returns to its usual scaling when Graphum closes.

<a id="good-operating-habits"></a>

## Good Operating Habits

- Use names and locations that match how people talk about the garden or farm.
- Test automations with harmless loads before connecting pumps, heaters, valves, or lights.
- Use hysteresis and short delays on threshold rules.
- Watch graphs after calibration changes.
- Keep MQTT broker addresses stable once Nodus devices or Home Assistant depend on them.
- Back up `sensor_settings/`, `switch_settings/`, `system_settings/`, and `sensorius_data.db` before major changes.
- Restart Sensorius after changes that affect startup, host binding, service setup, or MQTT subscriptions when the UI or save message indicates a restart is needed.

<a id="opening-sensorius"></a>

## Opening Sensorius

If you installed Sensorius as a service, it starts automatically when the host computer starts or restarts. Wait for the host computer or Raspberry Pi to finish starting; the dashboard will appear after a few seconds. Service installs continue running in the background. To restart a Linux or Raspberry Pi systemd service manually, open a terminal and enter:

```bash
sudo systemctl restart sensorius
```

If you start Sensorius manually, run this from the installed Sensorius folder (the default is `~/Sensorius`):

```bash
cd ~/Sensorius
.venv/bin/python Sensorius.py
```

The application will start and display the Sensorius dashboard. The first run may take a little longer while it sets up the system's location, database, and calendar data.

The dashboard can also be opened using one of these addresses:

- Same computer: `http://127.0.0.1:8000`
- Local network hostname: `http://<hostname>.local:8000`
- Another device on the same network: `http://<sensorius-host-ip>:8000`

Keep the terminal process running for manual starts.

### Keep Sensorius On A Trusted Network

Sensorius is built for a trusted private LAN: a network where you control
which people and devices can reach the hub, MQTT broker, and Nodus devices.
Being on home Wi-Fi alone does not make every connected device trustworthy;
restrict access from guest networks and untrusted devices. Authenticated VPN
clients can extend this private access to your phone, tablet, or computer
while you are away from home.

Sensorius does not provide a complete
login/session boundary around every settings, onboarding, calibration, switch,
or maintenance action. The optional web API key protects selected operations,
not the whole UI.

Do not expose the Sensorius HTTP or MQTT ports directly to the Internet,
including through router port forwarding. Keep the hub and devices behind a
firewall and use an isolated IoT VLAN where appropriate.

#### Remote Access With PiVPN And WireGuard

For access away from home, use a Raspberry Pi on your home network as a VPN
gateway with **PiVPN and WireGuard**. The gateway can serve Sensorius hubs on
Raspberry Pi, macOS, Windows, or Linux; each hub does not need its own VPN
server. Follow the official [PiVPN installation guide](https://docs.pivpn.io/install/)
and [WireGuard client guide](https://docs.pivpn.io/wireguard/) for setup,
mobile QR-code import, and client management.

1. Give the VPN Raspberry Pi a stable LAN address, such as a router DHCP
   reservation. Choose WireGuard during PiVPN setup and configure a reachable
   public endpoint; use dynamic DNS if your public IP changes.
2. Forward only the configured WireGuard UDP port (normally `51820`) from
   your router to the VPN Pi. Keep Sensorius HTTP and MQTT ports private.
   This requires an inbound-reachable Internet connection; carrier-grade NAT
   may require an ISP-provided public address or another VPN access method.
3. For access by IP address, choose **Quad9** for VPN-client DNS, or enter
   `9.9.9.9` and `149.112.112.112` as custom DNS servers. An existing WireGuard client
   profile can use `DNS = 9.9.9.9, 149.112.112.112` in its `[Interface]`
   section. Quad9's [secure DNS service](https://docs.quad9.net/services/)
   blocks known malicious domains. Public DNS does not resolve your private
   LAN device names. For access by hostname as well as IP, use a local DNS
   resolver that forwards public queries to Quad9, as described below.
4. Create a separate client profile for each phone or tablet with `pivpn add`.
   Display its QR code with `pivpn -qr`, import it into the
   [WireGuard app](https://www.wireguard.com/install/), and activate the tunnel.
   Keep profiles and QR codes private; revoke a lost device with `pivpn remove`.
5. Ensure VPN routes include the target LAN or IoT subnet and firewall rules
   permit the intended web access. Test from cellular data or another network,
   then open `http://<sensorius-lan-ip>:8000` in the phone or tablet browser
   (use your configured HTTP port if different).

Opening the web UI directly in your mobile browser uses its phone or tablet
layout. You can reach any Sensorius system, and an `xesp32s3` Nodus running
the `nodusweb` profile, by its known LAN IP and configured web port when VPN
routing and firewall rules allow it. The Nodus web UI likewise uses its mobile
layouts. Reserve device addresses or keep an address list so they are easy to
find while away.

##### Use LAN Hostnames And IP Addresses Through The VPN

PiVPN provides network access; it does not automatically turn device names
advertised through mDNS into DNS records. To use names while away, configure
your router's local DNS service or a separate resolver such as Pi-hole to
answer for your devices. The following example uses resolver `192.168.1.1`,
Sensorius `192.168.1.50`, and Nodus `192.168.1.60`; substitute your actual
addresses and configured web ports.

1. Reserve the devices' LAN IP addresses in DHCP. In the local resolver,
   create address records mapping `sensorius.home.arpa` to `192.168.1.50`
   and `nodus-greenhouse.home.arpa` to `192.168.1.60`. Some routers create
   DNS records from DHCP reservations, but verify this rather than assuming
   a device's hostname or display name is registered. If your router cannot
   serve local records, use a resolver that can. Configure its public-query
   upstreams to Quad9 (`9.9.9.9` and `149.112.112.112`).
2. During PiVPN installation, choose the local resolver's IP as the custom
   client DNS server. For an existing installation, edit
   `/etc/pivpn/wireguard/setupVars.conf` with `sudo nano` and set
   `pivpnDNS1=192.168.1.1`. Remove any `pivpnDNS2` entry pointing to public
   DNS. These settings apply to newly generated profiles.
3. Update each existing tunnel's DNS setting in the WireGuard app, or change
   its imported profile's `[Interface]` section to `DNS = 192.168.1.1` and
   reimport it. Reconnect the tunnel after changing it. Do not add Quad9 as a
   second client DNS server: clients may send private-name queries there
   instead of to your local resolver. Keep Quad9 upstream of the resolver.
4. Ensure the client's `AllowedIPs` includes both the resolver's address and
   the device subnets. A full tunnel includes these routes; a split tunnel
   needs them explicitly. Permit DNS traffic (UDP and TCP port `53`) from
   VPN clients to the resolver, and web traffic to the intended devices.
   The resolver must accept queries arriving through the VPN. Keep DNS
   private; do not forward port `53` from the Internet.

See PiVPN's [local-hostname guidance](https://docs.pivpn.io/wireguard/#resolving-local-hostnames)
and [local-resolver integration](https://docs.pivpn.io/wireguard/#pi-hole-with-pivpn)
for additional configuration details.

Use fully qualified DNS names in bookmarks. `home.arpa` is
[reserved for home-network DNS](https://www.rfc-editor.org/info/rfc8375/);
these examples require records in your resolver and are not automatic
Sensorius or Nodus defaults. If your router uses another domain, use the
names it actually serves. A short name such as `sensorius` may work only
when the client has the matching DNS search suffix, so prefer
`sensorius.home.arpa` across phones, tablets, and computers.

| Address example | How it is resolved | Access through a routed VPN |
| --- | --- | --- |
| `http://192.168.1.50:8000` | No DNS lookup | Works when routing and firewalls permit it. |
| `http://sensorius.home.arpa:8000` | Your local DNS resolver | Works with the local record and VPN DNS settings above. |
| `http://nodus-greenhouse.home.arpa:<web-port>` | Your local DNS resolver | Works for a reachable `nodusweb` device with its own DNS record. Replace `<web-port>`. |
| `http://sensorius.local:8000` | mDNS on the local network link | Normally works only on the same link when the host advertises that name; ordinary PiVPN routing does not carry mDNS discovery. |

The `.local` suffix has [special mDNS behavior](https://www.rfc-editor.org/info/rfc6762/).
Adding a `.local` record to ordinary DNS is not a reliable VPN workaround;
use a separate DNS name such as `sensorius.home.arpa` for the same IP.
This does not require changing the device's existing mDNS hostname.

Test with home Wi-Fi disabled and the VPN connected: first open the IP URL,
then the DNS URL. If the IP works but the DNS name fails, check the record,
client DNS setting, resolver access, and any browser secure-DNS setting that
bypasses local DNS. From a VPN-connected computer with `nslookup`,
`nslookup sensorius.home.arpa 192.168.1.1` should return `192.168.1.50`;
then run `nslookup sensorius.home.arpa` to check the client's default resolver.
If neither URL works, check tunnel routing, firewall rules, the web server's
bind address, and overlapping home/remote LAN subnets before troubleshooting
DNS.

RustDesk or Raspberry Pi Connect can also provide remote desktop access.
Their desktop sessions display the host's browser layout, which can require
scaling, zooming, or panning on a phone or tablet. Prefer WireGuard plus the
device's own browser for routine mobile web UI access.

If only the host computer needs the UI, set `SENSORIUS_HTTP_HOST=127.0.0.1`
in the installation's `.env` (for example,
`/home/<user>/Sensorius/.env`) and restart Sensorius. This host-only bind
prevents direct access from other LAN or VPN devices. Treat `.env`, runtime
settings, backups, and diagnostic exports as sensitive because stored secrets
are not protected by strong encryption.

<a id="where-sensorius-gets-its-information"></a>

## Where Sensorius Gets Its Information

Live sensor readings come from local Raspberry Pi sensor controllers and from MQTT-discovered Nodus devices. Sensor readings are written to the local SQLite database, `sensorius_data.db`, in the Sensorius process working directory unless the service or caller passes a different database path. Many service installs use the runtime directory, such as `/Users/<user>/Sensorius/sensorius_data.db` on macOS or `/home/<user>/Sensorius/sensorius_data.db` on Linux.

Sensor and switch names, locations, display choices, calibration offsets, and channel labels come from Sensorius settings files under the macOS runtime settings folder:

- System settings: `/Users/<user>/Sensorius/system_settings/<device_id>/settings.toml`
- Sensor settings: `/Users/<user>/Sensorius/sensor_settings/<sensor_id>/sensor.toml`
- Switch settings: `/Users/<user>/Sensorius/switch_settings/<switch_id>/switch.toml`
- Advanced automations: `/Users/<user>/Sensorius/automation_settings/automations.toml`

For Nodus devices, Sensorius also listens for MQTT metadata and state messages. That metadata tells Sensorius what a device is, which readings or channels it provides, whether it is online, and which remote settings can be updated.

<a id="troubleshooting"></a>

## Troubleshooting

If a sensor does not appear:

- Confirm Sensorius is running and the dashboard is reachable.
- For Nodus devices, confirm the device is powered, on the expected Wi-Fi, and publishing MQTT metadata.
- Check **Sensor Info** for last packet and offline events.
- Refresh the dashboard after onboarding or metadata changes.

If readings look wrong:

- Confirm the sensor is in the intended location.
- Compare against a trusted reference before calibrating.
- Use **Sensor Calibration** for one device and **System Calibration** for groups of similar temperature/RH sensors.
- Check the first six cards in **Sensor Settings > Display Metrics**.

If switch control does not work:

- Confirm the switch is online in **Switch Info**.
- Check channel labels in **Switch Settings**.
- For Nodus switches, confirm MQTT command and state topics are flowing.
- Check whether an enabled Advanced automation is controlling the same channel.

If graphs have gaps:

- Confirm the sensor was online during the missing period.
- Check whether Sensorius or the host restarted.
- Check database retention in **General Settings > Advanced**.
- Confirm the selected metric exists for the selected sensor.

If Home Assistant does not show entities:

- Confirm Home Assistant integration is enabled.
- Verify broker host, port, TLS, username, and password.
- Confirm Home Assistant's MQTT integration is running.
- Restart Home Assistant or reload MQTT entities if retained discovery was recently changed.

If the Biodynamic Calendar is unavailable:

- Confirm latitude and longitude in **General Settings > Astral**, and confirm
  the timezone in **General Settings > Network Settings**.
- Confirm the normal Sensorius `/healthz` endpoint responds and that Sensorius can write to its SQLite database.
- If the calendar is still warming, leave Sensorius running for several minutes and verify the Astral location is complete.

### Database faults and recovery

A database warning on the dashboard means Sensorius detected SQLite corruption
or a storage problem while accessing its history. A storage error can come
from a full disk, a read-only filesystem, permissions, or a device I/O error.
Check available space and the host's logs first. On a Raspberry Pi or Linux
host, `df -h /home/<user>/Sensorius` shows available space in the **Avail**
column. Replace the example path with your installation's absolute path.

If the warning reports corruption, or database errors continue after fixing
the storage problem, recover the database on the machine running Sensorius.

1. Stop Sensorius. For a foreground launch over SSH, press **Ctrl+C** in
   that session. The active `sensorius_data.db` is normally in the directory
   you launched the app from. For a systemd install, run
   `systemctl show sensorius.service -p WorkingDirectory` to find it.
2. Copy the database and any remaining `-wal`, `-shm`, or `-journal` files
   together to a separate folder. Keep the damaged original and run SQLite
   checks on the copy. If the app log says it already recovered or rebuilt
   the database, also preserve the files in its `database_recovery` folder.
3. Run `sqlite3 -readonly /absolute/path/to/copy/sensorius_data.db 'PRAGMA integrity_check;'`.
   A result of `ok` means the copy passed the check. If SQLite reports
   corruption, prefer a verified full snapshot from before the damage. A
   weekly history archive covers only its own period.
4. If a full snapshot is unavailable, try SQLite salvage on the copy. Use
   a new output path and allow enough space for the recovered database and
   the intermediate SQL file. Stop if either command reports an error.

   ```bash
   sqlite3 /absolute/path/to/copy/sensorius_data.db '.recover --ignore-freelist' > /absolute/path/to/salvage.sql &&
     sqlite3 -bail -cmd '.dbconfig defensive off' /absolute/path/to/recovered.sqlite3 < /absolute/path/to/salvage.sql
   sqlite3 -readonly /absolute/path/to/recovered.sqlite3 'PRAGMA integrity_check;'
   ```

5. Check the recovered file's reading count and oldest and newest timestamps.
   A structurally valid file can still be missing history. Use the
   [offline restore procedure](operations.md#create-and-restore-a-full-snapshot)
   to install the verified snapshot or recovered file. After restarting,
   open older history in Graphum, confirm new readings are being recorded,
   and check the Sensorius log for further database errors. Keep the rollback
   copy until these checks pass.
