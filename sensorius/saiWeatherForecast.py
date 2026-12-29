"""Weather forecast service helpers for Sensorius dashboard cards.

The service uses Astral-resolved latitude/longitude from ``saiSettings`` and
keeps a small SQLite cache so the dashboard can continue to show the last
forecast when remote forecast providers are unavailable.
"""
from __future__ import annotations

import asyncio
from collections import Counter
import json
import math
import re
import sqlite3
from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from .saiUtils import debug_enabled, printDM

from . import __version__ as SAI_APP_VERSION


MODULE = "saiWeatherForecast"
DEBUG = debug_enabled(MODULE)

MET_LOCATION_FORECAST_URL = "https://api.met.no/weatherapi/locationforecast/2.0/complete"
OPEN_METEO_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
NWS_POINTS_URL = "https://api.weather.gov/points/{latitude:.4f},{longitude:.4f}"
FORECAST_CACHE_TABLE = "weather_forecast"
FORECAST_REFRESH_SEC = 5 * 60
# Keep cached forecasts tied to the configured station coordinates.  The old
# 0.05-degree window could reuse data from a location several kilometres away
# after an Astral correction.
FORECAST_COORD_TOLERANCE_DEG = 0.0005
USER_AGENT = f"Sensorius/{SAI_APP_VERSION} weather-forecast"
FORECAST_PROVIDER_MET_NO = "met_no"
FORECAST_PROVIDER_OPEN_METEO = "open_meteo"
FORECAST_PROVIDER_US = "us"
FORECAST_PROVIDER_NONE = "none"


def normalize_weather_forecast_provider(value: object) -> str:
    """Return the configured weather forecast provider key."""
    text = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
    if text in {"", "met", "met_no", "met_norway", "norway"}:
        return FORECAST_PROVIDER_MET_NO
    if text in {"open_meteo", "openmeteo"}:
        return FORECAST_PROVIDER_OPEN_METEO
    if text in {"us", "usa", "nws", "noaa", "weather_gov", "weather.gov"}:
        return FORECAST_PROVIDER_US
    if text in {"none", "off", "false", "disabled", "disable"}:
        return FORECAST_PROVIDER_NONE
    return FORECAST_PROVIDER_MET_NO


def _safe_float(value: object) -> float | None:
    try:
        out = float(value)  # type: ignore[arg-type]
    except Exception:
        return None
    if not math.isfinite(out):
        return None
    return out


def _normalize_probability(value: object) -> float | None:
    """Return a bounded percentage or ``None`` when unavailable."""
    probability = _safe_float(value)
    if probability is None:
        return None
    return max(0.0, min(100.0, probability))


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso_utc(dt_obj: datetime | None = None) -> str:
    return (dt_obj or _utc_now()).astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _parse_datetime(value: object, *, tz_name: str = "UTC") -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        dt_obj = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except Exception:
        return None
    if dt_obj.tzinfo is None:
        try:
            dt_obj = dt_obj.replace(tzinfo=ZoneInfo(tz_name or "UTC"))
        except Exception:
            dt_obj = dt_obj.replace(tzinfo=timezone.utc)
    return dt_obj


def _to_local(dt_obj: datetime, tz_name: str) -> datetime:
    try:
        return dt_obj.astimezone(ZoneInfo(tz_name or "UTC"))
    except Exception:
        return dt_obj.astimezone(timezone.utc)


def _c_to_f(value: float) -> float:
    return (value * 9.0 / 5.0) + 32.0


def _f_to_c(value: float) -> float:
    return (value - 32.0) * (5.0 / 9.0)


def _mps_to_mph(value: float) -> float:
    return value * 2.2369362921


def _mph_to_mps(value: float) -> float:
    return value / 2.2369362921


def _range(values: list[float]) -> tuple[float, float] | None:
    clean = [v for v in values if math.isfinite(v)]
    if not clean:
        return None
    return min(clean), max(clean)


def _format_temp_range(hours: list[dict[str, Any]]) -> str:
    temp_range = _range([float(h["temp_c"]) for h in hours if _safe_float(h.get("temp_c")) is not None])
    if temp_range is None:
        return "--"
    lo_c, hi_c = temp_range
    return f"{lo_c:.1f}-{hi_c:.1f}\u00b0C / {round(_c_to_f(lo_c))}-{round(_c_to_f(hi_c))}\u00b0F"


def _format_rh_range(hours: list[dict[str, Any]]) -> str:
    rh_range = _range([float(h["rh"]) for h in hours if _safe_float(h.get("rh")) is not None])
    if rh_range is None:
        return "--"
    return f"{round(rh_range[0])}-{round(rh_range[1])}%"


