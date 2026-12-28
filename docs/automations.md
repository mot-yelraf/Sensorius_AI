# System Automations

Automations are configured from **General Settings > Automations** and evaluated
by the switch controller monitors.
Local GPIO relays and remote Nodus switches share the same controller contract,
so automation rules use the same behavior for both. The Saved Automations and
rule editor controls follow **Language & Region**. Rules use the same
condition and action values across display languages.

**Saved Automations** starts with four collapsible sections: **Indoor**, **Outdoor**,
**Greenhouse**, and **Other**, styled like the other settings sections.
Each section title shows its count, for example **Indoor - 3 Automations**;
empty sections show **0 Automations** without an empty-state message.
Sections start collapsed. Header names (including the hyphen) align right and
counts align left in two equal columns centered within the section header.
Select a group header to select that group. Its right-hand hamburger menu offers
**Up** and **Down** to change the section order. In the pane footer, **Add Group**
prompts for a unique name; **Remove Group** removes the selected group after
confirmation. Only empty groups can be removed; move their automations to
another group first. At least one group must remain. Group names and
section order persist across reloads.
Existing rules default to **Other**. New rules use **Other** when available,
otherwise the first remaining group.
Use the hamburger selector beside an automation's Enabled/Disabled indicator to
choose **Up** or **Down** within its group, or choose a group to move it to the
end of that section. The menu group choices match the displayed sections and
update immediately when a group is added, removed, or reordered.
Grouping and order persist across reloads and do not change
rule enablement, conditions, actions, or runtime evaluation priority.
The **New** button is in the pane footer.

To reuse a rule, open it from **Saved Automations** and select **Duplicate**
between **Saved Automations** and **New**. The editor opens an unnamed draft
with **Enable** set to **No** and copies the saved conditions and actions.
Give the copy a name, review its sensors and actors, and select **Save** to add
it as a separate automation. The original remains in **Saved Automations**.

## Automation Library

Select **Library** beside **New** to browse bundled starters and recipes. Filter
by Indoor/Outdoor/Greenhouse, Root/Leaf/Flower/Fruit, crop, and stage. The four generic
stages are Seedling, Immature, Mature, and Ready to Harvest. All bundle sections
start collapsed. Select individual rules or whole bundles; selections remain
selected while changing filters (maximum 100 per import).

The catalog contains twelve generic crop profiles, one for each
classification/environment combination. Generic starters provide low/high temperature,
relative-humidity, VPD and soil-moisture alerts, a matching BD tending-period
alert, and a stage-start reminder. These are starting points with no prescribed
growing thresholds or stage durations. Enter your own targets during review.
Crop starters and recipes import with Web UI **Alert** actions. The **Daily 8 AM
announcement** starter imports with an **Announce** action and needs no crop
or sensor bindings. It speaks the local date and time followed by “This is a
test announcement.” Enable the saved rule to use its daily 8:00–8:01 AM window.
Use the automation editor to change the time or message after import.

**Review Selected** lets you choose an existing Saved Automations group, name
each planting/variety, bind compatible sensor metrics, enter thresholds and
hysteresis, and optionally set stage start/end dates. Shared sensor bindings
apply one sensor choice to all selected alerts for a metric role. Temperature
values use the displayed units and are converted to the metric's native units
on import. Changing a sensor binding clears a generic threshold or restores an
editable recipe preset in the new units.

You can associate generic selections with a **BD Calendar Planting**. Set that planting's
**Automation stage windows** and environment in its editor first. The library
uses those dates for the selected stage and checks the planting's classification
and environment. Calendar guidance uses explicit planting stage windows when
present; older plantings retain their existing inferred stages.
Date ranges include their start and exclude their end, using
the hub timezone. Sensor alerts and BD reminders apply only within a specified
window; the stage-start template creates a one-time Calendar Date/Time event.
Unlinked sensor and BD alerts may omit a window. Stage-start reminders require
one. BD reminders use matching calendar transitions and the hub's configured
calendar location. Stage dates do not automatically enable rules or replace
previous-stage rules.

**Import Selected** validates and saves the entire selection together as disabled,
independent Advanced rules. Existing rules are preserved. Retrying an unchanged
import does not create duplicate copies. Each imported copy retains its template
ID, revision, and import batch, plus crop, stage, environment, and planting ID
when applicable, in `library_json`. Editing the saved rule preserves that provenance. Later catalog
updates and planting-date changes do not rewrite saved copies; review those
copies in the automation editor when dates change. Plantings show their linked
saved automations and enabled state.

