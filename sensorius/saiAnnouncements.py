"""Compose and queue spoken Advanced automation actions.

The system automation evaluator submits small jobs with captured trigger details.
One supervised worker resolves current content, synthesizes audio and serializes
host playback. Manual playback reads the same saved actions and group order.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, replace
from datetime import datetime, timezone
import json
import math
import textwrap
from types import SimpleNamespace
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .saiAutomationManager import AutomationManager, automation_group, automation_groups, automation_position
from .saiAutomationEvaluation import evaluate_condition_groups
from .saiDisplayUnits import display_conversion
from .saiMetricNames import native_metric_name
from .saiSensorSettingsManager import SensorSettingsManager
from .saiHomeAssistantMqtt import metric_meta_for_metric
from .saiLocalization import CATALOGS, DEFAULT_LOCALE, DisplayLocale, resolve_announcement_locale
from .saiSpeech import (
    DEFAULT_VOICE, FOLLOW_DISPLAY, MAX_SPEECH_TEXT, SPEECH_DIALECTS, VOICE_CHOICES, play_on_host, render_speech,
)
from .saiSystemStatus import normalize_system_status_condition, system_status_groups_unknown
from .saiUtils import printDM
from .sensor_modules.station_weewx import DEFAULT_SENSOR_ID as WEEWX_SENSOR_ID, DEFAULT_UPDATE_PERIOD_SEC as WEEWX_PERIOD

TASK_NAME = "Voice Announcements"
TEST_MESSAGE = "This is a Sensorius voice announcement."
ITEM_PAUSE_SECONDS = 0.05
SWITCH_CHANGE = "switch_change"
SENTENCE_ENDINGS = (".", "!", "?", "。", "！", "？", "؟", "।")
SIMPLE_ITEMS = {"trigger", "date_time", "location", "sunrise", "sunset", "daylight", "moon",
                "biodynamic", "lunar_event", "season", "forecast_today", "weather_alerts"}
SPOKEN_UNITS = {
    "°C": "degrees Celsius", "°F": "degrees Fahrenheit", "%": "percent",
    "°": "degrees", "hPa": "hectopascals", "inHg": "inches of mercury", "kPa": "kilopascals",
    "mm": "millimeters", "cm": "centimeters", "in": "inches", "ft": "feet", "m": "meters",
    "km/h": "kilometers per hour", "mph": "miles per hour", "m/s": "meters per second",
    "mm/h": "millimeters per hour", "in/h": "inches per hour", "in/hr": "inches per hour", "mm/hr": "millimeters per hour",
    "km": "kilometers", "mi": "miles", "W/m²": "watts per square meter", "lx": "lux",
    "V": "volts", "ppm": "parts per million",
}


def _text(value, limit=128):
    if isinstance(value, str) and 0 < len(value.strip()) <= limit and not any(ord(c) < 32 for c in value):
        return value.strip()
    raise ValueError("Enter valid announcement content.")


def normalize_switch_change_condition(condition: dict) -> dict:
    """Validate the switch channel and transition direction."""
    key = _text(condition.get("switch_key"), 256)
    direction = condition.get("direction", "either")
    if key.count("::") != 1 or not all(part.strip() for part in key.split("::")):
        raise ValueError("Select a switch channel for Switch state changes.")
    if direction not in ("either", "on", "off"):
        raise ValueError("Select Either change, Turns On, or Turns Off.")
    return {"type": SWITCH_CHANGE, "switch_key": key, "direction": direction}


def validate_switch_change_rule(conditions: list, actions: list) -> None:
    """Require a single switch transition trigger with voice actions."""
    if any(condition.get("type") == SWITCH_CHANGE for condition in conditions):
        if len(conditions) != 1 or not actions or any(action.get("type") != "announce" for action in actions):
            raise ValueError("Use Switch state changes as the only condition, with Announce actions.")


def normalize_announce_action(action: dict) -> dict:
    """Validate one Announce action for form saves, imports, and runtime loading."""
    items = action.get("items")
    if not isinstance(items, list) or not 1 <= len(items) <= 16:
        raise ValueError("Add between 1 and 16 items to each Announce action.")
    normalized = []
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("type"), str):
            raise ValueError("Select a valid announcement item.")
        kind = item["type"]
        content = {}
        if kind == "message":
            content["text"] = _text(item.get("text"), 600)
        elif kind == "sensor":
            content = {key: _text(item.get(key)) for key in ("sensor", "metric")}
            sensor_id = content["sensor"]
            if sensor_id in {".", ".."} or "/" in sensor_id or "\\" in sensor_id:
                raise ValueError("Select a valid sensor.")
        elif kind == "switch":
            key = _text(item.get("switch_key"), 256)
            if key.count("::") != 1 or not all(key.split("::")):
                raise ValueError("Select a switch channel to announce.")
            content["switch_key"] = key
        elif kind in {"forecast_hours", "forecast_days"}:
            count = item.get("count")
            maximum = 24 if kind == "forecast_hours" else 6
            if type(count) is not int or not 1 <= count <= maximum:
                raise ValueError(f"Choose between 1 and {maximum} forecast periods.")
            content["count"] = count
        elif kind == "system_status":
            status = normalize_system_status_condition(item)
            if status.get("device_id") == "__all__":
                raise ValueError("Select one device to announce.")
            content = {key: status[key] for key in ("status", "device_id", "device_type") if key in status}
        elif kind not in SIMPLE_ITEMS:
            raise ValueError("Select a valid announcement item.")
        normalized.append({"type": kind, **content})
    return {"type": "announce", "executor_switch_id": "__system__", "items": normalized}


def announcement_voice(settings, *, reload_if_changed=False) -> str:
    """Read the saved voice, retaining the mute on installations set to Off."""
    options = {"reload_if_changed": True} if reload_if_changed else {}
    value = settings.get_setting("Announcements", "VOICE", DEFAULT_VOICE, **options)
    return value if value == "off" or value in VOICE_CHOICES else DEFAULT_VOICE


def announcement_locale(settings, *, reload_if_changed=False) -> DisplayLocale:
    """Resolve the saved language used for hub playback and previews."""
    options = {"reload_if_changed": True} if reload_if_changed else {}
    mode = settings.get_setting("Display", "language_mode", "system", **options)
    return resolve_announcement_locale(mode)


def announcement_dialect(settings, *, reload_if_changed=False) -> str:
    """Read the saved dialect override or follow the hub's Display language."""
    options = {"reload_if_changed": True} if reload_if_changed else {}
    value = settings.get_setting("Announcements", "DIALECT", FOLLOW_DISPLAY, **options)
    return value if isinstance(value, str) and value in SPEECH_DIALECTS else FOLLOW_DISPLAY