def _wind_descriptor(avg_mps: float) -> str:
    if avg_mps < 2.0:
        return "light"
    if avg_mps < 5.0:
        return "light/moderate"
    if avg_mps < 8.0:
        return "moderate"
    return "breezy"


def _format_wind(hours: list[dict[str, Any]]) -> str:
    values = [float(h["wind_mps"]) for h in hours if _safe_float(h.get("wind_mps")) is not None]
    wind_range = _range(values)
    if wind_range is None:
        return "--"
    lo_mps, hi_mps = wind_range
    avg_mps = sum(values) / len(values)
    return (
        f"Mostly {_wind_descriptor(avg_mps)}\n"
        f"{round(lo_mps)}-{round(hi_mps)} m/s / {round(_mps_to_mph(lo_mps))}-{round(_mps_to_mph(hi_mps))} mph"
    )


def _normalize_forecast_temp_display(value: object) -> str:
    text = str(value or "").strip().replace("~", "")
    if not text or text == "--":
        return "--"
    f_idx = text.find("\u00b0F")
    c_idx = text.find("\u00b0C")
    if f_idx >= 0 and c_idx >= 0 and f_idx < c_idx:
        parts = [part.strip() for part in text.split("/")]
        if len(parts) == 2 and parts[0].endswith("\u00b0F") and parts[1].endswith("\u00b0C"):
            return f"{parts[1]} / {parts[0]}"
    return text


def _normalize_forecast_display_text(value: object) -> str:
    text = str(value or "").strip().replace("~", "")
    return text or "--"


