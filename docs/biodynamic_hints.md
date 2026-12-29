# Biodynamic summary hints in Sensorius

The Ponoma daily summary now uses local calendar segments to time
recommendations, keeps crop guidance with the planting that generated it, and
labels the activity group **Recommended activities**. This guide describes the
behavior to port into Sensorius and the cases to check for parity.

## Calendar inputs

Pass the row for the selected date in the calendar location’s timezone.

| Input | Use |
| --- | --- |
| `date` | ISO local date (`YYYY-MM-DD`) for comparing planting milestones. |
| `segments` | Ordered visible calendar intervals with `start`, `end`, `kind`, and `plant_part`. A Rest segment uses `kind: "off"`, `plant_part: "Rest"`, and an `off_kind` such as `perigee`. |
| `lunar_events` | Local event intervals with `type`, `start`, and `end`. Use these to describe the original event window when a Rest overlay is split across segments. |
| `dominant_plant_part`, `dominant_sign` | Day-level focus and sign, including fallback guidance for callers with no segment data. |
| `lunar_node`, `perigee`, `moon_direction` | Boolean flags support untimed cautions. Moon direction adds traditional context. |

Times are wall-clock values already clipped to the selected local date.
`24:00` marks the end of that date. Format the times for the viewer while
preserving the calendar location’s clock. The port consumes existing calendar
calculations and Rest overlays.

## Guidance rules

1. **Show Cautions first.** For each lunar node or perigee, use its interval
   from `lunar_events`, then fall back to matching Rest segments, then to a
   generic caution if only a flag is available. Advise deferring optional
   sowing during that traditional Rest period. Keep apogee in the astronomical
   details when available.
2. **Use the available focus windows.** On a day with multiple focuses or a
   mix of Rest and active segments, show each active window with an activity:
   Root checks harvest readiness and soil condition, Leaf checks moisture and
   leaf damage, Flower checks blooms and pollinator activity, and Fruit checks
   ripeness and seed maturity. A single-focus day gets one general suggestion.
   A full Rest day gets no focus activity or Moon-direction activity.
3. **Attribute Moon-direction advice to biodynamic tradition.** The ascending
   Moon cue mentions grafting and picking fruit. The descending Moon cue
   mentions transplanting and compost work. Keep the reminder to prioritize
   plant health, irrigation, weather, and disease pressure.
4. **Keep crop stage with its own planting.** Use the explicitly selected
   crop focus when available. Otherwise infer it from words in the planting’s
   identity fields, excluding free-text notes and attributes. Keep inferred
   stages in that planting’s guidance and label them as estimates. An explicit
   `crop_stage` supplied by a caller can still select stage-specific advice.
5. **Prioritize scheduled work.** Put sowing, transplanting, and expected
   harvests due on the selected date ahead of upcoming reminders. If both a
   start and an expected harvest are due for the same record, show both.
   Describe the start as scheduled and check ripeness before harvesting.
   Where alignment is shown, list every matching active interval for that
   crop, even if another focus dominates the day. If no interval matches,
   say so. For older rows without segments, use the dominant focus comparison.

## Rendering, translation, and cache

The summary retains an English text form and a structured form. Transfer the
behavior to Sensorius’s existing message and rendering APIs. If reusing the
standalone contract, preserve the routing prefixes:

| Prefix | Display group |
| --- | --- |
| `Caution`, `Plant Condition` | Cautions |
| `Suggestion`, `Timing`, `Observation` | Recommended activities |
| `Plant Plan`, `Plant Attributes` | Plant guidance |

Translate the heading and message templates, including nested activity and
time-window messages. Pass crop names as user text, focus and event names as
translatable labels, and clocks as typed values. Preserve placeholder names in
every catalog. The standalone browser and printable report render the same
structured hints, and the announcement composer uses the shared guidance.

Invalidate previously cached summaries when deploying the port. The standalone
app advanced its locale-independent summary cache from `daily-summary:v3` to
`daily-summary:v4` and still keys by date, explicit crop stage, and plantings.

## Parity checks

| Case | Expected result |
| --- | --- |
| Perigee Rest from 00:00 to 13:37, followed by Flower | The timed caution appears first and the Flower recommendation starts at 13:37. |
| Leaf until 15:00, then Fruit, with a tomato harvest due | The tomato row shows the Fruit interval despite Leaf being dominant. |
| Full-day Rest with a tomato start scheduled | The schedule stays visible, there is no Fruit window, and the summary shows no focus or Moon-direction activity. |
| Sow cherry tomato today, expected harvest in ten days, with the note “Next to basil” | Today’s sowing appears and the crop focus stays Fruit. |
| Lettuce harvest due on a Root day | The lettuce keeps its scheduled harvest. Its stage does not select the Root activity. |
| Start and expected harvest due on the same date | Both milestones appear. |
| English and another supported locale | The group heading, timed cautions, nested guidance, and clock formatting render with all placeholders resolved. |