def speech_dialect_for_locale(locale: DisplayLocale) -> str:
    """Use a regional pronunciation when it belongs to the text's language."""
    if locale.region in SPEECH_DIALECTS and locale.region.split("-", 1)[0] == locale.language.split("-", 1)[0]:
        return locale.region
    return locale.language


@dataclass(frozen=True)
class Announcement:
    """A saved action and the details captured when it fired."""

    rule_id: str
    name: str
    action: dict
    trigger: str = ""
    conditions: list | None = None
    trigger_language: str = DEFAULT_LOCALE
    switch_event: tuple[str, bool] | None = None


@dataclass(frozen=True)
class _SpokenPart:
    text: str
    language: str


@dataclass
class _Batch:
    announcements: tuple[Announcement, ...] = ()
    manual: bool = False
    test_voice: str = ""
    test_dialect: str | None = None
    result: asyncio.Future | None = None
    weather: tuple | None = None

    @property
    def weather_slot(self):
        if self.weather:
            _, event, actor_key = self.weather
            return actor_key, event["event_key"]
        return None


def _enabled(value):
    if isinstance(value, str):
        return value.strip().lower() not in {"0", "false", "no", "off", ""}
    return bool(value)


def _saved_announcements(data):
    groups = {group: index for index, group in enumerate(automation_groups(data))}

    def order(entry):
        rule_id, rule = entry
        return groups[automation_group(rule)], automation_position(rule), rule_id

    rules = ((key, rule) for key, rule in data.get("Advanced", {}).items() if isinstance(rule, dict))
    for rule_id, rule in sorted(rules, key=order):
        yield from _rule_announcements(rule_id, rule)


def _rule_announcements(rule_id, rule):
    if not _enabled(rule.get("enabled", False)):
        return
    try:
        script = json.loads(rule.get("script_json", "{}"))
        if not _enabled(script.get("enabled", True)):
            return
        for action in script.get("actions") or []:
            if action.get("type") == "announce":
                yield Announcement(rule_id, script.get("name") or rule_id,
                                   normalize_announce_action(action), conditions=script.get("conditions"))
    except (ValueError, TypeError, AttributeError) as exc:
        printDM(f"Invalid announcement in {rule_id}: {exc}", location=__name__, level="warning")