def normalize_forecast_display_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Normalize cached forecast display strings to the current dashboard format."""
    if not isinstance(payload, dict):
        return payload

    def _normalize_summary(summary: object) -> None:
        if not isinstance(summary, dict):
            return
        if "temp_range" in summary:
            summary["temp_range"] = _normalize_forecast_temp_display(summary.get("temp_range"))
        if "rh_range" in summary:
            summary["rh_range"] = _normalize_forecast_display_text(summary.get("rh_range"))
        if "wind" in summary:
            summary["wind"] = _normalize_forecast_display_text(summary.get("wind"))

    _normalize_summary(payload.get("current_24h"))
    days = payload.get("days")
    if isinstance(days, list):
        for day in days:
            _normalize_summary(day)
    return payload


def _cloud_phrase(avg_cloud: float | None) -> str:
    if avg_cloud is None:
        return "Mixed skies"
    if avg_cloud < 20:
        return "Clear"
    if avg_cloud < 45:
        return "Mostly clear"
    if avg_cloud < 75:
        return "Partly cloudy"
    return "Cloudy"


def _period_name(hour: int) -> str:
    if 5 <= hour < 12:
        return "morning"
    if 12 <= hour < 18:
        return "afternoon"
    if 18 <= hour < 22:
        return "evening"
    return "overnight"


def _overall_summary_message(rows: list[dict[str, Any]]) -> tuple[str, dict[str, str]]:
    """Describe the day's early sky and most likely precipitation period."""
    if not rows:
        return "Forecast unavailable", {}
    third = max(1, len(rows) // 3)
    early_clouds = [float(row["cloud"]) for row in rows[:third] if row.get("cloud") is not None]
    average_cloud = sum(early_clouds) / len(early_clouds) if early_clouds else None
    if average_cloud is None:
        opening = forecast_condition(rows[0])
    elif average_cloud < 20:
        opening = "Clear"
    elif average_cloud < 45:
        opening = "Mostly clear"
    elif average_cloud < 75:
        opening = "Partly cloudy"
    else:
        opening = "Cloudy"
    wet_rows = [
        row
        for row in rows
        if row.get("precip_mm", 0) >= 0.05
        or any(word in forecast_condition(row).lower() for word in ("rain", "shower", "snow", "sleet", "thunder"))
    ]
    if not wet_rows:
        late_clouds = [float(row["cloud"]) for row in rows[-third:] if row.get("cloud") is not None]
        if late_clouds:
            late_average = sum(late_clouds) / len(late_clouds)
            late = "Clear" if late_average < 20 else "Mostly clear" if late_average < 45 else "Partly cloudy" if late_average < 75 else "Cloudy"
            if late != opening:
                return "{opening} early, {later} late", {"opening": opening, "later": late}
        return "{opening} early", {"opening": opening}
    periods = Counter(
        _period_name(int(row.get("local_hour") or 0))
        for row in wet_rows
    )
    wet_period = periods.most_common(1)[0][0]
    total_mm = sum(float(row.get("precip_mm") or 0) for row in rows)
    intensity = "light rain/showers" if total_mm < 3 else "rain/showers" if total_mm < 12 else "heavy rain/showers"
    if any(any(word in forecast_condition(row).lower() for word in ("snow", "sleet")) for row in wet_rows):
        intensity = "snow/sleet"
    elif any("thunder" in forecast_condition(row).lower() for row in wet_rows):
        intensity = "thunderstorms"
    return "{opening} early, {precipitation} {period}", {
        "opening": opening, "precipitation": intensity, "period": wet_period,
    }


def _date_label(local_date: date) -> str:
    weekdays = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    return f"{weekdays[local_date.weekday()]} {months[local_date.month - 1]} {local_date.day}"


def _summarize_hours(hours: list[dict[str, Any]], *, label: str = "") -> dict[str, Any]:
    probabilities = [
        value
        for value in (_normalize_probability(hour.get("precip_probability")) for hour in hours)
        if value is not None
    ]
    message, values = _overall_summary_message(hours)
    summary = message.format(**{key: value.lower() if key == "later" else value for key, value in values.items()})
    return {
        "label": label,
        "condition": Counter(forecast_condition(row) for row in hours).most_common(1)[0][0] if hours else "Forecast unavailable",
        "precip_label": "Snow chance" if any(any(word in forecast_condition(row).lower() for word in ("snow", "sleet")) for row in hours) else "Rain chance",
        "forecast": summary,
        "overall": summary,
        "summary_message": [message, values],
        "temp_range": _format_temp_range(hours),
        "wind": _format_wind(hours),
        "rh_range": _format_rh_range(hours),
        "precip_mm": round(sum(float(h.get("precip_mm") or 0.0) for h in hours), 2),
        "precip_probability": round(max(probabilities)) if probabilities else None,
        "hour_count": len(hours),
    }


def _normalize_hour(record: dict[str, Any], *, tz_name: str) -> dict[str, Any] | None:
    dt_obj = _parse_datetime(record.get("time"), tz_name=tz_name)
    if dt_obj is None:
        return None
    local_dt = _to_local(dt_obj, tz_name)
    temp_c = _safe_float(record.get("temp_c"))
    if temp_c is None:
        return None
    return {
        "time": dt_obj.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "local_time": local_dt.replace(microsecond=0).isoformat(),
        "local_date": local_dt.date().isoformat(),
        "local_hour": local_dt.hour,
        "temp_c": temp_c,
        "rh": _safe_float(record.get("rh")),
        "wind_mps": _safe_float(record.get("wind_mps")),
        "cloud": _safe_float(record.get("cloud")),
        "precip_mm": _safe_float(record.get("precip_mm")) or 0.0,
        "precip_probability": _normalize_probability(record.get("precip_probability")),
        "symbol": str(record.get("symbol") or "").strip(),
        "condition": str(record.get("condition") or ""),
        "is_day": bool(record["is_day"]) if record.get("is_day") in (0, 1) else None,
    }


def normalize_met_forecast(payload: dict[str, Any], *, tz_name: str) -> list[dict[str, Any]]:
    """Normalize MET Norway Location Forecast payload into hourly rows."""
    rows: list[dict[str, Any]] = []
    props = payload.get("properties") if isinstance(payload, dict) else None
    timeseries = props.get("timeseries") if isinstance(props, dict) else None
    if not isinstance(timeseries, list):
        return rows
    for item in timeseries:
        if not isinstance(item, dict):
            continue
        data = item.get("data") if isinstance(item.get("data"), dict) else {}
        instant = data.get("instant") if isinstance(data.get("instant"), dict) else {}
        details = instant.get("details") if isinstance(instant.get("details"), dict) else {}
        next_1h = data.get("next_1_hours") if isinstance(data.get("next_1_hours"), dict) else {}
        next_6h = data.get("next_6_hours") if isinstance(data.get("next_6_hours"), dict) else {}
        next_12h = data.get("next_12_hours") if isinstance(data.get("next_12_hours"), dict) else {}
        precip = None
        precip_probability = None
        symbol = ""
        for block in (next_1h, next_6h, next_12h):
            if not block:
                continue
            block_details = block.get("details") if isinstance(block.get("details"), dict) else {}
            precip = _safe_float(block_details.get("precipitation_amount")) or 0.0
            precip_probability = _normalize_probability(block_details.get("probability_of_precipitation"))
            if precip_probability is None:
                precip_probability = 85 if precip >= 1 else 55 if precip > 0 else 5
            summary = block.get("summary") if isinstance(block.get("summary"), dict) else {}
            symbol = str(summary.get("symbol_code") or "").strip()
            break
        row = _normalize_hour(
            {
                "time": item.get("time"),
                "temp_c": details.get("air_temperature"),
                "rh": details.get("relative_humidity"),
                "wind_mps": details.get("wind_speed"),
                "cloud": details.get("cloud_area_fraction"),
                "precip_mm": precip or 0.0,
                "precip_probability": precip_probability,
                "symbol": symbol,
                "condition": _met_condition(symbol),
            },
            tz_name=tz_name,
        )
        if row is not None:
            rows.append(row)
    return sorted(rows, key=lambda row: row["time"])


def _open_meteo_symbol(code: Any) -> str:
    number = int(_safe_float(code) or 0)
    if number == 0:
        return "Clear"
    if number in {1, 2}:
        return "Partly cloudy"
    if number == 3:
        return "Cloudy"
    if number in {45, 48}:
        return "Fog"
    if 51 <= number <= 67:
        return "Rain"
    if 71 <= number <= 77:
        return "Snow"
    if 80 <= number <= 82:
        return "Rain showers"
    if 85 <= number <= 86:
        return "Snow showers"
    if number >= 95:
        return "Thunderstorms"
    return "Mixed skies"

def _met_condition(symbol: str) -> str:
    text = symbol.replace("_day", "").replace("_night", "").replace("_polartwilight", "")
    if "thunder" in text:
        return "Thunderstorms"
    if "snow" in text or "sleet" in text:
        return "Snow showers"
    if "rain" in text:
        return "Rain showers"
    if "fog" in text:
        return "Fog"
    if "cloudy" in text:
        return "Cloudy" if text == "cloudy" else "Partly cloudy"
    return "Clear"

def forecast_condition(row: dict[str, Any]) -> str:
    """Return Caelus's provider condition, preserving native NWS wording."""
    if row.get("condition"):
        return str(row["condition"])
    symbol = str(row.get("symbol") or "").strip()
    if symbol:
        if symbol == symbol.lower() and " " not in symbol:
            return _met_condition(symbol)
        return symbol
    if (_safe_float(row.get("precip_mm")) or 0) >= 0.05:
        return "Rain showers"
    return _cloud_phrase(_safe_float(row.get("cloud")))


def normalize_open_meteo_forecast(payload: dict[str, Any], *, tz_name: str) -> list[dict[str, Any]]:
    """Normalize Open-Meteo forecast payload into hourly rows."""
    hourly = payload.get("hourly") if isinstance(payload, dict) else None
    if not isinstance(hourly, dict):
        return []
    times = hourly.get("time")
    temps = hourly.get("temperature_2m")
    rhs = hourly.get("relative_humidity_2m")
    precip = hourly.get("precipitation")
    precip_probability = hourly.get("precipitation_probability")
    clouds = hourly.get("cloud_cover")
    winds = hourly.get("wind_speed_10m")
    codes = hourly.get("weather_code")
    daylight = hourly.get("is_day")
    if not isinstance(times, list):
        return []
    rows: list[dict[str, Any]] = []
    for idx, raw_time in enumerate(times):
        def _at(values: object) -> object:
            return values[idx] if isinstance(values, list) and idx < len(values) else None

        row = _normalize_hour(
            {
                "time": raw_time,
                "temp_c": _at(temps),
                "rh": _at(rhs),
                "wind_mps": _at(winds),
                "symbol": _open_meteo_symbol(_at(codes)),
                "is_day": _at(daylight),
                "cloud": _at(clouds),
                "precip_mm": _at(precip) or 0.0,
                "precip_probability": _at(precip_probability),
            },
            tz_name=tz_name,
        )
        if row is not None:
            rows.append(row)
    return sorted(rows, key=lambda row: row["time"])


def _nws_temp_c(value: object, unit: object) -> float | None:
    temp = _safe_float(value)
    if temp is None:
        return None
    unit_text = str(unit or "").strip().upper()
    if unit_text == "F":
        return _f_to_c(temp)
    return temp


def _nws_quantitative_value(raw: object) -> float | None:
    if isinstance(raw, dict):
        return _safe_float(raw.get("value"))
    return _safe_float(raw)


def _nws_wind_speed_mps(value: object) -> float | None:
    text = str(value or "").strip().lower()
    if not text:
        return None
    nums = [_safe_float(part) for part in re.findall(r"\d+(?:\.\d+)?", text)]
    speeds = [num for num in nums if num is not None]
    if not speeds:
        return None
    speed = sum(speeds) / len(speeds)
    if "km/h" in text or "kph" in text:
        return speed / 3.6
    if "kt" in text or "knot" in text:
        return speed * 0.514444
    if "m/s" in text:
        return speed
    return _mph_to_mps(speed)


def _nws_cloud_fraction(condition: str) -> float:
    text = condition.lower()
    if any(word in text for word in ("thunder", "rain", "shower", "snow", "sleet")):
        return 85.0
    if "cloud" in text or "overcast" in text:
        return 90.0 if "partly" not in text else 55.0
    if "fog" in text:
        return 100.0
    return 10.0


def normalize_nws_forecast(payload: dict[str, Any], *, tz_name: str) -> list[dict[str, Any]]:
    """Normalize National Weather Service hourly forecast periods."""
    props = payload.get("properties") if isinstance(payload, dict) else None
    periods = props.get("periods") if isinstance(props, dict) else None
    if not isinstance(periods, list):
        return []

    rows: list[dict[str, Any]] = []
    for period in periods:
        if not isinstance(period, dict):
            continue
        short_forecast = str(period.get("shortForecast") or "").strip()
        row = _normalize_hour(
            {
                "time": period.get("startTime"),
                "temp_c": _nws_temp_c(period.get("temperature"), period.get("temperatureUnit")),
                "rh": _nws_quantitative_value(period.get("relativeHumidity")),
                "wind_mps": _nws_wind_speed_mps(period.get("windSpeed")),
                "cloud": _nws_cloud_fraction(short_forecast),
                "precip_mm": 0.0,
                "precip_probability": _nws_quantitative_value(
                    period.get("probabilityOfPrecipitation")
                ),
                "symbol": short_forecast,
                "condition": short_forecast or "Mixed skies",
                "is_day": period.get("isDaytime"),
            },
            tz_name=tz_name,
        )
        if row is not None:
            rows.append(row)
    return sorted(rows, key=lambda row: row["time"])


def _iso_duration_hours(value: object) -> int:
    """Return a conservative whole-hour count for an ISO 8601 duration."""
    match = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?)?", str(value or "").strip())
    if match is None:
        return 1
    days = int(match.group(1) or 0)
    hours = int(match.group(2) or 0)
    minutes = int(match.group(3) or 0)
    return max(1, (days * 24) + hours + (1 if minutes else 0))


