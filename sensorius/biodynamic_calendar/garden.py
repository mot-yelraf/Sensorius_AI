"""Recurring frost dates and selected-day gardening context.

The rules use the garden’s local date and optional seasonal preferences.
"""

from dataclasses import dataclass
from datetime import date, datetime, timezone
import re


FROST_DATE_ERROR = "Enter frost dates as valid month and day values (MM-DD)."
SEASON_MODE_ERROR = "Choose a valid garden season mode."
SHORT_DAY_LATITUDE = 33
SHORT_DAY_MINUTES = 600


def meteorological_season(month: int, latitude: float) -> str:
    """Return the meteorological season in the local hemisphere."""
    seasons = ("Winter", "Spring", "Summer", "Autumn")
    north_index = (month % 12) // 3
    return seasons[(north_index + (2 if latitude < 0 else 0)) % 4]


def normalize_frost_date(value: object) -> str:
    """Normalize an optional, annually recurring MM-DD date."""
    text = str(value if value is not None else "").strip()
    if not text:
        return ""
    if not re.fullmatch(r"[0-9]{2}-[0-9]{2}", text):
        raise ValueError(FROST_DATE_ERROR)
    try:
        date.fromisoformat(f"2000-{text}")
    except ValueError as exc:
        raise ValueError(FROST_DATE_ERROR) from exc
    return text


@dataclass(frozen=True)
class GardenDay:
    """Describe seasonal context for one local calendar date."""

    season: str | None
    daylight_minutes: int | None
    short_day: bool
    seasonal_frost: bool


def garden_day(
    day: date,
    latitude: float,
    daylight_minutes: int | None,
    *,
    first_frost: str = "",
    last_frost: str = "",
    season_mode: str = "auto",
) -> GardenDay:
    """Resolve the garden cues using the selected date and daylight."""
    season = None
    if season_mode == "auto" and abs(latitude) > 23.44:
        season = meteorological_season(day.month, latitude)
    short_day = abs(latitude) >= SHORT_DAY_LATITUDE and (
        daylight_minutes is not None and daylight_minutes < SHORT_DAY_MINUTES
    )
    seasonal_frost = False
    if first_frost and last_frost:
        month_day = f"{day.month:02}-{day.day:02}"
        if first_frost <= last_frost:
            seasonal_frost = first_frost <= month_day <= last_frost
        else:
            seasonal_frost = month_day >= first_frost or month_day <= last_frost
    return GardenDay(season, daylight_minutes, short_day, seasonal_frost)


def normalize_season_mode(value: object) -> str:
    """Validate the automatic or neutral garden season setting."""
    if value not in ("auto", "neutral"):
        raise ValueError(SEASON_MODE_ERROR)
    return str(value)


GARDEN_PREFERENCES = (
    ("first_frost", "FIRST_FROST", normalize_frost_date, "", FROST_DATE_ERROR),
    ("last_frost", "LAST_FROST", normalize_frost_date, "", FROST_DATE_ERROR),
    ("season_mode", "GARDEN_SEASON_MODE", normalize_season_mode, "auto", SEASON_MODE_ERROR),
)


def garden_preferences(get_setting) -> dict[str, str]:
    """Read preferences with defaults for older or invalid settings files."""
    preferences = {}
    for name, key, normalize, default, _error_message in GARDEN_PREFERENCES:
        try:
            preferences[name] = normalize(get_setting("WeatherForecast", key, default))
        except ValueError:
            preferences[name] = default
    return preferences


def elapsed_daylight_minutes(sunrise: datetime, sunset: datetime) -> int:
    """Measure elapsed daylight across any change in UTC offset."""
    return round((sunset.astimezone(timezone.utc) - sunrise.astimezone(timezone.utc)).total_seconds() / 60)
