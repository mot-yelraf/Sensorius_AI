"""Serve an isolated Sensorius dashboard fixture for local Playwright checks.

The host exercises the real dashboard renderer and static assets without
starting hardware, MQTT, service, or persistent production runtime tasks.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from types import SimpleNamespace
from zoneinfo import ZoneInfo


REPO_ROOT = Path(__file__).resolve().parents[1]
_RUNTIME_DIR = tempfile.TemporaryDirectory(prefix="sensorius-playwright-")
os.environ.setdefault("SENSORIUS_PROJECT_ROOT", str(REPO_ROOT))
os.environ.setdefault("SENSORIUS_RUNTIME_ROOT", _RUNTIME_DIR.name)

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect  # noqa: E402
from fastapi.responses import HTMLResponse, PlainTextResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from fastapi.templating import Jinja2Templates  # noqa: E402

from sensorius import __version__  # noqa: E402
from sensorius.saiHtml import get_gauge_config, render_dashboard  # noqa: E402
from sensorius.saiDisplayUnits import apply_display_units_to_gauge_config  # noqa: E402
from sensorius.saiLocalization import LANGUAGE_OPTIONS, resolve_display_locale  # noqa: E402


app = FastAPI()
app.mount("/ui_static", StaticFiles(directory=str(REPO_ROOT / "ui_static")), name="ui_static")
templates = Jinja2Templates(directory=str(REPO_ROOT / "ui_templates"))


@app.get("/healthz", response_class=PlainTextResponse)
def healthz() -> str:
    """Report readiness to the Playwright web-server controller."""
    return "ok"


@app.get("/documentation-capture")
def documentation_capture() -> dict:
    """Identify this isolated capture host without reading machine settings."""
    return {"capture_id": os.environ.get("SENSORIUS_DOCS_CAPTURE_ID", "")}


@app.get("/documentation-capture/astronomy")
@lru_cache(maxsize=2)
def documentation_astronomy(view: str = "dashboard") -> dict:
    """Calculate example astronomy and calendar data from the bundled ephemeris."""
    from sensorius.biodynamic_calendar import BiodynamicConfig, get_astro_payload, get_biodynamic_payload

    config = BiodynamicConfig(latitude=39.7, longitude=-104.9, timezone_name="America/Denver")
    if view == "caelus":
        return get_astro_payload(config=config, target_date=date(2026, 9, 9))

    example_date = date(2026, 10, 14)
    astro = get_astro_payload(config=config, target_date=example_date, include_graphs=False)
    calendar = get_biodynamic_payload(example_date, config=config)
    example_day = example_date.isoformat()
    for day in calendar["calendar"]:
        day["is_today"] = day["date"] == example_day
        if day["is_today"]:
            segment = next(item for item in day["segments"] if item["start"] <= "06:00" < item["end"])
            calendar["current"] = {**segment, "window_start_hm": segment["start"], "window_end_hm": segment["end"]}
    calendar["astro"] = astro
    calendar["location"] = {"ok": True, "latitude": config.latitude, "longitude": config.longitude}
    return {"astro": astro, "biodynamic": calendar}


@app.get("/switch/history")
def switch_history() -> dict:
    """Provide empty switch history without reading a production database."""
    return {"events": []}


@app.websocket("/ws/switch-updates")
async def switch_updates(websocket: WebSocket) -> None:
    """Keep the dashboard's normal switch-status socket open during the check."""
    await websocket.accept()
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        return