def nws_grid_precipitation_probabilities(payload: dict[str, Any]) -> dict[str, float]:
    """Expand NWS grid precipitation probabilities into UTC hourly values."""
    props = payload.get("properties") if isinstance(payload, dict) else None
    probability = props.get("probabilityOfPrecipitation") if isinstance(props, dict) else None
    values = probability.get("values") if isinstance(probability, dict) else None
    if not isinstance(values, list):
        return {}

    hourly: dict[str, float] = {}
    for item in values:
        if not isinstance(item, dict):
            continue
        valid_time = str(item.get("validTime") or "").strip()
        start_text, separator, duration_text = valid_time.partition("/")
        start = _parse_datetime(start_text, tz_name="UTC")
        chance = _normalize_probability(item.get("value"))
        if start is None or chance is None:
            continue
        duration_hours = _iso_duration_hours(duration_text) if separator else 1
        for offset in range(duration_hours):
            timestamp = (start.astimezone(timezone.utc) + timedelta(hours=offset)).replace(microsecond=0)
            hourly[timestamp.isoformat().replace("+00:00", "Z")] = chance
    return hourly


def supplement_precipitation_probabilities(
    rows: list[dict[str, Any]],
    supplemental: list[dict[str, Any]] | dict[str, float],
) -> list[dict[str, Any]]:
    """Fill missing hourly probabilities from matching timestamps only."""
    if isinstance(supplemental, dict):
        probabilities = supplemental
    else:
        probabilities = {
            str(row.get("time") or ""): probability
            for row in supplemental
            if isinstance(row, dict)
            and (probability := _normalize_probability(row.get("precip_probability"))) is not None
        }
    for row in rows:
        if _normalize_probability(row.get("precip_probability")) is not None:
            continue
        probability = _normalize_probability(probabilities.get(str(row.get("time") or "")))
        if probability is not None:
            row["precip_probability"] = probability
    return rows


