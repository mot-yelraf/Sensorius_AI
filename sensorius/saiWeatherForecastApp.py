"""Launch the native full-screen Caelus weather forecast application.

The launcher manages window sizing, navigation, and lifecycle behavior around
the locally served forecast page without owning forecast retrieval itself.
"""

from __future__ import annotations

import asyncio
from collections import Counter
import math
import re
import sqlite3
import time
from datetime import date, datetime, timezone
from types import SimpleNamespace
from typing import Any
from urllib.parse import urlencode
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from astral import Observer
from astral.sun import elevation as sun_elevation

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse

from . import __version__ as SAI_APP_VERSION
from .saiHtml import (
    GAUGE_SIZES,
    canonicalize_metric_name,
    dashboard_sensor_label,
    extend_gauge_config_for_metrics,
    get_gauge_config,
    weather_station_gauge_metrics,
)
from .saiDisplayUnits import (
    apply_display_units_to_gauge_config,
    convert_display_value,
    display_conversion,
    normalize_display_unit_system,
)
from .saiLocalization import DEFAULT_LOCALE, DisplayLocale, resolve_display_locale
from .saiMetricNames import normalize_metric_keys, normalize_metric_stats
from .saiStats import saiStats
from .saiSensorSettingsManager import SensorSettingsManager
from .saiWeatherThermal import calculate_feels_like, calculate_wind_chill
from .saiWeatherAstronomy import astronomy_context
from .saiWeatherForecast import _parse_datetime, forecast_condition, get_weather_forecast_payload
from .saiThemeManager import ThemeManager, normalize_theme_selection
from .saiEcowitt import ecowitt_sensor_health
from .saiWeatherStation import is_weather_station_sensor, station_health
from .sensor_modules.station_ecowitt import DEFAULT_POLL_INTERVAL_SEC as ECOWITT_DEFAULT_POLL_INTERVAL_SEC
from .sensor_modules.station_weewx import (
    DEFAULT_UPDATE_PERIOD_SEC as WEEWX_DEFAULT_UPDATE_PERIOD_SEC,
    weewx_battery_status,
)


WEATHER_THEMES = {"pollinator", "garden", "island", "river", "desert"}


def normalize_weather_theme(value: object) -> str:
    """Return a supported weather scene theme."""
    theme = str(value or "").strip().lower()
    return theme if theme in WEATHER_THEMES else "pollinator"


def _metric_key(value: object) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value or "").lower())


def _safe_float(value: object) -> float | None:
    try:
        number = float(value)  # type: ignore[arg-type]
    except Exception:
        return None
    return number if math.isfinite(number) else None


def _find_metric(values: dict[str, Any], *aliases: str) -> tuple[str, float] | None:
    indexed = {_metric_key(name): (str(name), value) for name, value in (values or {}).items()}
    for alias in aliases:
        match = indexed.get(_metric_key(alias))
        if match is None:
            continue
        numeric = _safe_float(match[1])
        if numeric is not None:
            return match[0], numeric
    return None


def normalize_current_weather_readings(
    sensor_id: str,
    values: dict[str, Any],
    timestamp: object = "",
) -> dict[str, Any]:
    """Map dynamic Sensorius metrics into the weather display contract."""
    temp_f = _find_metric(values, "Temperature_F", "Outdoor Temperature_F", "Air Temperature_F")
    temp_c = _find_metric(values, "Temperature", "Temperature_C", "Outdoor Temperature", "Air Temperature")
    if temp_f is not None:
        temperature_f = temp_f[1]
        temperature_c = (temperature_f - 32.0) * 5.0 / 9.0
    elif temp_c is not None:
        temperature_c = temp_c[1]
        temperature_f = temperature_c * 9.0 / 5.0 + 32.0
    else:
        temperature_f = temperature_c = None

    humidity = _find_metric(values, "Rel-Humidity", "Relative Humidity", "Outdoor Humidity")
    pressure = _find_metric(values, "Baro-Pressure", "Barometric Pressure", "Pressure")
    wind_speed = _find_metric(values, "Wind Speed", "Windspeed")
    wind_gust = _find_metric(values, "Wind Gust", "Wind Gust Speed", "Gust")
    wind_direction = _find_metric(values, "Wind Direction", "Wind Dir")
    rain_today = _find_metric(values, "Rain Last 24h", "Rain Today", "Daily Rain", "Rain")
    rain_rate = _find_metric(values, "Rain Rate", "Rainfall Rate")
    uv = _find_metric(values, "UV Index", "UV")
    solar = _find_metric(values, "Solar Radiation", "Solar")

    return {
        "ok": bool(sensor_id and values),
        "sensor_id": str(sensor_id or ""),
        "timestamp": str(timestamp or ""),
        "temperature_f": round(temperature_f, 1) if temperature_f is not None else None,
        "temperature_c": round(temperature_c, 1) if temperature_c is not None else None,
        "humidity": humidity[1] if humidity else None,
        "pressure_hpa": pressure[1] if pressure else None,
        "wind_speed_mph": wind_speed[1] if wind_speed else None,
        "wind_gust_mph": wind_gust[1] if wind_gust else None,
        "wind_direction_deg": wind_direction[1] if wind_direction else None,
        "rain_today_in": rain_today[1] if rain_today else None,
        "rain_rate_in_h": rain_rate[1] if rain_rate else None,
        "uv": uv[1] if uv else None,
        "solar_radiation": solar[1] if solar else None,
    }