def _spoken_value(metric, value, unit_system, locale=DisplayLocale()):
    try:
        number = float(value)
    except (ValueError, TypeError):
        return ""
    if not math.isfinite(number):
        return ""
    native_unit = metric_meta_for_metric(metric).get("unit", "")
    config = display_conversion(metric, native_unit, unit_system)
    number = number * config["factor"] + config["offset"]
    fmt = f"{number:.2f}".rstrip("0").rstrip(".")
    if locale.language in {"de-DE", "es-419", "fr-CA", "it-IT", "nl-NL", "pl-PL", "pt-BR", "uk-UA"}:
        fmt = fmt.replace(".", ",")
    unit = config["unit"]
    if unit in SPOKEN_UNITS:
        template = f"{{value}} {SPOKEN_UNITS[unit]}"
        localized = locale.translate(template)
        if localized != template:
            return localized.format(value=fmt)
    return f"{fmt} {locale.translate(SPOKEN_UNITS.get(unit, unit))}".strip()


def _metric_label(metric, locale=DisplayLocale()):
    label = metric.removesuffix("_F").replace("_", " ")
    if locale.language != DEFAULT_LOCALE:
        for key in (metric, native_metric_name(metric), label):
            translated = locale.translate(key)
            if translated != key:
                return translated
    return label


def _parse_time(value):
    try:
        observed = datetime.fromisoformat(value)
        return observed if observed.tzinfo else observed.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _time_label(value):
    return value.strftime("%I:%M %p").lstrip("0")


