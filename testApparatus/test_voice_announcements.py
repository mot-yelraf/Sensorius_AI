"""Verify announcement persistence, condition edges, and host playback dispatch.

These checks use temporary automation settings and a fake audio sink.
"""

import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import wave

import httpx
import pytest

from sensorius import saiAnnouncements as voice, saiSpeech
from sensorius.saiAutomationManager import AutomationManager
from sensorius.saiAutomationTransfer import export_document, parse_document
from sensorius.saiDataLogger import saiDataLogger
from sensorius.saiEmailNotifications import AutomationNotificationService
from sensorius.saiWeatherAlerts import WeatherAlertService
from testApparatus.test_nodus_settings_schema_writes import _build_app
from testApparatus.test_weather_alerts import Settings as WeatherSettings, feature, ingest


class Settings:
    voice = "default"

    def get_setting(self, section, key, default=None, **kwargs):
        if (section, key) == ("Announcements", "VOICE"):
            return self.voice
        return default


@pytest.mark.asyncio
async def test_windows_speech_finds_fresh_install_before_path_refresh(tmp_path, monkeypatch):
    program_files = tmp_path / "Program Files"
    install_dir = program_files / "eSpeak NG"
    (install_dir / "espeak-ng-data").mkdir(parents=True)
    executable = install_dir / "espeak-ng.exe"
    executable.touch()
    monkeypatch.setattr(saiSpeech.platform, "system", lambda: "Windows")
    monkeypatch.setattr(saiSpeech.shutil, "which", lambda _: None)
    monkeypatch.setenv("ProgramW6432", str(program_files))

    async def render(command, *, input_data):
        assert command[0] == str(executable)
        assert f"--path={install_dir}" in command
        assert input_data == "Voix d’essai".encode("utf-8")
        path = Path(command[command.index("-w") + 1])
        with wave.open(str(path), "wb") as clip:
            clip.setparams((1, 2, 22050, 0, "NONE", "not compressed"))
            clip.writeframes(bytes(2))

    monkeypatch.setattr(saiSpeech, "_run", render)
    assert (await saiSpeech.render_speech("Voix d’essai", "default")).startswith(b"RIFF")


class Readings:
    def __init__(self):
        self.temperature = 10

    def get_latest_values(self, sensor_id):
        return {"Temperature": self.temperature}

    def get_latest_metric_reading(self, sensor_id, metric):
        now = datetime.now(timezone.utc)
        age = timedelta(minutes=12 if sensor_id == "stale" else 0, seconds=2)
        return self.temperature, (now - age).timestamp()


def announcement(*items):
    return {"type": "announce", "items": list(items)}


def script(*actions, name="Greenhouse", enabled=True):
    return {"name": name, "enabled": enabled, "conditions": [
        {"type": "sensor", "sensor": "greenhouse", "metric": "Temperature", "op": ">", "value": 25},
    ], "actions": list(actions)}