def build_display_metrics(
    values: dict[str, Any],
    configured_metrics: list[str],
    unit_system: object = "Imperial",
    *,
    include_config: bool = False,
    limit: int | None = 6,
) -> list[dict[str, Any]]:
    """Return ordered Display Metrics, optionally with tile gauge configuration."""
    indexed = {_metric_key(name): (str(name), value) for name, value in (values or {}).items()}
    gauge_config = get_gauge_config()
    extend_gauge_config_for_metrics(gauge_config, configured_metrics)
    gauge_config = apply_display_units_to_gauge_config(gauge_config, unit_system)
    display_metrics: list[dict[str, Any]] = []
    for configured_name in configured_metrics[:limit]:
        name = str(configured_name or "").strip()
        if not name:
            continue
        match = indexed.get(_metric_key(name))
        raw_value = match[1] if match is not None else None
        numeric = _safe_float(raw_value)
        canonical_name = canonicalize_metric_name(name, gauge_config)
        metric_config = gauge_config.get(canonical_name, {})
        precision = metric_config.get("display_precision", 2)
        try:
            precision = max(0, min(6, int(precision)))
        except Exception:
            precision = 2
        display_value = convert_display_value(numeric, metric_config) if numeric is not None else None
        display_metrics.append(
            {
                "name": str(metric_config.get("display_label") or name),
                "value": round(display_value, precision) if display_value is not None else None,
                "unit": str(metric_config.get("unit") or ""),
            }
        )
        if include_config:
            display_metrics[-1].update(metric=name, config=metric_config)
    return display_metrics


def _condition_icon(text: object) -> str:
    value = str(text or "").lower()
    if "thunder" in value:
        return "⛈️"
    if "snow" in value or "sleet" in value:
        return "🌨️"
    if "rain" in value or "shower" in value or "drizzle" in value:
        return "🌧️"
    if "fog" in value:
        return "🌫️"
    if "partly" in value:
        return "🌤️"
    if "cloud" in value or "overcast" in value:
        return "☁️"
    return "☀️"


def _condition_icon_key(text: object) -> str:
    """Return a font-independent icon name for the weather forecast UI."""
    value = str(text or "").lower()
    if "thunder" in value:
        return "thunder"
    if "snow" in value or "sleet" in value:
        return "snow"
    if "rain" in value or "shower" in value or "drizzle" in value:
        return "rain"
    if "fog" in value:
        return "fog"
    if "partly" in value:
        return "partly-cloudy"
    if "cloud" in value or "overcast" in value:
        return "cloudy"
    return "sunny"


def _hour_icon_key(row: dict[str, Any], location: dict[str, Any]) -> str:
    """Choose bundled hourly artwork using provider daylight or solar position."""
    key = _condition_icon_key(forecast_condition(row))
    if key not in ("sunny", "partly-cloudy"):
        return key
    is_day = row.get("is_day")
    if not isinstance(is_day, bool):
        symbol = str(row.get("symbol") or "")
        if symbol.endswith("_night"):
            is_day = False
        elif symbol.endswith("_day"):
            is_day = True
        else:
            try:
                at = datetime.fromisoformat(str(row.get("local_time") or row.get("time")).replace("Z", "+00:00"))
                if at.tzinfo is None:
                    at = at.replace(tzinfo=ZoneInfo(str(location.get("timezone") or "UTC")))
                observer = Observer(latitude=float(location["latitude"]), longitude=float(location["longitude"]))
                is_day = sun_elevation(observer, at, with_refraction=False) > -0.833
            except (KeyError, TypeError, ValueError):
                # Legacy or incomplete offline payloads retain daytime artwork.
                is_day = True
    if not is_day:
        return "clear-night" if key == "sunny" else "partly-cloudy-night"
    return key


def _precipitation_chance_label(condition: object) -> str:
    """Name a precipitation probability as a rain or snow chance."""
    text = str(condition or "").lower()
    return "Snow chance" if "snow" in text or "sleet" in text else "Rain chance"


def _hour_temperature_f(hour: dict[str, Any]) -> float | None:
    value = _safe_float(hour.get("temp_c"))
    return None if value is None else value * 9.0 / 5.0 + 32.0


def _forecast_display_value(
    value: object,
    metric_name: str,
    source_unit: str,
    unit_system: object,
) -> tuple[float | None, str]:
    """Convert one canonical forecast value into the selected display system."""
    numeric = _safe_float(value)
    conversion = display_conversion(metric_name, source_unit, unit_system)
    if numeric is None:
        return None, str(conversion["unit"])
    converted = numeric * float(conversion["factor"]) + float(conversion["offset"])
    return converted, str(conversion["unit"])


def _thermal_display_metrics(
    temperature_f: object, humidity: object, wind_mph: object, unit_system: object,
) -> list[dict[str, Any]]:
    """Format paired outdoor thermal estimates in the selected display units."""
    metrics = []
    for key, name, value in (
        ("feels_like", "Feels Like", calculate_feels_like(temperature_f, humidity, wind_mph)),
        ("wind_chill", "Wind Chill", calculate_wind_chill(temperature_f, wind_mph)),
    ):
        converted, unit = _forecast_display_value(value, "Temperature_F", "°F", unit_system)
        metrics.append({
            "key": key,
            "name": name,
            "value": round(converted, 1) if converted is not None else None,
            "unit": unit,
        })
    return metrics


def _forecast_temperature_range(value: object, unit_system: object) -> str:
    """Select the requested side of a canonical dual-unit temperature range."""
    text = str(value or "").strip()
    if not text or text == "--":
        return "--"
    wanted = "°C" if normalize_display_unit_system(unit_system) == "Metric" else "°F"
    for part in (item.strip() for item in text.split("/")):
        if wanted.lower() in part.lower():
            return part
    return text


