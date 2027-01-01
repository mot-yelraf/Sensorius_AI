"""Verify language negotiation, catalog compatibility, and settings persistence.

These checks exercise route behavior without using a live hub or hardware.
"""

from datetime import datetime
from pathlib import Path
from string import Formatter
from time import monotonic

import pytest
from fastapi.templating import Jinja2Templates
from httpx import ASGITransport, AsyncClient

from sensorius import saiSettings as settings_module, saiWebRoutes
from sensorius.saiLocalization import CATALOGS, DisplayLocale, resolve_announcement_locale, resolve_display_locale
from sensorius.saiMetricNames import METRIC_FAMILIES
from testApparatus.test_nodus_settings_schema_writes import (
    _RouteFakeSaiSettings,
    _build_route_app_with_settings,
)


@pytest.mark.parametrize(("mode", "preference", "language", "region"), [
    ("system", "de-AT;q=0.8, fr-FR;q=0.9", "fr-CA", "fr-FR"),
    ("system", "es;q=1,fr-CA;q=1", "es-419", "es-419"),
    ("system", "ar-EG,en;q=0.5", "ar", "ar-EG"),
    ("system", "zh-Hans", "zh-Hans-CN", "zh-Hans"),
    ("system", "zh-TW", "en-US", "zh-TW"),
    ("system", "zh-Hant", "en-US", "zh-Hant"),
    ("system", "sv-SE", "en-US", "sv-SE"),
    ("system", "fr;q=0,de;q=bad,*", "en-US", "en-US"),
    ("english", "fr-CA", "en-US", "en-US"),
    ("fr-CA", "de-AT", "fr-CA", "fr-CA"),
    ("ar", "en-US", "ar", "ar"),
])
def test_language_and_region_resolution(mode, preference, language, region):
    assert resolve_display_locale(mode, preference) == DisplayLocale(language, region)


def test_announcement_locale_uses_saved_language_or_hub_locale(monkeypatch):
    monkeypatch.setenv("LC_ALL", "de_AT.UTF-8")
    assert resolve_announcement_locale("system") == DisplayLocale("de-DE", "de-AT")
    assert resolve_announcement_locale("fr-CA") == DisplayLocale("fr-CA", "fr-CA")
    assert resolve_announcement_locale("english") == DisplayLocale()


def test_catalogs_cover_summary_labels_and_preserve_placeholders():
    fields = Formatter()
    required = {
        "Language & Region", "Summary", "Astral details", "Date: {date}",
        "Moon Phase: {phase} ({percent}% lit)", "Today’s forecast",
        "{first}, then {next} around {time}", "Temperatures {low}–{high}{unit}.",
        "Winds up to {speed} {unit}.", "Precipitation chance peaks at {percent}% around {time}.",
        "Biodynamic Calendar", "Root", "Leaf", "Flower", "Fruit", "Rest", "Transition",
        "Current readings", "Sunlight", "Weather in motion", "Regional radar",
        "Click to interact with map", "Map layers", "Radar", "Satellite", "Wind", "Rain and thunder", "Temperature",
        "Last Reading", "Battery Status", "Ok", "Replace", "Forecast from Now until Midnight", "Reload", "Reloading…",
        "Lunar Calendar", "Weather Station metrics", "6-day forecast",
        "Sensorius Dashboard Order", "Network Settings", "Notifications", "Caelus Metric Tile Style",
        "Garden Tools", "Current Readings Sensor", "Forecast Provider", "Custom",
        "Ambient VPD", "Plant VPD",
        "Saved Automations", "Remove Group", "Add Group", "Export", "Import", "Library", "New",
        "Duplicate", "Remove", "Automation Name", "Enable", "Yes", "No", "Add Condition", "Add Action",
        "Type", "Time of Day", "Timer", "Start Time", "Stop Time", "Duration", "Every",
        "Set State", "Restore Action", "Delay Action (secs)",
        "This is a Sensorius voice announcement.", "{sensor} {metric} is {value}",
        "{sensor} {metric} is unavailable", "{sensor} {metric} has no recent reading",
        "{sensor}, {metric} was {value}", "degrees Celsius", "degrees Fahrenheit", "percent",
    }
    dewpoint_metrics = [family for family in METRIC_FAMILIES if "Dew" in family[0]]
    for language in CATALOGS.values():
        locale = DisplayLocale(language)
        catalog = locale.bootstrap()["messages"]
        assert required <= catalog.keys()
        for canonical, *aliases in dewpoint_metrics:
            assert catalog[canonical] != canonical
            assert all(catalog[alias] == catalog[canonical] for alias in aliases)
        assert "Caelus" in catalog["Caelus Theme"]
        assert "Caelus" in catalog["Caelus Forecast"]
        for source, translated in catalog.items():
            assert translated
            assert sorted(part[1] for part in fields.parse(source) if part[1]) == sorted(
                part[1] for part in fields.parse(translated) if part[1]
            ), (language, source)
        assert locale.translate("Custom sensor name") == "Custom sensor name"
    assert DisplayLocale("ar").direction == "rtl"
    french = DisplayLocale("fr-CA")
    assert french.short_label("Custom") == "Perso."
    assert french.short_label("Moonrise") == "Lever"
    assert french.short_label("Moonset") == "Coucher"
    assert french.translate("Moonrise") == "Lever de la Lune"
    assert french.translate("Ambient VPD") == "VPD de l’air"
    assert french.translate("Dewpoint Depression") == "Écart au point de rosée"
    assert french.translate("dewVPD Risk") == "Risque DewVPD"
    assert DisplayLocale().short_label("Moonrise") == "Moonrise"