@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request, battery: str = "", station: str = "", documentation: bool = False, switches: bool = False, switches_first: bool = False, soil: bool = False, legacy: bool = False, unit_system: str = "Imperial", tile_style: str = "Theme", switch_tile_style: str = "Theme", gauge_size: str = "Small") -> HTMLResponse:
    """Render a deterministic dashboard with enough metrics to test interaction."""
    locale = resolve_display_locale("system", request.headers.get("accept-language", ""))
    sensor_id = station or ("ecowitt-pr-check" if battery else "aht-pr-check")
    metrics = {
        "Temperature": 72.4,
        "Temperature_F": 72.4,
        "Rel-Humidity": 48.0,
        "Ambient VPD": 1.2,
        "Dew Point": 51.0,
        "CO2": 612.0,
        "Gas": 104.0,
        "Baro-Pressure": 1013.2,
    }
    if documentation:
        sensor_id = "avpd-demo02"
        metrics.update({"Temperature": 22.4, "Temperature_F": 72.3})
    if soil:
        sensor_id = "soil-pr-check"
        metrics = {"Soil Temperature": 14.8, "Soil Moisture": 49.0}
    selected_metrics = ["Soil Temp_C", "Soil Moisture"] if soil else list(metrics)
    if station == "soil-ecowitt-fixture":
        metrics = {"Soil Moisture": 49.0, "Battery Voltage": 1.60}
        selected_metrics = list(metrics)
    if legacy:
        sensor_id = "legacy-pr-check"
        metrics = {name: 20.0 for name in ("Temperature", "Dew Point", "Plant Temperature", "Plant Dew Point", "Soil Temperature")}
        metrics.update({"Soil Moisture Deficit": 12, "Soil Stress Index": 30, "Baro-Pressure": 1013.2})
        selected_metrics = ["Temperature_F", "Dew Point_F", "Plant Temperature_F", "Plant Dew Point_F", "Soil-Temp_F", "SMD", "SSI", "Bar-Pressure"]
    available = ["co2-demo01", sensor_id] if documentation else [sensor_id]
    values = {sid: dict(metrics) for sid in available}
    stats = {sid: {"Temperature": {
        "min": 17.5, "avg": 21.2, "max": 25.0,
        "min_ts": "2026-10-14T10:00:00Z", "max_ts": "2026-10-13T21:00:00Z",
    }} for sid in available} if documentation else {}
    controllers = {
        "switch-pr-check": SimpleNamespace(
            is_present=True, switch_id="switch-pr-check", location="Test room",
            switches=["Fan"], last_state={"Fan": False},
            channel_id_for_label={"Fan": "S1-pr-check"},
        ),
    } if switches else {}
    if documentation:
        controllers = {
            sid: SimpleNamespace(
                is_present=True, switch_id=sid, location=location,
                switches=["Fan"], last_state={"Fan": False},
                channel_id_for_label={"Fan": channel},
            )
            for sid, location, channel in [
                ("switch-demo01", "Garden Beds", "s1-demo01"),
                ("switch-demo02", "Greenhouse", "s1-demo02"),
            ]
        }
    html = "".join(
        render_dashboard(
            request.query_params.get("sensor_id", "All"),
            None,
            available,
            values,
            stats,
            SimpleNamespace(expected_gauge_map={}),
            switch_controllers=controllers,
            sensor_locations={"co2-demo01": "Garden Beds", "avpd-demo02": "Greenhouse"} if documentation else None,
            dashboard_row_order=["__switches__", sensor_id] if switches_first else None,
            battery_statuses={sensor_id: battery} if battery or station else {},
            gauge_config=apply_display_units_to_gauge_config(get_gauge_config(), unit_system) if soil or legacy else get_gauge_config(),
            expected_gauge_map={sid: selected_metrics for sid in available},
            expected_display_style_map={sensor_id: {}},
            metric_tile_style_map={sensor_id: tile_style},
            switch_tile_style_map={"test room": switch_tile_style, "unknown": switch_tile_style, "__unknown__": switch_tile_style},
            display_style="Gauge",
            gauge_size=gauge_size,
            display_locale=locale,
            display_timezone="America/Denver" if documentation else "UTC",
            dashboard_background_theme="fruit" if documentation else "leaf",
            astro_payload={"ok": False, "reason": "documentation_fixture"} if documentation else None,
            biodynamic_payload={"ok": False, "reason": "documentation_fixture"} if documentation else None,
        )
    )
    return HTMLResponse(html, headers=locale.headers())


