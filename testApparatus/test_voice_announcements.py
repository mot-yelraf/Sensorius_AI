"""Verify announcement persistence, condition edges, and host playback dispatch.

These checks use temporary automation settings and a fake audio sink.
"""

import asyncio
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import struct
import time
import wave

import httpx
import pytest

from sensorius import saiAnnouncements as voice, saiSpeech
from sensorius.saiAutomationManager import AutomationManager
from sensorius.saiAutomationTransfer import export_document, parse_document
from sensorius.saiDataLogger import saiDataLogger
from sensorius.saiEmailNotifications import AutomationNotificationService
from sensorius.saiLocalization import CATALOGS, DisplayLocale
from sensorius.saiWeatherAlerts import WeatherAlertService
from testApparatus.test_nodus_settings_schema_writes import _build_app
from testApparatus.test_weather_alerts import Settings as WeatherSettings, feature, ingest


class Settings:
    voice = "female"
    language_mode = "english"
    dialect = "display"

    def get_setting(self, section, key, default=None, **kwargs):
        if (section, key) == ("Announcements", "VOICE"):
            return self.voice
        if (section, key) == ("Announcements", "DIALECT"):
            return self.dialect
        if (section, key) == ("Display", "language_mode"):
            return self.language_mode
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
        assert command[command.index("-s") + 1] == "150"
        assert input_data == "Voix d’essai".encode("utf-8")
        path = Path(command[command.index("-w") + 1])
        with wave.open(str(path), "wb") as clip:
            clip.setparams((1, 2, 22050, 0, "NONE", "not compressed"))
            clip.writeframes(bytes(2))

    monkeypatch.setattr(saiSpeech, "_run", render)
    assert (await saiSpeech.render_speech("Voix d’essai", "female")).startswith(b"RIFF")


@pytest.mark.parametrize(("saved", "selected"), [
    ("default", "female"), ("invalid", "female"), ("male", "male"), ("off", "off"),
])
def test_announcement_voice_reads_legacy_values(saved, selected):
    settings = Settings()
    settings.voice = saved
    assert voice.announcement_voice(settings) == selected