The small bundled catalog is defined in `sensorius/saiAutomationLibrary.py`;
`ui_static/js/automation_library.js` implements browsing and review. Import uses
`AutomationManager` and the existing atomic TOML persistence path. Planting
schedules are additive fields in the existing planting JSON records; no database
schema migration is needed.

### Oyster Mushroom

Under **Indoor → Fruit → Oyster Mushroom**, select the alerts for your stage.
Set stage dates manually if you want the alerts limited to that period.

| Stage | Temperature | Humidity and air VPD | Fan and lights |
| --- | --- | --- | --- |
| Bag Incubation | Below 65°F or above 70°F | Moisture comes from the hydrated substrate in the closed bag. | Use ordinary room light, filtered gas exchange, and spacing between bags. |
| Pinning | Below 62°F or above 68°F | Humidifier reminder below 90% RH. Low/high VPD alerts outside 0.190–0.234 kPa. | Choose daily reminder windows for fresh-air exchange and gentle indirect light. |
| Fruiting | Below 62°F or above 68°F | Humidifier reminder below 85% RH and high RH alert above 90%. Low/high VPD alerts outside 0.190–0.351 kPa. | Fan reminder at 800 ppm CO₂ or higher, or choose a daily fresh-air window. Enter the same daily light window used for pinning. |

Air VPD is saturation vapor pressure at the air temperature multiplied by
`(1 − RH / 100)`. The low limit uses the lowest temperature and highest RH
target. The high limit uses the highest temperature and lowest RH target.
Pinning uses 90% RH at both ends of the temperature range. Bind the VPD alerts
to the **Ambient VPD** or **VPD** reading for the air near the block. RH alerts
use **Rel-Humidity** in percent.

Daily windows use the hub system clock and can cross midnight. Each reminder
fires when its window becomes active. Equipment reminders appear as dashboard
alerts instructing the operator to turn the equipment on.

### Cannabis drying and curing

Under **Indoor → Flower → Cannabis**, select the **Drying** or **Curing** bundle.
Bind temperature and **Rel-Humidity** sensors and enter the actual **Drying
start** date and time in the hub timezone. The selected rules use that one start
time.

| Phase | Elapsed time from drying start | Temperature | Relative humidity |
| --- | --- | --- | --- |
| Initial drying | 0 to 48 hours | 18–21°C | 40% |
| Remaining drying | 48 to 240 hours | 18–21°C | 60% |
| Curing | From 240 hours onward | 18–21°C | 60% |

At exactly 48 hours, the 60% RH rules take over. At exactly 240 hours, the
curing rules take over. Elapsed times stay the same across daylight-saving
changes. The recipe uses low and high dashboard alerts with editable thresholds
and optional hysteresis. Enable the selected rules after import. Disable the
curing rules when curing is complete, or set an end time on each saved rule.
Saved **Stage Date/Time Range** conditions display their endpoints in UTC.

## Storage

System automations are stored in:

```text
automation_settings/automations.toml
```

At runtime this resolves under the Sensorius runtime directory, for example
`/Users/<user>/Sensorius/automation_settings/automations.toml` on
macOS or `/home/<user>/Sensorius/automation_settings/automations.toml`
on Linux.

During the path transition, rules that exist only in the former
`switch_settings/automations/automations.toml` file remain active and appear
with a **Legacy — open and Save** marker. Saving one rule writes only that rule
to the new path; rules already present at the new path take precedence by rule
ID. Deleting a legacy rule records its suppression in the new file so it does
not reappear, while leaving the former file untouched as a backup.
Before replacing an existing canonical file, the manager also preserves its
previous contents as `automations.toml.bak`. A parse failure blocks mutation
instead of being treated as an empty rule set.
Deployment and repair synchronization treats `automation_settings/` as
installed runtime state and preserves it across application updates and
restarts.

`sensorius/saiAutomationManager.py` owns this file. The current schema is:

- `[Meta]`: version, notes, and optional ordered `automation_groups` names.
- `[Advanced]`: named rules with `enabled` and compact JSON `script_json`.
  Optional `group` and `position` fields store presentation metadata;
  `library_json` retains imported template provenance; older
  rules default to Other and retain rule-ID ordering until arranged.
- `[Scripts]`: optional coarse global toggles.

Organizing legacy rules writes the affected group's positions to the canonical
file and leaves the former file untouched.