## Reference implementation

- [Hint generation](../src/biodynamic_calendar/hints.py) and [calendar segments](../src/biodynamic_calendar/core.py)
- [Structured messages](../src/biodynamic_calendar/summary_messages.py), [summary API](../src/biodynamic_calendar_app/app.py), and [dashboard and print rendering](../static/app.js)
- [Translation catalogs](../static/locales/) and [announcement rendering](../src/biodynamic_calendar_app/announcements.py)
- [Parity tests](../tests/test_sensorius_parity.py) and [localization tests](../tests/test_localization.py)

Standalone Ponoma must work offline. Sensorius can add frost information from its existing Caelus forecast service. Both editions should apply the same gardening rules to the same inputs.

## What prompted the change

The conversation started with Ponoma’s **Sun/Moon Positions** graphic. Running the existing calculations for December 28, 2026 gave Québec City 8 h 34 min of daylight, Quito 12 h 08 min, and Punta Arenas 16 h 55 min using the displayed sunrise and sunset times. Ponoma already uses the selected location and time zone for solar events. The graph samples the Sun with Astral and the Moon with Skyfield and JPL DE421, with Astral as a fallback for the Moon curve. This work concerns the separate **Biodynamic Hints** output. Reuse the solar calculation and keep the existing graphic behavior.

A later comparison ran the hint generator for each city's local date, with the default crop stage and no saved plantings:

| Location | Calendar coordinates | Time zone | Local date | Local season | Daylight | Existing lunar classification |
| --- | --- | --- | --- | --- | --- | --- |
| Christchurch, New Zealand | 43.5321° S, 172.6362° E | `Pacific/Auckland` | 2026-12-29 | Summer | 923 min (15 h 23 min) | Leo · Fire / Fruit all day · Descending Moon |
| Hamburg, Germany | 53.5511° N, 9.9937° E | `Europe/Berlin` | 2026-12-28 | Winter | 449 min (7 h 29 min) | Leo · Fire / Fruit all day · Descending Moon |

Both locations currently receive this exact text:

> Suggestion: Check fruit for ripeness and save seed only when it is mature.  
> Timing: Biodynamic tradition associates the descending Moon with transplanting and compost work.  
> Suggestion: prioritize actual plant health, irrigation status, weather, and disease pressure over calendar timing.

The Fruit rule chooses the first line and the Moon-direction rule appends the second. Weather appears in the final reminder as static text. The generator also has rules for rest windows, supplied crop stage and plant conditions, and saved plantings. Local season, day length, and frost do not currently enter those rules. Daylight and the next seasonal event are calculated elsewhere for **Astral Notes**.

## Inputs and rules

### Local season

- Determine the season from the selected calendar date in the garden’s IANA time zone. Use meteorological seasons as the default for temperate locations. In the Northern Hemisphere, use December–February for winter, March–May for spring, June–August for summer, and September–November for autumn. Reverse the seasons in the Southern Hemisphere.
- Support a local growing-season override for gardens where those four seasons are a poor fit. For a garden with no meaningful four-season pattern, use a neutral seasonal status and rely on daylight, crop stage, and any known conditions. Treat the season as calendar context. A winter label alone cannot establish frost risk, dormancy, or whether a crop is outdoors.
- Keep stage-specific and planting-specific guidance where applicable. Specific information such as a protected crop nearing harvest can inform the suggestion even during winter. If crop stage is unknown, phrase harvest checks conditionally.

### Day length

- Reuse the selected-day sunrise and sunset calculation. Compute elapsed minutes from the unrounded event times, using UTC arithmetic so an offset change does not distort the result. Use the same value in the summary and the hint. Christchurch and Hamburg’s fixtures above were verified through Ponoma’s existing `selected_day_sun()` helper.
- Use **under 600 minutes** as a default cue to qualify generic outdoor vegetable guidance. For example, suggest checking existing crops or planning a later start when the season and short days make a generic fruit-ripeness or transplant suggestion unlikely to fit. Treat this as a planning cue. Crop tolerance, cloud cover, greenhouse protection, and supplemental light can change the actual growing conditions.
- At about 33° latitude in either hemisphere, the shortest day falls below 10 hours. Calculate daylight from the actual location and date. There is no equivalent latitude threshold for frost. Preserve an unknown value if solar data is unavailable, and distinguish verified polar day or night from missing data if the solar helper supports that distinction.

