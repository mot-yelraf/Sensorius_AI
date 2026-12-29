"""Serve integrated Biodynamic Calendar routes and persistence workflows.

The module coordinates calendar rendering, note storage, payload caching, and
background warming for the main Sensorius process.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import threading
import time
from datetime import date, datetime, timedelta, timezone
from functools import partial
from pathlib import Path
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from . import __version__ as SAI_APP_VERSION
from .biodynamic_calendar import (
    BiodynamicConfig,
    get_astro_payload,
    get_biodynamic_payload,
)
from .biodynamic_calendar.core import CALCULATION_IMPLEMENTATION_VERSION, build_daily_summary_sections
from .biodynamic_calendar.garden import garden_preferences, meteorological_season
from .biodynamic_calendar.hints import (
    SEASONAL_FROST_CAUTION, UNKNOWN_FROST_CAUTION, _hint_messages_for_day, _normalize_crop_stage,
)
from .biodynamic_calendar.storage_validation import MAX_NOTE_LENGTH, _normalize_planting
from .biodynamic_calendar.summary_messages import render_summary
from .saiBiodynamicFrost import FORECAST_NIGHTS, overnight_frost_message
from .saiLocalization import resolve_display_locale
from .saiDataLogger import BiodynamicStorageError
from .saiDisplayUnits import DEFAULT_DISPLAY_UNIT_SYSTEM
from .saiUtils import debug_enabled, printDM
from .saiThemeManager import ThemeManager, normalize_theme_selection


MODULE = "saiBiodynamicCalendarApp"
DEBUG = debug_enabled(MODULE)
_MAX_CACHE_ENTRIES = 120
_REGISTERED_SERVICE: "BiodynamicCalendarService | None" = None
BIODYNAMIC_CALENDAR_THEMES = frozenset({"auto", "garden_tools", "spring", "summer", "autumn", "winter"})


def get_registered_biodynamic_calendar_service() -> "BiodynamicCalendarService | None":
    """Return the process-wide calendar service shared by UI and automations."""
    return _REGISTERED_SERVICE


def _env_float(name: str, default: float, *, minimum: float = 0.0) -> float:
    try:
        return max(float(os.environ.get(name, default)), minimum)
    except (TypeError, ValueError):
        return float(default)


def _env_int(name: str, default: int, *, minimum: int = 0) -> int:
    try:
        return max(int(os.environ.get(name, default)), minimum)
    except (TypeError, ValueError):
        return int(default)


def _env_bool(name: str, default: bool = True) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return bool(default)
    return str(raw).strip().lower() not in {"0", "false", "no", "off", "disabled"}


def _shift_month(anchor: date, offset: int) -> date:
    month_index = (anchor.year * 12) + (anchor.month - 1) + int(offset)
    year, month_zero = divmod(month_index, 12)
    return date(year, month_zero + 1, 1)


def normalize_biodynamic_calendar_theme(value: object) -> str:
    """Return a supported calendar theme preference."""
    theme = str(value or "").strip().lower().replace("-", "_")
    return theme if theme in BIODYNAMIC_CALENDAR_THEMES else "garden_tools"


def biodynamic_calendar_season(month: int, latitude: float = 0.0) -> str:
    """Return the built-in seasonal theme for this month and hemisphere."""
    return meteorological_season(month, latitude).lower()


def _automatic_calendar_theme(config: BiodynamicConfig | None) -> str:
    if config is None:
        return biodynamic_calendar_season(datetime.now().month)
    local_month = datetime.now(ZoneInfo(config.timezone_name)).month
    return biodynamic_calendar_season(local_month, config.latitude)


def _cache_digest(value: object) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:16]


class NoteRequest(BaseModel):
    """Validate a request to create or replace a dated calendar note."""
    model_config = ConfigDict(extra="forbid")

    day: date = Field(alias="date")
    note: str | None = Field(default="", max_length=MAX_NOTE_LENGTH)


class PlantingRequest(BaseModel):
    """Validate and normalize a calendar planting request payload."""
    model_config = ConfigDict(extra="forbid")

    id: Any = None
    name: Any = None
    plant: Any = None
    crop: Any = None
    variety: Any = None
    plant_type: Any = None
    type: Any = None
    plant_part: Any = None
    biodynamic_part: Any = None
    part: Any = None
    start_method: Any = None
    method: Any = None
    start_date: Any = None
    started_on: Any = None
    date: Any = None
    expected_harvest_date: Any = None
    harvest_date: Any = None
    days_to_maturity: Any = None
    harvest_window_days: Any = None
    location: Any = None
    bed: Any = None
    attributes: Any = None
    notes: Any = None
    environment: Any = None
    stage_schedule: Any = None


class BiodynamicSettingsStore(Protocol):
    """Describe the shared settings behavior required by the calendar service."""

    def get_setting(self, section: str, key: str, default=None, *, reload_if_changed: bool = False): ...

    def resolve_astral_location(self, **kwargs) -> dict[str, object]: ...


class BiodynamicDataStore(Protocol):
    """Describe the SQLite operations required by the integrated calendar."""

    def get_biodynamic_calendar_cache(self, cache_key: str, location_key: str): ...

    def save_biodynamic_calendar_cache(self, cache_key: str, location_key: str, payload: dict, **kwargs): ...

    def get_biodynamic_plantings(self, *, raise_on_error: bool = False): ...

    def get_biodynamic_notes_for_range(self, start_date, end_date, *, raise_on_error: bool = False): ...

    def save_biodynamic_note(self, note_date: str, note_text: str, *, raise_on_error: bool = False): ...

    def save_biodynamic_planting(self, planting: dict, *, raise_on_error: bool = False): ...

    def delete_biodynamic_planting(self, planting_id: str, *, raise_on_error: bool = False): ...


class BiodynamicCalendarService:
    """Serve and prewarm BD Calendar data without blocking Sensorius' event loop."""

    def __init__(
        self,
        *,
        settings: BiodynamicSettingsStore,
        data_logger: BiodynamicDataStore,
        supervisor=None,
        legacy_root: Path | None = None,
    ):
        self.settings = settings
        self.data_logger = data_logger
        self.supervisor = supervisor
        self.legacy_root = legacy_root or (Path.home() / ".biodynamic_calendar")
        self._build_lock = asyncio.Lock()
        self._sync_build_lock = threading.RLock()
        self._transition_lock = threading.Lock()
        self._month_tasks: dict[str, asyncio.Task] = {}
        self._summary_tasks: dict[str, asyncio.Task] = {}
        self._astro_cache: tuple[float, str, dict[str, object]] | None = None
        self._warm_task: asyncio.Task | None = None
        self._transition_cache: tuple[str, float, dict[str, object]] | None = None
        self._legacy_import_lock = asyncio.Lock()
        self._legacy_import_done = False

    def _import_legacy_state_sync(self) -> None:
        """Import former standalone JSON state when the matching DB table is empty."""
        root = self.legacy_root
        try:
            existing_notes = self.data_logger.get_biodynamic_notes_for_range(date(1, 1, 1), date(9999, 12, 31))
        except Exception:
            existing_notes = {}
        notes_path = root / "notes.json"
        if not existing_notes and notes_path.exists():
            try:
                raw_notes = json.loads(notes_path.read_text(encoding="utf-8"))
            except Exception:
                raw_notes = {}
            if isinstance(raw_notes, dict):
                for day_iso, note in raw_notes.items():
                    self.data_logger.save_biodynamic_note(str(day_iso), str(note or ""))

        try:
            existing_plantings = self.data_logger.get_biodynamic_plantings()
        except Exception:
            existing_plantings = []
        plantings_path = root / "plantings.json"
        if not existing_plantings and plantings_path.exists():
            try:
                raw_plantings = json.loads(plantings_path.read_text(encoding="utf-8"))
            except Exception:
                raw_plantings = []
            rows = raw_plantings.get("plantings") if isinstance(raw_plantings, dict) else raw_plantings
            if isinstance(rows, list):
                for index, row in enumerate(rows):
                    if not isinstance(row, dict):
                        continue
                    planting, _error = _normalize_planting(row, fallback_id=f"planting-{index + 1}")
                    if planting is not None:
                        self.data_logger.save_biodynamic_planting(planting)

    async def ensure_legacy_import(self) -> None:
        """Run the idempotent standalone-state import once per process."""
        if self._legacy_import_done:
            return
        async with self._legacy_import_lock:
            if self._legacy_import_done:
                return
            await asyncio.to_thread(self._import_legacy_state_sync)
            self._legacy_import_done = True

    def location(self) -> tuple[BiodynamicConfig | None, dict[str, object]]:
        resolved = self.settings.resolve_astral_location(persist_if_auto=False, timeout_sec=2.5)
        payload = {
            "ok": False,
            "source": str(resolved.get("source") or "none"),
            "provider": str(resolved.get("provider") or ""),
            "error": str(resolved.get("error") or ""),
            "altitude": resolved.get("altitude"),
            "latitude": resolved.get("lat"),
            "longitude": resolved.get("lon"),
            "timezone_name": str(resolved.get("tz") or ""),
            "lat": resolved.get("lat"),
            "lon": resolved.get("lon"),
            "tz": str(resolved.get("tz") or ""),
        }
        try:
            config = BiodynamicConfig(
                latitude=float(resolved["lat"]),
                longitude=float(resolved["lon"]),
                timezone_name=str(resolved["tz"]),
                **garden_preferences(partial(self.settings.get_setting, reload_if_changed=True)),
            )
        except Exception:
            return None, payload
        payload["ok"] = True
        return config, payload

    @staticmethod
    def _location_key(config: BiodynamicConfig) -> str:
        return json.dumps(
            {
                "lat": round(float(config.latitude), 6),
                "lon": round(float(config.longitude), 6),
                "tz": str(config.timezone_name),
            },
            sort_keys=True,
            separators=(",", ":"),
        )

    @staticmethod
    def _month_cache_key(anchor: date) -> str:
        return f"calculation-v{CALCULATION_IMPLEMENTATION_VERSION}:month:{anchor:%Y-%m}"

    def _refresh_month(self, payload: dict[str, object], config: BiodynamicConfig) -> dict[str, object]:
        refreshed = dict(payload)
        now_local = datetime.now(ZoneInfo(config.timezone_name))
        today_iso = now_local.date().isoformat()
        rows = []
        today_row = None
        for source in payload.get("calendar") or []:
            if not isinstance(source, dict):
                continue
            row = dict(source)
            row["is_today"] = str(row.get("date") or "") == today_iso
            if row["is_today"]:
                today_row = row
            rows.append(row)
        refreshed["calendar"] = rows
        if isinstance(today_row, dict):
            current_segment = None
            current_minute = (now_local.hour * 60) + now_local.minute
            for segment in today_row.get("segments") or []:
                if not isinstance(segment, dict):
                    continue
                try:
                    start_hour, start_minute = (int(part) for part in str(segment.get("start") or "00:00").split(":"))
                    end_text = str(segment.get("end") or "24:00")
                    end_hour, end_minute = (int(part) for part in end_text.split(":"))
                    start_total = (start_hour * 60) + start_minute
                    end_total = (end_hour * 60) + end_minute
                except Exception:
                    continue
                if start_total <= current_minute < end_total:
                    current_segment = segment
                    break
            if isinstance(current_segment, dict):
                start_text = str(current_segment.get("start") or "00:00")
                end_text = str(current_segment.get("end") or "24:00")
                start_local = datetime.fromisoformat(f"{today_iso}T{start_text}:00").replace(tzinfo=now_local.tzinfo)
                end_local = (
                    datetime.combine(now_local.date() + timedelta(days=1), datetime.min.time(), tzinfo=now_local.tzinfo)
                    if end_text == "24:00"
                    else datetime.fromisoformat(f"{today_iso}T{end_text}:00").replace(tzinfo=now_local.tzinfo)
                )
                refreshed["current"] = {
                    "timestamp": now_local.isoformat(),
                    "sign": str(current_segment.get("sign") or ""),
                    "element": str(current_segment.get("element") or ""),
                    "plant_part": str(current_segment.get("plant_part") or ""),
                    "color": str(current_segment.get("color") or ""),
                    "accent": str(current_segment.get("accent") or ""),
                    "kind": str(current_segment.get("kind") or ""),
                    "off_kind": str(current_segment.get("off_kind") or ""),
                    "off_label": str(current_segment.get("off_label") or ""),
                    "moon_direction": str(today_row.get("moon_direction") or ""),
                    "window_start": start_local.isoformat(),
                    "window_end": end_local.isoformat(),
                    "window_start_hm": start_text,
                    "window_end_hm": end_text,
                    "calendar_basis": "moon apparent position classified against fixed-star constellation boundaries",
                }
        refreshed["generated_at"] = datetime.now(timezone.utc).isoformat()
        return refreshed

    def _load_month(self, anchor: date, config: BiodynamicConfig) -> dict[str, object] | None:
        payload = self.data_logger.get_biodynamic_calendar_cache(
            self._month_cache_key(anchor),
            self._location_key(config),
        )
        if isinstance(payload, dict):
            return self._refresh_month(payload, config)
        return None

    def build_month_sync(self, anchor: date, config: BiodynamicConfig) -> dict[str, object]:
        """Load or synchronously build one persisted month payload."""
        with self._sync_build_lock:
            cached = self._load_month(anchor, config)
            if cached is not None:
                return cached
            payload = get_biodynamic_payload(anchor, config=config)
            if payload.get("ok"):
                self.data_logger.save_biodynamic_calendar_cache(
                    self._month_cache_key(anchor),
                    self._location_key(config),
                    payload,
                    max_entries=_MAX_CACHE_ENTRIES,
                )
            return dict(payload)

    def clear_dynamic_cache(self) -> None:
        """Discard the small current-transition cache after location changes."""
        with self._transition_lock:
            self._transition_cache = None

    def current_transition_sync(self) -> dict[str, object]:
        """Return the current persisted BD segment without rebuilding a month per monitor tick."""
        now_mono = time.monotonic()
        with self._transition_lock:
            cached = self._transition_cache
            if cached and cached[1] > now_mono:
                return dict(cached[2])

            config, _location = self.location()
            if config is None:
                self._transition_cache = ("", now_mono + 30.0, {})
                return {}
            location_key = self._location_key(config)
            now_local = datetime.now(ZoneInfo(config.timezone_name))
            payload = self.build_month_sync(now_local.date().replace(day=1), config)
            current = payload.get("current") if isinstance(payload, dict) else {}
            if not payload.get("ok") or not isinstance(current, dict):
                self._transition_cache = (location_key, now_mono + 30.0, {})
                return {}

            transition_at = str(current.get("window_start") or "").strip()
            if not transition_at:
                self._transition_cache = (location_key, now_mono + 30.0, {})
                return {}
            result = {
                "transition_at": transition_at,
                "window_end": str(current.get("window_end") or "").strip(),
                "sign": str(current.get("sign") or "").strip(),
                "element": str(current.get("element") or "").strip(),
                "plant_part": str(current.get("plant_part") or "").strip(),
                "color": str(current.get("color") or "").strip(),
                "accent": str(current.get("accent") or "").strip(),
            }
            ttl = 300.0
            try:
                window_end = datetime.fromisoformat(str(result["window_end"]))
                ttl = max(1.0, min((window_end - now_local).total_seconds(), 300.0))
            except Exception:
                pass
            self._transition_cache = (location_key, now_mono + ttl, dict(result))
            return result

    async def month(self, anchor: date, config: BiodynamicConfig) -> dict[str, object]:
        cached = await asyncio.to_thread(self._load_month, anchor, config)
        if cached is not None:
            return cached
        key = f"{self._location_key(config)}:{anchor:%Y-%m}"
        task = self._month_tasks.get(key)
        if task is None or task.done():
            async def _build() -> dict[str, object]:
                async with self._build_lock:
                    return await asyncio.to_thread(self.build_month_sync, anchor, config)
            task = asyncio.create_task(_build(), name=f"BDCalendarMonth:{anchor:%Y-%m}")
            self._month_tasks[key] = task
        try:
            return dict(await task)
        finally:
            if self._month_tasks.get(key) is task and task.done():
                self._month_tasks.pop(key, None)

    async def astro(self, config: BiodynamicConfig) -> dict[str, object]:
        location_key = self._location_key(config)
        now_mono = time.monotonic()
        if self._astro_cache and self._astro_cache[0] > now_mono and self._astro_cache[1] == location_key:
            return dict(self._astro_cache[2])
        async with self._build_lock:
            payload = await asyncio.to_thread(get_astro_payload, config=config)
        self._astro_cache = (time.monotonic() + 60.0, location_key, dict(payload))
        return dict(payload)

    def notes_for_payload(self, payload: dict[str, object]) -> dict[str, str]:
        dates = [str(row.get("date")) for row in payload.get("calendar") or [] if isinstance(row, dict) and row.get("date")]
        if not dates:
            return {}
        return self.data_logger.get_biodynamic_notes_for_range(
            min(dates),
            max(dates),
            raise_on_error=True,
        )

    async def daily_summary(self, summary_date: date, config: BiodynamicConfig) -> str:
        """Return the daily summary in its original English text format."""
        payload = await self.daily_summary_payload(summary_date, config)
        return payload["summary"]

    async def daily_summary_payload(
        self, summary_date: date, config: BiodynamicConfig, *, crop_stage: str | None = None,
    ) -> dict:
        """Build or reuse one summary with text and locale-independent messages."""
        stage = _normalize_crop_stage(crop_stage)
        plantings = await asyncio.to_thread(
            self.data_logger.get_biodynamic_plantings,
            raise_on_error=True,
        )
        cache_key = (
            f"calculation-v{CALCULATION_IMPLEMENTATION_VERSION}:daily-summary:v4:"
            f"{summary_date.isoformat()}:{stage}:"
            f"{_cache_digest([plantings, config.first_frost, config.last_frost, config.season_mode])}"
        )
        location_key = self._location_key(config)
        cached = await asyncio.to_thread(
            self.data_logger.get_biodynamic_calendar_cache,
            cache_key,
            location_key,
        )
        if isinstance(cached, dict) and isinstance(cached.get("summary_sections"), list):
            return cached
        task_key = f"{location_key}:{cache_key}"
        task = self._summary_tasks.get(task_key)
        if task is None or task.done():
            async def _build() -> dict:
                async with self._build_lock:
                    sections = await asyncio.to_thread(
                        build_daily_summary_sections,
                        summary_date,
                        config=config,
                        crop_stage=stage,
                        plantings=plantings,
                    )
                    summary = render_summary(sections)
                    payload = {
                        "ok": True,
                        "date": summary_date.isoformat(),
                        "summary": summary,
                        "summary_sections": jsonable_encoder(sections),
                    }
                    await asyncio.to_thread(
                        self.data_logger.save_biodynamic_calendar_cache,
                        cache_key,
                        location_key,
                        payload,
                    )
                    if stage == "general":
                        await asyncio.to_thread(
                            self.data_logger.save_biodynamic_daily_summary,
                            summary_date.isoformat(),
                            summary,
                        )
                    return payload
            task = asyncio.create_task(_build(), name=f"BDCalendarSummary:{summary_date.isoformat()}")
            self._summary_tasks[task_key] = task
        try:
            return await task
        finally:
            if self._summary_tasks.get(task_key) is task and task.done():
                self._summary_tasks.pop(task_key, None)

    def cached_range(self, anchor: date, months: int, config: BiodynamicConfig) -> tuple[list[dict[str, object]], list[str]]:
        ready: list[dict[str, object]] = []
        missing: list[str] = []
        for offset in range(months):
            month_anchor = _shift_month(anchor, offset)
            payload = self._load_month(month_anchor, config)
            if payload is None:
                missing.append(month_anchor.strftime("%Y-%m"))
            else:
                ready.append(payload)
        return ready, missing

    def ensure_background_warm(self) -> None:
        if not _env_bool("SENSORIUS_BIODYNAMIC_PREWARM_ENABLED", True):
            return
        if self._warm_task is None or self._warm_task.done():
            self._warm_task = asyncio.create_task(self.run_warm_once(), name="BDCalendarWarm")

    async def run_warm_once(self) -> None:
        delay = _env_float("SENSORIUS_BIODYNAMIC_PREWARM_DELAY_SEC", 45.0)
        pause = _env_float("SENSORIUS_BIODYNAMIC_PREWARM_PAUSE_SEC", 3.0)
        future = _env_int("SENSORIUS_BIODYNAMIC_PREWARM_FUTURE_MONTHS", 12)
        past = _env_int("SENSORIUS_BIODYNAMIC_PREWARM_PAST_MONTHS", 1)
        await asyncio.sleep(delay)
        await self.ensure_legacy_import()
        config, _location = await asyncio.to_thread(self.location)
        if config is None:
            return
        today = datetime.now(ZoneInfo(config.timezone_name)).date()
        anchor = today.replace(day=1)
        offsets = [0]
        if past:
            offsets.append(-1)
        if future:
            offsets.append(1)
        offsets.extend(range(2, future + 1))
        offsets.extend(range(-2, -past - 1, -1))
        seen = set()
        for offset in offsets:
            month_anchor = _shift_month(anchor, offset)
            if month_anchor in seen:
                continue
            seen.add(month_anchor)
            try:
                await self.month(month_anchor, config)
                if offset == 0:
                    await self.astro(config)
                    await self.daily_summary(today, config)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                if DEBUG:
                    printDM(f"Calendar warm skipped {month_anchor:%Y-%m}: {exc}", location=MODULE)
            await asyncio.sleep(pause)

    async def shutdown(self) -> None:
        global _REGISTERED_SERVICE
        if self._warm_task is not None and not self._warm_task.done():
            self._warm_task.cancel()
            await asyncio.gather(self._warm_task, return_exceptions=True)
        if _REGISTERED_SERVICE is self:
            _REGISTERED_SERVICE = None