## Switch Keys

Automation actions target switch keys in the form:

```text
<switch_id>::<channel_id>
```

Example:

```text
switch-sernum::S1-sernum
```

The manager keeps some alias tolerance for older `<switch_id>::<label>` shapes,
but new rules should use stable channel IDs.

## Rule Capabilities

Advanced rules can express:

- Rule-level enable/disable.
- Sensor metric thresholds, such as `Temperature_F > 82`.
- Hysteresis and minimum interval timing to reduce relay chatter.
- Time-of-day windows.
- Day-of-week schedules.
- Sunrise and sunset schedules through Astral settings.
- Timer windows through `duration_min`, `period_min`, and legacy `freq_hours`.
- Calendar events for filtered biodynamic transitions and the eight lunar phases.
- Calendar Stage Date Range conditions for date-bounded rules.
- **Severe Weather**: active NWS warnings, watches, Frost Advisories, and Heat Advisories at the Astral location.
- **System Status**: low disk space, failed database writes, sensor offline, or lost MQTT liveness.
- Multi-action rules.
- Email Notify actors with a per-action recipient when email is enabled.
- **Announce** actors for spoken updates through the hub’s audio output.
- `Alert` actors for Web UI-only notifications without relay or email actions.
  These retain the internal `none` action type for compatibility with existing
  rules. The dashboard toast uses three lines: `<automation name> @ <date time>`,
  `<trigger condition(s)>`, then `<trigger value>`. AND/OR condition groups are
  retained in the condition line. The configured sensor location is used as
  the device name when available; otherwise its sensor ID is shown.
- Revert behavior through `revert_action`.
- Optional delayed action application through `delay_s`.

Temperature conditions display thresholds and hysteresis in the selected
Metric/Imperial units. A threshold is an absolute temperature (77°F = 25°C), while
hysteresis is a difference (1.8°F = 1°C). Saving converts edited fields to the
selected metric's native units; `Temperature` stays Celsius and legacy
`Temperature_F` stays Fahrenheit. Unedited numeric fields retain their original
precision. Changing the display preference never rewrites rules or changes their
trigger points. Notification temperature values and thresholds use the preferred
units as well.

Existing rules and API requests without unit annotations retain their native
metric interpretation. The editor submits optional `value_unit` and `hyst_unit`
annotations, which the server validates and removes before storing `script_json`.
Unknown metrics are labelled as native units; no temperature conversion is guessed.
Non-temperature conditions continue to use native units. Sensorius evaluates its
own rules, including those controlling remote switches; Nodus device-native rules
and their metric storage are unchanged.

Time window behavior:

- `00:00` to `00:00` is all day.
- Other windows are inclusive of start and exclusive of end.
- Wraparound windows such as `22:00` to `06:00` are supported.

Timer behavior:

- `duration_min` controls how long a timer window stays active.
- `duration_min` ranges from 1 minute to the repeat interval minus 1 minute; the editor updates the maximum when **Every** changes.
- Hour-based intervals keep on-the-hour alignment.
- Minute-based intervals can use `anchor_epoch` so a newly saved rule starts
  from save time.

Calendar behavior:

- The Type menu lists Sensor, Time of Day, Timer, Switch state changes, Astral, Calendar, Severe Weather, System Status,
  and Or, in that order. Calendar adds a category selector and event selector (or date/time field) to the right.
- **Calendar → BD Transitions** offers **All**, **Earth/Root**, **Water/Leaf**,
  **Air/Flower**, and **Fire/Fruit**. The filter matches the incoming element.
  A new sign/element/plant-part segment produces one evaluation pulse; a daily
  rendering boundary at midnight does not itself create an event.
- **Calendar → Lunar Events** offers **All** and **New Moon**, **Waxing Crescent**,
  **First Quarter**, **Waxing Gibbous**, **Full Moon**, **Waning Gibbous**,
  **Last Quarter**, and **Waning Crescent**. These are timed apparent geocentric
  Sun–Moon elongation crossings at 0°, 45°, 90°, 135°, 180°, 225°, 270°, and 315°.
  Crescent/gibbous entries represent the phase milestones, rather than an
  entire multiday phase window or the approximate dates shown in the dashboard.