### Frost and weather

| Source | How hints should use it |
| --- | --- |
| Standalone with no frost input | Display “Overnight frost risk unknown” where an outdoor planting decision depends on it. Continue to provide seasonal and daylight guidance offline. |
| Standalone with user-supplied first and last frost dates | Describe the result as **seasonal frost risk**. Support frost seasons that cross New Year. A date outside the typical frost season leaves the particular night's conditions unknown. |
| Standalone with a user-entered low | Identify it as user supplied. Apply it to the garden and date or overnight window it covers. Preserve unknown overnight risk if the value is only a current observation. |
| Sensorius with valid Caelus coverage | Use the forecast minimum for the relevant overnight window and, when available, the time it occurs. Apply crop-specific cold sensitivity when known. Show the Caelus attribution and distinguish forecast conditions from seasonal risk. |
| Sensorius with unavailable or unsuitable data | Use the standalone rules for missing, stale, mismatched, or incomplete forecasts. A valid below-threshold hour can support a cold warning even if the rest of the window is incomplete. A reassuring message requires coverage of the full relevant window. |

Use **0°C** as a default trigger for a forecast **air freeze**. Ground frost can occur at a slightly higher reported air temperature, and tender crops can be affected before freezing. Use cautious language near freezing and prefer available crop-specific thresholds for action guidance. “No freeze indicated in the overnight forecast” describes the forecast. It gives no guarantee about ground frost or a garden microclimate.

### Advice precedence

1. Preserve existing lunar classifications, focus windows, and rest windows. Keep the distinction between a biodynamic tradition and an activity recommendation.
2. If conditions indicate a material risk for the crop or task, lead with the protective action. A freeze warning should defer tender outdoor transplanting even during a descending Moon. Preserve relevant existing plant-stress guidance.
3. Select practical activities using the known crop stage and growing setup, together with local season and day length. A long-day summer Fruit hint can prompt a ripeness check where fruit is present. A short-day winter Fruit hint can suggest checking stored fruit or sorting saved seed when there is no active crop information.
4. Keep the Moon timing cue when it adds context. Present it as conditional if the associated task depends on temperature or soil conditions. Preserve relevant planting reminders while qualifying the activity when conditions make it unsuitable.

## Integration points

### Standalone Ponoma Calendar

- `src/biodynamic_calendar_app/sun_info.py` already exposes `selected_day_sun(day, config)`. Reuse its calculation in the shared library or pass the result into daily-summary construction through an optional context. Avoid a library dependency on the FastAPI app.
- `src/biodynamic_calendar/core.py` builds the daily summary through `_daily_summary_sections()`. Pass the context to `src/biodynamic_calendar/hints.py` in `_hint_messages_for_day()`, including the `guidance_only` path.
- `src/biodynamic_calendar_app/app.py` serves `/api/daily-summary`. Continue returning localized structured messages and the rendered summary. Apply the same hints in any existing print or announcement path that presents the daily guidance. Preserve backward compatibility for older callers and settings.
- Keep season and daylight local. Use optional garden settings for frost dates or dated manual input. Invalidate cached hints when the relevant garden settings change.

### Sensorius and Caelus

- `sensorius/saiBiodynamicCalendarApp.py` builds and caches the selected-day summary through `daily_summary_payload()` and the integrated `sensorius/biodynamic_calendar/core.py` builder. Also check `sensorius/saiDailySummary.py` where it calls `get_hint_lines_for_day()` directly. Keep the hint rules in sync with standalone Ponoma.
- Reuse the existing Caelus service. The service registered in `app.state.weather_forecast_app_service` exposes `canonical_forecast()`. The implementation in `sensorius/saiWeatherForecast.py` provides the forecast location, time zone, retrieval timestamp, stale indicator, and time-stamped hourly data. Read canonical temperatures and timestamps, before display-unit conversion or localization.
- Validate the forecast against the calendar garden location, its freshness, and its coverage of the selected window. Define “overnight” in the garden time zone, including the part after local midnight. For a “tonight” hint, use the selected evening and the following morning. Avoid substituting the dashboard’s rolling 24-hour minimum or assuming that partial hourly coverage spans the night.
- Keep the stable summary and volatile forecast advice independently refreshable. Prefer adding the forecast-dependent hint when assembling the current response, using Caelus’s refresh policy, rather than persisting it indefinitely with the daily summary. Historical selections and dates beyond available coverage should still show the offline guidance. Do not place future forecasts into archived historical summaries.