def _forecast_wind(value: object, unit_system: object, *, include_description: bool = True) -> str:
    """Format a canonical wind summary or numeric range in the selected unit."""
    text = str(value or "").strip()
    if not text or text == "--":
        return "--"
    lines = text.splitlines()
    descriptor = lines[0].strip() if lines else ""
    measurement = " ".join(lines[1:]).strip() if len(lines) > 1 else text
    target = normalize_display_unit_system(unit_system)
    if target == "Imperial":
        match = re.search(
            r"(-?\d+(?:\.\d+)?)\s*[-–]\s*(-?\d+(?:\.\d+)?)\s*mph",
            measurement,
            re.IGNORECASE,
        )
        selected = f"{match.group(1)}-{match.group(2)} mph" if match else ""
    else:
        selected = ""
        match = re.search(
            r"(-?\d+(?:\.\d+)?)\s*[-–]\s*(-?\d+(?:\.\d+)?)\s*m/s",
            measurement,
            re.IGNORECASE,
        )
        if match:
            low = round(float(match.group(1)) * 3.6)
            high = round(float(match.group(2)) * 3.6)
            selected = f"{low}-{high} km/h"
    if not selected:
        return text if include_description else "--"
    return f"{descriptor}\n{selected}" if include_description and descriptor and descriptor != measurement else selected


def _format_hour_label(value: object) -> str:
    """Format an ISO forecast timestamp as a portable 12-hour clock label."""
    text = str(value or "")
    try:
        observed_at = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except Exception:
        return "--"
    hour = observed_at.strftime("%I").lstrip("0") or "12"
    minute = observed_at.strftime("%M")
    clock = hour if minute == "00" else f"{hour}:{minute}"
    return f"{clock} {observed_at.strftime('%p')}"


def format_observation_time(value: object, timezone_name: str) -> str:
    """Format an observation in local 12-hour time at minute precision."""
    try:
        observed_at = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
        local_tz = ZoneInfo(timezone_name or "UTC")
        if observed_at.tzinfo is None:
            observed_at = observed_at.replace(tzinfo=local_tz)
        local = observed_at.astimezone(local_tz)
    except Exception:
        return ""
    date_text = f"{local.strftime('%b')} {local.day}, {local.year}"
    time_text = local.strftime("%I:%M %p").lstrip("0")
    return f"{date_text} · {time_text}"


def _hour_window_condition(hours: list[dict[str, Any]]) -> str:
    """Select the most common provider condition, as in standalone Caelus."""
    return Counter(forecast_condition(row) for row in hours).most_common(1)[0][0] if hours else "Forecast unavailable"


def _localized_condition(condition: str, display_locale: DisplayLocale) -> str:
    if display_locale.language == DEFAULT_LOCALE:
        return condition
    translate = display_locale.translate
    translated = translate(condition)
    if translated != condition:
        return translated
    text = condition.lower()
    category = _condition_icon_key(condition)
    source = {
        "thunder": "Thunderstorms",
        "snow": "Snow showers",
        "rain": "Rain showers",
        "fog": "Fog",
        "partly-cloudy": "Partly cloudy",
        "cloudy": "Cloudy",
    }.get(category, "Clear" if "clear" in text or "sunny" in text else "Mixed skies")
    translated = translate(source)
    if "chance" in text or "possible" in text:
        return translate("Chance of {condition}", condition=translated.lower())
    if "likely" in text:
        return translate("Likely {condition}", condition=translated.lower())
    return translated


def _localized_daily_summary(
    raw: dict[str, Any], summary: str, condition: str, display_locale: DisplayLocale,
) -> str:
    if display_locale.language == DEFAULT_LOCALE:
        return summary
    message = raw.get("summary_message")
    if not isinstance(message, (tuple, list)) or len(message) != 2:
        return _localized_condition(condition, display_locale)
    source, values = message
    if not isinstance(source, str) or not isinstance(values, dict):
        return _localized_condition(condition, display_locale)
    localized = {
        key: _localized_condition(value, display_locale) if key in {"opening", "later"}
        else display_locale.translate(value)
        for key, value in values.items()
    }
    if "later" in localized:
        localized["later"] = localized["later"].lower()
    return display_locale.translate(source, **localized)


def _forecast_synopsis(
    hours: list[dict[str, Any]], unit_system: str, provider: str, display_locale: DisplayLocale,
) -> str:
    """Describe the upcoming hourly window in the viewer's interface language."""
    if not hours:
        return ""
    source_narrative = hours[0].get("narrative")
    if display_locale.language == DEFAULT_LOCALE and provider == "us" and source_narrative:
        return f"{hours[0].get('narrative_period') or 'Forecast period'} (NWS · original units): {source_narrative}"

    translate = display_locale.translate
    start = str(hours[0].get("local_time") or hours[0].get("time") or "")

    def timing(row):
        value = str(row.get("local_time") or row.get("time") or "")
        time = _format_hour_label(value)
        if display_locale.language != DEFAULT_LOCALE and time != "--":
            time = value[11:16]
        return time, value[:10] != start[:10]

    first = _localized_condition(_hour_window_condition(hours[:1]), display_locale)
    text = first
    for row in hours[1:]:
        following = _localized_condition(forecast_condition(row), display_locale)
        if following != first:
            time, next_day = timing(row)
            message = (
                "{first}, then {next} around {time} next day"
                if next_day else "{first}, then {next} around {time}"
            )
            text = translate(message, first=first, next=following.lower(), time=time)
            break
    parts = [text + "."]
    temperatures = [value for row in hours if (value := _forecast_display_value(row.get("temp_c"), "Temperature", "°C", unit_system)[0]) is not None]
    temp_unit = _forecast_display_value(None, "Temperature", "°C", unit_system)[1]
    if temperatures:
        parts.append(translate(
            "Temperatures {low}–{high}{unit}.", low=f"{min(temperatures):.0f}",
            high=f"{max(temperatures):.0f}", unit=temp_unit,
        ))
    winds = [value for row in hours if (value := _forecast_display_value(row.get("wind_mps"), "Wind Speed", "m/s", unit_system)[0]) is not None]
    wind_unit = _forecast_display_value(None, "Wind Speed", "m/s", unit_system)[1]
    if winds:
        parts.append(translate("Winds up to {speed} {unit}.", speed=f"{max(winds):.0f}", unit=wind_unit))
    probabilities = [row for row in hours if _safe_float(row.get("precip_probability")) is not None]
    if probabilities:
        peak = max(probabilities, key=lambda row: float(row["precip_probability"]))
        time, next_day = timing(peak)
        message = (
            "Precipitation chance peaks at {percent}% around {time} next day."
            if next_day else "Precipitation chance peaks at {percent}% around {time}."
        )
        parts.append(translate(message, percent=f"{float(peak['precip_probability']):.0f}", time=time))
    return " ".join(parts)