- **Calendar → Date/Time** presents a date/time field to the right. It is a
  one-time Sensorius Calendar event using the displayed IANA timezone, initially
  the hub's Astral timezone (or Time.TZ, default UTC). Save stores the local
  selection, timezone, and resolved offset-aware instant as `calendar_local`,
  `calendar_timezone`, and `calendar_at`; later timezone changes do not shift it.
  Nonexistent or ambiguous daylight-saving wall times are rejected with a clear
  error. It needs no location or ephemeris data. A past event is not replayed on
  startup, and a clock rollback cannot fire an already observed event twice.
- **Calendar → Season** offers **All**, **Imbolc**, **Spring Equinox / Ostara**,
  **Spring Equilux**, **Beltane**, **Summer Solstice / Litha**, **Lughnasadh /
  Lammas**, **Autumn Equilux**, **Autumn Equinox / Mabon**, **Samhain**, and
  **Winter Solstice / Yule**. The four solar turning points use calculated
  instants. Traditional northern-hemisphere cross-quarter observances start at
  local midnight on February 1, May 1, August 1, and October 31, respectively.
  Southern-hemisphere seasonal names follow the local seasons; Imbolc is
  August 1, Beltane November 1, Lughnasadh February 1, and Samhain April 30.
  These conventions reflect the [eightfold Wheel of the Year](https://druidry.org/druid-way/teaching-and-practice/druid-festivals);
  individual traditions may observe different dates.
- Equilux is separate from equinox: it depends on latitude and measured
  sunrise-to-sunset daylight. Sensorius finds each annual twelve-hour crossing,
  selects the neighboring local date closest to twelve hours, and triggers at
  that date's sunrise. The message states the convention, daylight duration,
  and local sunrise/sunset times. If there is no crossing (for example, near
  the equator), no equilux event is invented. See the
  [equilux definition](https://www.timeanddate.com/astronomy/equilux.html).
  Fixed observances and equilux calculations remain available without local
  ephemeris data; solstices and equinoxes require it.
- Date/Time and Season use the standard generic persistent Alert style and
  guarded Notify queue, including one event email with no CLEARED follow-up.
  Seasonal reports include the celebration name, meaning, timezone and local
  event time. Lunar imagery and phase details belong to Lunar Events.
- There are no condition time offsets. The condition pulses at the first
  automation evaluation at or after the calculated event (normally within the
  switch monitor interval). A switch actor's own Delay Action and Restore Action
  settings continue to apply. A one-pass event is not a sustained time window.
- The first valid evaluation after startup establishes a baseline, without
  replaying an old event. Local ephemeris data and resolved Astral coordinates
  and timezone are required for lunar events. Calculations warm in a worker;
  unavailable data does not trigger an event.
- An **Alert** actor shows a persistent, click-to-dismiss dashboard toast through
  the live WebSocket. BD alerts retain the incoming element's established color
  and From/To sign, element, and plant-part description. Lunar alerts retain the
  standard automation alert style. BD alerts and Notify condition reports show
  the transition time and From/To descriptions, without lunar sky details. Lunar
  alerts and Notify bodies include the Moon phase description, illumination,
  local date/time and location, moonrise/moonset, and sunrise/sunset. Missing rise/set events are identified
  explicitly, including polar conditions.
- A **Notify** actor sends one event email, without a subsequent CLEARED email.
  Each event rearms delivery independently. The guarded queue, retries, and
  rolling delivery limits still apply. The subject identifies the event and time.
- Lunar event email includes an inline PNG **Lunar Calendar** snapshot using the
  dashboard Moon texture, the event phase, four previous/upcoming phase dates,
  and local Sun/Moon times. It uses **Local View**, with the illuminated edge and
  lunar surface oriented for the configured observer at each phase's event time.
  The email also contains the full plain-text report.
  If image rendering fails, the text report is sent and an operator warning is
  logged. Image creation runs in the SMTP worker and needs no browser.
- Existing `type: "bd_transitions"` rules remain valid. The editor loads them as
  Calendar → BD Transitions → All; saving writes `type: "calendar"` with
  `calendar_kind`, `calendar_event`, and `executor_switch_id`. Legacy unsaved
  rules retain their automatic BD toast behavior, including compatibility for
  the initial empty switch/None actor representation.
- Operators can exercise the existing BD toast delivery path by sending a POST
  request to `/advanced/automations/test-bd-transition`, without changing state.

Notify behavior:

- A false-to-true rule transition sends a **TRIGGERED** message.
- A true-to-false rule transition sends a **CLEARED** message.
- Each message identifies the hub and automation, reports every evaluated
  condition grouped by AND/OR logic, includes current sensor values when
  applicable, and lists all configured switch and Notify actions.
- A rule that remains in the same state does not repeatedly send email.
- Notify delivery uses the guarded email queue with persisted delivery state,
  including the global rolling hourly and 24-hour limits and up to three
  retries after a failed SMTP attempt.
- When all delivery attempts fail, connected dashboards show a persistent
  error toast with the SMTP failure. Click the toast to dismiss it.
- Sensorius persists the last successfully emailed state for each automation
  recipient. Restarting while that state is unchanged does not resend it. If
  the current state changed while Sensorius was stopped, the corresponding
  ACTIVATED or CLEARED message remains eligible until delivery succeeds.
- Editing a Notify rule's conditions (including its sensor, metric, threshold,
  or hysteresis) starts a new notification state. A currently true condition
  can send a fresh ACTIVATED email; a currently false condition starts inactive
  without a CLEARED email for the old conditions. Renaming or saving unchanged
  conditions preserves the existing state. The manager stores an internal
  `_notification_revision` in `script_json` so this behavior survives restarts;
  existing rules without it retain their state until their conditions are edited.
  Queued messages from superseded conditions are discarded when the evaluator
  observes the edit. An SMTP send already in progress may still complete, but
  cannot mark the edited conditions as delivered.

### Voice announcements

Choose **Announce** under **Actors**, then add **What to announce** items in
speaking order. One action can combine a custom message, trigger details, current
sensor readings, the last reported switch state, time and location, Sun and Moon
information, biodynamic and seasonal events, forecasts, severe-weather alerts,
and system status. Add one Sensor reading item per metric. Use the arrows to
reorder items. Playback pauses briefly between items. Announce can run alongside
switch, Alert, and Notify actions. Each rule's announcement begins with the rule
name, followed by the selected items in order.

A rule speaks when its conditions become true. A condition that is already true
at startup establishes a baseline and can speak after it clears and becomes true
again. For a daily noon announcement, set **Time of Day** from **12:00 PM**
to **12:01 PM** and select the days it should run. The announcement fires on
entry to that window. Equal start and stop times at noon create an empty window.
A matching calendar event or active severe-weather event can speak once
per occurrence. Trigger details preserve the value or event seen by the rule.
Other items use current data when the announcement plays. Playback adds a short
pause between items. Selected sensor readings
are marked unavailable after five minutes, or three configured WeeWX update
periods if that is longer. Reported switch state may still reflect the previous
state while a command is awaiting device confirmation.

To announce both ends of a timer cycle, keep the timer and its **To previous
state** action in one rule and create a separate enabled voice rule.

1. Set the voice rule's only condition to **Switch state changes** and select the switch.
2. Choose **Either change** for On and Off, or select **Turns On** or **Turns Off**.
3. Set **Actors** to **Announce** and add a **Switch state** item for the same switch.

The voice rule also responds to manual changes and changes from other automations.
For remote switches, it uses live device reports. Retained MQTT messages and
repeated reports of the same state do not trigger speech. A state-only report
establishes a baseline when the previous state is unknown. A **Switch state** item
for the triggering switch speaks the state captured at the transition, even if
playback is delayed. **Trigger details** can also speak which switch changed and
in which direction.

Select **Play announcements** (the megaphone below the Sensorius graphic) on
the dashboard to play all enabled Announce actions in automation group, rule,
and action order. The megaphone is greyed out when there are no enabled
announcements or a legacy voice setting has paused them. Manual playback leaves condition
state and schedules alone.
The date and time appear above the graphic.

Open **General Settings > Notifications & Announcements > Announcements** to select
**Female** or **Male**. The hub displays its preferred voice and speech engine
beside the selector. To stop announcements, disable the rules that play them.
**Speech language and dialect** defaults to **Follow Display language**.
Choose a dialect to set speech independently of the dashboard language.
The choices reflect matching installed macOS voices and eSpeak NG dialects.
**Preview voice** uses the browser's audio
output. **Test host audio** uses the hub's audio output. Automatic and dashboard
megaphone playback use the hub's default output and run with the dashboard
closed. Sensorius localizes sensor readings and sensor-only trigger details
using the bundled catalog for the speech language when available. If that
language has no catalog, these items still follow Display language.
Type custom messages in the speech language you want spoken. In System mode,
**Follow Display language** uses the hub's locale. Other generated items, such as
forecast summaries and official NWS alert headlines, continue to use English
speech. macOS uses its installed voices with eSpeak NG as a fallback. Windows,
Linux, and Raspberry Pi require
eSpeak NG, which Sensorius runs at 150 words per minute. Linux and Pi also need
a working `paplay` or `aplay` output that the Sensorius process can access.
On Pi, host playback adds a quiet lead-in tone to wake the audio output before
each speech clip. See
[voice announcement dependencies](setup.md#voice-announcement-dependencies).

### Switch restore and timing

Revert behavior:

- `previous_state` restores the state that existed before the rule applied.
- `do_nothing` leaves the switch in its current state when the rule becomes
  false.
- Runtime ownership needed for `previous_state` is persisted in the switch
  settings runtime block.
- After recovery, Sensorius evaluates the current conditions. If an On window
  has ended and its saved previous state was Off, it requests Off even though
  the window ended while Sensorius was unavailable. Remote restoration ownership
  is retained until Nodus reports the restored state; command acceptance alone
  does not complete restoration. Failed or unconfirmed requests are retried by
  subsequent evaluations through the existing paced MQTT command path.
- History-based previous-state recovery also saves restoration ownership before
  sending the command, so retries survive another process restart. If conditions
  match again before restoration completes, the normal action state applies.
  This does not replay missed one-time Calendar events or change `do_nothing`.
- Actions set absolute states. They are not toggle or invert commands.
- Saving an enabled rule or enabling a disabled rule prepares every
  `previous_state` switch action with the opposite baseline: an On action starts
  from Off, and an Off action starts from On. Disabled saves, notifications, and
  `do_nothing` actions do not change switch state during save.
- Baseline preparation uses the shared controller path and waits up to 15
  seconds per channel for device confirmation. Existing rules being prepared
  are disabled first; a rejected or unconfirmed command leaves them disabled.
  Some channels may already have changed when another channel fails. Resolve
  the device error and retry save or enable. Missing/offline channels and
  channels owned by another enabled rule are rejected before preparation.
- Once enabled, conditions are evaluated normally. If they already match, the
  action may run immediately after baseline preparation; saving does not defer
  an active timer window until the next hour. Runtime startup does not reset
  baselines.
- `previous_state` is captured when an action actually changes a channel. If
  the channel is already at the requested state, the action is skipped and
  there is no new previous-state value for that action to restore.

## Paired Timer Example

Use one timer automation for paired outputs, such as alternating two LEDs or
two relay channels, by separating the baseline state from the active-window
state.

To run Green normally on and Yellow normally off, then flip them for 8 minutes
every 15 minutes:

1. Set the automation condition to `timer`, Every `15 minutes`, Duration `8`.
2. Set the action rows to the active-window state: Green off, Yellow on.
3. Set **Restore Action** to `To previous state` for both action rows.
4. Save with Enable set to Yes. Sensorius prepares Green on and Yellow off
   before enabling the rule.

During the timer window Sensorius applies the action states. When the window
ends, `To previous state` restores the baseline state that existed before the
actions changed the channels.

Do not encode the baseline as the action state. If the action rows are Green on
and Yellow off, saving the enabled rule prepares Green off and Yellow on, then
the timer window enforces Green on and Yellow off. Also note
that all action rows in a rule share the same condition groups; adding a second
condition row does not bind one condition to one action and another condition
to another action.

## System Status

Select **System Status** and choose one of the following on any supported host OS:

| Status | Default | Behavior |
| --- | --- | --- |
| Low disk space | Below 1 GiB free | User-selectable GiB threshold on the filesystem containing the active database. Disk metadata refreshes every 30 seconds. |
| Database write errors | 3 consecutive failures | User-selectable count of failed reading or switch-event writes after recovery attempts. A successful reading or switch-event write resets the count. |
| Sensor offline | More than 60 minutes | Select a discovered MQTT sensor reporting offline while its physical host is still communicating. |
| MQTT disconnected | More than 15 minutes | Select a discovered MQTT sensor or switch whose physical host has lost liveness. An offline child sensor alone does not indicate a disconnected host. |

1 GiB is 1,073,741,824 bytes. Both device durations are editable in minutes.
The device selector includes **All**. For Sensor offline this monitors all
discovered MQTT sensors; for MQTT disconnected it monitors sensors and switches.
The condition activates when **any** device exceeds its own outage duration,
and reports the affected devices. Newly discovered devices join automatically.
No discovered devices, or pending/unavailable status without a qualifying fault,
keeps the condition unknown rather than reporting recovery.
Device selections currently use Nodus discovery, heartbeat, report, and
availability data; these conditions do not poll device HTTP endpoints.
They cannot distinguish a host power/network failure from a broker outage.

Use **Alert** for a dashboard notification or **Notify** for activation and
recovery email. Standard AND/OR groups and switch actors also work. Unavailable
telemetry does not activate or clear an alert, or change an active switch action,
unless another known AND/OR condition decides the rule. Disk samples older than
90 seconds are unavailable.

Outage durations start when an enabled rule observes the fault, reset after
reconnection or interrupted observation, and restart with Sensorius. During a
duration warm-up, an existing alert remains active until an online state is
observed or another known condition decides the rule. A host that
stops communicating makes the sensor-offline status unavailable; use MQTT
disconnected to monitor that outage. Database failure counts are also in memory
and restart at zero. Input validation failures and post-write listener errors do
not count as database write errors; errors in other database maintenance or
metadata operations are outside this condition.

## Severe Weather

Select **Severe Weather** as a condition. It has no additional parameters and
requires **US · National Weather Service** as the forecast provider. Sensorius
validates the Astral coordinates with the NWS point service and a US state or
territory before polling the location-filtered active-alert feed once per minute.
MET Norway, Open-Meteo, Disabled, and unsupported locations cannot trigger it.
Actual weather and geophysical warnings and watches qualify, along with Frost
Advisories and Heat Advisories. An event must be effective and unexpired.

The condition can be combined with other conditions using the existing AND/OR
groups and can target any existing actor. Each automation/actor runs at most
once for a given event. NWS CAP references and VTEC identities correlate updates
with the original event. Trigger receipts live in SQLite `weather_alert_state`
and survive restarts and condition edits. Separate events can each trigger,
even when their periods overlap. Receipts are retained for 90 days after the
last sighting of an event. Explicitly disabling and saving an existing weather
automation, then enabling and saving it, rearms its actors for one new trigger
per active event. Saving an already-enabled rule, dismissing an Alert, restarting
the application, or receiving an NWS update does not rearm it.

- **Alert** displays the event type, headline, onset/end times in the Astral
  timezone, expected duration, affected area, description, and instructions.
  Dismissing this toast does not cause it to return on subsequent polls or a
  restart. Pending weather Alerts persist in SQLite and are delivered when a
  dashboard connects (within its 15-second refresh interval). Dismissal is saved
  separately and applies to every dashboard. Expired or cancelled events are
  no longer replayed. Older trigger receipts without a saved message cannot be
  replayed; this delivery protection applies to newly triggered events.
- **Notify** uses the same details in an email and the event type in its subject.
  The existing email delivery queue handles delivery attempts. No separate
  recovery email is generated for this event condition. Once accepted into the
  queue, the event receipt prevents re-enqueueing after restart; a process crash
  before the queued email is sent can therefore lose that delivery.
- **Switch** respects the configured delay and reversion behavior. After the
  event action succeeds, it is not repeatedly reasserted. A configured return
  to previous state runs when the rule becomes false.

The dashboard forecast content and Caelus Forecast button remain orange while
qualifying warnings are valid, independently of whether an automation exists
or its toast has been dismissed. Caelus replaces its daily synopsis with all
active event details. Expiry/cancellation restores the normal forecast. On a
feed failure, previously received warnings remain visible only until their
expiry/end; Caelus marks their details as potentially stale.

## Astral Conditions

Astral conditions require location and timezone settings from:

- Manual `[Astral].LATITUDE`, `[Astral].LONGITUDE`, and
  `[Astral].TIMEZONE`, or
- IP geolocation when `[Astral].AUTO_IP = true`.

Supported Astral events include:

- `sunrise`
- `sunset`
- `sunrise_to_sunset`
- `sunset_to_sunrise`

Selecting the `Alert` actor publishes a persistent, click-to-dismiss Web UI
notification when an Astral rule changes from false to true. This supports sunrise,
sunset, and Astral window notifications without changing a relay or sending
email. The same actor is available for other condition types and emits one
toast per false-to-true transition.

Window modes can let one automation turn a channel on at the beginning of a
window and revert it at the end.

## Runtime Evaluation

Each switch controller runs `run_controladora_monitor(...)` every few seconds.

Evaluation order:

1. Check whether any enabled rule applies to the switch.
2. Read live bound sensor values when a local sensor is available.
3. Fall back to cached values or DB-backed data paths where implemented.
4. Evaluate Advanced rules.
5. Call `set_state(...)` for actions that should change a switch.
6. Record state changes through `sensorius.saiDataLogger.log_switch_event`.

Manual UI toggles are blocked when an enabled Advanced automation owns the same
switch key. Disable the automation before manual operation.

## Nodus Ownership Status

Sensorius reports enabled Advanced rules that target Nodus channels back to the
physical device. This is presentation metadata only: Nodus continues to accept
normal channel commands and does not evaluate Sensorius rules locally.

- Status: `nodus/<device_id>/automation/sensorius/status`
- Availability: `nodus/<device_id>/automation/sensorius/availability`
- Both payloads are retained. Availability is refreshed every 60 seconds.
- Nodus treats the controller as unavailable after 180 seconds without a fresh
  online lease and removes the automation highlight.
- Removing or disabling a rule publishes a status snapshot without that channel.

The Nodus web UI uses a green State-cell background and lists the controlling
Sensorius rule names while the corresponding lease is fresh.

## Extension Notes

- Add new rule fields through the Advanced JSON schema and
  `sensorius/saiAutomationManager.py`, then update the UI and tests.
- Keep the shared switch controller interface stable:
  `get_switch_names`, `get_state`, `set_state`, `override_script`,
  `last_state`, and `run_controladora_monitor`.
- Use existing tests in `testApparatus/test_automation_contract.py` and
  `testApparatus/test_sai_switch_trigger_manager_compat.py` as starting points
  for automation changes.

## Manual Auto-Off Clock Handling

Manual auto-off countdowns use monotonic elapsed time. Host clock corrections
cannot shorten or extend a running countdown. The UI still receives an epoch
deadline and remaining seconds, recalculated from that elapsed-time clock.
Timers remain runtime-only and send one Off attempt on expiry; the existing
manual/Advanced automation ownership rules are unchanged.


## Export And Import Saved Automations

The Saved Automations footer places **Remove Group** and **Add Group** on the
left, **Export** (light green) and **Import** (green) in the middle, and **Library**
and **New** on the right. These sections stack on narrow screens.

**Export** saves all saved Advanced automations and the ordered group list. The
native desktop window uses the OS Save dialog. A web browser uses its file-save
picker when available, otherwise its normal download flow. The default name is
`automations.yy.doy.ver-hh-mm.json`: two-digit export year, three-digit export
day of year, application patch number, and hour/minute in the hub timezone. The
same filename format is used on every OS.

The UTF-8 file is indented JSON so it can be read in a text editor. Conditions
and actions appear as structured objects, rather than escaped `script_json`
strings. It contains a `format` marker (`sensorius-automations`),
`format_version` (`1`), full `application_version`, timezone-aware `exported_at`,
`value_units` (`native`), `groups`, and `automations`. Quantities retain their
stored native units, independent of the dashboard display units. Runtime-only
annotations are excluded. Each automation includes its source ID, group,
position, enabled state, script, and optional Library provenance.

**Import** opens the OS Open dialog in the desktop window, or a browser file
picker. A `.json` extension alone is insufficient: Sensorius validates UTF-8,
JSON syntax, duplicate keys, the format marker and version, required structure,
unique groups and source rule IDs, condition/action kinds, values, dates, and file
limits. The file can contain up to 1,000 rules and 4 MiB; each rule can contain
up to 100 conditions and 100 actions, within the editor’s 64 KiB script limit. Unknown format versions, malformed rules,
and non-finite values are rejected before any settings are written.

After validation, a confirmation shows the number of automations and groups.
Confirming adds independent **disabled copies** in one atomic settings update;
existing rules are never replaced. Groups with matching names (ignoring case)
are reused; missing groups are appended, and imported rules preserve their
relative order within each group. Empty groups are included. Canceling either
the file picker or confirmation leaves settings untouched. If applying an import
fails, select **Import** again to retry the same file without duplicating copies.
Selecting the same file after a completed import intentionally creates another
set of copies.

Review sensor and switch bindings, dates, and email recipients before enabling
imported rules, especially when moving a file between hubs. Sensor IDs, switch
keys, and planting references are copied as saved; device configuration, planting
records, credentials, and global Script toggles are not transferred. Plain JSON
can be edited, but edits must still satisfy the supported schema on import.