@app.get("/calendar", response_class=HTMLResponse)
def biodynamic_calendar(request: Request, documentation: bool = False):
    """Render the real integrated calendar shell for browser interaction tests."""
    locale = resolve_display_locale("system", request.headers.get("accept-language", ""))
    return templates.TemplateResponse(
        request,
        "biodynamic_calendar/index.html",
        {
            "config": None,
            "display_locale": locale,
            "plantings": [],
            "app_version": __version__ if documentation else "playwright",
            "sensorius_launch": True,
            "biodynamic_calendar_theme": "autumn" if documentation else "garden_tools",
            "biodynamic_calendar_resolved_theme": "autumn" if documentation else "garden_tools",
            "biodynamic_calendar_automatic_theme": "autumn",
            "biodynamic_calendar_theme_style": "",
            "runtime_instance_id": "playwright",
        },
        headers=locale.headers(),
    )


@app.get("/edit-system", response_class=HTMLResponse)
def system_settings(request: Request, documentation: bool = False) -> HTMLResponse:
    """Render the actual settings dialog without production settings or hardware."""
    from sensorius import __version__
    from sensorius.saiThemeManager import ThemeManager

    locale = resolve_display_locale("system", request.headers.get("accept-language", ""))
    example = {
        "hostname": "hub.example.com", "httpport": 8000,
        "astral_lat": 39.7, "astral_lon": -104.9,
        "dashboard_background_theme": "fruit", "weather_forecast_theme": "desert",
        "biodynamic_calendar_theme": "spring", "theme_palettes": ThemeManager.palettes(),
        "broker": "mqtt.example.com", "mqttport": 1883, "tz": "UTC",
        "astral_location_name": "Example Garden", "email_smtp_host": "smtp.example.com",
        "email_username": "operator@example.com", "email_from": "sensorius@example.com",
        "email_to": "gardener@example.com", "email_enabled": True,
        "email_security": "ssl", "email_password_configured": True,
    } if documentation else {}
    return HTMLResponse(templates.get_template("modals/system_settings.html").render(
        app_name_long="Sensorius Automatio Instrumentorum" if documentation else "Sensorius AI",
        app_version=__version__ if documentation else "playwright", custom_themes={},
        display_style="Gauge", metric_set="Pick 6", gauge_size="Small",
        display_locale=locale, tr=locale.translate, language_mode="system", language_options=LANGUAGE_OPTIONS,
        unit_system="Imperial", astral_altitude=1000, astral_altitude_unit="ft",
        announcement_dialect_labels={
            "en-GB": "English — United Kingdom", "en-029": "English — Caribbean", "id-ID": "Bahasa Indonesia",
        },
        announcement_voice_info={
            "display": {"female": "Samantha (English (US)) · macOS", "male": "Reed (English (US)) · macOS"},
            "en-GB": {"female": "Serena · macOS", "male": "Daniel · macOS"},
            "en-029": {"female": "female2 · eSpeak NG (en-029+f2)", "male": "male2 · eSpeak NG (en-029+m2)"},
            "id-ID": {"female": "Damayanti · macOS"},
        },
        **example,
    ), headers=locale.headers())