def _forecast_day(payload: dict[str, Any], today_hours: list[dict[str, Any]]) -> date | None:
    location = payload.get("location")
    timestamp = payload.get("retrieved_utc")
    if isinstance(location, dict) and isinstance(timestamp, str):
        try:
            retrieved = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
            if retrieved.tzinfo is None:
                retrieved = retrieved.replace(tzinfo=timezone.utc)
            return retrieved.astimezone(ZoneInfo(str(location.get("timezone") or "UTC"))).date()
        except (ValueError, ZoneInfoNotFoundError):
            pass
    for hour in today_hours:
        try:
            return date.fromisoformat(str(hour.get("local_date") or hour.get("local_time") or hour.get("time") or "")[:10])
        except ValueError:
            continue
    return None


def _forecast_date_label(day: date) -> str:
    return f"{day:%A, %B} {day.day} {day.year}"


def build_weather_display_forecast(
    payload: dict[str, Any],
    unit_system: object = "Imperial",
    *,
    display_locale: DisplayLocale = DisplayLocale(),
    forecast_at: datetime | None = None,
) -> dict[str, Any]:
    """Adapt the canonical Sensorius forecast payload for the full-screen UI.

    Supply a timezone-aware timestamp to use that hour's condition in the header.
    """
    display_unit_system = normalize_display_unit_system(unit_system)
    current = payload.get("today") or payload.get("current_24h") or {}
    today_hours = payload.get("today_hourly") or payload.get("hourly") or []
    raw_hours = payload.get("hourly") if isinstance(payload.get("hourly"), list) else []
    location = payload.get("location") if isinstance(payload.get("location"), dict) else {}
    timezone_name = str(location.get("timezone") or "UTC")
    hours = []
    current_hour = {}
    normalized_hours = [row for row in raw_hours[:24] if isinstance(row, dict)]
    for raw in normalized_hours:
        local_time = str(raw.get("local_time") or raw.get("time") or "")
        label = _format_hour_label(local_time)
        condition = _hour_window_condition([raw])
        temp_f = _hour_temperature_f(raw)
        temperature, temperature_unit = _forecast_display_value(
            raw.get("temp_c"), "Temperature", "°C", display_unit_system
        )
        precipitation, precipitation_unit = _forecast_display_value(
            raw.get("precip_mm"), "Rain", "mm", display_unit_system
        )
        hours.append(
            {
                "label": label,
                "thermal_metrics": _thermal_display_metrics(
                    temp_f, raw.get("rh"),
                    wind_mps / 0.44704 if (wind_mps := _safe_float(raw.get("wind_mps"))) is not None else None,
                    display_unit_system,
                ),
                "condition": _localized_condition(condition, display_locale),
                "humidity": round(rh) if (rh := _safe_float(raw.get("rh"))) is not None else None,
                "wind_speed": round(wind) if (wind := _forecast_display_value(raw.get("wind_mps"), "Wind Speed", "m/s", display_unit_system)[0]) is not None else None,
                "wind_unit": _forecast_display_value(None, "Wind Speed", "m/s", display_unit_system)[1],
                "icon": _condition_icon(condition),
                "icon_key": _hour_icon_key(raw, location),
                "precip_label": _precipitation_chance_label(condition),
                "temperature_f": round(temp_f) if temp_f is not None else None,
                "temperature": round(temperature) if temperature is not None else None,
                "temperature_unit": temperature_unit,
                "precipitation_mm": round(_safe_float(raw.get("precip_mm")) or 0.0, 1),
                "precipitation": round(precipitation or 0.0, 2),
                "precipitation_unit": precipitation_unit,
                "precip_probability": (
                    round(probability) if (probability := _safe_float(raw.get("precip_probability"))) is not None else None
                ),
            }
        )
        if forecast_at is not None:
            start = _parse_datetime(raw.get("time")) or _parse_datetime(local_time, tz_name=timezone_name)
            if start is not None and 0 <= (forecast_at - start).total_seconds() < 3600:
                current_hour = hours[-1]

    days = []
    for raw in payload.get("days") or []:
        if not isinstance(raw, dict):
            continue
        summary = str(raw.get("forecast") or raw.get("overall") or "Forecast unavailable")
        condition = str(raw.get("condition") or summary)
        days.append(
            {
                "date": str(raw.get("date") or ""),
                "label": str(raw.get("label") or raw.get("date") or "Day"),
                "summary": _localized_daily_summary(raw, summary, condition, display_locale),
                "condition": _localized_condition(condition, display_locale),
                "icon": _condition_icon(raw.get("condition") or summary),
                "icon_key": _condition_icon_key(raw.get("condition") or summary),
                "precip_label": raw.get("precip_label") or _precipitation_chance_label(summary),
                "temp_range": _forecast_temperature_range(raw.get("temp_range"), display_unit_system),
                "rh_range": str(raw.get("rh_range") or "--"),
                "wind": _forecast_wind(raw.get("wind"), display_unit_system),
                "wind_range": _forecast_wind(raw.get("wind"), display_unit_system, include_description=False),
                "precipitation_mm": _safe_float(raw.get("precip_mm")) or 0.0,
                "precip_probability": (
                    round(probability) if (probability := _safe_float(raw.get("precip_probability"))) is not None else None
                ),
            }
        )

    temp_values = [value for value in (_hour_temperature_f(row) for row in today_hours) if value is not None]
    display_temp_values = [
        converted
        for row in today_hours
        if (converted := _forecast_display_value(
            row.get("temp_c"), "Temperature", "°C", display_unit_system
        )[0]) is not None
    ]
    temperature_unit = _forecast_display_value(None, "Temperature", "°C", display_unit_system)[1]
    precipitation, precipitation_unit = _forecast_display_value(
        sum(_safe_float(row.get("precip_mm")) or 0.0 for row in today_hours),
        "Rain",
        "mm",
        display_unit_system,
    )
    probabilities = [
        value
        for value in (_safe_float(row.get("precip_probability")) for row in normalized_hours)
        if value is not None
    ]
    current_probability = _safe_float(current.get("precip_probability"))
    if current_probability is None and probabilities:
        current_probability = max(probabilities)
    condition = str(current.get("condition") or _hour_window_condition(today_hours))
    forecast_day = _forecast_day(payload, today_hours)
    return {
        "ok": bool(payload.get("ok")),
        "date": forecast_day.isoformat() if forecast_day else "",
        "date_label": _forecast_date_label(forecast_day) if forecast_day else "",
        "provider": str(payload.get("provider") or ""),
        "provider_label": {"met_no": "MET Norway", "open_meteo": "Open-Meteo", "us": "US · NWS"}.get(
            str(payload.get("provider") or ""), "Forecast"
        ),
        "stale": bool(payload.get("stale", False)),
        "reason": str(payload.get("reason") or ""),
        "condition": current_hour.get("condition") or _localized_condition(condition, display_locale),
        "synopsis": _forecast_synopsis(
            normalized_hours, display_unit_system, str(payload.get("provider") or ""), display_locale,
        ) or _localized_condition(condition, display_locale),
        "wind_range": _forecast_wind(current.get("wind"), display_unit_system, include_description=False),
        "icon": current_hour.get("icon") or _condition_icon(condition),
        "icon_key": current_hour.get("icon_key") or _condition_icon_key(condition),
        "precip_label": current.get("precip_label") or _precipitation_chance_label(condition),
        "high_f": round(max(temp_values)) if temp_values else None,
        "low_f": round(min(temp_values)) if temp_values else None,
        "high": round(max(display_temp_values)) if display_temp_values else None,
        "low": round(min(display_temp_values)) if display_temp_values else None,
        "temperature_unit": temperature_unit,
        "precipitation_mm": round(sum(_safe_float(row.get("precip_mm")) or 0.0 for row in today_hours), 1),
        "precipitation": round(precipitation or 0.0, 2),
        "precipitation_unit": precipitation_unit,
        "precip_probability": round(current_probability) if current_probability is not None else None,
        "temp_range": _forecast_temperature_range(current.get("temp_range"), display_unit_system),
        "rh_range": str(current.get("rh_range") or "--"),
        "wind": _forecast_wind(current.get("wind"), display_unit_system),
        "unit_system": display_unit_system,
        "hours": hours,
        "days": days,
        "location": location,
    }