def build_forecast_payload(
    *,
    provider: str,
    latitude: float,
    longitude: float,
    tz_name: str,
    hourly: list[dict[str, Any]],
    location_source: str = "",
    retrieved_utc: str | None = None,
) -> dict[str, Any]:
    """Build the dashboard-oriented forecast product from hourly rows."""
    retrieved = _parse_datetime(retrieved_utc or _iso_utc(), tz_name="UTC") or _utc_now()
    now_local = _to_local(retrieved, tz_name)
    now_cutoff = now_local - timedelta(minutes=90)
    future_hours = [
        row for row in hourly
        if (_parse_datetime(row.get("local_time"), tz_name=tz_name) or now_local) >= now_cutoff
    ]
    future_hours = sorted(future_hours, key=lambda row: row.get("local_time") or row.get("time") or "")
    next_24 = future_hours[:24] if len(future_hours) >= 24 else future_hours

    today_key = now_local.date().isoformat()
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in future_hours:
        key = str(row.get("local_date") or "")
        if not key:
            continue
        grouped.setdefault(key, []).append(row)

    days: list[dict[str, Any]] = []
    for key in sorted(grouped.keys()):
        if key <= today_key:
            continue
        try:
            day_date = date.fromisoformat(key)
        except Exception:
            continue
        summary = _summarize_hours(grouped[key], label=_date_label(day_date))
        summary["date"] = key
        days.append(summary)
        if len(days) >= 6:
            break

    return {
        "ok": bool(next_24),
        "provider": provider,
        "stale": False,
        "retrieved_utc": retrieved.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "refresh_sec": FORECAST_REFRESH_SEC,
        "condition_format": 1,
        "location": {
            "latitude": latitude,
            "longitude": longitude,
            "timezone": tz_name,
            "source": location_source,
        },
        "today": _summarize_hours(grouped.get(today_key) or next_24, label="Today"),
        "today_hourly": grouped.get(today_key) or next_24,
        "current_24h": _summarize_hours(next_24, label="24 Hour Forecast") if next_24 else {},
        "days": days,
        "hourly": next_24,
        "forecast_hours": [{"time": row.get("time"), "temp_c": row.get("temp_c")} for row in future_hours],
    }