@app.get("/edit-sensor", response_class=HTMLResponse)
def sensor_settings(sensor_id: str = "aht-pr-check", documentation: bool = False, defer_details: bool = False) -> HTMLResponse:
    """Render a sensor's real settings and calibration panes for mobile checks."""
    from sensorius.saiInputUnits import calibration_presentation
    from sensorius.saiSoilDerived import soil_form_channels

    is_soil = sensor_id in ("soil-pr-check", "soil-no-capability-pr-check")
    advertises_soil_calibration = sensor_id == "soil-pr-check"
    is_acurite = sensor_id.startswith("acurite-")
    if is_soil:
        offsets = [
            {"key": key, "label": label, "unit": unit, "value": 0.0}
            for key, label, unit in (
                ("soil_moisture_offset", "Soil Moisture", "%"),
                ("soil_temp_offset", "Soil Temperature", "°C"),
                ("soil_ph_offset", "Soil pH", "pH"),
                ("soil_ec_offset", "Soil EC", ""),
            )
        ]
    else:
        offsets = [
            {"key": "Calibration.Device.TEMP_OFFSET", "label": "Temperature", "unit": "°C", "value": 1.0},
            {"key": "Calibration.Device.RH_OFFSET", "label": "Rel-Humidity", "unit": "%", "value": 0.0},
        ]
        if is_acurite:
            offsets.append(
                {"key": "Calibration.Device.ALTITUDE_METERS", "label": "System Altitude", "unit": "m", "value": 1624.0,
                 "readonly": True, "force_send": True, "title": "Altitude is edited in General Settings."},
            )
    presentation = calibration_presentation(offsets, 0.0, "Imperial")
    example = {
        "nodus_board_type": "xesp32s3", "nodus_sensor_hardware": "BME280",
        "offline_events_24h": 1, "last_offline_epoch": 1791977400,
        "last_offline_event_label": "2026-10-14 11:30:00 UTC",
        "last_packet_epoch": 1791979195, "data_packets_received": 1200,
    } if documentation else {}
    soil_channels = {
        channel: {"metric_prefix": f"{channel} ", "groups": {
            "SoilDeficit": {"SPD_WET_THRESHOLD_PCT": wet, "SPD_DRY_THRESHOLD_PCT": 18},
        }}
        for channel, wet in (("CH1", 38), ("CH2", 44))
    } if advertises_soil_calibration else {}
    if advertises_soil_calibration:
        soil_channels["CH1"]["groups"]["SoilStress"] = {
            "SSI_TEMP_LOW_CRIT_C": 15, "SSI_TEMP_LOW_OK_C": 18, "SSI_TEMP_HIGH_OK_C": 24,
            "SSI_TEMP_HIGH_CRIT_C": 30, "SSI_MOISTURE_WEIGHT_PCT": 70, "SSI_TEMP_WEIGHT_PCT": 30,
        }
        soil_channels["CH1"]["groups"]["NPK"] = {
            "N_TARGET": 20, "P_TARGET": 30, "K_TARGET": 70, "SFI_MIN_WEIGHT_PCT": 50,
        }
    metrics = ["Temperature", "Rel-Humidity", "Ambient VPD", "Baro-Pressure", "Dew Point", "Dew Point Deficit", "DewVPD Risk"]
    metric_cards = [
        {"metric": name, "label": name, "style": "Graph24hr" if index < 3 else "Gauge"}
        for index, name in enumerate(metrics)
    ]
    return HTMLResponse(templates.get_template("modals/sensor_settings.html").render(
        device_kind="soil" if is_soil else ("acurite_usb" if is_acurite else "aht"),
        device_offsets=offsets, is_soil=is_soil, remote_soil=is_soil, **presentation,
        soil_derived_channels=soil_form_channels(
            soil_channels, {"CH1 Soil Moisture": 26.5, "CH2 Soil Moisture": 32}, "°F",
        ),
        supports_device_calibration=True, supports_system_calibration=not is_acurite,
        candidate_sensors=[] if defer_details else ["aht-pr-check", "reference"],
        sensor_id=sensor_id, is_ecowitt=sensor_id.startswith("ecowitt-"),
        is_usb_console=is_acurite, tracks_reporting_uptime=is_acurite or sensor_id.startswith("ecowitt-"),
        battery_status="OK", network_info={"ip_address": "192.0.2.20", "broker": "mqtt.example.com", "broker_status": "Connected"}
        if documentation else {"ip_address": "192.0.2.10"}, metric_cards=metric_cards,
        settings={}, location="Greenhouse", display_style_options=("Gauge", "Graph6hr", "Graph24hr"),
        metric_tile_style_options=("Theme", "Chrome", "Brass", "Mahogany & Brass"),
        current_metric_tile_style="Theme",
        details_deferred=defer_details,
        **example,
    ))


@app.get("/sensor-settings/calibration-candidates")
def calibration_candidates() -> dict:
    """Supply deferred calibration choices without production history queries."""
    return {"ok": True, "sensor_ids": ["aht-pr-check", "reference"]}