def _windy_url(latitude: float, longitude: float, unit_system: object = "Imperial") -> str:
    display_unit_system = normalize_display_unit_system(unit_system)
    windy_units = (
        {"metricRain": "mm", "metricTemp": "°C", "metricWind": "km/h"}
        if display_unit_system == "Metric"
        else {"metricRain": "in", "metricTemp": "°F", "metricWind": "mph"}
    )
    query = urlencode(
        {
            "lat": f"{latitude:.4f}",
            "lon": f"{longitude:.4f}",
            "detailLat": f"{latitude:.4f}",
            "detailLon": f"{longitude:.4f}",
            "marker": "true",
            "location": "coordinates",
            "type": "map",
            "overlay": "radar",
            **windy_units,
        }
    )
    return f"https://embed.windy.com/embed2.html?{query}"


class WeatherForecastAppService:
    """Bridge Sensorius settings, readings, forecasts, and astronomy to the weather UI."""

    def __init__(self, *, settings: Any, data_logger: Any, sensor_settings_manager: Any | None = None, statter: Any | None = None) -> None:
        self.settings = settings
        self.data_logger = data_logger
        self.sensor_settings_manager = sensor_settings_manager or SensorSettingsManager("sensor_settings")
        self.statter = statter or saiStats(str(getattr(data_logger, "db_path", "sensorius_data.db")))
        self._metric_inventory: tuple[float, str, list[str]] | None = None
        self._warm_task: asyncio.Task[dict[str, Any]] | None = None
        self.theme_manager = ThemeManager()

    def ensure_background_warm(self) -> None:
        """Start a non-blocking forecast cache warm once per app process."""
        if self._warm_task is not None and not self._warm_task.done():
            return
        self._warm_task = asyncio.create_task(self._load_forecast(), name="WeatherForecastWarm")

        def _consume_warm_result(done_task: asyncio.Task[dict[str, Any]]) -> None:
            try:
                if not done_task.cancelled():
                    done_task.exception()
            except Exception:
                pass

        self._warm_task.add_done_callback(_consume_warm_result)

    async def _load_forecast(self, *, force_refresh: bool = False) -> dict[str, Any]:
        return await get_weather_forecast_payload(
            self.settings,
            db_path=str(getattr(self.data_logger, "db_path", "sensorius_data.db") or "sensorius_data.db"),
            force_refresh=force_refresh,
            min_days=6,
            timeout_sec=8.0,
        )

    def _reload_settings(self) -> None:
        try:
            self.settings.get_section("WeatherForecast", reload_if_changed=True)
        except Exception:
            pass

    def integration_settings(self) -> dict[str, str]:
        self._reload_settings()
        theme = normalize_theme_selection(
            self.theme_manager,
            "caelus",
            self.settings.get_setting("WeatherForecast", "THEME", "pollinator"),
            "pollinator",
            normalize_weather_theme,
        )
        return {
            "theme": theme,
            "theme_class": "custom" if self.theme_manager.resolve("caelus", theme) else theme,
            "theme_style": self.theme_manager.style_attribute(
                self.theme_manager.style_values("caelus", theme)
            ),
            "metric_tile_style": SensorSettingsManager.normalize_metric_tile_style(
                self.settings.get_setting("WeatherForecast", "METRIC_TILE_STYLE", "Theme")
            ),
            "sensor_id": str(self.settings.get_setting("WeatherForecast", "CURRENT_SENSOR_ID", "") or "").strip(),
        }

    def location(self) -> dict[str, Any]:
        self._reload_settings()
        try:
            resolved = self.settings.resolve_astral_location(persist_if_auto=False, timeout_sec=2.5) or {}
        except Exception as exc:
            return {"ok": False, "reason": str(exc), "latitude": 0.0, "longitude": 0.0, "timezone": "UTC"}
        try:
            latitude = float(resolved["lat"])
            longitude = float(resolved["lon"])
            timezone_name = str(resolved["tz"])
        except Exception:
            return {"ok": False, "reason": "location_unavailable", "latitude": 0.0, "longitude": 0.0, "timezone": "UTC"}
        configured_name = str(self.settings.get_setting("Astral", "LOCATION_NAME", "") or "").strip()
        return {
            "ok": True,
            "latitude": latitude,
            "longitude": longitude,
            "timezone": timezone_name,
            "name": configured_name or str(resolved.get("name") or resolved.get("city") or "Sensorius station"),
            "source": str(resolved.get("source") or resolved.get("provider") or ""),
        }

    def astronomy(self) -> dict[str, Any]:
        """Return Sun and Moon information for the hub's Astral location."""
        location = self.location()
        adapter = SimpleNamespace(
            latitude=location["latitude"] if location["ok"] else None,
            longitude=location["longitude"] if location["ok"] else None,
            timezone=location["timezone"],
            location_name=location.get("name") or "Sensorius station",
        )
        payload = astronomy_context(adapter)
        payload["location"] = location
        return payload

    def current_readings(self) -> dict[str, Any]:
        """Return selected readings, metric tile configuration, thermal estimates, and health."""
        sensor_id = self.integration_settings()["sensor_id"]
        if not sensor_id:
            payload = normalize_current_weather_readings("", {}, "")
            payload["display_metrics"] = []
            payload["station_metrics"] = []
            payload["location"] = ""
            payload["refresh_interval_sec"] = 60
            return payload
        values = self.data_logger.get_latest_values(sensor_id) or {}
        timestamp = self.data_logger.get_latest_timestamp(sensor_id) or ""
        payload = normalize_current_weather_readings(sensor_id, values, timestamp)
        try:
            configured_metrics = self.sensor_settings_manager.get_display_metrics(sensor_id)
        except Exception:
            configured_metrics = []
        try:
            sensor_location = str(
                self.sensor_settings_manager.get_setting(sensor_id, "Sensor.LOCATION", "") or ""
            ).strip()
        except Exception:
            sensor_location = ""
        payload["station_metrics"], payload["statistics_available"] = self.station_metrics(
            sensor_id, values, configured_metrics
        )
        payload["metric_tile_style"] = self.integration_settings()["metric_tile_style"]
        gauge_size = str(self.settings.get_setting("Display", "gauge_size", "Small") or "Small")
        payload["metric_layout"] = GAUGE_SIZES.get(gauge_size, GAUGE_SIZES["Small"])
        payload["pressure_altitude"] = self.settings.get_setting("Astral", "ALTITUDE", "")
        configured_weewx_id = str(self.settings.get_setting("WeeWX", "SENSOR_ID", "weewx-station") or "").strip().lower()
        payload["is_weewx"] = sensor_id.lower().startswith("weewx") or sensor_id.lower() == configured_weewx_id
        payload["pressure_context"] = {"weewx": payload["is_weewx"]}
        try:
            calibration = self.sensor_settings_manager.get_setting(sensor_id, "Calibration.Device")
            payload["pressure_context"].update(
                device=self.sensor_settings_manager.get_setting(sensor_id, "Sensor.DEVICE", ""),
                altitude=calibration.get("ALTITUDE_METERS") if isinstance(calibration, dict) else None,
            )
        except (FileNotFoundError, KeyError):
            pass
        payload["is_ecowitt"] = sensor_id.startswith("ecowitt-") and is_weather_station_sensor(sensor_id, configured_weewx_id)
        payload["is_acurite"] = sensor_id.startswith("acurite-")
        payload["is_usb_weather"] = sensor_id.startswith(("davis-", "oregon-"))
        unit_system = self.settings.get_setting("Display", "unit_system", "Imperial")
        if is_weather_station_sensor(sensor_id, configured_weewx_id):
            payload["sensor_label"] = dashboard_sensor_label(sensor_id, weather_station=True)
            tile_config = {tile["metric"]: tile["config"] for tile in payload["station_metrics"]}
            configured = (canonicalize_metric_name(metric, tile_config) for metric in configured_metrics) if tile_config else ()
            summary_metrics = list(dict.fromkeys(metric for metric in configured if metric in tile_config)) or list(tile_config)
            payload["display_metrics"] = build_display_metrics(
                normalize_metric_keys(values, summary_metrics), summary_metrics, unit_system
            )
        else:
            payload["display_metrics"] = build_display_metrics(values, configured_metrics, unit_system)
        payload["thermal_metrics"] = []
        if payload["is_ecowitt"] or payload["is_weewx"] or payload["is_acurite"] or payload["is_usb_weather"]:
            # Only outdoor aliases qualify; gateway/indoor temperatures are excluded.
            outdoor_f = _find_metric(values, "Temperature_F", "Outdoor Temperature_F", "Air Temperature_F")
            outdoor_c = _find_metric(values, "Temperature", "Temperature_C", "Outdoor Temperature", "Air Temperature")
            temperature_f = outdoor_f[1] if outdoor_f else outdoor_c[1] * 1.8 + 32 if outdoor_c else None
            if temperature_f is not None:
                payload["thermal_metrics"] = _thermal_display_metrics(
                    temperature_f, payload["humidity"], payload["wind_speed_mph"],
                    unit_system,
                )
        if payload["is_ecowitt"]:
            payload.update(ecowitt_sensor_health(self.data_logger, sensor_id))
        elif payload["is_acurite"] or payload["is_usb_weather"]:
            payload["battery_status"] = station_health(self.data_logger, sensor_id)["battery_status"]
        elif payload["is_weewx"]:
            payload["battery_status"] = weewx_battery_status(values)
        payload["location"] = sensor_location
        payload["refresh_interval_sec"] = self.current_readings_refresh_interval(sensor_id)
        return payload

    def station_metrics(self, sensor_id: str, values: dict, configured_metrics: list[str]) -> tuple[list[dict], bool]:
        """Return station gauges with their current values, styles, and 24-hour statistics."""
        try:
            raw_stats = self.statter.get_24hr_stats(sensor_id) or {}
            stats_available = True
        except (sqlite3.Error, OSError):
            raw_stats = {}
            stats_available = False

        config = get_gauge_config()
        weather_station = is_weather_station_sensor(
            sensor_id, self.settings.get_setting("WeeWX", "SENSOR_ID", "weewx-station"),
        )
        get_extra_layout = getattr(self.sensor_settings_manager, "get_extra_metric_layout", None)
        extra_layout = get_extra_layout(sensor_id) if callable(get_extra_layout) else {}
        if weather_station:
            ordered, configured_slots = weather_station_gauge_metrics(
                config, [*configured_metrics, *extra_layout], values, raw_stats,
            )
        else:
            now = time.monotonic()
            cached = self._metric_inventory
            if cached and cached[1] == sensor_id and cached[0] > now:
                stored = cached[2]
            else:
                getter = getattr(self.data_logger, "get_available_metrics", None)
                stored = list(getter(sensor_id) or []) if callable(getter) else []
                self._metric_inventory = (now + 60, sensor_id, stored)
            known = list(dict.fromkeys(stored + list(values)))
            extend_gauge_config_for_metrics(config, configured_metrics + known)
            known_canonical = {canonicalize_metric_name(name, config) for name in known}
            ordered = list(dict.fromkeys(
                [canonicalize_metric_name(name, config) for name in configured_metrics]
                + [name for name in extra_layout if name in known_canonical]
                + [name for name in config if name in known_canonical]
            ))
            ordered = [name for name in ordered if name in config]
        normalized_values = normalize_metric_keys(values, ordered)
        unit_system = self.settings.get_setting("Display", "unit_system", "Imperial")
        tiles = build_display_metrics(normalized_values, ordered, unit_system, include_config=True, limit=None)
        display_config = apply_display_units_to_gauge_config(config, unit_system)
        stats = normalize_metric_stats(raw_stats, ordered)
        style_getter = getattr(self.sensor_settings_manager, "get_display_styles", None)
        styles = style_getter(sensor_id, default_style="Gauge") if callable(style_getter) else []
        default_style = self.settings.get_setting("Display", "display_style", "Gauge") or "Gauge"
        if extra_layout:
            saved_styles = dict(zip((canonicalize_metric_name(name, config) for name in configured_metrics), styles))
        for index, tile in enumerate(tiles):
            metric = tile["metric"]
            metric_config = tile["config"]
            tile["gauge_value"] = tile["value"]
            value_metric = str(metric_config.get("value_metric") or metric)
            value_config = display_config.get(value_metric) or metric_config
            raw_value = _safe_float(normalized_values.get(value_metric))
            tile["value"] = convert_display_value(raw_value, value_config) if raw_value is not None else None
            tile["value_config"] = value_config
            tile["unit"] = str(value_config.get("unit") or "")
            stat_metric = str(metric_config.get("stats_metric") or metric)
            stat = stats.get(stat_metric) or {}
            stat_config = display_config.get(stat_metric) or metric_config
            tile["statistics"] = {
                key: convert_display_value(stat[key], stat_config) if _safe_float(stat.get(key)) is not None else None
                for key in ("min", "avg", "max")
            }
            tile["statistics"].update({key: stat.get(key) for key in ("min_ts", "max_ts", "trend")})
            tile["statistics_config"] = stat_config
            if extra_layout:
                tile["display_style"] = saved_styles.get(metric) or extra_layout.get(metric, default_style)
            else:
                slot = configured_slots.get(metric, len(styles)) if weather_station else index
                tile["display_style"] = styles[slot] if slot < len(styles) else default_style
        return tiles, stats_available

    def current_readings_refresh_interval(self, sensor_id: str) -> int:
        """Return the selected sensor's configured collection cadence."""
        try:
            device = str(self.sensor_settings_manager.get_setting(sensor_id, "Sensor.DEVICE", "") or "").lower()
        except Exception:
            device = ""
        if device == "ecowitt":
            configured = self.settings.get_setting("Ecowitt", "POLL_INTERVAL_SEC", ECOWITT_DEFAULT_POLL_INTERVAL_SEC)
        elif device == "acurite_usb":
            configured = self.settings.get_setting("AcuRite", "POLL_INTERVAL_SEC", 60)
        elif device in {"davis_vue", "wmr100_usb"}:
            section = "DavisVue" if device == "davis_vue" else "OregonScientific"
            configured = self.settings.get_setting(section, "POLL_INTERVAL_SEC", 60)
        elif device == "weewx":
            configured = self.settings.get_setting("WeeWX", "UPDATE_PERIOD_SEC", WEEWX_DEFAULT_UPDATE_PERIOD_SEC)
        else:
            configured = 60
        try:
            return max(15, min(3600, int(float(configured))))
        except Exception:
            return 60

    async def canonical_forecast(self, *, force_refresh: bool = False) -> dict[str, Any]:
        """Return the canonical payload, sharing an active startup warm task."""
        self._reload_settings()
        warm_task = self._warm_task
        if not force_refresh and warm_task is not None and not warm_task.done():
            return await asyncio.shield(warm_task)
        return await self._load_forecast(force_refresh=force_refresh)

    async def forecast(
        self, *, force_refresh: bool = False, display_locale: DisplayLocale = DisplayLocale(),
    ) -> dict[str, Any]:
        """Adapt the shared provider forecast for one viewer's display."""
        payload = await self.canonical_forecast(force_refresh=force_refresh)
        forecast = build_weather_display_forecast(
            payload,
            self.settings.get_setting("Display", "unit_system", "Imperial"),
            display_locale=display_locale,
            forecast_at=datetime.now(timezone.utc),
        )
        alerts = getattr(self.data_logger, "weather_alert_service", None)
        forecast["severe_weather"] = alerts.snapshot() if alerts else {}
        return forecast