class AnnouncementService:
    """Own the hub's voice queue and resolve action content through runtime services."""

    def __init__(self, *, settings, data_logger, switch_controllers, supervisor=None):
        self.settings = settings
        self.data_logger = data_logger
        self.switch_controllers = switch_controllers
        self.supervisor = supervisor
        self.queue = asyncio.Queue(maxsize=12)
        self.manual_pending = False
        self.test_pending = False
        self.render_lock = asyncio.Lock()
        self._running = False
        self._playing = False
        self._event_loop = None
        self._switch_events = asyncio.Queue(maxsize=self.queue.maxsize)
        self._pending_weather = set()
        self._rule_states = {}
        self._sensor_settings = SensorSettingsManager("sensor_settings")
        if listen := getattr(data_logger, "add_switch_event_listener", None):
            listen(self._on_switch_transition, transitions_only=True)

    def _on_switch_transition(self, switch_key, is_on, _timestamp, _source, _sensor_id):
        loop = self._event_loop
        if loop is not None:
            loop.call_soon_threadsafe(self._queue_switch_event, switch_key, is_on)

    def _queue_switch_event(self, switch_key, is_on):
        if not self._running:
            return
        try:
            self._switch_events.put_nowait((switch_key, is_on))
        except asyncio.QueueFull:
            printDM("Switch event queue is full. Skipped a voice announcement trigger.",
                    location=__name__, level="warning")

    def _switch_announcements(self, switch_key, is_on):
        direction = "on" if is_on else "off"
        jobs = []
        for job in self._load_rules():
            conditions = job.conditions or []
            if len(conditions) != 1 or conditions[0].get("type") != SWITCH_CHANGE:
                continue
            condition = conditions[0]
            if str(condition.get("switch_key", "")).casefold() != switch_key.casefold():
                continue
            if condition.get("direction", "either") not in ("either", direction):
                continue
            jobs.append(replace(job, switch_event=(switch_key, is_on)))
        return tuple(jobs)

    async def _watch_switch_events(self):
        while True:
            switch_key, is_on = await self._switch_events.get()
            try:
                jobs = await asyncio.to_thread(self._switch_announcements, switch_key, is_on)
                if jobs:
                    self.enqueue(jobs)
            except Exception as exc:
                printDM(f"Switch state announcement failed: {exc}", location=__name__, level="warning")
            finally:
                self._switch_events.task_done()

    def enqueue(self, announcements: tuple[Announcement, ...], *, weather=None) -> bool:
        """Accept an automation occurrence without waiting for synthesis or playback."""
        if not self._running or announcement_voice(self.settings, reload_if_changed=True) == "off":
            return False
        batch = _Batch(announcements, weather=weather)
        slot = batch.weather_slot
        if slot in self._pending_weather:
            return False
        try:
            self.queue.put_nowait(batch)
        except asyncio.QueueFull:
            printDM("Voice queue is full. Skipped an automation announcement.", location=__name__, level="warning")
            return False
        if slot is not None:
            self._pending_weather.add(slot)
        return True

    def forget_inactive_rules(self, rule_ids: set[str]) -> None:
        """Drop edge baselines when rules are disabled or removed."""
        for rule_id in self._rule_states.keys() - rule_ids:
            del self._rule_states[rule_id]

    @staticmethod
    def _load_rules():
        return tuple(_saved_announcements(AutomationManager("automation_settings").load("__all__")))

    async def playback_available(self) -> bool:
        """Report whether an enabled announcement can be played on this hub."""
        if not self._running or announcement_voice(self.settings, reload_if_changed=True) == "off":
            return False
        return bool(await asyncio.to_thread(self._load_rules))

    @staticmethod
    def _still_enabled(job):
        rule = AutomationManager("automation_settings").load("__all__")["Advanced"].get(job.rule_id, {})
        return any(saved.action == job.action and saved.conditions == job.conditions
                   for saved in _rule_announcements(job.rule_id, rule))

    async def play_enabled(self) -> int:
        """Queue all enabled announcements in display order without evaluating conditions."""
        if not self._running:
            raise RuntimeError("Announcement playback is unavailable.")
        if announcement_voice(self.settings, reload_if_changed=True) == "off":
            raise ValueError("Enable a voice in General Settings to play announcements.")
        if self.manual_pending:
            raise RuntimeError("Announcements are already queued or playing.")
        self.manual_pending = True
        try:
            announcements = await asyncio.to_thread(self._load_rules)
            if not announcements:
                raise ValueError("No enabled announcements.")
            self.queue.put_nowait(_Batch(announcements, manual=True))
        except asyncio.QueueFull as exc:
            self.manual_pending = False
            raise RuntimeError("The announcement queue is full.") from exc
        except (Exception, asyncio.CancelledError):
            self.manual_pending = False
            raise
        return len(announcements)

    async def preview(self, voice: str, dialect: str | None = None) -> bytes:
        """Render the fixed browser preview through the shared speech engine."""
        if self.render_lock.locked():
            raise RuntimeError("The speech engine is busy.")
        text, language = await asyncio.to_thread(self._voice_test_content, dialect)
        async with self.render_lock:
            return await render_speech(text, voice, language=language)

    async def test_host(self, voice: str, dialect: str | None = None) -> None:
        """Play the fixed test through the host worker and report playback errors."""
        if voice not in VOICE_CHOICES:
            raise ValueError("Choose an enabled voice.")
        self._validate_dialect(dialect)
        if not self._running or self._playing or self.test_pending or not self.queue.empty():
            raise RuntimeError("Hub audio is busy or unavailable.")
        result = asyncio.get_running_loop().create_future()
        self.queue.put_nowait(_Batch(test_voice=voice, test_dialect=dialect, result=result))
        self.test_pending = True
        error = await asyncio.wait_for(result, 60)
        if error:
            raise RuntimeError(error)

    @staticmethod
    def _validate_dialect(dialect):
        if dialect not in (None, FOLLOW_DISPLAY) and dialect not in SPEECH_DIALECTS:
            raise ValueError("Choose a supported speech language or dialect.")

    def _speech_locale(self, dialect=None):
        if dialect is None:
            dialect = announcement_dialect(self.settings, reload_if_changed=True)
        base = dialect.split("-", 1)[0]
        catalog = DEFAULT_LOCALE if base == "en" else CATALOGS.get(base)
        if catalog:
            return DisplayLocale(catalog, dialect)
        return announcement_locale(self.settings, reload_if_changed=True)

    def _voice_test_content(self, dialect):
        self._validate_dialect(dialect)
        if dialect is None:
            dialect = announcement_dialect(self.settings, reload_if_changed=True)
        if dialect == "id-ID":
            return "Ini adalah pengumuman suara Sensorius.", dialect
        locale = self._speech_locale(dialect)
        return locale.translate(TEST_MESSAGE), speech_dialect_for_locale(locale)

    def _now(self):
        name = self.settings.get_setting("Astral", "TIMEZONE", "") or self.settings.get_setting("Time", "TZ", "UTC")
        try:
            zone = ZoneInfo(name)
        except (TypeError, ValueError, ZoneInfoNotFoundError):
            zone = timezone.utc
        return datetime.now(zone)

    def _sensor_name(self, sensor_id):
        try:
            location = self._sensor_settings.get_setting(sensor_id, "Sensor.LOCATION", "")
        except FileNotFoundError:
            return sensor_id
        return str(location or "").strip() or sensor_id

    def _reading_age_limit(self, sensor_id):
        if sensor_id == self.settings.get_setting("WeeWX", "SENSOR_ID", WEEWX_SENSOR_ID):
            try:
                return max(300, 3 * float(self.settings.get_setting("WeeWX", "UPDATE_PERIOD_SEC", WEEWX_PERIOD)))
            except (TypeError, ValueError):
                pass
        return 300

    def _switch_target(self, key):
        sid, channel_id = key.split("::")
        for controller in tuple(self.switch_controllers.values()):
            if controller.switch_id.casefold() != sid.casefold():
                continue
            label = controller.label_for_channel_id(channel_id)
            if not label and channel_id in controller.get_switch_names():
                label = channel_id
            if label:
                return controller, label
        return None, channel_id

    def _switch_state(self, key):
        controller, label = self._switch_target(key)
        if controller is not None:
            ecowitt = getattr(controller, "is_ecowitt", False)
            remote = getattr(controller, "is_remote", False)
            if (ecowitt and controller.available) or (not (remote or ecowitt) and controller.is_present):
                return f"{label} is {'on' if controller.get_state(label) else 'off'}"
            ingest = getattr(controller, "mqtt_ingest", None)
            if remote and ingest is not None:
                cached = ingest.get_last_switch_state(controller.switch_id) or {}
                channel = controller.channel_id_for_label.get(label) or key.split("::")[1]
                for candidate in (channel, channel.lower(), label, label.lower()):
                    state = str(cached.get(candidate, "")).lower()
                    if state in {"on", "off"}:
                        return f"{label} was last reported {state}"
            if state := self.data_logger.get_latest_switch_state(controller._switch_key(label)):
                return f"{label} was last reported {state.lower()}"
        return f"{label} state is unavailable"

    def _system_status(self, item):
        service = getattr(self.data_logger, "system_status_service", None)
        if service is None:
            return "System status is unavailable"
        return service.describe(item)

    def _compose_parts(self, announcement, forecast, now, locale, dialect=FOLLOW_DISPLAY):
        from .saiWeatherAstronomy import astronomy_context, moon_phase_context

        items = announcement.action["items"]
        switch_event = announcement.switch_event
        if switch_event:
            event_key, event_on = switch_event
            _, event_label = self._switch_target(event_key)
            event_state = "on" if event_on else "off"
        kinds = {item["type"] for item in items}
        unit_system = self.settings.get_setting("Display", "unit_system", "Imperial")
        metrics = dict.fromkeys((item["sensor"], item["metric"]) for item in items if item["type"] == "sensor")
        readings = {key: self.data_logger.get_latest_metric_reading(*key) for key in metrics}
        sky = {}
        if kinds & {"sunrise", "sunset", "daylight", "lunar_event", "season"}:
            try:
                location = self.settings.resolve_astral_location(persist_if_auto=False, timeout_sec=2.5) or {}
            except (OSError, ValueError, TimeoutError):
                location = {}
            if all(location.get(key) is not None for key in ("lat", "lon", "tz")):
                adapter = SimpleNamespace(latitude=location["lat"], longitude=location["lon"],
                                          timezone=location["tz"], location_name=location.get("name"))
                sky = astronomy_context(adapter, at=now)
        parts = []
        spoken_dialect = speech_dialect_for_locale(locale)
        custom_dialect = spoken_dialect if dialect == FOLLOW_DISPLAY else dialect
        english_dialect = spoken_dialect if locale.language == DEFAULT_LOCALE else DEFAULT_LOCALE
        for item in items:
            kind = item["type"]
            language = english_dialect
            if kind == "message":
                part = item["text"]
                language = custom_dialect
            elif kind == "trigger":
                if switch_event:
                    details = f"{event_label} turned {event_state}"
                elif announcement.trigger:
                    language = announcement.trigger_language
                    details = announcement.trigger
                else:
                    language = spoken_dialect
                    details = locale.translate("Played manually. No automation condition triggered")
                part = details
            elif kind == "sensor":
                sid, metric = item["sensor"], item["metric"]
                value, observed = readings[sid, metric]
                language = spoken_dialect
                fields = {"sensor": self._sensor_name(sid), "metric": _metric_label(metric, locale)}
                spoken = _spoken_value(native_metric_name(metric), value, unit_system, locale)
                if observed is None or not spoken:
                    part = locale.translate("{sensor} {metric} is unavailable", **fields)
                elif not 0 <= now.timestamp() - observed <= self._reading_age_limit(sid):
                    part = locale.translate("{sensor} {metric} has no recent reading", **fields)
                else:
                    part = locale.translate("{sensor} {metric} is {value}", **fields, value=spoken)
            elif kind == "switch":
                if switch_event and item["switch_key"].casefold() == event_key.casefold():
                    part = f"{event_label} is {event_state}"
                else:
                    part = self._switch_state(item["switch_key"])
            elif kind == "date_time":
                part = f"{now:%A, %B} {now.day}, {now.year}. The time is {_time_label(now)}"
            elif kind == "location":
                language = spoken_dialect
                part = self.settings.get_setting("Astral", "LOCATION_NAME", "") or locale.translate("Location name is unavailable")
            elif kind in {"sunrise", "sunset"}:
                display = sky.get(f"{kind}_display")
                part = f"{kind.title()}. {display}" if display and display != "—" else f"{kind.title()} is unavailable"
            elif kind == "daylight":
                duration = sky.get("daylight_hours")
                if duration is None:
                    part = "Daylight duration is unavailable"
                else:
                    hours, minutes = divmod(round(duration * 60), 60)
                    part = f"Daylight today is {hours} hours and {minutes} minutes"
            elif kind == "moon":
                part = f"Moon phase. {moon_phase_context(now)['name']}"
            elif kind == "biodynamic":
                from .saiBiodynamicCalendarApp import get_registered_biodynamic_calendar_service

                service = get_registered_biodynamic_calendar_service()
                segment = service.current_transition_sync() if service is not None else {}
                fields = ", ".join(str(segment[key]) for key in ("sign", "element", "plant_part") if segment.get(key))
                transition = _parse_time(segment.get("transition_at"))
                since = f", since {_time_label(transition.astimezone(now.tzinfo))}" if transition and fields else ""
                part = f"Biodynamic calendar. {fields or 'Current segment unavailable'}{since}"
            elif kind == "lunar_event":
                phases = sky.get("upcoming_phases") or []
                next_phase = phases[0] if phases else {}
                phase = next_phase.get("name") or "Lunar event unavailable"
                day = next_phase.get("date_label")
                part = f"Next lunar event. {phase}" + (f", {day}" if day else "")
            elif kind == "season":
                event = sky.get("next_season_label") or "Seasonal event unavailable"
                day = sky.get("next_season_date")
                part = f"Next seasonal event. {event}" + (f", {day}" if day and day != "—" else "")
            elif kind.startswith("forecast_"):
                part = _forecast_text(forecast, item, now, unit_system)
            elif kind == "weather_alerts":
                service = getattr(self.data_logger, "weather_alert_service", None)
                alerts = service.snapshot() if service else {}
                if not alerts.get("enabled") or not alerts.get("checked_at"):
                    part = "Severe weather alerts are unavailable"
                else:
                    headlines = [event.get("headline") or event.get("event") for event in alerts["events"]]
                    part = ". ".join(headline for headline in headlines if headline) or "No active severe weather alerts"
                    if alerts.get("stale"):
                        part = f"Cached severe weather alerts. {part}"
            else:
                part = self._system_status(item)
            part = part.strip()
            if part:
                text = part if part.endswith(SENTENCE_ENDINGS) else part + "."
                parts.append(_SpokenPart(text, language))
        return parts

    async def _play_batch(self, batch):
        if batch.test_voice:
            text, language = await asyncio.to_thread(self._voice_test_content, batch.test_dialect)
            async with self.render_lock:
                clip = await render_speech(text, batch.test_voice, language=language)
            await play_on_host(clip)
            return
        from .saiWeatherForecast import get_weather_forecast_payload

        spoken_rule_ids = set()
        for job in batch.announcements:
            if not await asyncio.to_thread(self._still_enabled, job):
                continue
            if batch.weather:
                weather_service, event, _ = batch.weather
                if not any(active["event_key"] == event["event_key"]
                           for active in weather_service.snapshot()["events"]):
                    return
            voice = announcement_voice(self.settings, reload_if_changed=True)
            if voice == "off":
                return
            forecast = {}
            items = job.action["items"]
            if any(item["type"].startswith("forecast_") for item in items):
                days = max((item["count"] for item in items if item["type"] == "forecast_days"), default=1)
                forecast = await get_weather_forecast_payload(self.settings, db_path=self.data_logger.db_path, min_days=days)
            dialect = announcement_dialect(self.settings, reload_if_changed=True)
            locale = await asyncio.to_thread(self._speech_locale, dialect)
            parts = await asyncio.to_thread(self._compose_parts, job, forecast, self._now(), locale, dialect)
            if not parts:
                continue
            if job.rule_id not in spoken_rule_ids:
                name = str(job.name).strip() or job.rule_id
                if not name.endswith(SENTENCE_ENDINGS):
                    name += "."
                language = speech_dialect_for_locale(locale) if dialect == FOLLOW_DISPLAY else dialect
                parts.insert(0, _SpokenPart(name, language))
                spoken_rule_ids.add(job.rule_id)
            if batch.weather and batch.weather_slot in self._pending_weather:
                weather_service, event, actor_key = batch.weather
                if weather_service.pending([event], actor_key):
                    weather_service.mark_triggered([event], actor_key)
            for index, part in enumerate(parts):
                if index:
                    await asyncio.sleep(ITEM_PAUSE_SECONDS)
                for text in textwrap.wrap(part.text, width=MAX_SPEECH_TEXT):
                    if announcement_voice(self.settings, reload_if_changed=True) == "off":
                        return
                    async with self.render_lock:
                        clip = await render_speech(text, voice, language=part.language)
                    if announcement_voice(self.settings, reload_if_changed=True) == "off":
                        return
                    await play_on_host(clip)

    async def run(self) -> None:
        """Serialize playback and maintain the supervisor heartbeat during long clips."""
        self._switch_events = asyncio.Queue(maxsize=self.queue.maxsize)
        self._event_loop = asyncio.get_running_loop()
        switch_events_task = asyncio.create_task(self._watch_switch_events())
        self._running = True
        try:
            while True:
                if self.supervisor:
                    self.supervisor.feedthedogs(TASK_NAME)
                try:
                    batch = await asyncio.wait_for(self.queue.get(), 2)
                except TimeoutError:
                    continue
                error = ""
                self._playing = True
                try:
                    if batch.result is not None and batch.result.cancelled():
                        continue
                    task = asyncio.create_task(self._play_batch(batch))
                    try:
                        while not task.done():
                            await asyncio.wait({task}, timeout=5)
                            if self.supervisor:
                                self.supervisor.feedthedogs(TASK_NAME)
                        task.result()
                    finally:
                        if not task.done():
                            task.cancel()
                            await asyncio.gather(task, return_exceptions=True)
                except asyncio.CancelledError:
                    error = "Announcement playback stopped."
                    raise
                except Exception as exc:
                    error = str(exc) or "Voice announcement failed."
                    printDM(error, location=__name__, level="warning")
                finally:
                    self._playing = False
                    self._pending_weather.discard(batch.weather_slot)
                    if batch.manual:
                        self.manual_pending = False
                    if batch.result is not None:
                        self.test_pending = False
                        if not batch.result.done():
                            batch.result.set_result(error)
                    self.queue.task_done()
        finally:
            self._running = False
            self._event_loop = None
            switch_events_task.cancel()
            await asyncio.gather(switch_events_task, return_exceptions=True)