@app.get("/edit-switch", response_class=HTMLResponse)
def switch_settings(documentation: bool = False, switch_id: str = "") -> HTMLResponse:
    """Render a remote switch dialog without contacting a device."""
    example = {
        "nodus_board_type": "xesp32s3",
        "network_info": {"ip_address": "192.0.2.30", "broker": "mqtt.example.com", "broker_status": "Connected"},
        "offline_events_24h": 0, "switch_last_packet_epoch": 1791979195,
        "switch_channel_state_stats": [
            {"channel_id": "s1-demo", "row_label": "S1 current state, age:", "state": "Off", "state_epoch": 1791977400},
            {"channel_id": "s2-demo", "row_label": "S2 current state, age:", "state": "On", "state_epoch": 1791978600},
        ],
    } if documentation else {}
    ecowitt = switch_id.startswith("ecowitt-")
    channel_index = 1 if ecowitt else 0
    return HTMLResponse(templates.get_template("modals/switch_settings.html").render(
        switch_id=switch_id if ecowitt else ("switch-demo" if documentation else "switch-pr-check"),
        settings={"Switch": {"SWITCH_LOCATION": "Greenhouse", "TYPE": "ecowitt" if ecowitt else "nodus"}},
        channels=[{"index": channel_index, "label": "Plug" if ecowitt else "Pump"}], channel_indices=[channel_index],
        switch_tile_style_options=("Theme", "Chrome", "Brass", "Mahogany & Brass"),
        current_switch_tile_style="Theme",
        **example,
    ))


@app.get("/api/weather-alerts")
def weather_alerts():
    """Keep browser checks independent of live NWS weather and locations."""
    return {"enabled": False, "active": False, "events": [], "message": ""}


