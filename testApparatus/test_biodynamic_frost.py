"""Verify local garden cues and the precedence of Caelus frost guidance.

Fixtures exercise canonical hourly values and real calendar summary routes
without an external forecast request.
"""

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, FastAPI
from httpx import ASGITransport, AsyncClient
import pytest

from sensorius.biodynamic_calendar import BiodynamicConfig, core
from sensorius.biodynamic_calendar.garden import garden_day, normalize_frost_date
from sensorius.biodynamic_calendar.hints import get_hint_lines_for_day
from sensorius.saiBiodynamicCalendarApp import register_biodynamic_calendar_routes
from sensorius.saiBiodynamicFrost import overnight_frost_message
from testApparatus.test_integrated_biodynamic_calendar import _Logger, _Settings


def _forecast(day, config, now):
    local = ZoneInfo(config.timezone_name)
    start = datetime.combine(day, time(18), local).astimezone(timezone.utc)
    end = datetime.combine(day + timedelta(days=1), time(6), local).astimezone(timezone.utc)
    return {
        "ok": True,
        "retrieved_utc": now.isoformat(),
        "location": {
            "latitude": config.latitude, "longitude": config.longitude, "timezone": config.timezone_name,
        },
        "forecast_hours": [
            {"time": (start + timedelta(hours=i)).isoformat(), "temp_c": 12}
            for i in range(int((end - start).total_seconds() / 3600) + 1)
        ],
    }


def test_overnight_forecast_covers_both_fall_back_hours_and_ignores_daytime_low():
    config = BiodynamicConfig(40, -105, "America/Denver")
    day = date(2026, 10, 31)
    now = datetime(2026, 10, 31, 21, tzinfo=timezone.utc)
    forecast = _forecast(day, config, now)
    hours = forecast["forecast_hours"]
    assert len(hours) == 14
    hours.append({"time": now.isoformat(), "temp_c": -8})
    assert "No freeze indicated" in str(overnight_frost_message(forecast, day, config, now=now))
    hours[8]["temp_c"] = None
    assert overnight_frost_message(forecast, day, config, now=now) is None
    hours[7]["temp_c"] = -2
    warning = overnight_frost_message(forecast, day, config, now=now)
    assert warning.values["time"].value == "01:00"
    assert "postpone tender outdoor transplants" in str(warning)
    hours[7]["temp_c"] = 1
    near_freezing = overnight_frost_message(forecast, day, config, now=now)
    assert "33.8 °F overnight" in str(near_freezing)
    assert "Ground frost is possible" in str(near_freezing)
    assert overnight_frost_message({**forecast, "stale": True}, day, config, now=now) is None
    assert overnight_frost_message(forecast, day, config, now=now + timedelta(minutes=6)) is None
    assert overnight_frost_message(forecast, day, BiodynamicConfig(41, -105, config.timezone_name), now=now) is None
    assert overnight_frost_message(forecast, day - timedelta(days=1), config, now=now) is None


def test_ponoma_seasons_and_daylight_keep_explicit_crop_guidance():
    day = date(2026, 12, 28)
    fruit = {"dominant_plant_part": "Fruit", "moon_direction": "descending"}
    north = garden_day(day, 53.5511, 449, first_frost="10-21", last_frost="04-21")
    south = garden_day(day + timedelta(days=1), -43.5321, 923)
    assert north.season == "Winter" and north.seasonal_frost
    assert south.season == "Summer" and not south.seasonal_frost
    assert "Suggestion: Check stored fruit or sort saved seed." in get_hint_lines_for_day(fruit, garden=north)
    assert any("fruiting crops are producing" in line for line in get_hint_lines_for_day(fruit, garden=south))
    assert any("suitable for fruit, seed, and grain harvest" in line for line in get_hint_lines_for_day(
        fruit, crop_stage="harvest", plant_state={"protected": True}, garden=north,
    ))
    assert garden_day(day, 33, 599, season_mode="neutral").short_day
    assert not garden_day(day, 33, 600).short_day
    assert garden_day(day, 33, None, season_mode="neutral").season is None
    assert normalize_frost_date(" 02-29 ") == "02-29"
    with pytest.raises(ValueError, match="MM-DD"):
        normalize_frost_date("02-30")


@pytest.mark.asyncio
async def test_summary_refreshes_caelus_without_persisting_weather(monkeypatch):
    class GardenSettings(_Settings):
        dates = {"FIRST_FROST": "01-01", "LAST_FROST": "12-31"}
        unit_system = "Imperial"

        def get_setting(self, section, key, default=None, **kwargs):
            if section == "WeatherForecast":
                return self.dates.get(key, default)
            if (section, key) == ("Display", "unit_system"):
                return self.unit_system
            return super().get_setting(section, key, default, **kwargs)

    class CalendarLogger(_Logger):
        archived = ""

        def save_biodynamic_daily_summary(self, _day, summary):
            self.archived = summary

    app = FastAPI()
    router = APIRouter()
    logger = CalendarLogger()
    settings = GardenSettings()
    service = register_biodynamic_calendar_routes(router, app=app, settings=settings, data_logger=logger)
    app.include_router(router)
    config, _ = service.location()
    now = datetime.now(timezone.utc)
    day = now.astimezone(ZoneInfo(config.timezone_name)).date() + timedelta(days=1)
    row = {"date": day.isoformat(), "dominant_plant_part": "Fruit", "in_month": True, "daylight_minutes": 599}
    payload = {"ok": True, "calendar": [row]}
    monkeypatch.setattr(core, "get_biodynamic_payload", lambda *_args, **_kwargs: payload)
    monkeypatch.setattr(core, "get_astro_payload", lambda **_kwargs: {"ok": False})

    async def report_month(_anchor, _config):
        return payload

    monkeypatch.setattr(service, "month", report_month)

    class Caelus:
        data = _forecast(day, config, now)

        async def canonical_forecast(self):
            if self.data is None:
                raise OSError("provider unavailable")
            return self.data

    caelus = Caelus()
    app.state.weather_forecast_app_service = caelus
    url = f"/api/biodynamic-calendar-app/daily-summary?day={day}"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = (await client.get(url)).json()
        assert "Caelus overnight low 53.6 °F" in response["summary"]
        assert "No freeze indicated" in response["summary"]
        assert "typical frost season" in logger.archived
        assert "Caelus" not in logger.archived

        caelus.data["forecast_hours"] = [dict(caelus.data["forecast_hours"][-2], temp_c=-2)]
        response = (await client.get(url)).json()
        assert "Caelus forecasts an overnight air freeze (28.4 °F" in response["summary"]
        warning = response["summary_sections"][0][1]
        assert warning["values"]["time"]["kind"] == "clock"
        assert warning["values"]["low"]["value"] == 28.4
        assert warning["values"]["unit"] == "°F"
        report_url = f"/api/biodynamic-calendar-app/report-hints?month={day:%Y-%m}"
        report = (await client.get(report_url)).json()
        assert report["hints"][day.isoformat()][1] == warning

        settings.unit_system = "Metric"
        response = (await client.get(url)).json()
        assert "Caelus forecasts an overnight air freeze (-2 °C" in response["summary"]
        report = (await client.get(report_url)).json()
        assert report["hints"][day.isoformat()][1] == response["summary_sections"][0][1]
        assert len(logger.cache) == 1

        caelus.data = None
        assert "typical frost season" in (await client.get(url)).json()["summary"]
        settings.dates = {"FIRST_FROST": ""}
        assert "Overnight frost risk unknown" in (await client.get(url)).json()["summary"]
        assert len(logger.cache) == 2