def _ensure_forecast_cache(conn: sqlite3.Connection) -> None:
    conn.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {FORECAST_CACHE_TABLE} (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            retrieved_utc TEXT NOT NULL,
            provider TEXT NOT NULL,
            latitude REAL NOT NULL,
            longitude REAL NOT NULL,
            timezone TEXT,
            forecast_json TEXT NOT NULL
        )
        """
    )
    conn.execute(f"CREATE INDEX IF NOT EXISTS idx_{FORECAST_CACHE_TABLE}_retrieved ON {FORECAST_CACHE_TABLE}(retrieved_utc)")


def save_weather_forecast_cache(db_path: str, payload: dict[str, Any]) -> None:
    """Persist a forecast payload in the bounded SQLite forecast cache."""
    location = payload.get("location") if isinstance(payload.get("location"), dict) else {}
    lat = _safe_float(location.get("latitude"))
    lon = _safe_float(location.get("longitude"))
    if lat is None or lon is None:
        return
    retrieved_utc = str(payload.get("retrieved_utc") or _iso_utc())
    provider = str(payload.get("provider") or "").strip() or "unknown"
    tz_name = str(location.get("timezone") or "").strip()
    with sqlite3.connect(db_path, timeout=30.0) as conn:
        _ensure_forecast_cache(conn)
        conn.execute(
            f"""
            INSERT INTO {FORECAST_CACHE_TABLE}
                (retrieved_utc, provider, latitude, longitude, timezone, forecast_json)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                retrieved_utc,
                provider,
                lat,
                lon,
                tz_name,
                json.dumps(payload, separators=(",", ":"), ensure_ascii=False),
            ),
        )
        conn.commit()


def load_weather_forecast_cache(
    db_path: str,
    *,
    latitude: float,
    longitude: float,
    provider: str | None = None,
) -> dict[str, Any] | None:
    """Load the newest cached forecast matching a location and provider."""
    provider_key = normalize_weather_forecast_provider(provider) if provider is not None else ""
    try:
        with sqlite3.connect(db_path, timeout=30.0) as conn:
            _ensure_forecast_cache(conn)
            provider_clause = "AND provider = ?" if provider_key else ""
            params: list[object] = [latitude, FORECAST_COORD_TOLERANCE_DEG, longitude, FORECAST_COORD_TOLERANCE_DEG]
            if provider_key:
                params.append(provider_key)
            row = conn.execute(
                f"""
                SELECT forecast_json
                FROM {FORECAST_CACHE_TABLE}
                WHERE ABS(latitude - ?) <= ? AND ABS(longitude - ?) <= ?
                {provider_clause}
                ORDER BY retrieved_utc DESC, id DESC
                LIMIT 1
                """,
                tuple(params),
            ).fetchone()
    except Exception as exc:
        if DEBUG:
            printDM(f"forecast cache load failed: {exc}", location=MODULE)
        return None
    if not row:
        return None
    try:
        payload = json.loads(row[0])
    except Exception:
        return None
    return normalize_forecast_display_payload(payload) if isinstance(payload, dict) else None