@pytest.mark.asyncio
async def test_language_mode_and_locale_aware_dashboard_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(_RouteFakeSaiSettings, "DEFAULT_BASE_DIR", str(tmp_path / "system_settings"))
    app = await _build_route_app_with_settings(tmp_path, monkeypatch, {"Display": {"unit_system": "Metric"}})
    monkeypatch.setattr(settings_module, "saiSettings", _RouteFakeSaiSettings)
    monkeypatch.setattr(_RouteFakeSaiSettings, "get_all_clients", lambda self: [], raising=False)
    root = Path(__file__).resolve().parents[1]
    app.state.templates = Jinja2Templates(directory=str(root / "ui_templates"))
    app.state.route_state.astro_payload = (monotonic() + 60, {"ok": True})
    month = datetime.now().date().replace(day=1).isoformat()
    app.state.route_state.biodynamic_payloads[month] = (monotonic() + 60, {"ok": True})

    def render(*args, display_locale, **kwargs):
        yield f"{display_locale.language} {display_locale.region}"

    monkeypatch.setattr(saiWebRoutes, "render_dashboard", render)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        fr = {"Accept-Language": "fr-FR"}
        de = {"Accept-Language": "de-AT"}
        first = await client.get("/", headers=fr)
        german = await client.get("/?dashboard_return=true", headers=de)
        returned = await client.get("/?dashboard_return=true", headers=fr)
        assert first.text == returned.text == "fr-CA fr-FR"
        assert first.headers["vary"] == "Accept-Language"
        assert returned.headers["x-sensorius-dashboard-shell"] == "hit"
        assert german.text == "de-DE de-AT"
        assert "x-sensorius-dashboard-shell" not in german.headers

        fragment = await client.get("/edit-system?embed=1", headers=fr)
        assert fragment.headers["content-language"] == "fr-CA"
        assert "Langue et région" in fragment.text
        page = await client.get("/edit-system", headers=fr)
        assert 'id="display-locale"' in page.text
        assert page.text.index("localization.js") < page.text.index("advanced_automation.js")
        assert "Automatisations enregistrées" in page.text
        assert 'value="system" selected' in fragment.text

        raw = await client.get("/?json_only=true", headers=fr)
        assert "content-language" not in raw.headers
        assert raw.json() == (await client.get("/?json_only=true", headers=de)).json()

        invalid = await client.post("/submit-pi-setup", data={"language_mode": "sv-SE"})
        assert invalid.status_code == 400
        saved_german = await client.post("/submit-pi-setup", data={"language_mode": "de-DE"})
        assert saved_german.status_code == 303
        assert _RouteFakeSaiSettings.STORED_SETTINGS["Display"]["language_mode"] == "de-DE"
        explicit = await client.get("/?dashboard_return=true", headers=fr)
        assert explicit.text == "de-DE de-DE"
        assert explicit.headers["content-language"] == "de-DE"
        explicit_fragment = await client.get("/edit-system?embed=1", headers=fr)
        assert 'value="de-DE" lang="de-DE" selected' in explicit_fragment.text
        saved = await client.post("/submit-pi-setup", data={"language_mode": "english"})
        assert saved.status_code == 303
        assert _RouteFakeSaiSettings.STORED_SETTINGS["Display"] == {
            "language_mode": "english", "unit_system": "Metric",
        }
        english = await client.get("/?dashboard_return=true", headers=fr)
        assert english.text == "en-US en-US"
        assert english.headers["content-language"] == "en-US"