@app.get("/weather-forecast", response_class=HTMLResponse)
def weather_forecast(request: Request, units: str = "Metric", native: bool = False, battery: str = "", station: str = "ecowitt-pr-check", thermal: bool = False, metrics: bool = False, tile_style: str = "Theme", gauge_size: str = "Small", documentation: bool = False):
    """Render the real Caelus page with a complete, deterministic six-day outlook."""
    from sensorius.saiWeatherForecastApp import build_weather_display_forecast

    locale = resolve_display_locale("system", request.headers.get("accept-language", ""))
    start = datetime(2026, 9, 9, 15, tzinfo=timezone.utc)
    station_timezone = ZoneInfo("America/Denver") if documentation else timezone.utc
    forecast = build_weather_display_forecast({
        "ok": True, "provider": "us" if native else "open_meteo",
        "current_24h": {"overall": "Cloudy early, clearing late", "precip_probability": 55, "rh_range": "35-85%", "wind": "Mostly light\n1-8 m/s / 2-18 mph"},
        "hourly": [{
            "time": (start + timedelta(hours=hour)).isoformat(),
            "local_time": (start + timedelta(hours=hour)).astimezone(station_timezone).isoformat(),
            "temp_c": 30 - hour / 2, "precip_probability": 55,
            "narrative": "Sunny, with a high near 80. West wind 5 to 10 mph. " * 12 if native else "",
            "narrative_period": "This Afternoon",
            "symbol": "partlycloudy_day" if hour < 5 else "rain", "rh": 55, "wind_mps": 4,
        } for hour in range(24)],
        "days": [{
            "date": (start + timedelta(days=day)).date().isoformat(),
            "label": (start + timedelta(days=day)).strftime("%a %b %d"),
            "forecast": "Partly cloudy", "temp_range": "17.8-30.0°C / 64-86°F",
            "rh_range": "35-85%", "wind": "Mostly light\n1-8 m/s / 2-18 mph",
            "precip_probability": 59,
        } for day in range(1, 7)],
    }, units, display_locale=locale, forecast_at=start + timedelta(minutes=20))
    latest = {"is_ecowitt": station.startswith("ecowitt-"), "is_acurite": station.startswith("acurite-"), "is_weewx": station in {"weewx-station", "custom-weather-station"}, "battery_status": battery if battery in {"OK", "LOW"} else "UNKNOWN", "sensor_id": station, "location": "Weather Station", "ok": True} if battery else {}
    if thermal or metrics:
        from sensorius.saiWeatherForecastApp import WeatherForecastAppService

        values = {"Temperature_F": 20, "Rel-Humidity": 70, "Wind Speed": 15}
        if metrics:
            values = {"Temperature": 20, "Rel-Humidity": 60, "Rain": .2, "Rain Last 24h": .6,
                      "Wind Direction": 250, "Gateway Baro-Pressure": 1012,
                      "Wind Speed": 6, "Dew Point": 10, "UV Index": 3, "Solar Radiation": 500, "Rain Rate": None}
        configured_metrics = [*list(values)[:5], "Rain Rate"] if metrics else list(values)[:6]
        fixture_settings = {
            ("WeatherForecast", "CURRENT_SENSOR_ID"): station,
            ("WeeWX", "SENSOR_ID"): "custom-weather-station",
            ("Display", "unit_system"): units,
            ("Display", "gauge_size"): gauge_size,
            ("WeatherForecast", "METRIC_TILE_STYLE"): tile_style,
        }
        latest = WeatherForecastAppService(
            settings=SimpleNamespace(get_setting=lambda section, key, default=None: fixture_settings.get((section, key), default)),
            data_logger=SimpleNamespace(get_latest_values=lambda sid: values, get_latest_timestamp=lambda sid: start.isoformat()),
            sensor_settings_manager=SimpleNamespace(get_display_metrics=lambda sid: configured_metrics, get_setting=lambda *args: ""),
            statter=SimpleNamespace(get_24hr_stats=lambda sid: {
                name: {"min": value - 1, "avg": value, "max": value + 1,
                       "min_ts": start.isoformat(), "max_ts": (start + timedelta(hours=1)).isoformat(),
                       "trend": {"rate_per_hour": .5, "samples": 12}}
                for name, value in values.items() if value is not None
            }),
        ).current_readings()
    location = {"name": "Greenhouse", "latitude": 39.7, "longitude": -104.9, "timezone": "America/Denver"}
    moon = {"updated_at": start.isoformat(), "daylight_minutes": 587}
    windy_iframe_url = ""
    if documentation:
        from sensorius.saiWeatherForecastApp import _windy_url
        from sensorius.saiWeatherAstronomy import astronomy_context

        moon = astronomy_context(SimpleNamespace(location_name=location["name"], **location), at=start)
        windy_iframe_url = _windy_url(location["latitude"], location["longitude"], units)
        if battery in {"OK", "LOW"}:
            latest["battery_status"] = battery
    return templates.TemplateResponse(request, "weather_forecast/index.html", {
        "settings": {"theme": "pollinator", "theme_class": "pollinator"},
        "location": location,
        "latest": latest, "moon": moon,
        "forecast": forecast, "display_locale": locale, "app_version": "playwright",
        "windy_iframe_url": windy_iframe_url,
    }, headers=locale.headers())


@app.get("/ac1100-fixture", response_class=HTMLResponse)
def ac1100_dashboard(plug_id: int = 2257, switch_name: str = "Plug") -> HTMLResponse:
    """Render the actual switch card with an isolated AC1100 definition."""
    from sensorius.saiSwitchSettingsManager import SwitchSettingsManager

    sid = f"ecowitt-{plug_id}"
    channel_id = f"{sid}-1"
    SwitchSettingsManager().save(sid, {"Switch": {
        "TYPE": "ecowitt", "DEVICE": "AC1100", "SWITCH_DEVICE_ID": sid,
        "SWITCH_LOCATION": "Greenhouse", "SWITCH_1_LABEL": switch_name,
        "SWITCH_1_CHANNEL_ID": channel_id,
    }})
    controller = SimpleNamespace(
        switch_id=sid, location="Greenhouse", is_present=True, is_ecowitt=True,
        available=True, confirmed=True, switches=[switch_name], last_state={switch_name: False},
        last_set_time={}, override_script={}, channel_id_for_label={switch_name: channel_id},
    )
    return HTMLResponse("".join(render_dashboard(
        "All", None, [], {}, {}, SimpleNamespace(expected_gauge_map={}),
        switch_controllers={sid: controller}, gauge_config=get_gauge_config(),
        expected_gauge_map={}, expected_display_style_map={},
    )))