def _cache_age_sec(payload: dict[str, Any]) -> float | None:
    if payload.get("condition_format") != 1:
        return None
    retrieved = _parse_datetime(payload.get("retrieved_utc"), tz_name="UTC")
    if retrieved is None:
        return None
    return max(0.0, (_utc_now() - retrieved.astimezone(timezone.utc)).total_seconds())


async def _fetch_met_forecast(latitude: float, longitude: float, *, tz_name: str, timeout_sec: float) -> list[dict[str, Any]]:
    async def _fetch_primary() -> list[dict[str, Any]]:
        async with httpx.AsyncClient(
            timeout=timeout_sec,
            headers={"User-Agent": USER_AGENT},
            follow_redirects=True,
        ) as client:
            resp = await client.get(
                MET_LOCATION_FORECAST_URL,
                params={"lat": f"{latitude:.6f}", "lon": f"{longitude:.6f}"},
            )
            resp.raise_for_status()
            return normalize_met_forecast(resp.json(), tz_name=tz_name)

    return await _fetch_primary()


async def _fetch_open_meteo_forecast(latitude: float, longitude: float, *, tz_name: str, timeout_sec: float) -> list[dict[str, Any]]:
    hourly = (
        "temperature_2m,relative_humidity_2m,precipitation,"
        "precipitation_probability,cloud_cover,wind_speed_10m,weather_code,is_day"
    )
    async with httpx.AsyncClient(timeout=timeout_sec, headers={"User-Agent": USER_AGENT}, follow_redirects=True) as client:
        resp = await client.get(
            OPEN_METEO_FORECAST_URL,
            params={
                "latitude": f"{latitude:.6f}",
                "longitude": f"{longitude:.6f}",
                "hourly": hourly,
                "timezone": tz_name or "auto",
                "forecast_days": 7,
                "temperature_unit": "celsius",
                "wind_speed_unit": "ms",
            },
        )
        resp.raise_for_status()
        return normalize_open_meteo_forecast(resp.json(), tz_name=tz_name)


async def _fetch_nws_forecast(latitude: float, longitude: float, *, tz_name: str, timeout_sec: float) -> list[dict[str, Any]]:
    async with httpx.AsyncClient(timeout=timeout_sec, headers={"User-Agent": USER_AGENT}, follow_redirects=True) as client:
        points_resp = await client.get(NWS_POINTS_URL.format(latitude=latitude, longitude=longitude))
        points_resp.raise_for_status()
        points = points_resp.json()
        props = points.get("properties") if isinstance(points, dict) else None
        hourly_url = str((props or {}).get("forecastHourly") or "").strip() if isinstance(props, dict) else ""
        grid_url = str((props or {}).get("forecastGridData") or "").strip() if isinstance(props, dict) else ""
        if not hourly_url:
            raise RuntimeError("NWS hourly forecast URL unavailable")

        async def _fetch_optional(url: str) -> httpx.Response | None:
            if not url:
                return None
            try:
                return await client.get(url)
            except Exception as exc:
                if DEBUG:
                    printDM(f"NWS optional forecast request failed: {exc}", location=MODULE)
                return None

        narrative_url = str((props or {}).get("forecast") or "").strip()
        hourly_resp, grid_resp, narrative_resp = await asyncio.gather(
            client.get(hourly_url), _fetch_optional(grid_url), _fetch_optional(narrative_url)
        )
        hourly_resp.raise_for_status()
        rows = normalize_nws_forecast(hourly_resp.json(), tz_name=tz_name)
        if grid_resp is not None:
            try:
                grid_resp.raise_for_status()
                supplemental = nws_grid_precipitation_probabilities(grid_resp.json())
            except Exception as exc:
                if DEBUG:
                    printDM(f"NWS grid probability supplement failed: {exc}", location=MODULE)
            else:
                supplement_precipitation_probabilities(rows, supplemental)
        if narrative_resp is not None:
            try:
                narrative_resp.raise_for_status()
                attach_nws_narratives(rows, narrative_resp.json())
            except Exception as exc:
                if DEBUG:
                    printDM(f"NWS narrative supplement failed: {exc}", location=MODULE)
        return rows


def attach_nws_narratives(rows: list[dict[str, Any]], payload: dict[str, Any]) -> None:
    """Attach native NWS text only to hours within its forecast period."""
    properties = payload.get("properties") or {}
    for period in properties.get("periods") or []:
        start = _parse_datetime(period.get("startTime"))
        end = _parse_datetime(period.get("endTime"))
        text = str(period.get("detailedForecast") or "").strip()
        if not start or not end or not text:
            continue
        for row in rows:
            instant = _parse_datetime(row.get("time"))
            if instant and start <= instant < end:
                row["narrative"] = text
                row["narrative_period"] = str(period.get("name") or "Forecast period")