def _forecast_text(forecast, item, now, unit_system):
    from .saiWeatherForecast import forecast_condition

    if not forecast.get("ok"):
        return "Forecast is unavailable"
    kind = item["type"]
    if kind == "forecast_today":
        first = (_parse_time(row.get("local_time")) for row in forecast.get("today_hourly", []))
        today = forecast.get("today", {}) if any(at and at.astimezone(now.tzinfo).date() == now.date() for at in first) else {}
        rows = [f"Today's forecast. {today['overall']}"] if today.get("overall") else []
    elif kind == "forecast_days":
        rows = [f"{day['label']}. {day['overall']}" for day in forecast.get("days", [])
                if day.get("overall") and str(day.get("date", "")) > now.date().isoformat()][:item["count"]]
    else:
        rows = []
        for row in forecast.get("hourly", []):
            at = _parse_time(row.get("local_time") or row.get("time"))
            if at is None or (now - at).total_seconds() >= 3600 or (at - now).total_seconds() >= item["count"] * 3600:
                continue
            local = at.astimezone(now.tzinfo)
            label = _time_label(local)
            if local.date() != now.date():
                label = f"{local:%A} at {label}"
            parts = [label, forecast_condition(row),
                     _spoken_value("Temperature", row.get("temp_c"), unit_system)]
            if row.get("precip_probability") is not None:
                parts.append(f"{row['precip_probability']:.0f} percent chance of precipitation")
            rows.append(", ".join(filter(None, parts)))
    if not rows:
        return "Selected forecast periods are unavailable"
    return ("Cached forecast. " if forecast.get("stale") else "") + ". ".join(rows)