@pytest.mark.asyncio
async def test_announcements_share_the_system_evaluator_and_capture_trigger_values(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    readings = Readings()
    service = voice.AnnouncementService(settings=Settings(), data_logger=readings, switch_controllers={})
    service._running = True
    manager = AutomationManager("automation_settings")
    manager.upsert_advanced_rule("__system__", "heat", enabled=True, script=script(announcement(
        {"type": "trigger"}, {"type": "sensor", "sensor": "greenhouse", "metric": "Temperature"},
        {"type": "sensor", "sensor": "stale", "metric": "Temperature"},
    )))
    actor = AutomationNotificationService(data_logger=readings, announcement_service=service)._get_controller()
    readings.temperature = 30
    actor._evaluate_and_apply_advanced({})
    assert service.queue.empty(), "An already-active rule should establish a quiet baseline"
    readings.temperature = 12
    actor._evaluate_and_apply_advanced({})
    readings.temperature = 30
    actor._evaluate_and_apply_advanced({})
    actor._evaluate_and_apply_advanced({})
    assert service.queue.qsize() == 1
    batch = service.queue.get_nowait()
    readings.temperature = 35
    text = " ".join(service._compose_parts(batch.announcements[0], {}, datetime.now(timezone.utc)))
    assert "Temperature was 86 degrees Fahrenheit" in text
    assert "greenhouse Temperature is 95 degrees Fahrenheit" in text
    assert "stale Temperature has no recent reading" in text


@pytest.mark.asyncio
async def test_calendar_pulse_announces_even_when_another_or_group_is_true(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    readings = Readings()
    service = voice.AnnouncementService(settings=Settings(), data_logger=readings, switch_controllers={})
    service._running = True
    manager = AutomationManager("automation_settings")
    rule = script(announcement({"type": "trigger"}))
    rule["conditions"] = [
        {"type": "time", "start": "00:00", "end": "00:00"}, {"type": "or"},
        {"type": "calendar", "calendar_kind": "lunar_events", "calendar_event": "all"},
    ]
    manager.upsert_advanced_rule("__system__", "report", enabled=True, script=rule)
    actor = AutomationNotificationService(data_logger=readings, announcement_service=service)._get_controller()
    lunar_event = {"event_key": "new", "phase": "new_moon", "transition_at": "2026-11-09T07:00:00+00:00"}
    monkeypatch.setattr(actor, "_get_calendar_snapshot", lambda: {"lunar_event": lunar_event})
    actor._evaluate_and_apply_advanced({})
    assert service.queue.empty()
    lunar_event.update(event_key="full", phase="full_moon", transition_at="2026-11-24T07:00:00+00:00")
    actor._evaluate_and_apply_advanced({})
    actor._evaluate_and_apply_advanced({})
    assert service.queue.qsize() == 1
    assert "Full Moon" in service.queue.get_nowait().announcements[0].trigger


@pytest.mark.asyncio
async def test_each_weather_event_gets_one_announcement_receipt(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    logger = saiDataLogger(tmp_path / "voice-weather.db")
    weather = WeatherAlertService(settings=WeatherSettings(), data_logger=logger)
    weather._location = (39.7, -104.9)
    logger.weather_alert_service = weather
    service = voice.AnnouncementService(settings=Settings(), data_logger=logger, switch_controllers={})
    rule = script(announcement({"type": "trigger"}))
    rule["conditions"] = [{"type": "severe_weather"}]
    AutomationManager("automation_settings").upsert_advanced_rule("__system__", "weather", enabled=True, script=rule)
    actor = AutomationNotificationService(data_logger=logger, announcement_service=service)._get_controller()
    played = []

    async def render(text, _voice):
        return text.encode()

    async def play(audio):
        played.append(audio.decode())

    monkeypatch.setattr(voice, "render_speech", render)
    monkeypatch.setattr(voice, "play_on_host", play)
    worker = asyncio.create_task(service.run())
    try:
        await asyncio.sleep(0)
        ingest(weather, feature("watch", event="Tornado Watch"), feature("warning"))
        actor._evaluate_and_apply_advanced({})
        actor._evaluate_and_apply_advanced({})
        assert service.queue.qsize() == 2
        await asyncio.wait_for(service.queue.join(), 3)
        assert len(played) == 2
        assert sum("Tornado Watch" in text for text in played) == 1
        assert sum("Severe Thunderstorm Warning" in text for text in played) == 1
        actor._evaluate_and_apply_advanced({})
        assert service.queue.empty()
    finally:
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)
        logger.close()


@pytest.mark.asyncio
async def test_dashboard_play_uses_saved_order_and_skips_disabled_actions(tmp_path, monkeypatch):
    app, *_ = await _build_app(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    manager = AutomationManager("automation_settings")
    played = []
    played_at = []

    async def render(text, selected_voice):
        assert selected_voice == "default"
        return text.encode()

    async def play(audio):
        played.append(audio.decode())
        played_at.append(asyncio.get_running_loop().time())

    monkeypatch.setattr(voice, "render_speech", render)
    monkeypatch.setattr(voice, "play_on_host", play)
    service = voice.AnnouncementService(settings=Settings(), data_logger=Readings(), switch_controllers={})
    app.state.runtime_services.announcements = service

    async def save(client, rule_id, messages, enabled):
        response = await client.post("/submit-advanced-trigger", json={
            "switch_id": "__system__", "rule_id": rule_id, "enabled": enabled,
            "script_json": json.dumps(script(announcement(*[
                {"type": "message", "text": message} for message in messages
            ]), enabled=enabled)),
        })
        assert response.status_code == 200, response.text

    worker = asyncio.create_task(service.run())
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                     headers={"sec-fetch-site": "same-origin"}) as client:
            await save(client, "muted", ["Disabled update"], False)
            unavailable = await client.get("/announcements/availability")
            assert unavailable.json() == {"available": False}
            assert unavailable.headers["cache-control"] == "no-store"
            await save(client, "first", ["Indoor update", "Test message"], True)
            await save(client, "later", ["Outdoor update"], True)
            assert (await client.get("/announcements/availability")).json() == {"available": True}
            manager.arrange_rule("__system__", "later", "Outdoor")
            manager.arrange_rule("__system__", "first", "Indoor")
            response = await client.post("/announcements/play", json={})
            assert response.status_code == 202, response.text
            assert response.json() == {"queued": 2}
            await asyncio.wait_for(service.queue.join(), 3)
            expected = ["Indoor update.", "Test message.", "Outdoor update."]
            assert played == expected
            assert played_at[1] - played_at[0] >= voice.ITEM_PAUSE_SECONDS
            assert not service._rule_states
            preview = await client.post("/announcements/preview", params={"voice": "default"}, json={})
            assert preview.status_code == 200, preview.text
            assert preview.headers["content-type"] == "audio/wav"
            assert played == expected
            output_test = await client.post("/announcements/test-host", params={"voice": "default"}, json={})
            assert output_test.status_code == 200, output_test.text
            assert played[-1] == voice.TEST_MESSAGE
            service.settings.voice = "off"
            assert (await client.get("/announcements/availability")).json() == {"available": False}
            assert (await client.post("/announcements/play", json={})).status_code == 422
            assert service.queue.empty()
    finally:
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)


def test_announcement_transfers_preserve_order_and_validate_content(tmp_path):
    manager = AutomationManager(str(tmp_path))
    action = voice.normalize_announce_action(announcement(
        {"type": "message", "text": "Daily report"}, {"type": "forecast_days", "count": 2},
        {"type": "sensor", "sensor": "bed", "metric": "Temperature"},
    ))
    manager.upsert_advanced_rule("__system__", "report", enabled=True, script=script(action))
    _, content = export_document(manager.load("__all__"))
    document = parse_document(content)
    assert document["automations"][0]["script"]["actions"] == [action]
    with pytest.raises(ValueError, match="forecast periods"):
        voice.normalize_announce_action(announcement({"type": "forecast_days", "count": 7}))


def test_partial_packets_do_not_refresh_the_timestamp_of_a_different_metric(tmp_path):
    logger = saiDataLogger(tmp_path / "announcements.db")
    now = datetime.now(timezone.utc)
    earlier = now - timedelta(minutes=10)
    try:
        logger.log_readings(earlier, "Greenhouse", {"Temperature_F": 77.0})
        logger.log_readings(now, "Greenhouse", {"Rel-Humidity": 48.0})
        value, observed = logger.get_latest_metric_reading("greenhouse", "Temperature")
        assert value == pytest.approx(25)
        assert observed == pytest.approx(earlier.timestamp())
        assert logger.get_latest_metric_reading("Greenhouse", "Rel-Humidity") == (48.0, now.timestamp())
        logger.log_readings(now, "Greenhouse", {"Temperature_F": None})
        assert logger.get_latest_metric_reading("Greenhouse", "Temperature") == (None, now.timestamp())
    finally:
        logger.close()