def _resolve_forecast_location(settings: Any, *, timeout_sec: float) -> dict[str, Any]:
    try:
        resolved = settings.resolve_astral_location(persist_if_auto=False, timeout_sec=timeout_sec) or {}
    except Exception as exc:
        return {"ok": False, "reason": f"location_resolve_failed:{exc}"}
    lat = _safe_float(resolved.get("lat"))
    lon = _safe_float(resolved.get("lon"))
    tz_name = str(resolved.get("tz") or "").strip()
    if lat is None or lon is None or not tz_name:
        return {"ok": False, "reason": "location_unavailable", "resolved": resolved}
    return {
        "ok": True,
        "latitude": lat,
        "longitude": lon,
        "timezone": tz_name,
        "source": str(resolved.get("source") or resolved.get("provider") or "").strip(),
    }


async def get_weather_forecast_payload(
    settings: Any,
    *,
    db_path: str = "sensorius_data.db",
    force_refresh: bool = False,
    min_days: int = 1,
    timeout_sec: float = 8.0,
) -> dict[str, Any]:
    """Return the dashboard forecast payload using live providers plus cache."""
    provider_key = normalize_weather_forecast_provider(settings.get_setting("WeatherForecast", "PROVIDER", FORECAST_PROVIDER_MET_NO))
    if provider_key == FORECAST_PROVIDER_NONE:
        return {
            "ok": False,
            "stale": False,
            "provider": FORECAST_PROVIDER_NONE,
            "reason": "provider_disabled",
            "current_24h": {},
            "days": [],
        }

    location = await asyncio.to_thread(_resolve_forecast_location, settings, timeout_sec=2.5)
    if not location.get("ok"):
        return {
            "ok": False,
            "stale": False,
            "provider": provider_key,
            "reason": location.get("reason") or "location_unavailable",
            "current_24h": {},
            "days": [],
        }

    lat = float(location["latitude"])
    lon = float(location["longitude"])
    tz_name = str(location["timezone"])
    cached = await asyncio.to_thread(
        load_weather_forecast_cache, db_path, latitude=lat, longitude=lon, provider=provider_key,
    )
    if cached:
        age = _cache_age_sec(cached)
        if age is not None:
            cached["cache_age_sec"] = round(age, 1)
        cached_days = cached.get("days") if isinstance(cached.get("days"), list) else []
        has_requested_day_count = len(cached_days) >= max(1, int(min_days or 1))
        if not force_refresh and age is not None and age <= FORECAST_REFRESH_SEC and has_requested_day_count:
            cached["stale"] = False
            cached["cache_hit"] = True
            return cached

    provider_errors: list[str] = []
    provider_fetchers = {
        FORECAST_PROVIDER_MET_NO: _fetch_met_forecast,
        FORECAST_PROVIDER_OPEN_METEO: _fetch_open_meteo_forecast,
        FORECAST_PROVIDER_US: _fetch_nws_forecast,
    }
    fetcher = provider_fetchers.get(provider_key)
    providers = ((provider_key, fetcher),) if fetcher is not None else ()
    for provider, fetcher in providers:
        try:
            hourly = await fetcher(lat, lon, tz_name=tz_name, timeout_sec=timeout_sec)
            payload = build_forecast_payload(
                provider=provider,
                latitude=lat,
                longitude=lon,
                tz_name=tz_name,
                hourly=hourly,
                location_source=str(location.get("source") or ""),
                retrieved_utc=_iso_utc(),
            )
            if payload.get("ok"):
                await asyncio.to_thread(save_weather_forecast_cache, db_path, payload)
                return payload
            provider_errors.append(f"{provider}:empty_forecast")
        except Exception as exc:
            provider_errors.append(f"{provider}:{exc}")
            if DEBUG:
                printDM(f"forecast provider failed: {provider}: {exc}", location=MODULE)

    if cached:
        cached["stale"] = True
        cached["cache_hit"] = True
        cached["reason"] = "provider_unavailable"
        cached["provider_errors"] = provider_errors
        age = _cache_age_sec(cached)
        if age is not None:
            cached["cache_age_sec"] = round(age, 1)
        return cached

    return {
        "ok": False,
        "stale": False,
        "reason": "provider_unavailable",
        "provider_errors": provider_errors,
        "location": {
            "latitude": lat,
            "longitude": lon,
            "timezone": tz_name,
            "source": str(location.get("source") or ""),
        },
        "current_24h": {},
        "days": [],
    }