@app.get("/rain-gauges", response_class=HTMLResponse)
def rain_gauges(unit_system: str = "Metric", value: float = .25) -> HTMLResponse:
    """Render rain accumulation gauges with deterministic readings for UI checks."""
    from sensorius.saiDisplayUnits import apply_display_units_to_gauge_config
    from sensorius.saiRainClimate import RAIN_PERIODS

    sensor_id = "rain-pr-check"
    metrics = {metric: value for metric in RAIN_PERIODS}
    stats = {sensor_id: {metric: {"min": value, "avg": value, "max": value} for metric in metrics}}
    html = "".join(render_dashboard(
        "All", None, [sensor_id], {sensor_id: metrics}, stats,
        SimpleNamespace(expected_gauge_map={}),
        gauge_config=apply_display_units_to_gauge_config(get_gauge_config(), unit_system),
        expected_gauge_map={sensor_id: list(metrics)},
        expected_display_style_map={sensor_id: {}}, display_style="Gauge",
    ))
    return HTMLResponse(html)


@app.get("/api/weather-climate")
def weather_climate() -> dict:
    """Supply deterministic historical statistics without external network access."""
    return {"status": "ready", "date": "2026-09-18", "baseline": "1991–2026",
            "start_date": "1991-01-01", "end_date": "2026-09-13", "averages": {
        "temperature_c": 20, "humidity_pct": 55, "wind_kmh": 16.09344, "rain_mm": 2.54, "samples": 35,
        "extremes": {
            "min": {field: {"value": value, "year": 1993} for field, value in
                    {"temperature_c": 6.7, "humidity_pct": 10, "wind_kmh": 0.3218688, "rain_mm": 0}.items()},
            "max": {field: {"value": value, "year": 2016} for field, value in
                    {"temperature_c": 30.7, "humidity_pct": 100, "wind_kmh": 28.16352, "rain_mm": 21.082}.items()},
        },
    }}


@app.get("/pressure-gauges", response_class=HTMLResponse)
def pressure_gauges(unit_system: str = "Metric", altitude: str = "1609.3", nodus_altitude: str = "1719.0", corrected_device: str = "bme280") -> HTMLResponse:
    """Render raw and corrected pressure sensors together for browser checks."""
    from sensorius.saiDisplayUnits import apply_display_units_to_gauge_config

    values = {
        "raw": {"Baro-Pressure": 835.0, "Plant Baro-Pressure": 836.0},
        "corrected": {"Baro-Pressure": 1022.5},
        "nodus": {"Baro-Pressure": 1018.6},
        "ecowitt": {"Gateway Baro-Pressure": 1032.5, "Gateway Absolute Baro-Pressure": 840.0},
    }
    return HTMLResponse("".join(render_dashboard(
        "All", None, list(values), values, {}, SimpleNamespace(expected_gauge_map={}),
        gauge_config=apply_display_units_to_gauge_config(get_gauge_config(), unit_system),
        expected_gauge_map={sid: list(metrics) for sid, metrics in values.items()},
        expected_display_style_map={sid: {} for sid in values}, display_style="Gauge",
        pressure_altitude=altitude,
        pressure_sensor_context={
            "corrected": {"device": corrected_device, "altitude": 1609.3},
            "nodus": {"device": "avpd", "altitude": nodus_altitude},
        },
    )))


@app.get("/advanced/automation-library")
def automation_library_catalog() -> dict:
    """Expose the actual starter catalog without reading runtime settings."""
    from sensorius.saiAutomationLibrary import catalog
    return {**catalog(), "groups": ["Indoor", "Outdoor", "Greenhouse", "Other"]}
