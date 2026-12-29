"""Adapt Caelus hourly air temperatures to Ponoma's overnight guidance.

Forecast messages are created at response time so the persisted garden
guidance can be reused as provider data and freshness change.
"""

from datetime import date, datetime, time, timedelta, timezone
import math
from zoneinfo import ZoneInfo

from .biodynamic_calendar.core import BiodynamicConfig
from .biodynamic_calendar.summary_messages import SummaryMessage as Message, SummaryValue as Value
from .saiDisplayUnits import DEFAULT_DISPLAY_UNIT_SYSTEM, display_conversion
from .saiWeatherForecast import FORECAST_COORD_TOLERANCE_DEG, FORECAST_REFRESH_SEC


FORECAST_NIGHTS = 7
HOUR = timedelta(hours=1)


def _timestamp(value: object) -> datetime:
    stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        raise ValueError("Forecast timestamps require a UTC offset.")
    return stamp.astimezone(timezone.utc)


def overnight_frost_message(
    forecast: dict, day: date, config: BiodynamicConfig, *, now: datetime,
    unit_system: object = DEFAULT_DISPLAY_UNIT_SYSTEM,
) -> Message | None:
    """Use fresh matching hourly data for the evening through next morning."""
    tz = ZoneInfo(config.timezone_name)
    days_ahead = (day - now.astimezone(tz).date()).days
    if not forecast.get("ok") or forecast.get("stale") or not 0 <= days_ahead < FORECAST_NIGHTS:
        return None

    location = forecast.get("location") or {}
    try:
        age = (now - _timestamp(forecast["retrieved_utc"])).total_seconds()
        matches = (
            location["timezone"] == config.timezone_name
            and abs(float(location["latitude"]) - config.latitude) <= FORECAST_COORD_TOLERANCE_DEG
            and abs(float(location["longitude"]) - config.longitude) <= FORECAST_COORD_TOLERANCE_DEG
        )
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    if not matches or not 0 <= age <= FORECAST_REFRESH_SEC:
        return None

    start = datetime.combine(day, time(18), tz).astimezone(timezone.utc)
    end = datetime.combine(day + timedelta(days=1), time(6), tz).astimezone(timezone.utc)
    hours: dict[datetime, float] = {}
    for row in forecast.get("forecast_hours") or forecast.get("hourly") or []:
        try:
            stamp = _timestamp(row["time"])
            temperature = float(row["temp_c"])
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if start <= stamp <= end and math.isfinite(temperature):
            hours[stamp] = min(hours.get(stamp, temperature), temperature)
    if not hours:
        return None

    stamps = sorted(hours)
    low_at = min(stamps, key=hours.__getitem__)
    low = hours[low_at]
    conversion = display_conversion("Temperature", "°C", unit_system)
    display_low = round(low * float(conversion["factor"]) + float(conversion["offset"]), 3)
    values = {
        "low": Value("number", display_low, f"{display_low:g}"),
        "unit": conversion["unit"],
        "time": Value("clock", low_at.astimezone(tz).strftime("%H:%M")),
    }
    if low <= 0:
        return Message(
            "Caution: Caelus forecasts an overnight air freeze ({low} {unit} at {time}). "
            "Protect frost-sensitive plants and postpone tender outdoor transplants.",
            **values,
        )
    if low <= 2:
        return Message(
            "Caution: Caelus forecasts {low} {unit} overnight at {time}. "
            "Ground frost is possible. Check local conditions and protect tender plants.",
            **values,
        )

    complete = (
        stamps[0] - start < HOUR
        and end - stamps[-1] < HOUR
        and all(later - earlier <= HOUR for earlier, later in zip(stamps, stamps[1:]))
    )
    if complete:
        return Message(
            "Observation: Caelus overnight low {low} {unit} at {time}. No freeze indicated in the overnight forecast.",
            **values,
        )
    return None