## Expected output for the two example gardens

The season, daylight, and lunar classification below are for the local dates in the table. The Caelus temperatures are **hypothetical fixtures**, not retrieved forecasts.

### Christchurch · December 29, 2026

**Summer · 15 h 23 min of daylight · Leo / Fruit · Descending Moon**

> If your fruiting crops are producing, check for ripeness and save seed only when mature. Biodynamic tradition associates the descending Moon with transplanting and compost work. Transplant if the crop is ready and local conditions suit it.  
> **Standalone:** Overnight frost risk unknown.  
> **Sensorius with a complete Caelus forecast and a 12°C overnight minimum:** Overnight low 12°C. No freeze indicated in the overnight forecast.

### Hamburg · December 28, 2026

**Winter · 7 h 29 min of daylight · Leo / Fruit · Descending Moon**

> With short winter days, check stored fruit or sort saved seed. Do compost work if the pile is workable. For outdoor transplants, wait until the soil is workable and temperatures suit the crop.  
> **Standalone:** Overnight frost risk unknown. Check local conditions before transplanting.  
> **Sensorius with a Caelus forecast showing a −2°C overnight low:** Protect frost-sensitive plants and postpone tender outdoor transplants.

Each edition shows its own frost line. In Sensorius, the freeze message should appear before the relevant task suggestion when a freeze is forecast.

## Acceptance checks

- Christchurch and Hamburg resolve to the specified local dates, seasons, and daylight fixtures. With identical lunar classifications, default outdoor activity suggestions differ. With no forecast or local frost input, both show unknown overnight risk.
- Test 599 and 600 minutes for the default short-day rule, the hemisphere reversal, a frost period that crosses New Year, and a garden with a growing-season override. Missing solar data still allows the lunar hints.
- A fresh Caelus fixture covering the relevant hours gives the example output. A rolling 24-hour minimum from outside the overnight window does not drive the hint. A partial forecast with a below-threshold hour can warn, while a partial forecast without one cannot support reassurance.
- Exercise a forecast/location mismatch, stale data, missing temperatures, an overnight window that crosses midnight or a daylight-saving transition, dates outside forecast coverage, and a forecast update that changes the low across the threshold.
- Preserve existing rest windows, crop-stage advice, planting reminders, and stress cues. Check that a protected or actively harvested crop can still get specific guidance under short days.
- Run the behavior through the real daily-summary entry points in both apps. Check structured messages and localization along with existing calendar and summary regression tests. Verify that standalone makes no forecast request and that a failed Caelus lookup leaves the base hint available.

## References

- [Ponoma Calendar calculation and summary code](https://github.com/mot-yelraf/Ponoma_Calendar/blob/0a716f4aff8a3f645f295829fcb92272f958aa3a/src/biodynamic_calendar/core.py#L1932)
- [Ponoma Calendar hint rules](https://github.com/mot-yelraf/Ponoma_Calendar/blob/0a716f4aff8a3f645f295829fcb92272f958aa3a/src/biodynamic_calendar/hints.py#L438)
- [West Virginia University Extension on deep-winter vegetable production](https://extension.wvu.edu/lawn-gardening-pests/news/2018/02/15/deep-winter-vegetable-production)
- [Purdue Extension on light and temperature in winter high tunnels](https://www.extension.purdue.edu/extmedia/HO/HO-297-W.pdf#page=2)
- [National Weather Service on freezes and frost](https://www.weather.gov/abq/clifeaturespringfreeze)
## Ponoma implementation

Ponoma uses recurring month-day frost dates from **Settings → Location**. Both dates are needed to mark a typical frost season, and the first and last dates are included. The range wraps at New Year when the first date comes after the last date. Dates outside that range still have unknown overnight frost risk.

For generic garden activities, Ponoma applies the short-day cue only at or beyond 33° north or south and with less than 600 minutes of measured daylight on the selected day. The automatic season label uses the local meteorological season outside the tropics. **No seasonal labels** overrides that label while keeping daylight and frost guidance. Solar dates without a usable sunrise and sunset keep daylight unknown.

Winter also changes the default activity when the short-day cue does not apply. With no known crop stage or protection, Fruit guidance favors stored fruit and saved seed. In winter, descending Moon guidance suggests workable compost rather than generic outdoor transplanting, and ascending Moon guidance frames grafting and picking as jobs to plan for suitable conditions.

The daily summary, print view, and spoken guidance use the same offline rules. This implementation covers the Ponoma workflow for typical frost dates. Dated temperature entries and integration with Sensorius’s Caelus forecast service are separate work.