def register_biodynamic_calendar_routes(
    router: APIRouter,
    *,
    app,
    settings: BiodynamicSettingsStore,
    data_logger: BiodynamicDataStore,
) -> BiodynamicCalendarService:
    """Register the full-screen calendar and its namespaced API routes."""
    global _REGISTERED_SERVICE
    service = BiodynamicCalendarService(
        settings=settings,
        data_logger=data_logger,
        supervisor=getattr(app.state, "supervisor", None),
    )
    theme_manager = getattr(app.state, "theme_manager", None)
    if not isinstance(theme_manager, ThemeManager):
        theme_manager = ThemeManager()
    app.state.biodynamic_calendar_service = service
    _REGISTERED_SERVICE = service
    app.add_event_handler("startup", service.ensure_background_warm)
    app.add_event_handler("shutdown", service.shutdown)

    def storage_unavailable(exc: Exception) -> JSONResponse:
        """Return a stable response for unavailable user-owned calendar data."""
        printDM(f"Biodynamic calendar storage unavailable: {exc}", location=MODULE)
        return JSONResponse({"ok": False, "error": "storage_unavailable"}, status_code=503)

    @router.get("/calendar", response_class=HTMLResponse)
    async def calendar_page(request: Request):
        await service.ensure_legacy_import()
        config, _location = await asyncio.to_thread(service.location)
        language_mode = await asyncio.to_thread(
            settings.get_setting, "Display", "language_mode", "system", reload_if_changed=True
        )
        display_locale = resolve_display_locale(language_mode, request.headers.get("accept-language", ""))
        biodynamic_calendar_theme = normalize_theme_selection(
            theme_manager,
            "biodynamic",
            settings.get_setting("Display", "biodynamic_calendar_theme", "garden_tools"),
            "garden_tools",
            normalize_biodynamic_calendar_theme,
        )
        automatic_theme = _automatic_calendar_theme(config)
        custom_theme_style = theme_manager.style_attribute(
            theme_manager.style_values("biodynamic", biodynamic_calendar_theme)
        )
        resolved_theme = (
            "custom"
            if custom_theme_style
            else automatic_theme if biodynamic_calendar_theme == "auto" else biodynamic_calendar_theme
        )
        try:
            plantings = await asyncio.to_thread(data_logger.get_biodynamic_plantings, raise_on_error=True)
        except BiodynamicStorageError as exc:
            return storage_unavailable(exc)
        return app.state.templates.TemplateResponse(
            request,
            "biodynamic_calendar/index.html",
            {
                "config": config,
                "display_locale": display_locale,
                "plantings": plantings,
                "app_version": SAI_APP_VERSION,
                "sensorius_launch": True,
                "biodynamic_calendar_theme": biodynamic_calendar_theme,
                "biodynamic_calendar_resolved_theme": resolved_theme,
                "biodynamic_calendar_automatic_theme": automatic_theme,
                "biodynamic_calendar_theme_style": custom_theme_style,
                "runtime_instance_id": str(getattr(request.app.state, "ui_runtime_instance_id", "") or ""),
            },
            headers={"Cache-Control": "no-cache", **display_locale.headers()},
        )

    @router.get("/calendar/report", response_class=HTMLResponse)
    async def calendar_report(request: Request):
        return app.state.templates.TemplateResponse(
            request,
            "biodynamic_calendar/print_report.html",
            {"app_version": SAI_APP_VERSION},
        )

    @router.get("/api/biodynamic-calendar-app/calendar", response_class=JSONResponse)
    async def api_calendar(month: str = ""):
        await service.ensure_legacy_import()
        config, location = await asyncio.to_thread(service.location)
        if config is None:
            return JSONResponse({"ok": False, "reason": "config_missing", "calendar": [], "notes": {}, "plantings": [], "location": location})
        try:
            anchor = datetime.strptime(month, "%Y-%m").date().replace(day=1) if month else datetime.now(ZoneInfo(config.timezone_name)).date().replace(day=1)
        except Exception:
            return JSONResponse({"error": "invalid_month"}, status_code=400)
        payload = await service.month(anchor, config)
        payload["astro"] = await service.astro(config)
        try:
            payload["notes"] = await asyncio.to_thread(service.notes_for_payload, payload)
            payload["plantings"] = await asyncio.to_thread(
                data_logger.get_biodynamic_plantings,
                raise_on_error=True,
            )
        except BiodynamicStorageError as exc:
            return storage_unavailable(exc)
        payload["location"] = location
        payload["automatic_theme"] = _automatic_calendar_theme(config)
        return JSONResponse(payload)

    @router.get("/api/biodynamic-calendar-app/calendar-range", response_class=JSONResponse)
    async def api_calendar_range(start: str = "", months: int = 13):
        config, location = await asyncio.to_thread(service.location)
        if config is None:
            return JSONResponse({"ok": False, "reason": "config_missing", "months": [], "plantings": [], "location": location})
        try:
            anchor = datetime.strptime(start, "%Y-%m").date().replace(day=1) if start else datetime.now(ZoneInfo(config.timezone_name)).date().replace(day=1)
            month_count = max(1, min(int(months or 13), 36))
        except Exception:
            return JSONResponse({"error": "invalid_range"}, status_code=400)
        ready, missing = await asyncio.to_thread(service.cached_range, anchor, month_count, config)
        if missing:
            service.ensure_background_warm()
        try:
            plantings = await asyncio.to_thread(data_logger.get_biodynamic_plantings, raise_on_error=True)
        except BiodynamicStorageError as exc:
            return storage_unavailable(exc)
        return JSONResponse(
            {
                "ok": bool(ready),
                "reason": "warming" if missing else "",
                "warming": bool(missing),
                "missing_months": missing,
                "start_month": anchor.strftime("%Y-%m"),
                "months_requested": month_count,
                "months": ready,
                "notes": {},
                "plantings": plantings,
                "location": location,
                "generated_at": datetime.now(timezone.utc).isoformat(),
            }
        )

    async def load_garden_forecast(config: BiodynamicConfig, first: date, last: date) -> dict:
        today = datetime.now(ZoneInfo(config.timezone_name)).date()
        if last < today or (first - today).days >= FORECAST_NIGHTS:
            return {}
        forecast_service = getattr(app.state, "weather_forecast_app_service", None)
        if forecast_service is None:
            return {}
        try:
            return await forecast_service.canonical_forecast()
        except Exception as exc:
            if DEBUG:
                printDM(f"[biodynamic-calendar] Caelus forecast unavailable: {exc}", location=MODULE)
            return {}

    @router.get("/api/biodynamic-calendar-app/daily-summary", response_class=JSONResponse)
    async def api_daily_summary(day: str = ""):
        config, location = await asyncio.to_thread(service.location)
        if config is None:
            return JSONResponse({"ok": False, "reason": "config_missing", "summary": "", "location": location})
        try:
            summary_date = datetime.strptime(day, "%Y-%m-%d").date()
        except Exception:
            return JSONResponse({"error": "invalid_day"}, status_code=400)
        try:
            payload = await service.daily_summary_payload(summary_date, config)
        except BiodynamicStorageError as exc:
            return storage_unavailable(exc)
        sections = payload["summary_sections"]
        if sections:
            hints = sections[0]
            for index, hint in enumerate(hints):
                if hint in (SEASONAL_FROST_CAUTION, UNKNOWN_FROST_CAUTION):
                    forecast = await load_garden_forecast(config, summary_date, summary_date)
                    message = overnight_frost_message(
                        forecast, summary_date, config, now=datetime.now(timezone.utc),
                        unit_system=settings.get_setting("Display", "unit_system", DEFAULT_DISPLAY_UNIT_SYSTEM),
                    )
                    if message:
                        payload = {
                            **payload,
                            "summary": payload["summary"].replace(hint, str(message), 1),
                            "summary_sections": [
                                [*hints[:index], jsonable_encoder(message), *hints[index + 1:]],
                                *sections[1:],
                            ],
                        }
                    break
        return JSONResponse(payload, headers={"Cache-Control": "no-store"})

    @router.get("/api/biodynamic-calendar-app/report-hints", response_class=JSONResponse)
    async def api_report_hints(month: str):
        """Return shared guidance for one print report without per-day astronomy."""
        try:
            anchor = datetime.strptime(month, "%Y-%m").date().replace(day=1)
        except ValueError:
            return JSONResponse({"error": "invalid_month"}, status_code=400)
        config, location = await asyncio.to_thread(service.location)
        if config is None:
            return JSONResponse({"ok": False, "reason": "config_missing", "location": location})
        payload = await service.month(anchor, config)
        try:
            plantings = await asyncio.to_thread(data_logger.get_biodynamic_plantings, raise_on_error=True)
        except BiodynamicStorageError as exc:
            return storage_unavailable(exc)
        days = [
            day for day in payload.get("calendar") or []
            if isinstance(day, dict) and day.get("in_month") and day.get("date")
        ]
        forecast = {}
        if days:
            forecast = await load_garden_forecast(config, anchor, date.fromisoformat(days[-1]["date"]))
        now = datetime.now(timezone.utc)
        unit_system = settings.get_setting("Display", "unit_system", DEFAULT_DISPLAY_UNIT_SYSTEM)
        hints = {}
        for day in days:
            day_date = date.fromisoformat(day["date"])
            guidance = _hint_messages_for_day(
                day, plantings=plantings, garden=config.garden_context(day_date, day.get("daylight_minutes")),
            )
            message = overnight_frost_message(forecast, day_date, config, now=now, unit_system=unit_system)
            if message:
                guidance = [
                    message if line in (SEASONAL_FROST_CAUTION, UNKNOWN_FROST_CAUTION) else line
                    for line in guidance
                ]
            hints[day["date"]] = guidance
        return JSONResponse(
            {"ok": bool(payload.get("ok")), "hints": jsonable_encoder(hints)},
            headers={"Cache-Control": "no-store"},
        )

    @router.post("/api/biodynamic-calendar-app/note", response_class=JSONResponse)
    async def api_note(body: NoteRequest):
        try:
            ok = await asyncio.to_thread(
                data_logger.save_biodynamic_note,
                body.day.isoformat(),
                body.note or "",
                raise_on_error=True,
            )
        except BiodynamicStorageError as exc:
            return storage_unavailable(exc)
        return JSONResponse({"ok": ok}, status_code=200 if ok else 503)

    @router.get("/api/biodynamic-calendar-app/plantings", response_class=JSONResponse)
    async def api_plantings():
        try:
            plantings = await asyncio.to_thread(data_logger.get_biodynamic_plantings, raise_on_error=True)
        except BiodynamicStorageError as exc:
            return storage_unavailable(exc)
        return JSONResponse({"ok": True, "plantings": plantings})

    @router.post("/api/biodynamic-calendar-app/planting", response_class=JSONResponse)
    async def api_save_planting(body: PlantingRequest):
        raw = body.model_dump(exclude_none=True)
        if raw.get("id") and ("stage_schedule" not in raw or "environment" not in raw):
            try:
                existing = await asyncio.to_thread(data_logger.get_biodynamic_plantings, raise_on_error=True)
            except BiodynamicStorageError as exc:
                return storage_unavailable(exc)
            previous = next((item for item in existing if item.get("id") == raw["id"]), {})
            for key in ("stage_schedule", "environment"):
                if key in previous:
                    raw.setdefault(key, previous[key])
        planting, error = _normalize_planting(raw)
        if planting is None:
            return JSONResponse({"error": "invalid_planting", "reason": error}, status_code=400)
        try:
            ok = await asyncio.to_thread(
                data_logger.save_biodynamic_planting,
                planting,
                raise_on_error=True,
            )
            plantings = await asyncio.to_thread(data_logger.get_biodynamic_plantings, raise_on_error=True)
        except BiodynamicStorageError as exc:
            return storage_unavailable(exc)
        return JSONResponse(
            {"ok": ok, "planting": planting, "plantings": plantings},
            status_code=200 if ok else 503,
        )

    @router.delete("/api/biodynamic-calendar-app/planting/{planting_id}", response_class=JSONResponse)
    async def api_delete_planting(planting_id: str):
        try:
            deleted = await asyncio.to_thread(
                data_logger.delete_biodynamic_planting,
                planting_id,
                raise_on_error=True,
            )
            plantings = await asyncio.to_thread(data_logger.get_biodynamic_plantings, raise_on_error=True)
        except BiodynamicStorageError as exc:
            return storage_unavailable(exc)
        return JSONResponse({"ok": True, "deleted": deleted, "plantings": plantings})

    return service