def evaluate_announcement_actions(service, rule_id, script, groups, evaluate, observations, report, weather_service):
    """Evaluate edge and event semantics once per rule for all its Announce actions."""
    conditions = [{key: value for key, value in condition.items() if not key.startswith("_")}
                  for condition in script["conditions"]]
    if any(condition.get("type") == SWITCH_CHANGE for condition in conditions):
        return
    previous_conditions, previous_active = service._rule_states.get(rule_id, (None, None))
    if previous_conditions != conditions:
        previous_active = None
    # Evaluation attaches event payloads to each copy. Other actors retain their
    # own evaluation context while sharing the controller's calendar pulses.
    copies = [[{key: value for key, value in condition.items() if not key.startswith("_")}
               for condition in group] for group in groups]
    results = evaluate_condition_groups(
        copies, evaluate, target_label="", current_action_state=bool(previous_active), rule_id=rule_id,
    )
    if system_status_groups_unknown(results):
        return
    matches = [[condition for condition, _ in group["conditions"]] for group in results if group["result"]]
    level = []
    calendar = []
    alerts = []
    for group in matches:
        if any(condition.get("_weather_events") for condition in group):
            alerts.append(group)
        elif any(any(condition.get(key) for key in ("_bd_transition", "_lunar_event", "_calendar_event"))
                 for condition in group):
            calendar.append(group)
        else:
            level.append(group)
    service._rule_states[rule_id] = conditions, bool(level)
    active_groups = calendar + (level if previous_active is False else [])
    if not active_groups and not alerts:
        return
    actions = tuple(normalize_announce_action(action) for action in script["actions"] if action.get("type") == "announce")
    include_trigger = any(item["type"] == "trigger" for action in actions for item in action["items"])
    name = script.get("name") or rule_id

    def batch(groups_to_speak):
        locale = service._speech_locale() if include_trigger and all(
            condition["type"] == "sensor" for group in groups_to_speak for condition in group
        ) else DisplayLocale()

        def condition_text(condition):
            if condition["type"] == "sensor":
                metric = condition["metric"]
                units = service.settings.get_setting("Display", "unit_system", "Imperial")
                value = _spoken_value(metric, observations.get(id(condition)), units, locale)
                return locale.translate("{sensor}, {metric} was {value}", sensor=condition["sensor"],
                                        metric=_metric_label(metric, locale), value=value or locale.translate("unavailable"))
            return report(condition).removeprefix("[TRUE] ")

        trigger = ""
        if include_trigger:
            join_or = f". {locale.translate('Or')}, "
            join_and = f". {locale.translate('And')}, "
            trigger = join_or.join(join_and.join(condition_text(cond) for cond in group) for group in groups_to_speak)
        return tuple(Announcement(rule_id, name, action, trigger, conditions, speech_dialect_for_locale(locale))
                     for action in actions)

    if active_groups:
        service.enqueue(batch(active_groups))
    if alerts and weather_service:
        actor_key = weather_service.actor_key(rule_id, "__system__", {"type": "announce"}, script.get("_weather_rearm_revision"))
        events = {event["event_key"]: event for group in alerts for condition in group
                  for event in condition.get("_weather_events", [])}
        for event in weather_service.pending(list(events.values()), actor_key):
            matching = [[dict(cond, _weather_events=[event]) if cond.get("_weather_events") else cond for cond in group]
                        for group in alerts if any(event in cond.get("_weather_events", []) for cond in group)]
            service.enqueue(batch(matching), weather=(weather_service, event, actor_key))