@pytest.mark.asyncio
async def test_macos_voice_information_matches_synthesis_and_espeak_fallback(monkeypatch):
    monkeypatch.setattr(saiSpeech.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(saiSpeech, "_mac_voice_listing", lambda:
        "Flo (English (US)) en_US # Test\n"
        "Samantha (English (US)) en_US # Test\n"
        "Alex en_US # Test")
    monkeypatch.setattr(saiSpeech, "_espeak", lambda: "/usr/bin/espeak-ng")
    monkeypatch.setattr(saiSpeech, "_espeak_voice_languages", lambda *_: {"en-gb": "gmw/en", "fr-fr": "roa/fr"})
    assert saiSpeech.speech_dialect_options("en-US")["display"] == {
        "female": "Samantha (English (US)) · macOS",
        "male": "Alex · macOS",
    }
    options = saiSpeech.speech_dialect_options("fr-CA")
    assert "fr-CA" not in options
    assert options["en-GB"]["female"] == "female2 · eSpeak NG (gmw/en+f2)"
    assert options["display"] == {
        "female": "female2 · eSpeak NG (roa/fr+f2)",
        "male": "male2 · eSpeak NG (roa/fr+m2)",
    }
    used = []

    async def render(command, *, input_data):
        used.append((command[0], command[command.index("-v") + 1]))
        output_option = "-o" if command[0].endswith("say") else "-w"
        with wave.open(command[command.index(output_option) + 1], "wb") as clip:
            clip.setparams((1, 2, 22050, 0, "NONE", "not compressed"))
            clip.writeframes(bytes(2))

    monkeypatch.setattr(saiSpeech, "_run", render)
    await saiSpeech.render_speech("Voice test.", "female")
    await saiSpeech.render_speech("Voix d’essai.", "female", language="fr-CA")
    assert used == [("/usr/bin/say", "Samantha (English (US))"), ("/usr/bin/espeak-ng", "roa/fr+f2")]


@pytest.mark.asyncio
async def test_dialect_override_localizes_supported_text_and_keeps_english_items(monkeypatch):
    settings = Settings()
    settings.dialect = "fr-FR"
    service = voice.AnnouncementService(settings=settings, data_logger=Readings(), switch_controllers={})
    received = []

    async def render(text, selected_voice, *, language):
        received.append((text, selected_voice, language))
        return b"preview"

    monkeypatch.setattr(voice, "render_speech", render)
    action = announcement(
        {"type": "message", "text": "Bonjour"},
        {"type": "sensor", "sensor": "greenhouse", "metric": "Temperature"},
        {"type": "date_time"},
    )
    job = voice.Announcement("reading", "Serre", action)
    now = datetime.now(timezone.utc)
    parts = service._compose_parts(job, {}, now, service._speech_locale(), settings.dialect)
    assert [part.language for part in parts] == ["fr-FR", "fr-FR", "en-US"]
    assert parts[1].text.startswith("Pour")
    await service.preview("female")
    await service.preview("male", "display")
    await service.preview("female", "id-ID")
    assert received == [
        ("Ceci est une annonce vocale de Sensorius.", "female", "fr-FR"),
        (voice.TEST_MESSAGE, "male", "en-US"),
        ("Ini adalah pengumuman suara Sensorius.", "female", "id-ID"),
    ]
    settings.dialect = "id-ID"
    parts = service._compose_parts(job, {}, now, service._speech_locale(), settings.dialect)
    assert [part.language for part in parts] == ["id-ID", "en-US", "en-US"]


@pytest.mark.asyncio
@pytest.mark.parametrize("is_pi", [True, False])
async def test_host_playback_warms_pi_audio_before_speech(monkeypatch, is_pi):
    rate = 22050
    speech = struct.pack("<hh", 4100, -3000) * 20
    audio = io.BytesIO()
    with wave.open(audio, "wb") as clip:
        clip.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        clip.writeframes(speech)
    monkeypatch.setattr(saiSpeech.platform, "system", lambda: "Linux")
    monkeypatch.setattr(saiSpeech, "_is_raspberry_pi", lambda: is_pi)
    monkeypatch.setattr(saiSpeech.shutil, "which", lambda player: f"/usr/bin/{player}")
    played = []

    async def play(command, *, timeout):
        played.append(command[0])
        expected_frames = len(speech) // 2 + (rate if is_pi else 0)
        with wave.open(command[1], "rb") as clip:
            assert (clip.getnchannels(), clip.getsampwidth(), clip.getframerate()) == (1, 2, rate)
            assert clip.getnframes() == expected_frames
            if is_pi:
                tone = struct.iter_unpack("<h", clip.readframes(rate * 4 // 5))
                assert 0 < max(abs(sample) for sample, in tone) <= 1800
                assert clip.readframes(rate // 5) == bytes(2 * (rate // 5))
            assert clip.readframes(len(speech) // 2) == speech
        assert timeout == pytest.approx(10 + expected_frames / rate)
        if command[0].endswith("paplay"):
            raise RuntimeError("Simulated player failure")

    monkeypatch.setattr(saiSpeech, "_run", play)
    await saiSpeech.play_on_host(audio.getvalue())
    assert played == ["/usr/bin/paplay", "/usr/bin/aplay"]


class Readings:
    def __init__(self):
        self.temperature = 10

    def get_latest_values(self, sensor_id):
        return {"Temperature": self.temperature}

    def get_latest_metric_reading(self, sensor_id, metric):
        if sensor_id == "missing":
            return None, None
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
    parts = service._compose_parts(batch.announcements[0], {}, datetime.now(timezone.utc), DisplayLocale())
    text = " ".join(part.text for part in parts)
    assert "Temperature was 86 degrees Fahrenheit" in text
    assert "greenhouse Temperature is 95 degrees Fahrenheit" in text
    assert "stale Temperature has no recent reading" in text


@pytest.mark.asyncio
async def test_saved_language_drives_sensor_items_free_text_and_voice_tests(monkeypatch):
    settings = Settings()
    settings.language_mode = "fr-CA"
    service = voice.AnnouncementService(settings=settings, data_logger=Readings(), switch_controllers={})
    monkeypatch.setattr(service, "_still_enabled", lambda job: True)
    monkeypatch.setattr(service, "_sensor_name", lambda sid: {"greenhouse": "Serre", "stale": "Jardin", "missing": "Chambre"}[sid])
    action = announcement(
        {"type": "sensor", "sensor": "greenhouse", "metric": "Temperature"},
        {"type": "sensor", "sensor": "stale", "metric": "Temperature"},
        {"type": "sensor", "sensor": "missing", "metric": "Temperature"},
        {"type": "message", "text": "Bonne journée"},
    )
    job = voice.Announcement("reading", "Serre", action)
    received = []

    async def render(text, selected_voice, *, language):
        received.append((text, selected_voice, language))
        return b"test-audio"

    async def play(audio):
        assert audio == b"test-audio"

    monkeypatch.setattr(voice, "render_speech", render)
    monkeypatch.setattr(voice, "play_on_host", play)
    await service._play_batch(voice._Batch((job,)))
    await service.preview("female")
    await service._play_batch(voice._Batch(test_voice="male"))
    assert received == [
        ("Serre.", "female", "fr-CA"),
        ("Pour Serre, la mesure de Température est de 50 degrés Fahrenheit.", "female", "fr-CA"),
        ("Il n’y a pas de mesure récente de Température pour Jardin.", "female", "fr-CA"),
        ("La mesure de Température pour Chambre n’est pas disponible.", "female", "fr-CA"),
        ("Bonne journée.", "female", "fr-CA"),
        ("Ceci est une annonce vocale de Sensorius.", "female", "fr-CA"),
        ("Ceci est une annonce vocale de Sensorius.", "male", "fr-CA"),
    ]


@pytest.mark.asyncio
async def test_espeak_combines_selected_language_and_voice(monkeypatch):
    assert set(saiSpeech.ESPEAK_LANGUAGES) == {"en-US", *CATALOGS.values()}
    monkeypatch.setattr(saiSpeech.platform, "system", lambda: "Linux")
    monkeypatch.setattr(saiSpeech, "_espeak", lambda: "/usr/bin/espeak-ng")
    monkeypatch.setattr(saiSpeech, "_espeak_voice_languages", lambda *_: {"fr-fr": "roa/fr"})

    async def render(command, *, input_data):
        assert command[command.index("-v") + 1] == "roa/fr+f2"
        assert input_data.decode() == "Température de la serre"
        with wave.open(command[command.index("-w") + 1], "wb") as clip:
            clip.setparams((1, 2, 22050, 0, "NONE", "not compressed"))
            clip.writeframes(bytes(2))

    monkeypatch.setattr(saiSpeech, "_run", render)
    assert (await saiSpeech.render_speech("Température de la serre", "female", language="fr-CA")).startswith(b"RIFF")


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

    async def render(text, _voice, *, language):
        assert language == "en-US"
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
        assert len(played) == 4
        assert played[::2] == ["Greenhouse.", "Greenhouse."]
        assert sum("Tornado Watch" in text for text in played) == 1
        assert sum("Severe Thunderstorm Warning" in text for text in played) == 1
        actor._evaluate_and_apply_advanced({})
        assert service.queue.empty()
    finally:
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)
        logger.close()


@pytest.mark.asyncio
async def test_timer_switch_transitions_speak_captured_state_and_rule_name(tmp_path, monkeypatch):
    from testApparatus.test_sai_switch_controller import _make_controller

    monkeypatch.chdir(tmp_path)
    logger = saiDataLogger(tmp_path / "voice-switch.db")
    controller = _make_controller()
    controller.data_logger = logger
    controller.get_switch_names = lambda: ["Fan"]
    controller._set_switch_state = lambda *args, **kwargs: True
    controller._persist_advanced_runtime_state = lambda: None
    switch_key = controller._switch_key("Fan")
    service = voice.AnnouncementService(settings=Settings(), data_logger=logger,
                                        switch_controllers={controller.switch_id: controller})
    manager = AutomationManager("automation_settings")
    timer = {
        "name": "Run fan", "enabled": True,
        "conditions": [{"type": "timer", "period_min": 60, "duration_min": 5}],
        "actions": [{"type": "switch", "switch_key": switch_key, "set": True, "revert_action": "previous_state"}],
    }
    report = script(announcement({"type": "switch", "switch_key": switch_key}),
                    announcement({"type": "message", "text": "Fan cycle update"}), name="Fan status")
    report["conditions"] = [{"type": "switch_change", "switch_key": switch_key, "direction": "either"}]
    off = script(announcement({"type": "trigger"}), name="End of cycle")
    off["conditions"] = [dict(report["conditions"][0], direction="off")]
    for rule_id, doc in (("timer", timer), ("voice-either", report), ("voice-off", off)):
        manager.upsert_advanced_rule("__system__", rule_id, enabled=True, script=doc)
    played = []

    async def render(text, selected_voice, *, language):
        return text.encode()

    async def play(audio):
        played.append(audio.decode())

    monkeypatch.setattr(voice, "render_speech", render)
    monkeypatch.setattr(voice, "play_on_host", play)
    worker = asyncio.create_task(service.run())
    try:
        await asyncio.sleep(0)
        monkeypatch.setattr(time, "localtime", lambda *args: time.struct_time((2026, 12, 14, 12, 0, 0, 0, 348, 0)))
        controller._evaluate_and_apply_advanced({})
        assert controller.get_state("Fan") is True
        controller.set_state("Fan", True, force=True)
        monkeypatch.setattr(time, "localtime", lambda *args: time.struct_time((2026, 12, 14, 12, 5, 0, 0, 348, 0)))
        controller._evaluate_and_apply_advanced({})
        assert controller.get_state("Fan") is False
        await asyncio.sleep(0)
        await asyncio.wait_for(service._switch_events.join(), 3)
        await asyncio.wait_for(service.queue.join(), 3)
        assert played == [
            "Fan status.", "Fan is on.", "Fan cycle update.",
            "Fan status.", "Fan is off.", "Fan cycle update.", "End of cycle.", "Fan turned off.",
        ]
    finally:
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)
        logger.close()


@pytest.mark.asyncio
async def test_switch_change_trigger_saves_and_round_trips(tmp_path, monkeypatch):
    app, *_ = await _build_app(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    doc = script(announcement({"type": "switch", "switch_key": "hub::S1"}), name="Fan status")
    condition = {"type": "switch_change", "switch_key": "hub::S1", "direction": "either"}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        async def save(conditions):
            return await client.post("/submit-advanced-trigger", json={
                "switch_id": "__system__", "rule_id": "fan_status", "enabled": True,
                "script_json": json.dumps(dict(doc, conditions=conditions)),
            })

        assert (await save([dict(condition, direction="invalid")])).status_code == 400
        assert (await save([condition, {"type": "time", "start": "00:00", "end": "00:00"}])).status_code == 400
        saved = await save([condition])
        assert saved.status_code == 200, saved.text

    _, exported = export_document(AutomationManager("automation_settings").load("__all__"))
    assert parse_document(exported)["automations"][0]["script"]["conditions"] == [condition]


@pytest.mark.asyncio
async def test_dashboard_play_uses_saved_order_and_skips_disabled_actions(tmp_path, monkeypatch):
    app, *_ = await _build_app(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    manager = AutomationManager("automation_settings")
    played = []
    played_at = []

    async def render(text, selected_voice, *, language):
        assert selected_voice == "female"
        assert language == "en-US"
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
            expected = ["Greenhouse.", "Indoor update.", "Test message.", "Greenhouse.", "Outdoor update."]
            assert played == expected
            assert played_at[1] - played_at[0] >= voice.ITEM_PAUSE_SECONDS
            assert not service._rule_states
            preview = await client.post("/announcements/preview", params={"voice": "female"}, json={})
            assert preview.status_code == 200, preview.text
            assert preview.headers["content-type"] == "audio/wav"
            assert played == expected
            output_test = await client.post("/announcements/test-host", params={"voice": "female"}, json={})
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