def register_weather_forecast_app_routes(
    router: APIRouter,
    *,
    app: Any,
    settings: Any,
    data_logger: Any,
    sensor_settings_manager: Any | None = None,
    statter: Any | None = None,
) -> WeatherForecastAppService:
    """Register the full-screen weather application and namespaced APIs."""
    service = WeatherForecastAppService(
        settings=settings,
        data_logger=data_logger,
        sensor_settings_manager=sensor_settings_manager,
        statter=statter,
    )
    service.theme_manager = getattr(app.state, "theme_manager", service.theme_manager)
    app.state.weather_forecast_app_service = service
    app.add_event_handler("startup", service.ensure_background_warm)

    @router.get("/weather-forecast", response_class=HTMLResponse)
    async def weather_forecast_page(request: Request, force_refresh: bool = False):
        language_mode = await asyncio.to_thread(
            settings.get_setting, "Display", "language_mode", "system", reload_if_changed=True
        )
        display_locale = resolve_display_locale(language_mode, request.headers.get("accept-language", ""))
        forecast, moon, latest = await asyncio.gather(
            service.forecast(force_refresh=force_refresh, display_locale=display_locale),
            asyncio.to_thread(service.astronomy),
            asyncio.to_thread(service.current_readings),
        )
        location = moon.get("location") if isinstance(moon.get("location"), dict) else service.location()
        if not forecast["date"]:
            try:
                local_tz = ZoneInfo(str(location.get("timezone") or "UTC"))
            except (ValueError, ZoneInfoNotFoundError):
                local_tz = timezone.utc
            forecast_day = datetime.now(local_tz).date()
            forecast.update(date=forecast_day.isoformat(), date_label=_forecast_date_label(forecast_day))
        return app.state.templates.TemplateResponse(
            request,
            "weather_forecast/index.html",
            {
                "app_version": SAI_APP_VERSION,
                "settings": service.integration_settings(),
                "location": location,
                "latest": latest,
                "latest_observation_time": format_observation_time(
                    latest.get("timestamp"), str(location.get("timezone") or "UTC")
                ),
                "moon": moon,
                "forecast": forecast,
                "display_locale": display_locale,
                "windy_iframe_url": _windy_url(
                    float(location.get("latitude") or 0.0),
                    float(location.get("longitude") or 0.0),
                    forecast.get("unit_system"),
                ),
                "runtime_instance_id": str(getattr(request.app.state, "ui_runtime_instance_id", "") or ""),
            },
            headers={"Cache-Control": "no-store, max-age=0", "Pragma": "no-cache", **display_locale.headers()},
        )

    @router.get("/api/weather-forecast-app/forecast", response_class=JSONResponse)
    async def api_weather_app_forecast(force_refresh: bool = False):
        return JSONResponse(await service.forecast(force_refresh=force_refresh))

    @router.get("/api/weather-forecast-app/astronomy", response_class=JSONResponse)
    async def api_weather_app_astronomy():
        return JSONResponse(await asyncio.to_thread(service.astronomy))

    @router.get("/api/weather-forecast-app/current-readings", response_class=JSONResponse)
    async def api_weather_app_current_readings():
        return JSONResponse(await asyncio.to_thread(service.current_readings))

    return service
