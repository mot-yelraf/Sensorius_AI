"""Pytest coverage for onboarding and settings-schema materialization.

These tests exercise route-level settings writes, broker rewriting, Astral value
handling, and Nodus-facing config payload generation.
"""

from __future__ import annotations

from testApparatus.webui_contract_helpers import read_config

import asyncio
import io
import json
import math
import os
import sqlite3
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from datetime import datetime, timedelta
from jinja2 import Environment, FileSystemLoader
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import sensorius.saiAddDevice as saiAddDevice
import sensorius.saiDataLogger as saiDataLoggerModule
import sensorius.saiMQTTIngest as saiMQTTIngest
import sensorius.saiSensorSettingsManager as saiSensorSettingsManager
import sensorius.saiSettings as saiSettingsModule
import sensorius.saiSwitchSettingsManager as saiSwitchSettingsManager
import sensorius.saiWebRoutes as saiWebRoutes
import sensorius.saiCalibration as saiCalibration
from sensorius.sensor_modules.station_weewx import WEEWX_RAIN_24H_METRIC

_REAL_SENSOR_SETTINGS_MANAGER = saiSensorSettingsManager.SensorSettingsManager
_REAL_SWITCH_SETTINGS_MANAGER = saiSwitchSettingsManager.SwitchSettingsManager


def test_nodus_sgp_display_defaults_use_concrete_hardware():
    assert saiWebRoutes._nodus_display_defaults_for_device("voc", "SGP30")[:2] == [
        "Equivalent CO2",
        "TVOC",
    ]
    assert saiWebRoutes._nodus_display_defaults_for_device("voc", "SGP40")[:2] == [
        "VOC Index",
        "",
    ]
    assert saiWebRoutes._nodus_display_defaults_for_device("voc", "SGP41")[:2] == [
        "VOC Index",
        "NOx Index",
    ]
    assert saiWebRoutes._infer_nodus_sensor_device(
        "sensor-test123",
        ["Equivalent CO2", "TVOC"],
    ) == "voc"


class _DummyFastStats:
    def __init__(self, *_args, **_kwargs):
        pass

    async def start(self):
        return

    def stop(self):
        return


class _HubSettings:
    def get_all_sensor_ids(self):
        return []

    def get_setting(self, _section, _key, default=None):
        return default


class _HubSettingsWithAltitude(_HubSettings):
    def __init__(self, altitude: str = "1624.00"):
        self.altitude = altitude

    def get_setting(self, section, key, default=None):
        if section == "Astral" and key == "ALTITUDE":
            return self.altitude
        return default


class _FakeNetMgr:
    pass


class _FakeGcMgr:
    pass


class _FakeIngest:
    def __init__(self):
        self.added: list[str] = []
        self.refreshed: list[str] = []
        self.published_json: list[dict] = []
        self.switch_commands: list[dict] = []
        self.mqtt_clients: list[str] = []
        self.calibration_commands: list[dict] = []
        self.calibration_state: dict[str, dict] = {}
        self.sample_events_by_message: dict[str, list[dict]] = {}
        self.next_calibration_ack: dict | None = {"accepted": True}
        self.next_calibration_result: dict | None = {"applied": True, "status": {"status": "calibrated", "calibrated": True}}
        self.next_calibration_result_by_action: dict[str, dict | None] = {}
        self.meta_patches_by_message: dict[str, dict] = {}
        self.next_meta_patch_by_action: dict[str, dict | None] = {}
        self.device_location: dict[str, str] = {}
        self.expected_gauge_map: dict[str, list[str]] = {}
        self.device_status: dict[str, str] = {}
        self.nodus_liveness: dict[str, dict] = {}
        self.nodus_switch_topic_map: dict[str, dict] = {}
        self.nodus_firmware_versions: dict[str, str] = {}
        self.nodus_board_types: dict[str, str] = {}
        self._switch_state_cache: dict[str, dict] = {}
        self._host_ip_cache: dict[str, str] = {}
        self._host_ipv4addr: dict[str, str] = {}
        self._removed_nodus_ids: set[str] = set()
        self.next_config_ack: dict | None = {"accepted": True}
        self.next_config_result: dict | None = {"applied": True, "updated": 1, "error": ""}
        self.next_switch_command_ok: bool = True
        self.ha_client = None
        self.client = SimpleNamespace(published=[])
        self.client.publish = self._publish_raw

    def set_onboarding_event_handler(self, handler):
        self.handler = handler

    def _publish_raw(self, topic: str, payload="", qos: int = 0, retain: bool = False):
        self.client.published.append(
            {
                "topic": topic,
                "payload": payload,
                "qos": qos,
                "retain": retain,
            }
        )
        return SimpleNamespace(rc=0, wait_for_publish=lambda timeout: None, is_published=lambda: True)

    def resolve_nodus_hostname(self, *_args, **_kwargs):
        return None

    def _normalize_host_key(self, hostname: str | None) -> str | None:
        host = str(hostname or "").strip()
        if not host:
            return None
        return host[:-6] if host.endswith(".local") else host

    def _host_candidates(self, hostname: str) -> list[str]:
        base = self._normalize_host_key(hostname)
        if not base:
            return []
        cached_ip = self._host_ip_cache.get(base)
        mdns = f"{base}.local"
        return [cached_ip, mdns] if cached_ip else [mdns]

    def get_known_devices(self):
        return list(self.mqtt_clients)

    def get_known_switch_devices(self):
        return []

    def suppress_nodus_devices(self, device_ids, *, persist=True):
        added = []
        for device_id in device_ids or []:
            value = str(device_id or "").strip().lower()
            if value and value not in self._removed_nodus_ids:
                self._removed_nodus_ids.add(value)
                added.append(value)
        return {
            "added": added,
            "persisted": bool(persist),
            "persistence_supported": True,
            "active": bool(self._removed_nodus_ids),
        }

    def allow_nodus_devices(self, device_ids, *, persist=True):
        removed = []
        for device_id in device_ids or []:
            value = str(device_id or "").strip().lower()
            if value in self._removed_nodus_ids:
                self._removed_nodus_ids.remove(value)
                removed.append(value)
        return {"removed": removed, "persisted": bool(persist)}

    def get_measure_status(self, _sid: str):
        return "online"

    def get_nodus_liveness(self, device_id: str, **_kwargs):
        return dict(self.nodus_liveness.get(str(device_id or "").strip(), {"state": "unknown"}))

    def add_client(self, host: str):
        self.added.append(host)

    async def force_refresh_device_metadata(self, device_id: str):
        self.refreshed.append(device_id)

    def publish_json(self, topic: str, obj: dict, *, qos: int = 0, retain: bool = False, use_ha_client: bool = True):
        self.published_json.append(
            {
                "topic": topic,
                "payload": dict(obj or {}),
                "qos": qos,
                "retain": retain,
                "use_ha_client": use_ha_client,
            }
        )
        return True

    def publish_nodus_config(self, device_id: str, *, payload: dict, message_id: str | None = None, qos: int = 1, restart: bool = False, onboard_token: str = ""):
        mid = message_id or f"cfg-{len(self.published_json) + 1}"
        envelope = {
            "message_id": mid,
            "payload": dict(payload or {}),
            "restart": bool(restart),
        }
        if onboard_token:
            envelope["onboard_token"] = onboard_token
        topic = f"nodus/{device_id}/config/set"
        ok = self.publish_json(topic, envelope, qos=qos, retain=False, use_ha_client=False)
        return {"ok": ok, "message_id": mid, "topic": topic, "payload": envelope}

    def publish_nodus_restart(self, device_id: str, *, restart_mode: str = "soft", message_id: str | None = None, qos: int = 1):
        mid = message_id or f"rst-{len(self.published_json) + 1}"
        envelope = {
            "message_id": mid,
            "payload": {},
            "restart": True,
            "restart_mode": str(restart_mode or "soft"),
        }
        topic = f"nodus/{device_id}/config/set"
        ok = self.publish_json(topic, envelope, qos=qos, retain=False, use_ha_client=False)
        return {"ok": ok, "message_id": mid, "topic": topic, "payload": envelope}

    async def wait_for_config_ack(self, message_id: str, timeout: float = 0):
        if self.next_config_ack is None:
            return None
        out = dict(self.next_config_ack)
        out.setdefault("message_id", message_id)
        return out

    async def wait_for_config_result(self, message_id: str, timeout: float = 0):
        if self.next_config_result is None:
            return None
        out = dict(self.next_config_result)
        out.setdefault("message_id", message_id)
        return out

    def publish_nodus_calibration(
        self,
        device_id: str,
        *,
        action: str,
        payload=None,
        message_id=None,
        qos=1,
        sensor_id="",
        name="",
    ):
        message = {
            "device_id": device_id,
            "sensor_id": sensor_id,
            "name": name,
            "action": action,
            "payload": payload,
            "message_id": message_id or f"test-{len(self.calibration_commands) + 1}",
            "qos": qos,
        }
        self.calibration_commands.append(message)
        return {"ok": True, "message_id": message["message_id"], "topic": f"nodus/{device_id}/calibration/set"}

    def set_switch_by_channel_id(self, switch_id: str, channel_id: str, new_state: bool, qos: int = 0, retain: bool = False, *, reason=None, rule_name=None):
        self.switch_commands.append(
            {
                "switch_id": switch_id,
                "channel_id": channel_id,
                "new_state": bool(new_state),
                "qos": qos,
                "retain": retain,
                "reason": reason,
                "rule_name": rule_name,
            }
        )
        return bool(self.next_switch_command_ok)

    def set_switch(self, switch_id: str, channel_label: str, new_state: bool, qos: int = 0, retain: bool = False, *, event_origin: str | None = None, event_label: str | None = None):
        self.switch_commands.append(
            {
                "switch_id": switch_id,
                "channel_label": channel_label,
                "new_state": bool(new_state),
                "qos": qos,
                "retain": retain,
                "event_origin": event_origin,
                "event_label": event_label,
            }
        )
        return bool(self.next_switch_command_ok)

    async def wait_for_calibration_ack(self, message_id: str, timeout: float = 0):
        if self.next_calibration_ack is None:
            return None
        out = dict(self.next_calibration_ack)
        out.setdefault("message_id", message_id)
        return out

    async def wait_for_calibration_result(self, message_id: str, timeout: float = 0):
        action = ""
        for row in self.calibration_commands:
            if row.get("message_id") == message_id:
                action = str(row.get("action") or "")
                break
        if action in self.next_calibration_result_by_action:
            payload = self.next_calibration_result_by_action.get(action)
        else:
            payload = self.next_calibration_result
        if payload is None:
            return None
        out = dict(payload)
        out.setdefault("message_id", message_id)
        return out

    async def wait_for_calibration_samples(self, message_id: str, expected_count: int | None = None, timeout: float = 0):
        rows = [dict(item) for item in self.sample_events_by_message.get(message_id, [])]
        if expected_count is None or len(rows) >= int(expected_count):
            return rows
        return rows

    async def wait_for_nodus_meta_patch(self, message_id: str, *, source: str | None = None, timeout: float = 0):
        if message_id in self.meta_patches_by_message:
            payload = self.meta_patches_by_message.get(message_id)
        else:
            action = ""
            for row in self.calibration_commands:
                if row.get("message_id") == message_id:
                    action = str(row.get("action") or "")
                    break
            payload = self.next_meta_patch_by_action.get(action)
        if payload is None:
            return None
        out = dict(payload)
        out.setdefault("message_id", message_id)
        if source:
            out_source = str(out.get("source") or "").strip().lower()
            if out_source != str(source or "").strip().lower():
                return None
        return out

    def get_nodus_calibration_state(self, sensor_id: str):
        state = self.calibration_state.get(sensor_id)
        return dict(state) if isinstance(state, dict) else state

    def get_nodus_firmware_version(self, device_id: str | None, device_type: str | None = None):
        dev = str(device_id or "").strip()
        if not dev:
            return ""
        return str(self.nodus_firmware_versions.get(dev) or "")

    def get_nodus_board_type(self, device_id: str | None, device_type: str | None = None):
        dev = str(device_id or "").strip()
        if not dev:
            return ""
        return str(self.nodus_board_types.get(dev) or "")


class _FakeSaiSettings:
    DEFAULT_BASE_DIR = ""
    STANDARD_FILENAME = "settings.toml"

    def __init__(self, *args, **_kwargs):
        self.settings_root = self.DEFAULT_BASE_DIR
        self.system_dir = self.DEFAULT_BASE_DIR
        self.settings = {}
        self._dirty = False

    def get_setting(self, _section, _key, default=None):
        return default

    def get_section(self, _section, reload_if_changed=False):
        return {}

    def save_settings(self):
        return

    @staticmethod
    def obfuscate_secret(value):
        return value

    @staticmethod
    def deobfuscate_secret(value):
        return value


class _AllMetricFakeSaiSettings(_FakeSaiSettings):
    def get_setting(self, section, key, default=None):
        if section == "Display" and key == "metric_set":
            return "All"
        if section == "Display" and key == "display_style":
            return "Graph6hr"
        return default


class _PersistentFakeSaiSettings(_FakeSaiSettings):
    STORED_SETTINGS: dict = {}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.settings = {
            section: dict(values or {})
            for section, values in self.__class__.STORED_SETTINGS.items()
        }

    def get_setting(self, section, key, default=None):
        return self.settings.get(section, {}).get(key, default)

    def set_many_in_memory(self, updates):
        for section, key, value in updates:
            self.settings.setdefault(section, {})[key] = value

    def replace_setting(self, section, key, value):
        self.settings.setdefault(section, {})[key] = value
        self.save_settings()

    def get_section(self, section, reload_if_changed=False):
        data = self.settings.get(section, {})
        if isinstance(data, dict):
            return dict(data)
        return data

    def save_settings(self):
        self.__class__.STORED_SETTINGS = {
            section: dict(values or {})
            for section, values in self.settings.items()
        }
        self._dirty = False


class _BaseDirOnlyFakeSaiSettings:
    DEFAULT_BASE_DIR = ""

    def __init__(self, *args, **_kwargs):
        self.base_dir = self.DEFAULT_BASE_DIR
        self.settings = {}
        self._dirty = False

    def get_setting(self, _section, _key, default=None):
        return default


class _RouteFakeSaiSettings(_PersistentFakeSaiSettings):
    RESOLVED_ASTRAL: dict | None = None

    def get_setting(self, section, key, default=None):
        return self.settings.get(section, {}).get(key, default)

    def replace_setting(self, section, key, value):
        bucket = self.settings.setdefault(section, {})
        bucket[key] = value
        self.save_settings()

    def resolve_astral_location(self, persist_if_auto=False, timeout_sec=0):
        response = self.__class__.RESOLVED_ASTRAL
        if response is None:
            lat = self.get_setting("Astral", "LATITUDE", "")
            lon = self.get_setting("Astral", "LONGITUDE", "")
            tz_name = self.get_setting("Astral", "TIMEZONE", "") or self.get_setting("Time", "TZ", "")
            source = self.get_setting("Astral", "SOURCE", "")
            provider = self.get_setting("Astral", "PROVIDER", "")
            return {
                "lat": float(lat) if str(lat).strip() else None,
                "lon": float(lon) if str(lon).strip() else None,
                "tz": str(tz_name or "").strip(),
                "source": str(source or "").strip() or ("manual" if str(lat).strip() and str(lon).strip() else "none"),
                "provider": str(provider or "").strip(),
                "error": "",
            }
        out = dict(response)
        if persist_if_auto and out.get("source") == "ip" and out.get("lat") is not None and out.get("lon") is not None:
            self.replace_setting("Astral", "LATITUDE", f"{float(out['lat']):.6f}")
            self.replace_setting("Astral", "LONGITUDE", f"{float(out['lon']):.6f}")
            self.replace_setting("Astral", "SOURCE", "ip")
            self.replace_setting("Astral", "PROVIDER", str(out.get("provider") or ""))
            if out.get("tz"):
                self.replace_setting("Astral", "TIMEZONE", str(out["tz"]))
        return out

    @staticmethod
    def timezone_info(tz_name: str):
        if str(tz_name).strip() == "America/Denver":
            return -21600, "MDT"
        return 0, "UTC"


class _FakeSystemSettingsManager:
    def __init__(self, base_dir: str):
        self.base_dir = Path(base_dir)

    def get_setting(self, device_id: str, dotted_key: str, default=None):
        section, key = dotted_key.split(".", 1)
        path = self.base_dir / device_id / "settings.toml"
        if not path.exists():
            return default
        data = path.read_text(encoding="utf-8")
        block = {}
        current = None
        for line in data.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if stripped.startswith("[") and stripped.endswith("]"):
                current = stripped[1:-1]
                block.setdefault(current, {})
                continue
            if "=" not in stripped or current is None:
                continue
            k, v = [part.strip() for part in stripped.split("=", 1)]
            block[current][k] = v.strip('"')
        return block.get(section, {}).get(key, default)


class _RecordedResponse:
    def __init__(self, status_code: int = 200, payload: dict | None = None):
        self.status_code = status_code
        self._payload = payload or {"success": True}
        self.text = ""

    def json(self):
        return dict(self._payload)


class _RecordingAsyncClient:
    calls: list[dict] = []

    def __init__(self, *args, **kwargs):
        self.headers = kwargs.get("headers") or {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def post(self, url: str, json: dict | None = None):
        self.__class__.calls.append({"url": url, "json": dict(json or {})})
        return _RecordedResponse()


def _write_system_settings(root: Path, device_id: str, hostname: str, *, broker: str = "") -> None:
    target = root / device_id
    target.mkdir(parents=True, exist_ok=True)
    lines = [
        "[Network]",
        f'HOSTNAME = "{hostname}"',
    ]
    if broker:
        lines.extend([
            "",
            "[MQTT]",
            f'BROKER = "{broker}"',
        ])
    (target / "settings.toml").write_text("\n".join(lines) + "\n", encoding="utf-8")


async def _build_app(tmp_path, monkeypatch, hub_settings=None, ota_service=None, data_logger=None):
    system_root = tmp_path / "system_settings"
    sensor_root = tmp_path / "sensor_settings"
    switch_root = tmp_path / "switch_settings"
    system_root.mkdir()
    sensor_root.mkdir()
    switch_root.mkdir()


    _FakeSaiSettings.DEFAULT_BASE_DIR = str(system_root)

    monkeypatch.setattr(saiWebRoutes, "_SYS_BASE_DIR", str(system_root))
    monkeypatch.setattr(saiWebRoutes, "_SENSOR_BASE_DIR", str(sensor_root))
    monkeypatch.setattr(saiWebRoutes, "_SWITCH_BASE_DIR", str(switch_root))
    monkeypatch.setattr(saiWebRoutes, "FastStats", _DummyFastStats)
    monkeypatch.setattr(saiWebRoutes, "saiSettings", _FakeSaiSettings)
    monkeypatch.setattr(saiWebRoutes, "SystemSettingsManager", _FakeSystemSettingsManager, raising=False)
    monkeypatch.setattr(saiWebRoutes, "SensorSettingsManager", lambda *_a, **_k: _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root)))
    monkeypatch.setattr(saiSensorSettingsManager, "SensorSettingsManager", lambda *_a, **_k: _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root)))
    monkeypatch.setattr(saiWebRoutes, "SwitchSettingsManager", lambda *_a, **_k: _REAL_SWITCH_SETTINGS_MANAGER(str(switch_root)))
    monkeypatch.setattr(saiSwitchSettingsManager, "SwitchSettingsManager", lambda *_a, **_k: _REAL_SWITCH_SETTINGS_MANAGER(str(switch_root)))
    app = FastAPI()
    if data_logger is not None:
        app.state.data_logger = data_logger
        monkeypatch.setattr(saiWebRoutes, "data_logger", data_logger)
    if ota_service is not None:
        app.state.nodus_ota_service = ota_service
    ingest = _FakeIngest()
    await saiWebRoutes.register_routes(app, hub_settings or _HubSettings(), _FakeNetMgr(), _FakeGcMgr(), ingest)
    return app, ingest, system_root, sensor_root, switch_root


async def _build_app_base_dir_only(tmp_path, monkeypatch):
    system_root = tmp_path / "system_settings"
    sensor_root = tmp_path / "sensor_settings"
    switch_root = tmp_path / "switch_settings"
    system_root.mkdir()
    sensor_root.mkdir()
    switch_root.mkdir()

    _BaseDirOnlyFakeSaiSettings.DEFAULT_BASE_DIR = str(system_root)

    monkeypatch.setattr(saiWebRoutes, "_SYS_BASE_DIR", str(system_root))
    monkeypatch.setattr(saiWebRoutes, "_SENSOR_BASE_DIR", str(sensor_root))
    monkeypatch.setattr(saiWebRoutes, "_SWITCH_BASE_DIR", str(switch_root))
    monkeypatch.setattr(saiWebRoutes, "FastStats", _DummyFastStats)
    monkeypatch.setattr(saiWebRoutes, "saiSettings", _BaseDirOnlyFakeSaiSettings)
    monkeypatch.setattr(saiWebRoutes, "SystemSettingsManager", _FakeSystemSettingsManager, raising=False)
    monkeypatch.setattr(saiWebRoutes, "SensorSettingsManager", lambda *_a, **_k: _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root)))
    monkeypatch.setattr(saiWebRoutes, "SwitchSettingsManager", lambda *_a, **_k: _REAL_SWITCH_SETTINGS_MANAGER(str(switch_root)))
    monkeypatch.setattr(saiSwitchSettingsManager, "SwitchSettingsManager", lambda *_a, **_k: _REAL_SWITCH_SETTINGS_MANAGER(str(switch_root)))
    app = FastAPI()
    ingest = _FakeIngest()
    await saiWebRoutes.register_routes(app, _HubSettings(), _FakeNetMgr(), _FakeGcMgr(), ingest)
    return app, ingest, system_root, sensor_root, switch_root


@pytest.mark.asyncio
async def test_custom_theme_upload_and_list_routes(tmp_path, monkeypatch):
    app, _ingest, _system_root, _sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    image_buffer = io.BytesIO()
    Image.new("RGB", (640, 360), "#8bbf8b").save(image_buffer, "PNG")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        created = await client.post(
            "/api/themes",
            data={
                "section": "biodynamic",
                "name": "Moon Garden",
                "image_names": "Moonlit Beds",
                "palettes": "pale_water",
            },
            files={"images": ("moon-garden.png", image_buffer.getvalue(), "image/png")},
        )
        listed = await client.get("/api/themes", params={"section": "biodynamic"})

    assert created.status_code == 200
    payload = created.json()
    assert payload["theme"]["section"] == "biodynamic"
    assert payload["theme"]["images"][0]["name"] == "Moonlit Beds"
    assert payload["theme"]["images"][0]["selection"].startswith("custom:")
    assert listed.status_code == 200
    assert listed.json()["themes"][0]["name"] == "Moon Garden"
    assert list((tmp_path / "theme_assets").glob("*/*.webp"))


@pytest.mark.asyncio
async def test_bd_transition_test_endpoint_broadcasts_to_live_dashboards(
    tmp_path,
    monkeypatch,
):
    app, _ingest, _system_root, _sensor_root, _switch_root = await _build_app(
        tmp_path,
        monkeypatch,
    )

    class _CalendarService:
        @staticmethod
        def current_transition_sync():
            return {
                "transition_at": "2026-08-16T00:00:00-06:00",
                "sign": "Virgo",
                "element": "Earth",
                "plant_part": "Root",
                "color": "#e5b172",
                "accent": "#644817",
            }

    broadcasts = []

    async def _broadcast(payload):
        broadcasts.append(payload)

    app.state.biodynamic_calendar_service = _CalendarService()
    app.state.switch_broadcast = _broadcast

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/advanced/automations/test-bd-transition")

    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert len(broadcasts) == 1
    assert broadcasts[0]["type"] == "bd_transition"
    assert broadcasts[0]["test"] is True
    assert broadcasts[0]["from"]["sign"] == "Virgo"
    assert broadcasts[0]["to"]["plant_part"] == "Root"


@pytest.mark.asyncio
async def test_ota_package_browse_defaults_to_service_package_root(tmp_path, monkeypatch):
    package_root = tmp_path / "ota_packages"
    (package_root / "pkg-one").mkdir(parents=True)
    ota_service = saiWebRoutes.NodusOTAService(package_root=package_root)
    app, _ingest, _system_root, _sensor_root, _switch_root = await _build_app(
        tmp_path,
        monkeypatch,
        ota_service=ota_service,
    )

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"sec-fetch-site": "same-origin"},
    ) as client:
        res = await client.get("/api/nodus-ota/package/browse")

    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    folder = body["folder"]
    assert folder["path"] == str(package_root.resolve())
    assert {row["name"] for row in folder["directories"]} == {"pkg-one"}


async def _build_route_app_with_settings(tmp_path, monkeypatch, stored_settings: dict):
    _RouteFakeSaiSettings.STORED_SETTINGS = {
        section: dict(values or {})
        for section, values in (stored_settings or {}).items()
    }
    _RouteFakeSaiSettings.RESOLVED_ASTRAL = None
    monkeypatch.setattr(saiWebRoutes, "FastStats", _DummyFastStats)
    monkeypatch.setattr(saiWebRoutes, "saiSettings", _RouteFakeSaiSettings)
    app = FastAPI()
    ingest = _FakeIngest()
    await saiWebRoutes.register_routes(app, _HubSettings(), _FakeNetMgr(), _FakeGcMgr(), ingest)
    return app


def test_build_picow_settings_updates_uses_profile_and_mqtt(monkeypatch):
    monkeypatch.setattr(saiAddDevice, "resolve_pi_wifi_credentials", lambda: ("MyWiFi", "secret"))
    monkeypatch.setattr(saiAddDevice, "PI_HOSTNAME", "sensorius-main")

    updates = saiAddDevice.build_picow_settings_updates(
        {"broker": "broker.local"},
        {"TZ": "America/Denver", "TZ_OFFSET": -25200, "TZ_NAME": "MST"},
        "aqi-test",
    )

    assert {"section": "Network", "key": "SSID", "value": "MyWiFi"} in updates
    assert {"section": "Network", "key": "PASSWORD", "value": "secret"} in updates
    assert {"section": "Profile", "key": "ACTIVE_PROFILE", "value": "sensorius"} in updates
    assert {"section": "MQTT", "key": "BROKER", "value": "broker.local"} in updates
    assert not any(item["section"] == "Network" and item["key"] == "BROKER" for item in updates)


def test_build_picow_settings_updates_rewrites_ip_broker_to_hub_hostname(monkeypatch):
    monkeypatch.setattr(saiAddDevice, "resolve_pi_wifi_credentials", lambda: ("MyWiFi", "secret"))
    monkeypatch.setattr(saiAddDevice, "PI_HOSTNAME", "sensoria-hub-0")

    updates = saiAddDevice.build_picow_settings_updates(
        {"broker": "192.168.4.17"},
        {"TZ": "America/Denver", "TZ_OFFSET": -25200, "TZ_NAME": "MST"},
        "aqi-test",
    )

    assert {"section": "MQTT", "key": "BROKER", "value": "sensoria-hub-0.local"} in updates


def test_system_settings_template_has_astral_altitude_field():
    source = Path(__file__).resolve().parents[1] / "ui_templates" / "modals" / "system_settings.html"
    text = source.read_text(encoding="utf-8")

    assert 'class="field-grid-astral"' in text
    assert "{{ tr('Altitude') }} ({{ astral_altitude_unit | default('m') }})" in text
    assert 'id="astral_altitude" name="astral_altitude"' in text
    assert text.index('id="astral_lat"') < text.index('id="astral_lon"') < text.index('id="astral_altitude"')
    for removed_id in ("astral_sunrise", "astral_sunset", "astral_daylight", "astral_noon"):
        assert f'id="{removed_id}"' not in text


def test_system_settings_template_has_caelus_location_name_beside_timezone():
    source = Path(__file__).resolve().parents[1] / "ui_templates" / "modals" / "system_settings.html"
    text = source.read_text(encoding="utf-8")
    general_section = text[
        text.index('data-runtime-section="system-general"'):
        text.index('data-runtime-section="system-wifi"')
    ]

    assert '<label for="astral_location_name">Community/Location Name</label>' in general_section
    assert 'id="astral_location_name" name="astral_location_name"' in general_section
    assert general_section.index('id="tz"') < general_section.index('id="astral_location_name"')


def test_system_settings_template_has_weather_forecast_controls():
    source = Path(__file__).resolve().parents[1] / "ui_templates" / "modals" / "system_settings.html"
    text = source.read_text(encoding="utf-8")

    assert 'class="field-grid-network"' in text
    assert 'data-runtime-section="system-weather-forecast"' in text
    assert '<label for="weather_forecast_provider">{{ tr(\'Forecast Provider\') }}</label>' in text
    assert 'name="weather_forecast_provider"' in text
    assert '<option value="met_no"' in text
    assert '<option value="us"' in text
    assert '<option value="open_meteo"' in text
    assert '<option value="none"' in text
    assert 'name="weather_forecast_theme"' in text
    assert 'name="weather_forecast_sensor_id"' in text
    assert 'class="weather-forecast-controls"' in text
    assert 'id="weather_forecast_theme" style="--thumbnail-count:5"' in text
    for theme in ("pollinator", "garden", "island", "river", "desert"):
        assert f'name="weather_forecast_theme" value="{theme}"' in text
    assert "The forecast uses the Sensorius Astral location." not in text


def test_system_settings_display_has_conditional_gauge_size_and_theme_thumbnails():
    source = Path(__file__).resolve().parents[1] / "ui_templates" / "modals" / "system_settings.html"
    factory_settings = Path(__file__).resolve().parents[1] / "system_settings" / "factory" / "settings.toml"
    text = source.read_text(encoding="utf-8")
    factory_text = factory_settings.read_text(encoding="utf-8")
    display_section = text[
        text.index('data-runtime-section="system-display"'):
        text.index('data-runtime-section="system-general"')
    ]

    assert display_section.index('id="unit_system"') < display_section.index('id="metric_set"')
    assert display_section.index('id="metric_set"') < display_section.index('id="display_style"')
    assert display_section.index('id="display_style"') < display_section.index('id="gauge_size"')
    assert 'class="field-grid-stack display-settings-top-row"' in display_section
    assert 'id="gauge_size_field"' in display_section
    assert '<label for="unit_system">{{ tr(\'Units\') }}</label>' in display_section
    assert '<option value="Imperial"' in display_section
    assert '<option value="Metric"' in display_section
    assert '<label for="metric_set">{{ tr(\'Metric Set\') }}</label>' in display_section
    assert '<option value="Pick 6"' in display_section
    assert '<option value="All"' in display_section
    assert 'id="dashboard_background_theme"' in display_section
    assert "<summary>{{ tr('Sensorius Dashboard Theme') }}</summary>" in display_section
    assert '<legend class="theme-selector-legend">{{ tr(\'Sensorius Dashboard Theme\') }}</legend>' in display_section
    assert 'id="weather_forecast_theme"' in display_section
    assert "<summary>{{ tr('Caelus Theme') }}</summary>" in display_section
    assert '<legend class="theme-selector-legend">{{ tr(\'Caelus Theme\') }}</legend>' in display_section
    assert 'id="biodynamic_calendar_theme"' in display_section
    assert "<summary>{{ tr('Ponoma Calendar Theme') }}</summary>" in display_section
    assert '<legend class="theme-selector-legend">{{ tr(\'Ponoma Calendar Theme\') }}</legend>' in display_section
    for section in ('dashboard', 'caelus', 'calendar'):
        assert f'<details class="theme-section" data-runtime-section="display-{section}-theme">' in display_section
    assert display_section.count('<div class="theme-section-content">') == 4
    assert 'id="announcement_voice"' not in display_section
    assert '#setupPiModal .theme-section > summary {' in text
    assert '#setupPiModal .theme-section > summary::before {' in text
    assert '#setupPiModal .theme-section[open] > summary::before' in text
    assert 'text-align: left;' in text[
        text.index('#setupPiModal .theme-section > summary {'):
        text.index('#setupPiModal .theme-section > summary::-webkit-details-marker')
    ]
    assert display_section.count('style="--thumbnail-count:5"') == 3
    for theme in ("leaf", "root", "leaf_crop", "flower", "fruit"):
        assert f'name="dashboard_background_theme" value="{theme}"' in display_section
    for theme in ("auto", "garden_tools", "spring", "summer", "autumn", "winter"):
        assert f'name="biodynamic_calendar_theme" value="{theme}"' in display_section
    biodynamic_builtin = display_section[
        display_section.index('id="biodynamic_calendar_theme"'):
        display_section.index('{% for theme in custom_themes.biodynamic')
    ]
    assert biodynamic_builtin.count('class="thumbnail-option"><input type="radio" name="biodynamic_calendar_theme"') == 5
    assert display_section.count('open-custom-theme') == 3
    assert 'data-theme-section="sensorius"' in display_section
    assert 'data-theme-section="caelus"' in display_section
    assert 'data-theme-section="biodynamic"' in display_section
    assert "Automatic Season Rotation uses only the built-in seasonal themes." in text
    assert 'customThemeField("Image Selector", file)' in text
    assert 'customThemeField("Image", preview)' in text
    assert 'customThemeField("Palette Selector", palette)' in text
    assert 'customThemeField("Image Name", name)' in text
    assert 'remove.textContent = "Remove Image"' in text
    assert 'customThemeAddImage.textContent = "Add Image"' in text
    assert 'main.append(fileWrap, previewWrap, paletteWrap)' in text
    assert 'row.append(main, nameWrap, actions)' in text
    assert 'justify-content:space-between' in text
    assert '#setupPiModal .sai-system-dialog.custom-theme-dialog { width:min(54rem' in text
    assert '#setupPiModal .custom-theme-image-actions .custom-theme-remove-image { margin-left:auto; }' in text
    assert '#setupPiModal .custom-theme-dialog .sai-system-dialog-actions .button {' in text
    assert '#setupPiModal .custom-theme-dialog .sai-system-dialog-actions #custom-theme-create {' in text
    assert 'background:var(--dashboard-card-bg' in text
    assert 'background:var(--dashboard-dialog-panel' in text
    assert 'border:1px solid var(--dashboard-card-border' in text
    assert "Automatic Season Rotation" in display_section
    assert "Changes between Spring, Summer, Autumn, and Winter." not in display_section
    assert display_section.index('class="thumbnail-options"', display_section.index('id="biodynamic_calendar_theme"')) < display_section.index('class="biodynamic-auto-option"')
    assert display_section.index('id="dashboard_background_theme"') < display_section.index('id="weather_forecast_theme"')
    assert display_section.index('id="weather_forecast_theme"') < display_section.index('id="biodynamic_calendar_theme"')
    assert 'background_theme = "leaf"' in factory_text
    assert 'metric_set = "Pick 6"' in factory_text
    assert 'unit_system = "Imperial"' in factory_text
    assert 'biodynamic_calendar_theme = "garden_tools"' in factory_text
    assert 'THEME = "pollinator"' in factory_text
    assert 'if (ev?.target?.id === "display_style")' in text
    assert "updateGaugeSizeVisibility();" in text


def test_system_settings_sections_match_integration_accordions():
    source = Path(__file__).resolve().parents[1] / "ui_templates" / "modals" / "system_settings.html"
    text = source.read_text(encoding="utf-8")

    section_markup = 'class="integration-block system-section-block"'
    assert text.count(section_markup) == 6
    assert 'data-target="pane-system">{{ tr(\'General Settings\') }}</button>' in text
    assert '<h3 class="pane-title">{{ tr(\'General Settings\') }}</h3>' in text
    assert f'<details {section_markup} data-runtime-section="system-general">' in text
    assert f'<details {section_markup} id="nodus-wifi-section" data-runtime-section="system-wifi">' in text
    assert "<summary>{{ tr('Network Settings') }}</summary>" in text
    expected_order = (
        'data-runtime-section="system-astral"',
        'data-runtime-section="system-display"',
        'data-runtime-section="display-calendar-theme"',
        'data-runtime-section="system-general"',
        'data-runtime-section="system-wifi"',
        'data-runtime-section="system-notifications"',
        'data-runtime-section="notification-email"',
        'data-runtime-section="notification-announcements"',
        'data-runtime-section="system-weather-forecast"',
    )
    assert [text.index(item) for item in expected_order] == sorted(
        text.index(item) for item in expected_order
    )
    assert text.count('class="button blue btn-system-save"') == 6
    system_pane = text[text.index('<div class="settings-pane" id="pane-system">'):text.index('<div class="settings-pane" id="pane-automations"')]
    assert 'class="button black btn-back-system">Dashboard</button>' not in system_pane
    assert system_pane.count('class="pane-footer section-action-footer"') == 7
    assert 'class="pane-footer pane-global-footer"' not in system_pane
    assert 'id="btn-system-save"' not in text


def test_notification_subsection_titles_are_left_aligned():
    source = Path(__file__).resolve().parents[1] / "ui_templates" / "modals" / "system_settings.html"
    text = source.read_text(encoding="utf-8")

    assert "#setupPiModal .notification-subsection > summary {" in text
    assert "  text-align: left;" in text
    assert "#setupPiModal .notification-subsection > summary::before {" in text


def test_notifications_has_one_email_action_row():
    source = Path(__file__).resolve().parents[1] / "ui_templates" / "modals" / "system_settings.html"
    text = source.read_text(encoding="utf-8")

    email_section = text[
        text.index('data-runtime-section="notification-email"'):
        text.index('data-runtime-section="notification-announcements"')
    ]
    assert "<summary>Notification Rules</summary>" not in email_section
    assert 'class="pane-footer section-action-footer"' in email_section
    assert 'class="button black btn-back-system">Dashboard</button>' not in email_section
    assert 'class="button blue btn-system-save">Save</button>' in email_section
    assert 'class="email-grid-two email-server-grid"' in email_section
    assert 'class="email-port-security-grid"' in email_section
    assert email_section.index('for="email_smtp_host"') < email_section.index('class="email-port-security-grid"')
    assert email_section.index('for="email_smtp_port"') < email_section.index('for="email_security"')
    assert email_section.index('for="email_security"') < email_section.index('for="email_username"')


def test_system_settings_template_uses_compact_field_spacing():
    source = Path(__file__).resolve().parents[1] / "ui_templates" / "modals" / "system_settings.html"
    text = source.read_text(encoding="utf-8")

    assert "#setupPiModal .field-stack {\n  display: flex;\n  flex-direction: column;\n  gap: .16rem;" in text
    assert "#setupPiModal .field-stack label {\n  font-weight: 600;\n  margin: 0;\n  line-height: 1.1;" in text
    assert "min-height: 2.72rem;" in text
    assert "gap: .5rem .9rem;" in text


def test_system_settings_weewx_pane_omits_inline_mqtt_instructions():
    source = Path(__file__).resolve().parents[1] / "ui_templates" / "modals" / "system_settings.html"
    text = source.read_text(encoding="utf-8")

    assert "id=\"pane-integrations\"" in text
    integrations_pane = text[text.index('id="pane-integrations"'):text.index('id="pane-locations"')]
    assert integrations_pane.count('class="integration-block"') == 3
    assert "id=\"weewx-conf-example\"" not in text
    assert "Configure the WeeWX MQTT extension" not in text
    assert "[StdRESTful]" not in text


def test_system_settings_titlebar_close_button_closes_modal():
    source = Path(__file__).resolve().parents[1] / "ui_templates" / "modals" / "system_settings.html"
    text = source.read_text(encoding="utf-8")

    assert '>Dashboard</button>' not in text
    assert 'class="settings-title-close btn-back-system"' in text
    assert 'classList.contains("btn-back-system")) {\n      if (document.getElementById("pane-add")' in text
    assert "      goHomeFromSettings();\n    }" in text


def test_system_settings_save_applies_dashboard_weather_forecast_change():
    source = Path(__file__).resolve().parents[1] / "ui_templates" / "modals" / "system_settings.html"
    text = source.read_text(encoding="utf-8")

    assert "function applyDashboardWeatherForecastChange" in text
    assert "body.get(\"weather_forecast_provider\")" in text
    assert "window.loadWeatherForecast(true)" in text
    assert "window.location.reload()" in text


def test_system_settings_save_serializes_only_clicked_section():
    source = Path(__file__).resolve().parents[1] / "ui_templates" / "modals" / "system_settings.html"
    text = source.read_text(encoding="utf-8")

    assert 'saveButton?.closest(".system-section-block")' in text
    assert "const body = sectionFormBody(section);" in text
    assert 'section.querySelectorAll("input[name], select[name], textarea[name]")' in text
    assert "new URLSearchParams(new FormData(form))" not in text
    assert 'classList.contains("btn-system-save")' in text
    assert "saveSystemSettings(ev.target);" in text


def test_system_settings_save_tolerates_absent_notification_rule_editor():
    source = Path(__file__).resolve().parents[1] / "ui_templates" / "modals" / "system_settings.html"
    text = source.read_text(encoding="utf-8")

    declaration = 'const notificationRulesInput = document.getElementById("notification_rules_json");'
    assert declaration in text
    assert text.index(declaration) < text.index("function syncNotificationRulesInput()")
    assert "if (!notificationRulesInput || !notificationRuleList) return;" in text


def test_remove_device_success_reloads_dashboard():
    root = Path(__file__).resolve().parents[1] / "ui_templates" / "modals"
    system_settings = (root / "system_settings.html").read_text(encoding="utf-8")
    standalone_remove = (root / "system_remove_device.html").read_text(encoding="utf-8")

    shared_remove = (root / "_remove_device_script.html").read_text(encoding="utf-8")
    for text in (system_settings, standalone_remove):
        assert '{% include "modals/_remove_device_script.html" %}' in text
    assert "window.location.reload()" in shared_remove
    assert "Removed ${targetLabel}. Reloading dashboard..." in shared_remove
    assert "Failed to remove ${targetLabel}:" in shared_remove

    assert 'class="status-text sai-live-status" id="remove-device-status" aria-live="polite"' in system_settings
    assert 'class="sai-live-status"\n         aria-live="polite"' in standalone_remove


@pytest.mark.asyncio
async def test_submit_pi_setup_saves_voice_and_independent_speech_dialect(tmp_path, monkeypatch):
    app = await _build_route_app_with_settings(tmp_path, monkeypatch, {
        "Announcements": {"VOICE": "off"}, "Display": {"language_mode": "english"},
    })
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        rejected = await client.post("/submit-pi-setup", data={
            "announcement_voice": "male", "announcement_dialect": "unknown",
        })
        assert rejected.status_code == 400
        assert _RouteFakeSaiSettings.STORED_SETTINGS["Announcements"] == {"VOICE": "off"}
        saved = await client.post("/submit-pi-setup", data={
            "announcement_voice": "female", "announcement_dialect": "id-ID",
        })
    assert saved.status_code == 303
    assert _RouteFakeSaiSettings.STORED_SETTINGS["Announcements"] == {"VOICE": "female", "DIALECT": "id-ID"}
    assert _RouteFakeSaiSettings.STORED_SETTINGS["Display"]["language_mode"] == "english"


@pytest.mark.asyncio
async def test_submit_pi_setup_blank_astral_fields_clear_saved_astral_location(tmp_path, monkeypatch):
    app = await _build_route_app_with_settings(
        tmp_path,
        monkeypatch,
        {
            "Astral": {
                "LATITUDE": "40.015000",
                "LONGITUDE": "-105.270500",
                "ALTITUDE": "1624.00",
                "TIMEZONE": "America/Denver",
            }
        },
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/submit-pi-setup",
            data={
                "broker": "",
                "tz": "America/Denver",
                "httpport": "8000",
                "astral_lat": "",
                "astral_lon": "",
                "astral_altitude": "",
                "gauge_size": "medium",
                "display_style": "grid",
            },
            follow_redirects=False,
        )

    assert res.status_code == 303
    stored = _RouteFakeSaiSettings.STORED_SETTINGS
    assert stored["Astral"]["LATITUDE"] == ""
    assert stored["Astral"]["LONGITUDE"] == ""
    assert stored["Astral"]["ALTITUDE"] == ""
    assert stored["Astral"]["TIMEZONE"] == ""
    assert stored["Astral"]["SOURCE"] == ""
    assert stored["Astral"]["PROVIDER"] == ""


@pytest.mark.asyncio
async def test_submit_pi_setup_blank_astral_fields_auto_detects_when_available(tmp_path, monkeypatch):
    app = await _build_route_app_with_settings(
        tmp_path,
        monkeypatch,
        {
            "Astral": {
                "LATITUDE": "40.015000",
                "LONGITUDE": "-105.270500",
                "TIMEZONE": "America/Denver",
            }
        },
    )
    _RouteFakeSaiSettings.RESOLVED_ASTRAL = {
        "lat": 39.7392,
        "lon": -104.9903,
        "tz": "America/Denver",
        "source": "ip",
        "provider": "ipapi.co",
    }

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/submit-pi-setup",
            data={
                "broker": "",
                "tz": "America/Denver",
                "httpport": "8000",
                "astral_lat": "",
                "astral_lon": "",
                "gauge_size": "medium",
                "display_style": "grid",
            },
            headers={"Accept": "application/json", "X-Requested-With": "XMLHttpRequest"},
            follow_redirects=False,
        )

    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    assert body["astral"] == {
        "ok": True,
        "source": "ip",
        "provider": "ipapi.co",
        "error": "",
        "lat": 39.7392,
        "lon": -104.9903,
        "tz": "America/Denver",
    }
    assert "re-detected" in body["message"]
    stored = _RouteFakeSaiSettings.STORED_SETTINGS
    assert stored["Astral"]["LATITUDE"] == "39.739200"
    assert stored["Astral"]["LONGITUDE"] == "-104.990300"
    assert stored["Astral"]["TIMEZONE"] == "America/Denver"
    assert stored["Astral"]["SOURCE"] == "ip"
    assert stored["Astral"]["PROVIDER"] == "ipapi.co"


@pytest.mark.asyncio
async def test_submit_pi_setup_partial_blank_astral_fields_return_error(tmp_path, monkeypatch):
    app = await _build_route_app_with_settings(
        tmp_path,
        monkeypatch,
        {
            "Astral": {
                "LATITUDE": "40.015000",
                "LONGITUDE": "-105.270500",
                "ALTITUDE": "1624.00",
                "TIMEZONE": "America/Denver",
            }
        },
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/submit-pi-setup",
            data={
                "broker": "",
                "tz": "America/Denver",
                "httpport": "8000",
                "astral_lat": "",
                "astral_lon": "-105.270500",
                "astral_altitude": "1600",
                "gauge_size": "medium",
                "display_style": "grid",
            },
            follow_redirects=False,
        )

    assert res.status_code == 400
    stored = _RouteFakeSaiSettings.STORED_SETTINGS
    assert stored["Astral"]["LATITUDE"] == "40.015000"
    assert stored["Astral"]["LONGITUDE"] == "-105.270500"
    assert stored["Astral"]["ALTITUDE"] == "1624.00"
    assert stored["Astral"]["TIMEZONE"] == "America/Denver"


@pytest.mark.asyncio
async def test_submit_pi_setup_persists_astral_altitude(tmp_path, monkeypatch):
    app = await _build_route_app_with_settings(tmp_path, monkeypatch, {})

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/submit-pi-setup",
            data={
                "broker": "",
                "tz": "America/Denver",
                "httpport": "8000",
                "astral_lat": "40.015",
                "astral_lon": "-105.2705",
                "astral_altitude": "1624",
                "gauge_size": "medium",
                "display_style": "grid",
            },
            follow_redirects=False,
        )

    assert res.status_code == 303
    stored = _RouteFakeSaiSettings.STORED_SETTINGS
    assert stored["Astral"]["LATITUDE"] == "40.015000"
    assert stored["Astral"]["LONGITUDE"] == "-105.270500"
    assert stored["Astral"]["ALTITUDE"] == "1624.00"
    assert stored["Astral"]["TIMEZONE"] == "America/Denver"
    assert stored["Astral"]["SOURCE"] == "manual"
    assert stored["Astral"]["PROVIDER"] == ""


@pytest.mark.asyncio
async def test_submit_pi_setup_persists_optional_caelus_location_name(tmp_path, monkeypatch):
    app = await _build_route_app_with_settings(
        tmp_path,
        monkeypatch,
        {
            "Time": {"TZ": "America/Denver", "TZ_OFFSET": -21600, "TZ_NAME": "MDT"},
            "Astral": {"LOCATION_NAME": "Old Location"},
        },
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/submit-pi-setup",
            data={"tz": "America/Denver", "astral_location_name": "Silver City"},
            headers={"Accept": "application/json", "X-Requested-With": "XMLHttpRequest"},
        )

    assert res.status_code == 200
    stored = _RouteFakeSaiSettings.STORED_SETTINGS
    assert stored["Astral"]["LOCATION_NAME"] == "Silver City"
    assert stored["Time"]["TZ"] == "America/Denver"


@pytest.mark.asyncio
async def test_submit_pi_setup_ajax_returns_json_success(tmp_path, monkeypatch):
    app = await _build_route_app_with_settings(tmp_path, monkeypatch, {})

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/submit-pi-setup",
            data={
                "broker": "",
                "tz": "America/Denver",
                "httpport": "8000",
                "astral_lat": "",
                "astral_lon": "",
                "gauge_size": "medium",
                "display_style": "grid",
            },
            headers={"Accept": "application/json", "X-Requested-With": "XMLHttpRequest"},
            follow_redirects=False,
        )

    assert res.status_code == 200
    assert res.json()["ok"] is True


@pytest.mark.asyncio
async def test_submit_pi_setup_persists_sensornetwork_tls_and_mqtt_port(tmp_path, monkeypatch):
    app = await _build_route_app_with_settings(tmp_path, monkeypatch, {})

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/submit-pi-setup",
            data={
                "broker": "hub.local",
                "tz": "America/Denver",
                "httpport": "8000",
                "mqttport": "8883",
                "sensornetwork_use_tls": "on",
                "astral_lat": "",
                "astral_lon": "",
                "gauge_size": "medium",
                "display_style": "grid",
            },
            follow_redirects=False,
        )

    assert res.status_code == 303
    stored = _RouteFakeSaiSettings.STORED_SETTINGS
    assert stored["SensorNetwork"]["BROKER"] == "hub.local"
    assert stored["SensorNetwork"]["MQTTPORT"] == 8883
    assert stored["SensorNetwork"]["USE_TLS"] is True


@pytest.mark.asyncio
async def test_submit_pi_setup_persists_weather_forecast_provider(tmp_path, monkeypatch):
    app = await _build_route_app_with_settings(tmp_path, monkeypatch, {})

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/submit-pi-setup",
            data={
                "broker": "",
                "tz": "America/Denver",
                "httpport": "8000",
                "astral_lat": "",
                "astral_lon": "",
                "gauge_size": "medium",
                "display_style": "grid",
                "weather_forecast_provider": "open_meteo",
                "weather_forecast_theme": "desert",
                "weather_forecast_sensor_id": "nodus-weather",
            },
            follow_redirects=False,
        )

    assert res.status_code == 303
    stored = _RouteFakeSaiSettings.STORED_SETTINGS
    assert stored["WeatherForecast"]["PROVIDER"] == "open_meteo"
    assert stored["WeatherForecast"]["THEME"] == "desert"
    assert stored["WeatherForecast"]["CURRENT_SENSOR_ID"] == "nodus-weather"


@pytest.mark.asyncio
async def test_submit_pi_setup_display_section_does_not_write_other_sections(tmp_path, monkeypatch):
    initial = {
        "Network": {"HTTPPORT": 8123},
        "SensorNetwork": {"BROKER": "hub.local", "MQTTPORT": 8883, "USE_TLS": True},
        "Time": {"TZ": "America/Denver", "TZ_OFFSET": -21600, "TZ_NAME": "MDT"},
        "Astral": {
            "LATITUDE": "40.015000",
            "LONGITUDE": "-105.270500",
            "ALTITUDE": "1624.00",
            "TIMEZONE": "America/Denver",
            "SOURCE": "manual",
            "PROVIDER": "",
        },
        "Display": {"gauge_size": "Small", "display_style": "Gauge"},
        "WeatherForecast": {"PROVIDER": "open_meteo", "THEME": "desert", "CURRENT_SENSOR_ID": "weather-one"},
    }
    app = await _build_route_app_with_settings(tmp_path, monkeypatch, initial)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/submit-pi-setup",
            data={"gauge_size": "Large", "display_style": "Graph24hr"},
            headers={"Accept": "application/json", "X-Requested-With": "XMLHttpRequest"},
        )

    assert res.status_code == 200
    stored = _RouteFakeSaiSettings.STORED_SETTINGS
    assert stored["Display"] == {"gauge_size": "Large", "display_style": "Graph24hr"}
    for section in ("Network", "SensorNetwork", "Time", "Astral", "WeatherForecast"):
        assert stored[section] == initial[section]


@pytest.mark.asyncio
async def test_submit_pi_setup_persists_metric_set_and_independent_background_themes(tmp_path, monkeypatch):
    app = await _build_route_app_with_settings(
        tmp_path,
        monkeypatch,
        {"Display": {"gauge_size": "Small", "display_style": "Gauge", "background_theme": "leaf"}},
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/submit-pi-setup",
            data={
                "gauge_size": "Large",
                "display_style": "Gauge",
                "metric_set": "All",
                "unit_system": "Metric",
                "dashboard_background_theme": "flower",
                "biodynamic_calendar_theme": "autumn",
            },
            headers={"Accept": "application/json", "X-Requested-With": "XMLHttpRequest"},
        )

    assert res.status_code == 200
    assert _RouteFakeSaiSettings.STORED_SETTINGS["Display"] == {
        "gauge_size": "Large",
        "display_style": "Gauge",
        "metric_set": "All",
        "unit_system": "Metric",
        "background_theme": "flower",
        "biodynamic_calendar_theme": "autumn",
    }


@pytest.mark.asyncio
async def test_submit_pi_setup_rejects_unsupported_metric_set(tmp_path, monkeypatch):
    initial = {"Display": {"metric_set": "Pick 6"}}
    app = await _build_route_app_with_settings(tmp_path, monkeypatch, initial)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/submit-pi-setup",
            data={"metric_set": "Everything"},
            headers={"Accept": "application/json", "X-Requested-With": "XMLHttpRequest"},
        )

    assert res.status_code == 400
    assert _RouteFakeSaiSettings.STORED_SETTINGS == initial


@pytest.mark.asyncio
async def test_submit_pi_setup_rejects_unsupported_unit_system(tmp_path, monkeypatch):
    initial = {"Display": {"unit_system": "Imperial"}}
    app = await _build_route_app_with_settings(tmp_path, monkeypatch, initial)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/submit-pi-setup",
            data={"unit_system": "Native"},
            headers={"Accept": "application/json", "X-Requested-With": "XMLHttpRequest"},
        )

    assert res.status_code == 400
    assert _RouteFakeSaiSettings.STORED_SETTINGS == initial


@pytest.mark.asyncio
async def test_submit_pi_setup_astral_section_uses_saved_timezone_without_writing_other_sections(tmp_path, monkeypatch):
    initial = {
        "Network": {"HTTPPORT": 8123},
        "SensorNetwork": {"BROKER": "hub.local"},
        "Time": {"TZ": "America/Denver", "TZ_OFFSET": -21600, "TZ_NAME": "MDT"},
        "Astral": {"LATITUDE": "", "LONGITUDE": "", "ALTITUDE": ""},
        "Display": {"gauge_size": "Small", "display_style": "Gauge"},
    }
    app = await _build_route_app_with_settings(tmp_path, monkeypatch, initial)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/submit-pi-setup",
            data={"astral_lat": "39.7392", "astral_lon": "-104.9903", "astral_altitude": "1609"},
            headers={"Accept": "application/json", "X-Requested-With": "XMLHttpRequest"},
        )

    assert res.status_code == 200
    stored = _RouteFakeSaiSettings.STORED_SETTINGS
    assert stored["Astral"]["LATITUDE"] == "39.739200"
    assert stored["Astral"]["LONGITUDE"] == "-104.990300"
    assert stored["Astral"]["ALTITUDE"] == "1609.00"
    assert stored["Astral"]["TIMEZONE"] == "America/Denver"
    for section in ("Network", "SensorNetwork", "Time", "Display"):
        assert stored[section] == initial[section]


@pytest.mark.asyncio
async def test_advanced_database_save_writes_only_retention_setting(tmp_path, monkeypatch):
    monkeypatch.setattr(saiWebRoutes, "PROJECT_ROOT", tmp_path)
    monkeypatch.setenv("SENSORIUS_DB_RETENTION_DAYS", "90")
    env_path = tmp_path / ".env"
    env_path.write_text(
        "SENSORIUS_LOG_LEVEL=WARNING\n"
        "SENSORIUS_FILE_LOG=true\n"
        "SENSORIUS_DEBUG_MODULES=saiDataLogger\n"
        "SENSORIUS_DB_RETENTION_DAYS=90\n"
        "SENSORIUS_AUTOSTART_SCOPE=user\n"
        "SENSORIUS_AUTOSTART_ENABLED=false\n",
        encoding="utf-8",
    )
    app = await _build_route_app_with_settings(tmp_path, monkeypatch, {})

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post("/advanced/save", json={"db_retention_days": 120})

    assert res.status_code == 200
    saved_env = env_path.read_text(encoding="utf-8")
    assert "SENSORIUS_DB_RETENTION_DAYS=120" in saved_env
    assert "SENSORIUS_LOG_LEVEL=WARNING" in saved_env
    assert "SENSORIUS_FILE_LOG=true" in saved_env
    assert "SENSORIUS_DEBUG_MODULES=saiDataLogger" in saved_env
    assert "SENSORIUS_AUTOSTART_SCOPE=user" in saved_env
    assert "SENSORIUS_AUTOSTART_ENABLED=false" in saved_env


@pytest.mark.asyncio
async def test_archive_routes_keep_internal_failure_details_out_of_responses(tmp_path, monkeypatch):
    from sensorius import saiArchiveSftp

    def reject_settings(*_args):
        raise ValueError("Internal archive settings detail")

    def reject_transfer(_destination):
        raise OSError("Internal SFTP transport detail")

    def reject_snapshot():
        raise OSError("Internal snapshot detail")

    def reject_env_write(self, *args, **kwargs):
        if self.name == ".env":
            raise OSError("Internal environment write detail")
        return write_text(self, *args, **kwargs)

    monkeypatch.setattr(saiWebRoutes, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(_RouteFakeSaiSettings, "DEFAULT_BASE_DIR", str(tmp_path / "system_settings"))
    app = await _build_route_app_with_settings(tmp_path, monkeypatch, {})
    logger = app.state.runtime_services.data_logger
    monkeypatch.setattr(logger, "archives", SimpleNamespace(configure=reject_settings), raising=False)
    monkeypatch.setattr(logger, "create_database_archive", reject_snapshot, raising=False)
    monkeypatch.setattr(logger, "archive_and_create_new_database", reject_snapshot, raising=False)
    monkeypatch.setattr(saiArchiveSftp, "test_destination", reject_transfer)
    write_text = Path.write_text
    monkeypatch.setattr(Path, "write_text", reject_env_write)
    destination = "sftp://backup@server.example/history"

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers={"Sec-Fetch-Site": "same-origin"},
    ) as client:
        save = await client.post("/advanced/save", json={
            "auto_archive": True, "archive_sftp_enabled": True, "archive_sftp_url": destination,
        })
        transfer = await client.post("/advanced/database/test-sftp", json={"destination": destination})
        env_write = await client.post("/advanced/save", json={"db_retention_days": 120})
        snapshot = await client.post("/advanced/database/archive")
        renew = await client.post("/new-database", data={"confirm": "true"})

    assert save.status_code == 400
    assert save.json() == {"error": saiArchiveSftp.DESTINATION_ERROR}
    assert transfer.status_code == 400
    assert "Internal SFTP transport detail" not in transfer.text
    assert "See the Sensorius log for details." in transfer.json()["error"]
    assert env_write.status_code == 500
    assert env_write.json() == {"error": "env_write_failed"}
    assert snapshot.status_code == 500
    assert snapshot.json() == {"ok": False, "error": "archive_failed"}
    assert renew.status_code == 500
    assert "Internal snapshot detail" not in renew.text
    assert "See the Sensorius log for details." in renew.text


@pytest.mark.asyncio
async def test_archive_synced_folder_save_and_local_picker(tmp_path, monkeypatch):
    monkeypatch.setenv("SAI_WEB_API_KEY", "archive-picker-test")
    app = await _build_route_app_with_settings(tmp_path, monkeypatch, {})
    folder = str(tmp_path / "synced archives")
    configured = []

    def configure(enabled, sftp, url, *, mode, folder):
        configured.append((enabled, sftp, url, mode, folder))

    monkeypatch.setattr(saiWebRoutes, "folder_picker_available", lambda: True)
    monkeypatch.setattr(saiWebRoutes, "choose_host_folder", lambda: folder)
    monkeypatch.setattr(app.state.runtime_services.data_logger, "archives",
                        SimpleNamespace(configure=configure), raising=False)
    path = "/advanced/database/choose-folder"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as client:
        picked = await client.post(path, json={}, headers={"Sec-Fetch-Site": "same-origin"})
        assert picked.status_code == 200
        assert picked.json() == {"folder": folder}
        cross_origin = await client.post(path, json={}, headers={
            "Origin": "https://different.example", "X-API-Key": "archive-picker-test",
        })
        assert cross_origin.status_code == 403
        saved = await client.post("/advanced/save", headers={"Sec-Fetch-Site": "same-origin"}, json={
            "auto_archive": True, "archive_destination": "folder", "archive_folder_path": folder,
            "archive_sftp_url": "",
        })
        assert saved.status_code == 200
        assert configured == [(True, False, "", "folder", folder)]

    transport = ASGITransport(app=app, client=("192.0.2.1", 12345))
    async with AsyncClient(transport=transport, base_url="http://localhost") as client:
        remote = await client.post(path, json={}, headers={"Sec-Fetch-Site": "same-origin"})
        assert remote.status_code == 403


def test_advanced_save_builds_payload_from_clicked_section_only():
    source = Path(__file__).resolve().parents[1] / "ui_templates" / "modals" / "system_settings.html"
    text = source.read_text(encoding="utf-8")

    assert 'saveButton?.closest(".advanced-section")' in text
    assert 'section.id === "adv-section-startup"' in text
    assert 'section.id === "adv-section-database"' in text
    assert 'section.id === "adv-section-debug"' in text
    assert "saveAdvancedSettings(ev.target);" in text


def test_sensor_and_switch_save_forms_are_scoped_to_settings_panes():
    modal_root = Path(__file__).resolve().parents[1] / "ui_templates" / "modals"
    sensor_text = (modal_root / "sensor_settings.html").read_text(encoding="utf-8")
    switch_text = (modal_root / "switch_settings.html").read_text(encoding="utf-8")

    sensor_settings_pane = sensor_text[
        sensor_text.index('id="sensor-settings-pane"'):sensor_text.index('id="sensor-calibration-pane"')
    ]
    assert 'action="/submit-sensor-settings"' in sensor_settings_pane
    assert 'new URLSearchParams(new FormData(form))' in sensor_text
    assert sensor_text.index("</form>") < sensor_text.index('id="sensor-calibration-pane"')

    switch_settings_pane = switch_text[
        switch_text.index('id="switchSettingsPane"'):switch_text.index('id="switchStatisticsPane"')
    ]
    assert 'action="/submit-switch-settings"' in switch_settings_pane
    assert switch_text.index("</form>") < switch_text.index('id="switchStatisticsPane"')


@pytest.mark.asyncio
async def test_submit_homeassistant_settings_persists_enabled_tls_and_port(tmp_path, monkeypatch):
    app = await _build_route_app_with_settings(tmp_path, monkeypatch, {})

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/submit-homeassistant-settings",
            json={
                "enabled": True,
                "use_tls": True,
                "broker": "homeassistant.local",
                "port": 8883,
                "username": "ha-user",
                "password": "secret",
            },
            follow_redirects=False,
        )

    assert res.status_code == 200
    stored = _RouteFakeSaiSettings.STORED_SETTINGS
    assert stored["HomeAssistant"]["ENABLED"] is True
    assert stored["HomeAssistant"]["USE_TLS"] is True
    assert stored["HomeAssistant"]["HA_BROKER"] == "homeassistant.local"
    assert stored["HomeAssistant"]["HA_MQTTPORT"] == 8883
    assert stored["HomeAssistant"]["HA_USERNAME"] == "ha-user"
    assert stored["HomeAssistant"]["HA_PASSWORD"] == "secret"


@pytest.mark.asyncio
async def test_submit_farmos_settings_persists_enabled_and_verify_tls(tmp_path, monkeypatch):
    app = await _build_route_app_with_settings(tmp_path, monkeypatch, {})

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/submit-farmos-settings",
            json={
                "enabled": True,
                "verify_tls": False,
                "base_url": "https://farm.example.com",
                "access_token": "token",
                "client_id": "farm",
                "client_secret": "client-secret",
                "username": "farm-user",
                "password": "farm-pass",
                "log_bundle": "observation",
            },
            follow_redirects=False,
        )

    assert res.status_code == 200
    stored = _RouteFakeSaiSettings.STORED_SETTINGS
    assert stored["FarmOS"]["ENABLED"] is True
    assert stored["FarmOS"]["VERIFY_TLS"] is False
    assert stored["FarmOS"]["BASE_URL"] == "https://farm.example.com"
    assert stored["FarmOS"]["ACCESS_TOKEN"] == "token"
    assert stored["FarmOS"]["CLIENT_ID"] == "farm"
    assert stored["FarmOS"]["CLIENT_SECRET"] == "client-secret"
    assert stored["FarmOS"]["USERNAME"] == "farm-user"
    assert stored["FarmOS"]["PASSWORD"] == "farm-pass"
    assert stored["FarmOS"]["LOG_BUNDLE"] == "observation"


@pytest.mark.asyncio
async def test_submit_sensor_settings_ajax_returns_json_success(tmp_path, monkeypatch):
    app, _ingest, _system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "apvpd-test123",
        {
            "Sensor": {
                "TYPE": "local",
                "DEVICE": "aqi",
                "SENSOR_ID": "apvpd-test123",
                "LOCATION": "Old Room",
            },
            "Display": {"METRIC_1": "Temperature"},
        },
    )
    app.state.route_state.sensor_locations["apvpd-test123"] = (float("inf"), "Old Room")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/submit-sensor-settings",
            data={"sensor_id": "apvpd-test123", "location": "Grow Tent"},
            headers={"Accept": "application/json", "X-Requested-With": "XMLHttpRequest"},
            follow_redirects=False,
        )

    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    assert body["sensor_id"] == "apvpd-test123"
    saved = sensor_mgr.load("apvpd-test123")
    assert saved["Sensor"]["LOCATION"] == "Grow Tent"
    assert saved["Display"]["METRIC_1"] == "Temperature"
    assert "apvpd-test123" not in app.state.route_state.sensor_locations


@pytest.mark.asyncio
async def test_submit_switch_settings_ajax_returns_json_success(tmp_path, monkeypatch):
    app, _ingest, _system_root, _sensor_root, switch_root = await _build_app(tmp_path, monkeypatch)
    switch_mgr = _REAL_SWITCH_SETTINGS_MANAGER(str(switch_root))
    switch_mgr.save(
        "switch-1",
        {
            "Switch": {
                "TYPE": "local",
                "SWITCH_LOCATION": "Old Room",
                "SWITCH_1_LABEL": "Fan",
            }
        },
    )
    controller = SimpleNamespace(switch_id="switch-1", location="Old Room")
    app.state.switch_controllers = app.state.runtime_services.switch_controllers = {"switch-1": controller}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/submit-switch-settings",
            data={"switch_id": "switch-1", "location": "Grow Tent", "SWITCH_1_LABEL": "Fan"},
            headers={"Accept": "application/json", "X-Requested-With": "XMLHttpRequest"},
            follow_redirects=False,
        )

    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    assert body["switch_id"] == "switch-1"
    saved = switch_mgr.load("switch-1")
    assert saved["Switch"]["SWITCH_LOCATION"] == "Grow Tent"
    assert saved["Switch"]["SWITCH_1_LABEL"] == "Fan"
    assert controller.location == "Grow Tent"


def test_location_save_surfaces_reload_existing_dashboard_layout():
    root = Path(__file__).resolve().parents[1]
    sensor_script = (root / "ui_static" / "js" / "sensor_settings_modal.js").read_text(encoding="utf-8")
    switch_template = (root / "ui_templates" / "modals" / "switch_settings.html").read_text(encoding="utf-8")
    system_template = (root / "ui_templates" / "modals" / "system_settings.html").read_text(encoding="utf-8")
    legacy_locations = (root / "ui_templates" / "modals" / "system_device_locations.html").read_text(encoding="utf-8")

    assert "savedLocation !== initialLocation" in sensor_script
    assert "savedLocation !== initialLocation" in switch_template
    assert 'input.dataset.originalLocation = (dev.location || "").trim();' in system_template
    assert "window.setTimeout(() => window.location.reload(), 400);" in system_template
    assert "window.setTimeout(() => window.location.reload(), 400);" in legacy_locations


@pytest.mark.asyncio
async def test_submit_sensor_settings_pushes_sensor_and_display_updates_for_nodus(tmp_path, monkeypatch):
    app, ingest, system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "apvpd-test123",
        {
            "Sensor": {
                "TYPE": "nodus",
                "DEVICE": "aqi",
                "SENSOR_ID": "apvpd-test123",
                "LOCATION": "Old Room",
            },
            "Display": {"METRIC_1": "Old"},
        },
    )
    _write_system_settings(system_root, "apvpd-test123", "apvpd-test123")
    ingest.published_json.clear()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/submit-sensor-settings",
            data={
                "sensor_id": "apvpd-test123",
                "sensor_id_field": "apvpd-test123",
                "device": "aqi",
                "location": "Grow Tent",
                "metric_tile_style": "Brass",
                "metric_1": "Temperature",
                "metric_2": "Humidity",
                "metric_3": "PM2.5",
                "metric_4": "",
                "metric_5": "",
                "metric_6": "",
                "display_style_1": "Graph24hr",
                "display_style_2": "Gauge",
                "display_style_3": "Graph6hr",
                "display_style_4": "Gauge",
                "display_style_5": "Gauge",
                "display_style_6": "Gauge",
            },
        )

    assert sensor_mgr.get_metric_tile_style("apvpd-test123") == "Brass"
    assert res.status_code == 303
    assert len(ingest.published_json) == 13
    assert all(len((((row.get("payload") or {}).get("payload") or {}).get("updates") or [])) == 1 for row in ingest.published_json)
    posted = [
        update
        for row in ingest.published_json
        for update in (((row.get("payload") or {}).get("payload") or {}).get("updates") or [])
    ]
    assert any(p["section"] == "Sensor" and p["key"] == "LOCATION" and p["value"] == "Grow Tent" for p in posted)
    assert any(p["section"] == "Display" and p["key"] == "METRIC_1" and p["value"] == "Temperature" for p in posted)
    assert any(p["section"] == "Display" and p["key"] == "METRIC_2" and p["value"] == "Humidity" for p in posted)
    assert any(p["section"] == "Display" and p["key"] == "METRIC_3" and p["value"] == "PM2.5" for p in posted)
    assert any(p["section"] == "Display" and p["key"] == "METRIC_4" and p["value"] == "" for p in posted)
    assert any(p["section"] == "Display" and p["key"] == "METRIC_5" and p["value"] == "" for p in posted)
    assert any(p["section"] == "Display" and p["key"] == "METRIC_6" and p["value"] == "" for p in posted)
    assert any(p["section"] == "Display.Style" and p["key"] == "METRIC_1" and p["value"] == "Graph24hr" for p in posted)
    assert any(p["section"] == "Display.Style" and p["key"] == "METRIC_3" and p["value"] == "Graph6hr" for p in posted)
    assert not any(p["section"] == "Sensor" and p["key"] == "DEVICE" for p in posted)
    assert not any(p["section"] == "Sensor" and p["key"] == "SENSOR_ID" for p in posted)
    assert any(p.get("name") == "sensor_i2c.toml" for p in posted)
    assert not any(p["key"] == "METRIC_TILE_STYLE" for p in posted)
    assert ingest.refreshed == []
    saved = sensor_mgr.load("apvpd-test123")
    assert saved["Sensor"]["DEVICE"] == "aqi"
    assert saved["Sensor"]["SENSOR_ID"] == "apvpd-test123"
    assert saved["Display"]["Style"]["METRIC_1"] == "Graph24hr"
    assert saved["Display"]["Style"]["METRIC_3"] == "Graph6hr"


@pytest.mark.asyncio
@pytest.mark.parametrize("station,confirmed", [
    ("ecowitt-test", True), ("aht-test123", True), ("aht-test123", False),
])
async def test_ordered_sensor_layout_saves_with_the_correct_authority(tmp_path, monkeypatch, station, confirmed):
    app, ingest, system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    manager = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    weather = station.startswith("ecowitt")
    manager.save(station, {
        "Sensor": {"TYPE": "station" if weather else "nodus", "DEVICE": "ecowitt" if weather else "aht", "LOCATION": "Greenhouse"},
        "Display": {"METRIC_1": "Temperature", "Style": {"METRIC_1": "Gauge"}},
    })
    _write_system_settings(system_root, station, station)
    metrics = ["Rel-Humidity", "Temperature", "Humidity", "Dew Point", "Ambient VPD", "DewVPD Risk", "Dew Point Deficit"]
    values = dict.fromkeys(metrics, 1)
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_values", lambda sid: values if sid == station else {})
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_metrics", lambda sid: metrics if sid == station else [])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_values_and_timestamps",
                        lambda ids: ({station: values}, {station: datetime.now().isoformat()}))
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_sensors", lambda: [station])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_timestamp", lambda sid: datetime.now().isoformat())
    monkeypatch.setattr(saiWebRoutes.statter, "get_24hr_stats", lambda sid: {})
    monkeypatch.setattr(saiWebRoutes.statter, "get_all_stats_fast", lambda: {})
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_switch_identities", lambda: [])

    waiting_for_nodus = asyncio.Event()
    allow_confirmation = asyncio.Event()

    async def result(message_id, timeout=0):
        assert manager.get_display_metrics(station) == ["Temperature"]
        waiting_for_nodus.set()
        await allow_confirmation.wait()
        return {"applied": confirmed}

    if not weather:
        monkeypatch.setattr(ingest, "wait_for_config_result", result)
    layout = [[name, "Graph6hr" if index in (0, 6) else "Gauge"] for index, name in enumerate(metrics)]
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        request = {"sensor_id": station, "metric_layout": json.dumps(layout)}
        save_id = "a" * 32
        save = asyncio.create_task(client.post(
            "/submit-sensor-settings", data=request,
            headers={"Accept": "application/json", "X-Sensor-Save-Id": save_id},
        ))
        try:
            if not weather:
                await asyncio.wait_for(waiting_for_nodus.wait(), timeout=2)
                progress = await client.get("/sensor-settings/save-progress", params={"save_id": save_id})
                assert progress.json() == {"message": "Waiting for Nodus to apply Metric 1 (1 of 12)."}
                assert progress.headers["cache-control"] == "no-store"
        finally:
            allow_confirmation.set()
            response = await save
        assert (await client.get("/sensor-settings/save-progress", params={"save_id": save_id})).json() == {"message": None}
        if confirmed:
            dashboard = (await client.get("/", params={"json_only": "true"})).json()
            assert dashboard["expected_gauge_map"][station] == metrics
            assert dashboard["expected_display_style_map"][station]["METRIC_7"] == "Graph6hr"
            invalid = {"sensor_id": station, "metric_layout": json.dumps([["Solar Radiation", "Gauge"]])}
            assert (await client.post("/submit-sensor-settings", data=invalid, headers={"Accept": "application/json"})).status_code == 400

    assert response.status_code == (200 if confirmed else 502), response.text
    if confirmed:
        assert manager.get_display_metrics(station) == metrics[:6]
        assert manager.get_display_styles(station)[0] == "Graph6hr"
        assert manager.get_extra_metric_layout(station) == {metrics[6]: "Graph6hr"}
    else:
        assert manager.get_display_metrics(station) == ["Temperature"]
        assert manager.get_extra_metric_layout(station) == {}

    updates = [row["payload"]["payload"]["updates"] for row in ingest.published_json]
    if weather:
        assert not updates
    elif not confirmed:
        assert len(updates) == 1
    else:
        assert len(updates) == 12
        assert all(len(message) == 1 for message in updates)
        assert [(message[0]["section"], message[0]["key"]) for message in updates] == [
            (section, f"METRIC_{index}") for section in ("Display", "Display.Style") for index in range(1, 7)
        ]
        assert [message[0]["value"] for message in updates[:6]] == metrics[:6]


@pytest.mark.asyncio
async def test_submit_second_sensor_settings_targets_physical_host_and_second_file(
    tmp_path,
    monkeypatch,
):
    app, ingest, system_root, sensor_root, _switch_root = await _build_app(
        tmp_path,
        monkeypatch,
    )
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "lux-test123",
        {
            "Sensor": {
                "TYPE": "nodus",
                "DEVICE": "lux",
                "SENSOR_ID": "lux-test123",
                "LOCATION": "Bench",
            },
            "Nodus": {
                "DEVICE_ID": "aht-lux-test123",
                "CONFIG_FILE": "sensor_i2c_2.toml",
            },
            "Display": {"METRIC_1": "Lux"},
        },
    )
    ingest.published_json.clear()

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        res = await client.post(
            "/submit-sensor-settings",
            data={
                "sensor_id": "lux-test123",
                "location": "Canopy",
            },
        )

    assert res.status_code == 303
    assert ingest.published_json
    assert all(
        row["topic"] == "nodus/aht-lux-test123/config/set"
        for row in ingest.published_json
    )
    updates = [
        update
        for row in ingest.published_json
        for update in row["payload"]["payload"]["updates"]
    ]
    assert updates == [
        {
            "sensor_id": "lux-test123",
            "name": "sensor_i2c_2.toml",
            "section": "Sensor",
            "key": "LOCATION",
            "value": "Canopy",
        }
    ]


@pytest.mark.asyncio
async def test_submit_sensor_settings_ignores_legacy_metric_display_mode_for_nodus(tmp_path, monkeypatch):
    app, ingest, system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "apvpd-test123",
        {
            "Sensor": {
                "TYPE": "nodus",
                "DEVICE": "aqi",
                "SENSOR_ID": "apvpd-test123",
                "LOCATION": "Grow Tent",
            },
            "Display": {"METRIC_1": "Temperature"},
        },
    )
    _write_system_settings(system_root, "apvpd-test123", "apvpd-test123")
    ingest.published_json.clear()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/submit-sensor-settings",
            data={
                "sensor_id": "apvpd-test123",
                "location": "Grow Tent",
                "metric_display_mode": "All",
            },
        )

    assert res.status_code == 303
    assert ingest.published_json == []
    saved = sensor_mgr.load("apvpd-test123")
    assert saved["Display"] == {"METRIC_1": "Temperature"}


@pytest.mark.asyncio
async def test_submit_sensor_settings_pushes_explicit_blank_metric_clears_for_nodus(tmp_path, monkeypatch):
    app, ingest, system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "co2-ykdvea",
        {
            "Sensor": {
                "TYPE": "nodus",
                "DEVICE": "co2",
                "SENSOR_ID": "co2-ykdvea",
                "LOCATION": "Lab",
            },
            "Display": {
                "METRIC_1": "CO2",
                "METRIC_2": "Temperature",
                "METRIC_3": "Rel-Humidity",
                "METRIC_4": "Ambient VPD",
            },
        },
    )
    _write_system_settings(system_root, "co2-ykdvea", "co2-ykdvea")
    ingest.published_json.clear()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/submit-sensor-settings",
            data={
                "sensor_id": "co2-ykdvea",
                "sensor_id_field": "co2-ykdvea",
                "device": "co2",
                "location": "Lab",
                "metric_1": "CO2",
                "metric_2": "Temperature",
                "metric_3": "Rel-Humidity",
                "metric_4": "Ambient VPD",
                "metric_5": "",
                "metric_6": "",
            },
        )

    assert res.status_code == 303
    posted = [
        update
        for row in ingest.published_json
        for update in (((row.get("payload") or {}).get("payload") or {}).get("updates") or [])
    ]
    assert {
        "sensor_id": "co2-ykdvea",
        "section": "Display",
        "key": "METRIC_5",
        "value": "",
        "name": "sensor_i2c.toml",
    } in posted
    assert {
        "sensor_id": "co2-ykdvea",
        "section": "Display",
        "key": "METRIC_6",
        "value": "",
        "name": "sensor_i2c.toml",
    } in posted


@pytest.mark.asyncio
async def test_submit_sensor_settings_uses_extended_nodus_config_timeouts(tmp_path, monkeypatch):
    app, ingest, system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "co2-ykdvea",
        {
            "Sensor": {
                "TYPE": "nodus",
                "DEVICE": "co2",
                "SENSOR_ID": "co2-ykdvea",
                "LOCATION": "Old Lab",
            },
        },
    )
    _write_system_settings(system_root, "co2-ykdvea", "co2-ykdvea")
    ingest.published_json.clear()

    ack_timeouts: list[float] = []
    result_timeouts: list[float] = []

    async def _wait_for_config_ack(message_id: str, timeout: float = 0):
        ack_timeouts.append(float(timeout))
        return {"message_id": message_id, "accepted": True, "duplicate": False, "error": ""}

    async def _wait_for_config_result(message_id: str, timeout: float = 0):
        result_timeouts.append(float(timeout))
        if float(timeout) < 20.0:
            return None
        return {"message_id": message_id, "applied": True, "updated": 1, "error": ""}

    ingest.wait_for_config_ack = _wait_for_config_ack
    ingest.wait_for_config_result = _wait_for_config_result

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/submit-sensor-settings",
            data={
                "sensor_id": "co2-ykdvea",
                "sensor_id_field": "co2-ykdvea",
                "device": "co2",
                "location": "New Lab",
            },
        )

    assert res.status_code == 303
    assert ack_timeouts == [5.0]
    assert result_timeouts == [20.0]


@pytest.mark.asyncio
async def test_submit_sensor_settings_prefers_cached_ip_for_nodus_push(tmp_path, monkeypatch):
    app, ingest, system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "apvpd-test123",
        {
            "Sensor": {
                "TYPE": "nodus",
                "DEVICE": "co2",
                "SENSOR_ID": "apvpd-test123",
                "LOCATION": "Lab",
            },
            "Display": {"METRIC_1": "CO2"},
        },
    )
    _write_system_settings(system_root, "apvpd-test123", "apvpd-test123")
    ingest._host_ip_cache["apvpd-test123"] = "192.168.4.23"
    ingest._host_ipv4addr["apvpd-test123"] = "192.168.4.23"
    ingest.published_json.clear()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/submit-sensor-settings",
            data={
                "sensor_id": "apvpd-test123",
                "sensor_id_field": "apvpd-test123",
                "device": "co2",
                "location": "Lab",
                "metric_1": "CO2",
                "metric_2": "Temperature",
                "metric_3": "",
                "metric_4": "",
                "metric_5": "",
                "metric_6": "",
                "display_style_1": "Graph6hr",
                "display_style_2": "Gauge",
                "display_style_3": "Gauge",
                "display_style_4": "Gauge",
                "display_style_5": "Gauge",
                "display_style_6": "Gauge",
            },
        )

    assert res.status_code == 303
    assert ingest.published_json
    assert ingest.published_json[0]["topic"] == "nodus/apvpd-test123/config/set"
    assert all(len((((row.get("payload") or {}).get("payload") or {}).get("updates") or [])) == 1 for row in ingest.published_json)


@pytest.mark.asyncio
async def test_sensor_settings_modal_shows_nodus_firmware_version_in_settings_pane_title(tmp_path, monkeypatch):
    env = Environment(loader=FileSystemLoader(str(Path(__file__).resolve().parent.parent / "ui_templates")))
    template = env.get_template("modals/sensor_settings.html")

    html = template.render(
        sensor_id="apvpd-test123",
        settings={"Sensor": {"TYPE": "nodus", "DEVICE": "aqi", "SENSOR_ID": "apvpd-test123", "LOCATION": "Veg Tent"}},
        metric_cards=[{"metric": "Temperature", "label": "Temperature", "style": "Gauge"}],
        display_style_options=["Gauge", "Graph6hr", "Graph24hr"],
        location="Veg Tent",
        device_kind="aqi",
        device_label="aqi",
        is_apvpd=False,
        is_soil=False,
        ambient_temp_offset=0.0,
        ambient_rh_offset=0.0,
        nodus_firmware_version="v1.2.3",
        nodus_board_type="pico2w",
        nodus_sensor_hardware="BME280",
        offline_events_24h=7,
        last_offline_epoch=1780783200.0,
        uptime_since_last_offline_label="12m 4s",
        last_offline_event_label="2026-06-06 12:00:00",
        data_packets_received=42,
        last_packet_epoch=1780783260.0,
        last_packet_received_label="11m 4s ago",
        network_info={
            "ip_address": "10.0.0.23",
            "broker": "broker.local",
            "broker_status": "Connected",
        },
        soil_ph_offset=0.0,
        device_offsets=[],
        candidate_sensors=[],
        default_range_hours=24,
        can_restart_device=True,
    )

    assert "Sensor Settings v1.2.3" in html
    assert "apvpd-test123 (pico2w)" not in html
    assert "Sensor Info: Board Type: pico2w Sensor:BME280" in html
    assert html.index('<h4 class="section-title">Network</h4>') < html.index('<h4 class="section-title">Statistics</h4>')
    assert "IP Address:" in html
    assert "10.0.0.23" in html
    assert "Broker:" in html
    assert "broker.local" in html
    assert "Broker Status:" in html
    assert "Connected" in html
    assert "Host Name:" not in html
    assert "Broker IP:" not in html
    assert "24hr Offline Events:" not in html
    assert "Last 24hr offline events:" in html
    assert "Last offline event time:" in html
    assert "Last packet received:" in html
    assert "Data packets received:" in html
    assert "Data packets last 24hr:" not in html
    assert 'data-stat-value="offline-events">7</strong>' in html
    assert 'data-stat-value="packets">42</strong>' in html
    assert 'class="sensor-location-input"' in html
    assert 'class="sensor-settings-form"' in html
    assert html.index("Restart Device") < html.index("Save")
    assert 'aria-label="Close Sensor Settings"' in html
    assert 'name="metric_display_mode"' not in html
    assert 'data-layout-metric="Temperature"' in html
    assert 'aria-label="Temperature display style"' in html


@pytest.mark.asyncio
async def test_switch_settings_modal_shows_statistics_pane(tmp_path, monkeypatch):
    env = Environment(loader=FileSystemLoader(str(Path(__file__).resolve().parent.parent / "ui_templates")))
    template = env.get_template("modals/switch_settings.html")

    html = template.render(
        switch_id="switch-test123",
        settings={"Switch": {"SWITCH_LOCATION": "Veg Tent"}},
        channel_indices=[1],
        channels=[{"index": 1, "label": "Fan", "channel_id": "S1-test123"}],
        nodus_firmware_version="v1.2.3",
        nodus_board_type="xesp32s3",
        can_restart_device=True,
        offline_events_24h=3,
        last_offline_epoch=1780783200.0,
        uptime_since_last_offline_label="12m 4s",
        last_offline_event_label="2026-06-06 12:00:00",
        switch_last_packet_epoch=1780783260.0,
        switch_last_packet_received_label="11m 4s ago",
        switch_channel_state_stats=[
            {
                "channel_id": "S1-test123",
                "state": "Off",
                "state_epoch": 1780783260.0,
                "row_label": "S1 current state, age:",
                "state_age_label": "Off, 11m 4s",
            }
        ],
        network_info={
            "ip_address": "10.0.0.24",
            "broker": "broker.local",
            "broker_status": "Connected",
        },
    )

    assert "Switch Settings v1.2.3" in html
    assert "switch-test123 (xesp32s3)" not in html
    assert "Switch Info: Board Type: xesp32s3" in html
    assert "Statistics" in html
    assert html.index('<h4 class="section-title">Network</h4>') < html.index('<h4 class="section-title">Statistics</h4>')
    assert "IP Address:" in html
    assert "10.0.0.24" in html
    assert "Broker:" in html
    assert "broker.local" in html
    assert "Broker Status:" in html
    assert "Connected" in html
    assert "Host Name:" not in html
    assert "Broker IP:" not in html
    assert "Last 24hr offline events:" in html
    assert "Last offline event time:" in html
    assert "Last packet received:" in html
    assert "S1 current state, age:" in html
    assert "Switch packets received:" not in html
    assert "Switch packets last 24hr:" not in html
    assert "Last state change:" not in html
    assert "State changes last 24hr:" not in html
    assert "Current state age:" not in html
    assert "Data packets received:" not in html
    assert 'data-stat-value="offline-events">3</strong>' in html


@pytest.mark.asyncio
async def test_sensor_settings_modal_shows_network_info_and_recorded_statistics(tmp_path, monkeypatch):
    app, ingest, system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    app.state.templates = Environment(loader=FileSystemLoader(str(Path(__file__).resolve().parent.parent / "ui_templates")))
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "apvpd-test123",
        {
            "Sensor": {
                "TYPE": "nodus",
                "DEVICE": "apvpd",
                "SENSOR_ID": "apvpd-test123",
                "LOCATION": "Veg Tent",
                "MCU": "xesp32s3",
                "HARDWARE": "SCD4x",
            },
            "Display": {"METRIC_1": "Temperature"},
        },
    )
    _write_system_settings(system_root, "apvpd-test123", "apvpd-test123", broker="broker.local")
    ingest._host_ipv4addr["apvpd-test123"] = "10.0.0.25"
    ingest.client.is_connected = lambda: True
    monkeypatch.setattr(
        saiWebRoutes.data_logger,
        "get_sensor_offline_event_count",
        lambda sid, **_kwargs: 4 if sid == "apvpd-test123" else 0,
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get("/edit-sensor", params={"sensor_id": "apvpd-test123", "embed": "1"})

    assert res.status_code == 200
    assert "apvpd-test123 (xesp32s3)" not in res.text
    assert "Sensor Info: Board Type: xesp32s3 Sensor:SCD4x" in res.text
    assert res.text.index('<h4 class="section-title">Network</h4>') < res.text.index('<h4 class="section-title">Statistics</h4>')
    assert "IP Address:" in res.text
    assert "10.0.0.25" in res.text
    assert "Broker:" in res.text
    assert "broker.local" in res.text
    assert "Broker Status:" in res.text
    assert "Connected" in res.text
    assert "Host Name:" not in res.text
    assert "Broker IP:" not in res.text
    assert "24hr Offline Events:" not in res.text
    assert "Last 24hr offline events:" in res.text
    assert 'data-stat-value="offline-events">4</strong>' in res.text


@pytest.mark.asyncio
async def test_sensor_settings_modal_shows_local_pi_board_and_sensor_type(tmp_path, monkeypatch):
    app, _ingest, _system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    app.state.templates = Environment(loader=FileSystemLoader(str(Path(__file__).resolve().parent.parent / "ui_templates")))
    sensor_id = "co2-i2c-1-sensorius-hub-3"
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        sensor_id,
        {
            "Sensor": {
                "TYPE": "pi",
                "DEVICE": "co2",
                "SENSOR_ID": sensor_id,
                "LOCATION": "Veg Tent",
            },
            "Display": {"METRIC_1": "CO2"},
        },
    )
    app.state.sensor_map = app.state.runtime_services.sensor_map = [
        SimpleNamespace(
            sensor_id=sensor_id,
            sensor=SimpleNamespace(sensor_id=sensor_id, _co2_model="SCD4x"),
        )
    ]
    monkeypatch.setattr(
        saiWebRoutes.data_logger,
        "get_sensor_offline_event_count",
        lambda sid, **_kwargs: 0,
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get("/edit-sensor", params={"sensor_id": sensor_id, "embed": "1"})

    assert res.status_code == 200
    assert "Sensor Info: Board Type: rPi Sensor:SCD4x" in res.text
    assert f"{sensor_id} (rPi)" not in res.text


@pytest.mark.asyncio
async def test_sensor_directory_keeps_local_pi_sensor_before_first_logged_reading(tmp_path, monkeypatch):
    app, _ingest, _system_root, _sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    sensor_id = "co2-i2c-1-sensorius-hub-2"
    app.state.sensor_map = app.state.runtime_services.sensor_map = [SimpleNamespace(sensor_id=sensor_id)]
    app.state.route_state.sensor_ids_payload = None
    app.state.route_state.sensor_ids_until = 0.0
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_sensors", lambda: [])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_timestamp", lambda _sid: "")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get("/sensor-directory")

    assert res.status_code == 200
    assert sensor_id in [row["id"] for row in res.json()]


@pytest.mark.asyncio
async def test_direct_i2c_sensor_shadow_seeded_as_nodus_is_repaired_for_calibration(tmp_path, monkeypatch):
    app, ingest, _system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    sensor_id = "aqi-i2c-0-sensorius-0"
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        sensor_id,
        {
            "Sensor": {
                "TYPE": "nodus",
                "DEVICE": "aqi",
                "SENSOR_ID": sensor_id,
                "LOCATION": "GH Desk",
            },
            "Calibration": {
                "Device": {
                    "TEMP_OFFSET": 0.0,
                    "RH_OFFSET": 0.0,
                    "AQI_OFFSET": 0.0,
                }
            },
        },
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/calibration/device/apply",
            json={
                "sensor_id": sensor_id,
                "device_kind": "aqi",
                "offsets": [{"key": "Calibration.Device.TEMP_OFFSET", "value": 1.25}],
            },
        )

    assert res.status_code == 200
    assert ingest.calibration_commands == []
    saved = sensor_mgr.load(sensor_id)
    assert saved["Sensor"]["TYPE"] == "pi"
    assert saved["Calibration"]["Device"]["TEMP_OFFSET"] == 1.25


@pytest.mark.asyncio
async def test_sensor_settings_modal_shows_weewx_station_model(tmp_path, monkeypatch):
    app, _ingest, _system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    app.state.templates = Environment(loader=FileSystemLoader(str(Path(__file__).resolve().parent.parent / "ui_templates")))
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "weewx-station",
        {
            "Sensor": {
                "TYPE": "weewx",
                "DEVICE": "weewx",
                "SENSOR_ID": "weewx-station",
                "LOCATION": "Weather Station",
                "STATION_MODEL": "AcuRite 01536",
                "STATION_TYPE": "AcuRite",
                "STATION_DRIVER": "weewx.drivers.acurite",
            },
            "Display": {"METRIC_1": "Temperature_F"},
        },
    )
    monkeypatch.setattr(
        saiWebRoutes.data_logger,
        "get_sensor_offline_event_count",
        lambda sid, **_kwargs: 0,
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get("/edit-sensor", params={"sensor_id": "weewx-station", "embed": "1"})

    assert res.status_code == 200
    assert "Sensor Info: Station: AcuRite 01536" in res.text
    assert "Station: AcuRite</span>" not in res.text


@pytest.mark.asyncio
async def test_switch_settings_modal_uses_paired_sensor_broker_info(tmp_path, monkeypatch):
    app, ingest, system_root, sensor_root, switch_root = await _build_app(tmp_path, monkeypatch)
    app.state.templates = Environment(loader=FileSystemLoader(str(Path(__file__).resolve().parent.parent / "ui_templates")))
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "co2-ykdvea",
        {
            "Sensor": {
                "TYPE": "nodus",
                "DEVICE": "co2",
                "SENSOR_ID": "co2-ykdvea",
                "LOCATION": "Veg Tent",
            },
            "Display": {"METRIC_1": "CO2"},
        },
    )
    switch_mgr = _REAL_SWITCH_SETTINGS_MANAGER(str(switch_root))
    switch_mgr.save(
        "switch-ykdvea",
        {
            "Switch": {
                "TYPE": "nodus",
                "SWITCH_LOCATION": "Veg Tent",
                "MCU": "pico2w",
                "SWITCH_1_LABEL": "Fan",
                "SWITCH_1_CHANNEL_ID": "S1-ykdvea",
                "SWITCH_1_PIN": "GP15",
            },
        },
    )
    _write_system_settings(system_root, "co2-ykdvea", "co2-ykdvea", broker="broker.local")
    ingest._host_ipv4addr["co2-ykdvea"] = "10.0.0.26"
    ingest.client.is_connected = lambda: True

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get("/edit-switch", params={"switch_id": "switch-ykdvea", "embed": "1"})

    assert res.status_code == 200
    assert "switch-ykdvea (pico2w)" not in res.text
    assert "Switch Info: Board Type: pico2w" in res.text
    assert res.text.index('<h4 class="section-title">Network</h4>') < res.text.index('<h4 class="section-title">Statistics</h4>')
    assert "IP Address:" in res.text
    assert "10.0.0.26" in res.text
    assert "Broker:" in res.text
    assert "broker.local" in res.text
    assert "Broker Status:" in res.text
    assert "Connected" in res.text
    assert "Host Name:" not in res.text
    assert "Broker IP:" not in res.text


@pytest.mark.asyncio
async def test_sensor_settings_modal_seeds_live_nodus_sensor_without_shadow(tmp_path, monkeypatch):
    app, ingest, _system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    app.state.templates = Environment(loader=FileSystemLoader(str(Path(__file__).resolve().parent.parent / "ui_templates")))
    ingest.device_location["sensor/aht-yuk0nv/data"] = "Propagation Tent"

    observed_metrics = [
        "DewVPD Risk",
        "Ambient VPD",
        "Temperature_F",
        "Humidity",
        "Rel-Humidity",
        "Dew Point_F",
        "Dew Point",
        "Dew Point Deficit",
        "Temperature",
    ]
    monkeypatch.setattr(
        saiWebRoutes.data_logger,
        "get_available_metrics",
        lambda sid: list(observed_metrics) if sid == "aht-yuk0nv" else [],
    )
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_values", lambda _sid: {})
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_sensor_offline_event_count", lambda *_a, **_k: 0)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get("/edit-sensor", params={"sensor_id": "aht-yuk0nv", "embed": "1"})

    assert res.status_code == 200
    assert "aht-yuk0nv (pico2w)" not in res.text
    assert "Sensor Info: Board Type: pico2w" in res.text
    assert "Sensor Info: Board Type: pico2w Sensor:" not in res.text

    saved = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root)).load("aht-yuk0nv")
    assert saved["Sensor"]["TYPE"] == "nodus"
    assert saved["Sensor"]["DEVICE"] == "aht"
    assert saved["Sensor"]["LOCATION"] == "Propagation Tent"
    assert saved["Display"]["METRIC_1"] == "Ambient VPD"
    assert saved["Display"]["METRIC_2"] == "Temperature"
    assert saved["Display"]["METRIC_3"] == "Rel-Humidity"
    assert saved["Display"]["METRIC_4"] == "Humidity"


@pytest.mark.asyncio
async def test_sensor_settings_modal_shows_read_only_system_altitude_for_supported_sensor(tmp_path, monkeypatch):
    app, _ingest, _system_root, sensor_root, _switch_root = await _build_app(
        tmp_path,
        monkeypatch,
        _HubSettingsWithAltitude("1624.00"),
    )
    app.state.templates = Environment(loader=FileSystemLoader(str(Path(__file__).resolve().parent.parent / "ui_templates")))
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "aqi-test123",
        {
            "Sensor": {
                "TYPE": "pi",
                "DEVICE": "aqi",
                "SENSOR_ID": "aqi-test123",
                "LOCATION": "Veg Tent",
            },
            "Calibration": {
                "Device": {
                    "TEMP_OFFSET": 0.0,
                    "RH_OFFSET": 0.0,
                }
            },
        },
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get("/edit-sensor", params={"sensor_id": "aqi-test123", "embed": "1"})

    assert res.status_code == 200
    html = res.text
    assert "System Altitude" in html
    assert 'data-key="Calibration.Device.ALTITUDE_METERS"' in html
    assert 'data-force-send="1"' in html
    assert 'readonly aria-readonly="true"' in html
    assert f'value="{1624.0 / 0.3048}"' in html
    assert 'data-input-unit="ft"' in html


@pytest.mark.asyncio
async def test_sensor_settings_modal_uses_fresh_system_altitude_for_local_avpd_sensor(tmp_path, monkeypatch):
    app, _ingest, _system_root, sensor_root, _switch_root = await _build_app(
        tmp_path,
        monkeypatch,
        _HubSettings(),
    )
    app.state.templates = Environment(loader=FileSystemLoader(str(Path(__file__).resolve().parent.parent / "ui_templates")))
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "avpd-i2c-1-sensorius-hub-3",
        {
            "Sensor": {
                "TYPE": "pi",
                "DEVICE": "avpd",
                "SENSOR_ID": "avpd-i2c-1-sensorius-hub-3",
                "LOCATION": "Sun Room",
            },
            "Calibration": {
                "Device": {
                    "TEMP_OFFSET": 0.0,
                    "RH_OFFSET": 0.0,
                }
            },
        },
    )

    class _FreshAltitudeSettings(_FakeSaiSettings):
        def get_setting(self, section, key, default=None):
            if section == "Astral" and key == "ALTITUDE":
                return "1783"
            return default

    monkeypatch.setattr(saiWebRoutes, "saiSettings", _FreshAltitudeSettings)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get(
            "/edit-sensor",
            params={"sensor_id": "avpd-i2c-1-sensorius-hub-3", "embed": "1"},
        )

    assert res.status_code == 200
    html = res.text
    assert "System Altitude" in html
    assert 'data-key="Calibration.Device.ALTITUDE_METERS"' in html
    assert 'data-force-send="1"' in html
    assert 'readonly aria-readonly="true"' in html
    assert f'value="{1783.0 / 0.3048}"' in html
    assert 'data-input-unit="ft"' in html


def test_switch_settings_modal_shows_nodus_firmware_version_in_settings_pane_title():
    env = Environment(loader=FileSystemLoader(str(Path(__file__).resolve().parent.parent / "ui_templates")))
    template = env.get_template("modals/switch_settings.html")

    html = template.render(
        switch_id="switch-test123",
        settings={"Switch": {"TYPE": "nodus", "SWITCH_LOCATION": "Veg Tent"}},
        channel_indices=[1],
        channels=[{"index": 1, "label": "Fan"}],
        nodus_firmware_version="v1.2.3",
        nodus_board_type="pico2w",
        can_restart_device=True,
    )

    assert "Switch Settings v1.2.3" in html
    assert "switch-test123 (pico2w)" not in html
    assert "Switch Info: Board Type: pico2w" in html
    assert html.index("Restart Device") < html.index("Save")
    assert 'aria-label="Close Switch Settings"' in html
    assert "Device Restarting..." in html


def test_sensor_settings_modal_restart_button_uses_restarting_label():
    env = Environment(loader=FileSystemLoader(str(Path(__file__).resolve().parent.parent / "ui_templates")))
    template = env.get_template("modals/sensor_settings.html")

    html = template.render(
        sensor_id="apvpd-test123",
        settings={"Sensor": {"TYPE": "nodus", "DEVICE": "aqi", "SENSOR_ID": "apvpd-test123", "LOCATION": "Veg Tent"}},
        metric_options=["", "Temperature", "Rel-Humidity", "Ambient VPD"],
        current_metrics=["Temperature", "Rel-Humidity", "Ambient VPD", "", "", ""],
        display_style_options=["Gauge", "Graph6hr", "Graph24hr"],
        current_metric_styles=["Gauge", "Graph6hr", "Graph24hr", "Gauge", "Gauge", "Gauge"],
        location="Veg Tent",
        device_kind="aqi",
        device_label="aqi",
        is_apvpd=False,
        is_soil=False,
        ambient_temp_offset=0.0,
        ambient_rh_offset=0.0,
        nodus_firmware_version="v1.2.3",
        soil_ph_offset=0.0,
        device_offsets=[],
        candidate_sensors=[],
        default_range_hours=24,
        can_restart_device=True,
    )

    assert "Device Restarting..." in html


def test_local_calibration_nested_soil_updates_write_device_section(tmp_path, monkeypatch):
    sensor_root = tmp_path / "sensor_settings"
    sensor_root.mkdir()
    monkeypatch.setattr(saiCalibration, "SensorSettingsManager", lambda *_a, **_k: _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root)))
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "soil-123",
        {
            "Sensor": {
                "TYPE": "pi",
                "DEVICE": "soil",
                "SENSOR_ID": "soil-123",
            },
            "Calibration": {
                "Device": {
                    "SOIL_TEMP_CAL_VAL": 0.0,
                    "SOIL_MOIST_CAL_VAL": 0.0,
                }
            },
        },
    )

    assert saiCalibration.apply_calibration_updates_local(
        "soil-123",
        {
            "soil": {
                "SOIL_PH_CAL_VAL": 0.75,
                "SOIL_MOIST_CAL_VAL": 10.0,
            }
        },
    ) is True

    saved = sensor_mgr.load("soil-123")
    assert saved["Calibration"]["Device"]["SOIL_PH_CAL_VAL"] == 0.75
    assert saved["Calibration"]["Device"]["SOIL_MOIST_CAL_VAL"] == 10.0
    assert "Soil" not in saved["Calibration"]


@pytest.mark.asyncio
async def test_restart_sensor_device_publishes_soft_restart_to_nodus_config_set(tmp_path, monkeypatch):
    app, ingest, system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    restart_logs: list[tuple[str, str, str]] = []
    monkeypatch.setattr(saiWebRoutes, "printDM", lambda msg, location="", level="debug": restart_logs.append((str(msg), str(location), str(level))))
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "apvpd-test123",
        {
            "Sensor": {
                "TYPE": "nodus",
                "DEVICE": "aqi",
                "SENSOR_ID": "apvpd-test123",
            }
        },
    )
    _write_system_settings(system_root, "apvpd-test123", "aqi-nz6g89")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/sensor-settings/restart-device",
            data={"sensor_id": "apvpd-test123"},
        )

    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    assert body["message"] == "Device restarting..."
    assert ingest.published_json[-1]["topic"] == f"nodus/{body['target_device']}/config/set"
    assert ingest.published_json[-1]["payload"]["restart"] is True
    assert ingest.published_json[-1]["payload"]["restart_mode"] == "soft"
    assert ingest.published_json[-1]["payload"]["payload"] == {}
    assert any("[restart-request]" in msg for msg, _location, _level in restart_logs)
    assert any("[restart-result]" in msg and "ok=True" in msg for msg, _location, _level in restart_logs)


@pytest.mark.asyncio
async def test_restart_switch_device_publishes_soft_restart_to_nodus_config_set(tmp_path, monkeypatch):
    app, ingest, system_root, _sensor_root, switch_root = await _build_app(tmp_path, monkeypatch)
    restart_logs: list[tuple[str, str, str]] = []
    monkeypatch.setattr("sensorius.saiWebSwitches.printDM", lambda msg, location="", level="debug": restart_logs.append((str(msg), str(location), str(level))))
    switch_mgr = _REAL_SWITCH_SETTINGS_MANAGER(str(switch_root))
    switch_mgr.save(
        "switch-test123",
        {
            "Switch": {
                "TYPE": "nodus",
                "SWITCH_LOCATION": "Veg Tent",
                "SWITCH_1_LABEL": "Fan",
            }
        },
    )
    _write_system_settings(system_root, "switch-test123", "switch-nz6g89")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/switch-settings/restart-device",
            data={"switch_id": "switch-test123"},
        )

    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    assert body["message"] == "Device restarting..."
    assert ingest.published_json[-1]["topic"] == "nodus/switch-nz6g89/config/set"
    assert ingest.published_json[-1]["payload"]["restart"] is True
    assert ingest.published_json[-1]["payload"]["restart_mode"] == "soft"
    assert any("[restart-request]" in msg for msg, _location, _level in restart_logs)
    assert any("[restart-result]" in msg and "ok=True" in msg for msg, _location, _level in restart_logs)


@pytest.mark.asyncio
async def test_restart_sensor_device_requires_config_result_before_reporting_success(tmp_path, monkeypatch):
    app, ingest, _system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "apvpd-test123",
        {
            "Sensor": {
                "TYPE": "nodus",
                "DEVICE": "aqi",
                "SENSOR_ID": "apvpd-test123",
            }
        },
    )
    ingest.next_config_result = None

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/sensor-settings/restart-device",
            data={"sensor_id": "apvpd-test123"},
        )

    assert res.status_code == 502
    body = res.json()
    assert body["ok"] is False
    assert "timed out waiting for device result" in body["error"]


@pytest.mark.asyncio
async def test_restart_sensor_device_accepts_legacy_restart_ack_and_result_shapes(tmp_path, monkeypatch):
    app, ingest, _system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "apvpd-test123",
        {
            "Sensor": {
                "TYPE": "nodus",
                "DEVICE": "aqi",
                "SENSOR_ID": "apvpd-test123",
            }
        },
    )
    ingest.next_config_ack = {"message_id": "ignored-by-fake", "duplicate": False}
    ingest.next_config_result = {"message_id": "ignored-by-fake", "rebooting": True, "error": ""}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/sensor-settings/restart-device",
            data={"sensor_id": "apvpd-test123"},
        )

    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    assert body["message"] == "Device restarting..."


@pytest.mark.asyncio
async def test_device_calibration_apply_for_remote_nodus_uses_mqtt_and_updates_shadow_on_success(tmp_path, monkeypatch):
    app, ingest, _system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "apvpd-test123",
        {
            "Sensor": {
                "TYPE": "nodus",
                "DEVICE": "aqi",
                "SENSOR_ID": "apvpd-test123",
            }
        },
    )
    ingest.meta_patches_by_message["test-1"] = {
        "schema": "nodus-meta-patch/v1",
        "device_id": "apvpd-test123",
        "message_id": "test-1",
        "source": "calibration_set",
        "updates": [
            {"section": "Calibration.Device", "key": "TEMP_OFFSET", "value": 1.5},
        ],
    }

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/calibration/device/apply",
            json={
                "sensor_id": "apvpd-test123",
                "device_kind": "aqi",
                "offsets": [{"key": "Calibration.Device.TEMP_OFFSET", "value": 1.5}],
            },
        )

    assert res.status_code == 200
    assert res.json()["shadow_synced"] is True
    assert ingest.calibration_commands[-1]["action"] == "apply"
    assert ingest.calibration_commands[-1]["payload"]["offsets"][0]["key"] == "Calibration.Device.TEMP_OFFSET"
    saved = sensor_mgr.load("apvpd-test123")
    assert saved["Calibration"]["Device"]["TEMP_OFFSET"] == 1.5


@pytest.mark.asyncio
async def test_device_calibration_apply_for_remote_nodus_uses_extended_calibration_timeouts(tmp_path, monkeypatch):
    app, ingest, _system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "co2-ykdvea",
        {
            "Sensor": {
                "TYPE": "nodus",
                "DEVICE": "co2",
                "SENSOR_ID": "co2-ykdvea",
            }
        },
    )
    ingest.meta_patches_by_message["test-1"] = {
        "schema": "nodus-meta-patch/v1",
        "device_id": "co2-ykdvea",
        "message_id": "test-1",
        "source": "calibration_set",
        "updates": [
            {"section": "Calibration.Device", "key": "RH_OFFSET", "value": 3.0},
        ],
    }

    ack_timeouts: list[float] = []
    result_timeouts: list[float] = []

    async def _wait_for_calibration_ack(message_id: str, timeout: float = 0):
        ack_timeouts.append(float(timeout))
        if float(timeout) < 8.0:
            return None
        return {"message_id": message_id, "accepted": True}

    async def _wait_for_calibration_result(message_id: str, timeout: float = 0):
        result_timeouts.append(float(timeout))
        if float(timeout) < 20.0:
            return None
        return {"message_id": message_id, "applied": True, "updated": 1, "error": ""}

    ingest.wait_for_calibration_ack = _wait_for_calibration_ack
    ingest.wait_for_calibration_result = _wait_for_calibration_result

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/calibration/device/apply",
            json={
                "sensor_id": "co2-ykdvea",
                "device_kind": "co2",
                "offsets": [{"key": "Calibration.Device.RH_OFFSET", "value": 3.0}],
            },
        )

    assert res.status_code == 200
    assert ack_timeouts == [8.0]
    assert result_timeouts == [20.0]
    assert sensor_mgr.load("co2-ykdvea")["Calibration"]["Device"]["RH_OFFSET"] == 3.0


@pytest.mark.asyncio
async def test_device_calibration_apply_for_remote_nodus_uses_meta_patch_fallback_when_ack_missing(tmp_path, monkeypatch):
    app, ingest, _system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    ingest.next_calibration_ack = None
    ingest.next_calibration_result = None
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "apvpd-test123",
        {
            "Sensor": {
                "TYPE": "nodus",
                "DEVICE": "aqi",
                "SENSOR_ID": "apvpd-test123",
            }
        },
    )
    ingest.meta_patches_by_message["test-1"] = {
        "schema": "nodus-meta-patch/v1",
        "device_id": "apvpd-test123",
        "message_id": "test-1",
        "source": "calibration_set",
        "updates": [
            {"section": "Calibration.Device", "key": "TEMP_OFFSET", "value": 2.25},
        ],
    }

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/calibration/device/apply",
            json={
                "sensor_id": "apvpd-test123",
                "device_kind": "aqi",
                "offsets": [{"key": "Calibration.Device.TEMP_OFFSET", "value": 2.25}],
            },
        )

    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "success"
    assert body["shadow_synced"] is True
    saved = sensor_mgr.load("apvpd-test123")
    assert saved["Calibration"]["Device"]["TEMP_OFFSET"] == 2.25


@pytest.mark.asyncio
async def test_device_calibration_apply_for_remote_nodus_uses_meta_patch_fallback_when_result_missing(tmp_path, monkeypatch):
    app, ingest, _system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    ingest.next_calibration_ack = {"accepted": True}
    ingest.next_calibration_result = None
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "apvpd-test123",
        {
            "Sensor": {
                "TYPE": "nodus",
                "DEVICE": "aqi",
                "SENSOR_ID": "apvpd-test123",
            }
        },
    )
    ingest.meta_patches_by_message["test-1"] = {
        "schema": "nodus-meta-patch/v1",
        "device_id": "apvpd-test123",
        "message_id": "test-1",
        "source": "calibration_set",
        "updates": [
            {"section": "Calibration.Device", "key": "RH_OFFSET", "value": -1.75},
        ],
    }

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/calibration/device/apply",
            json={
                "sensor_id": "apvpd-test123",
                "device_kind": "aqi",
                "offsets": [{"key": "Calibration.Device.RH_OFFSET", "value": -1.75}],
            },
        )

    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "success"
    assert body["shadow_synced"] is True
    saved = sensor_mgr.load("apvpd-test123")
    assert saved["Calibration"]["Device"]["RH_OFFSET"] == -1.75


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("ack_payload", "expected_message"),
    [
        (None, "Calibration command was not acknowledged"),
        ({"accepted": True}, "Timed out waiting for calibration result"),
    ],
)
async def test_device_calibration_apply_for_remote_nodus_without_ack_result_or_patch_still_fails(
    tmp_path,
    monkeypatch,
    ack_payload,
    expected_message,
):
    app, ingest, _system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    ingest.next_calibration_ack = ack_payload
    ingest.next_calibration_result = None
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "apvpd-test123",
        {
            "Sensor": {
                "TYPE": "nodus",
                "DEVICE": "aqi",
                "SENSOR_ID": "apvpd-test123",
            }
        },
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/calibration/device/apply",
            json={
                "sensor_id": "apvpd-test123",
                "device_kind": "aqi",
                "offsets": [{"key": "Calibration.Device.TEMP_OFFSET", "value": 1.5}],
            },
        )

    assert res.status_code == 502
    assert res.json()["message"] == expected_message
    saved = sensor_mgr.load("apvpd-test123")
    assert "Calibration" not in saved


@pytest.mark.asyncio
async def test_device_calibration_apply_for_remote_nodus_ignores_meta_patch_fallback_with_wrong_source(tmp_path, monkeypatch):
    app, ingest, _system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    ingest.next_calibration_ack = None
    ingest.next_calibration_result = None
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "apvpd-test123",
        {
            "Sensor": {
                "TYPE": "nodus",
                "DEVICE": "aqi",
                "SENSOR_ID": "apvpd-test123",
            }
        },
    )
    ingest.meta_patches_by_message["test-1"] = {
        "schema": "nodus-meta-patch/v1",
        "device_id": "apvpd-test123",
        "message_id": "test-1",
        "source": "config_set",
        "updates": [
            {"section": "Calibration.Device", "key": "TEMP_OFFSET", "value": 2.25},
        ],
    }

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/calibration/device/apply",
            json={
                "sensor_id": "apvpd-test123",
                "device_kind": "aqi",
                "offsets": [{"key": "Calibration.Device.TEMP_OFFSET", "value": 2.25}],
            },
        )

    assert res.status_code == 502
    assert res.json()["message"] == "Calibration command was not acknowledged"
    saved = sensor_mgr.load("apvpd-test123")
    assert "Calibration" not in saved


@pytest.mark.asyncio
async def test_device_calibration_apply_persists_altitude_for_local_sensor(tmp_path, monkeypatch):
    app, ingest, _system_root, sensor_root, _switch_root = await _build_app(
        tmp_path,
        monkeypatch,
        _HubSettingsWithAltitude("1624.00"),
    )
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "local-aqi",
        {
            "Sensor": {
                "TYPE": "pi",
                "DEVICE": "aqi",
                "SENSOR_ID": "local-aqi",
            }
        },
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/calibration/device/apply",
            json={
                "sensor_id": "local-aqi",
                "device_kind": "aqi",
                "offsets": [
                    {"key": "Calibration.Device.ALTITUDE_METERS", "value": 9999.0, "force": True}
                ],
            },
        )

    assert res.status_code == 200
    assert ingest.calibration_commands == []
    saved = sensor_mgr.load("local-aqi")
    assert saved["Calibration"]["Device"]["ALTITUDE_METERS"] == 1624.0
    assert res.json()["applied"] == ["Calibration.Device.ALTITUDE_METERS"]


@pytest.mark.asyncio
async def test_device_calibration_apply_sends_altitude_even_when_shadow_value_matches(tmp_path, monkeypatch):
    app, ingest, _system_root, sensor_root, _switch_root = await _build_app(
        tmp_path,
        monkeypatch,
        _HubSettingsWithAltitude("1624.00"),
    )
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "co2-test123",
        {
            "Sensor": {
                "TYPE": "nodus",
                "DEVICE": "co2",
                "SENSOR_ID": "co2-test123",
            },
            "Calibration": {
                "Device": {
                    "ALTITUDE_METERS": 1624.0,
                }
            },
        },
    )
    ingest.meta_patches_by_message["test-1"] = {
        "schema": "nodus-meta-patch/v1",
        "device_id": "co2-test123",
        "message_id": "test-1",
        "source": "calibration_set",
        "updates": [
            {"section": "Calibration.Device", "key": "ALTITUDE_METERS", "value": 1624.0},
        ],
    }

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/calibration/device/apply",
            json={
                "sensor_id": "co2-test123",
                "device_kind": "co2",
                "offsets": [
                    {"key": "Calibration.Device.ALTITUDE_METERS", "value": 9999.0, "force": True}
                ],
            },
        )

    assert res.status_code == 200
    assert ingest.calibration_commands[-1]["payload"]["offsets"] == [
        {"key": "Calibration.Device.ALTITUDE_METERS", "value": 1624.0}
    ]
    assert sensor_mgr.load("co2-test123")["Calibration"]["Device"]["ALTITUDE_METERS"] == 1624.0


@pytest.mark.asyncio
async def test_device_calibration_apply_for_remote_nodus_sends_each_offset_as_own_command(tmp_path, monkeypatch):
    app, ingest, _system_root, sensor_root, _switch_root = await _build_app(
        tmp_path,
        monkeypatch,
        _HubSettingsWithAltitude("1783.00"),
    )
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "co2-ykdvea",
        {
            "Sensor": {
                "TYPE": "nodus",
                "DEVICE": "co2",
                "SENSOR_ID": "co2-ykdvea",
            },
            "Calibration": {
                "Device": {
                    "CO2_OFFSET": 0.0,
                    "ALTITUDE_METERS": 1783.0,
                }
            },
        },
    )
    ingest.meta_patches_by_message["test-1"] = {
        "schema": "nodus-meta-patch/v1",
        "device_id": "co2-ykdvea",
        "message_id": "test-1",
        "source": "calibration_set",
        "updates": [
            {"section": "Calibration.Device", "key": "CO2_OFFSET", "value": -100.0},
        ],
    }
    ingest.meta_patches_by_message["test-2"] = {
        "schema": "nodus-meta-patch/v1",
        "device_id": "co2-ykdvea",
        "message_id": "test-2",
        "source": "calibration_set",
        "updates": [
            {"section": "Calibration.Device", "key": "ALTITUDE_METERS", "value": 1783.0},
        ],
    }

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/calibration/device/apply",
            json={
                "sensor_id": "co2-ykdvea",
                "device_kind": "co2",
                "offsets": [
                    {"key": "Calibration.Device.CO2_OFFSET", "value": -100.0},
                    {"key": "Calibration.Device.ALTITUDE_METERS", "value": 9999.0, "force": True},
                ],
            },
        )

    assert res.status_code == 200
    assert len(ingest.calibration_commands) == 2
    assert all(len((cmd["payload"] or {}).get("offsets") or []) == 1 for cmd in ingest.calibration_commands)
    assert ingest.calibration_commands[0]["payload"]["offsets"] == [
        {"key": "Calibration.Device.CO2_OFFSET", "value": -100.0}
    ]
    assert ingest.calibration_commands[1]["payload"]["offsets"] == [
        {"key": "Calibration.Device.ALTITUDE_METERS", "value": 1783.0}
    ]
    body = res.json()
    assert body["shadow_synced"] is True
    assert body["applied"] == [
        "Calibration.Device.CO2_OFFSET",
        "Calibration.Device.ALTITUDE_METERS",
    ]
    saved = sensor_mgr.load("co2-ykdvea")
    assert saved["Calibration"]["Device"]["CO2_OFFSET"] == -100.0
    assert saved["Calibration"]["Device"]["ALTITUDE_METERS"] == 1783.0


@pytest.mark.asyncio
async def test_device_calibration_apply_for_remote_nodus_can_update_same_offset_multiple_times(tmp_path, monkeypatch):
    app, ingest, _system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "apvpd-test123",
        {
            "Sensor": {
                "TYPE": "nodus",
                "DEVICE": "co2",
                "SENSOR_ID": "apvpd-test123",
            },
            "Calibration": {
                "Device": {
                    "CO2_OFFSET": 0.0,
                }
            },
        },
    )
    ingest.meta_patches_by_message["test-1"] = {
        "schema": "nodus-meta-patch/v1",
        "device_id": "apvpd-test123",
        "message_id": "test-1",
        "source": "calibration_set",
        "updates": [
            {"section": "Calibration.Device", "key": "CO2_OFFSET", "value": -750.0},
        ],
    }
    ingest.meta_patches_by_message["test-2"] = {
        "schema": "nodus-meta-patch/v1",
        "device_id": "apvpd-test123",
        "message_id": "test-2",
        "source": "calibration_set",
        "updates": [
            {"section": "Calibration.Device", "key": "CO2_OFFSET", "value": -250.0},
        ],
    }

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        first = await client.post(
            "/calibration/device/apply",
            json={
                "sensor_id": "apvpd-test123",
                "device_kind": "co2",
                "offsets": [{"key": "Calibration.Device.CO2_OFFSET", "value": -750.0}],
            },
        )
        second = await client.post(
            "/calibration/device/apply",
            json={
                "sensor_id": "apvpd-test123",
                "device_kind": "co2",
                "offsets": [{"key": "Calibration.Device.CO2_OFFSET", "value": -250.0}],
            },
        )

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["shadow_synced"] is True
    assert second.json()["shadow_synced"] is True
    assert sensor_mgr.load("apvpd-test123")["Calibration"]["Device"]["CO2_OFFSET"] == -250.0
    assert [cmd["payload"]["offsets"][0]["value"] for cmd in ingest.calibration_commands[-2:]] == [-750.0, -250.0]


@pytest.mark.asyncio
async def test_device_calibration_apply_for_remote_nodus_filters_unchanged_offsets_before_mqtt(tmp_path, monkeypatch):
    app, ingest, _system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "apvpd-test123",
        {
            "Sensor": {
                "TYPE": "nodus",
                "DEVICE": "aqi",
                "SENSOR_ID": "apvpd-test123",
            },
            "Calibration": {
                "Device": {
                    "TEMP_OFFSET": 0.0,
                    "RH_OFFSET": 0.0,
                    "AQI_OFFSET": 0.0,
                    "GAS_OFFSET": 0.0,
                }
            },
        },
    )
    ingest.meta_patches_by_message["test-1"] = {
        "schema": "nodus-meta-patch/v1",
        "device_id": "apvpd-test123",
        "message_id": "test-1",
        "source": "calibration_set",
        "updates": [
            {"section": "Calibration.Device", "key": "RH_OFFSET", "value": 0.4},
        ],
    }

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/calibration/device/apply",
            json={
                "sensor_id": "apvpd-test123",
                "device_kind": "aqi",
                "offsets": [
                    {"key": "Calibration.Device.TEMP_OFFSET", "value": 0},
                    {"key": "Calibration.Device.RH_OFFSET", "value": 0.4},
                    {"key": "Calibration.Device.AQI_OFFSET", "value": 0},
                    {"key": "Calibration.Device.GAS_OFFSET", "value": 0},
                ],
            },
        )

    assert res.status_code == 200
    assert res.json()["shadow_synced"] is True
    sent_offsets = ingest.calibration_commands[-1]["payload"]["offsets"]
    assert sent_offsets == [{"key": "Calibration.Device.RH_OFFSET", "value": 0.4}]
    saved = sensor_mgr.load("apvpd-test123")
    assert saved["Calibration"]["Device"]["RH_OFFSET"] == 0.4


@pytest.mark.asyncio
async def test_device_calibration_apply_for_remote_nodus_waits_for_meta_patch_before_shadow_update(tmp_path, monkeypatch):
    app, ingest, _system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "apvpd-test123",
        {
            "Sensor": {
                "TYPE": "nodus",
                "DEVICE": "aqi",
                "SENSOR_ID": "apvpd-test123",
            }
        },
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/calibration/device/apply",
            json={
                "sensor_id": "apvpd-test123",
                "device_kind": "aqi",
                "offsets": [{"key": "Calibration.Device.TEMP_OFFSET", "value": 1.5}],
            },
        )

    assert res.status_code == 200
    body = res.json()
    assert body["shadow_synced"] is False
    saved = sensor_mgr.load("apvpd-test123")
    assert "Calibration" not in saved


@pytest.mark.asyncio
async def test_device_calibration_apply_for_remote_nodus_does_not_update_shadow_on_failure(tmp_path, monkeypatch):
    app, ingest, _system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    ingest.next_calibration_result = {"applied": False, "error": "bad_payload", "status": {"status": "idle", "calibrated": False}}
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "apvpd-test123",
        {
            "Sensor": {
                "TYPE": "nodus",
                "DEVICE": "aqi",
                "SENSOR_ID": "apvpd-test123",
            }
        },
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/calibration/device/apply",
            json={
                "sensor_id": "apvpd-test123",
                "device_kind": "aqi",
                "offsets": [{"key": "Calibration.Device.TEMP_OFFSET", "value": 1.5}],
            },
        )

    assert res.status_code == 400
    saved = sensor_mgr.load("apvpd-test123")
    assert "Calibration" not in saved


@pytest.mark.asyncio
async def test_remote_soil_moisture_calibration_reopens_with_canonical_nodus_key(tmp_path, monkeypatch):
    app, ingest, _system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    app.state.templates = Environment(loader=FileSystemLoader(str(Path(__file__).resolve().parent.parent / "ui_templates")))
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "soil-0xc4wu",
        {
            "Sensor": {
                "TYPE": "nodus",
                "DEVICE": "soil",
                "SENSOR_ID": "soil-0xc4wu",
                "LOCATION": "Greenhouse",
            },
            "Calibration": {
                "Device": {
                    "SOIL_TEMP_CAL_VAL": 0.0,
                    "SOIL_TEMP_MOIST_VAL": 0.0,
                    "SOIL_PH_CAL_VAL": 3.0,
                    "SOIL_EC_CAL_VAL": 0.0,
                }
            },
        },
    )
    ingest.meta_patches_by_message["test-1"] = {
        "schema": "nodus-meta-patch/v1",
        "device_id": "soil-0xc4wu",
        "message_id": "test-1",
        "source": "calibration_set",
        "updates": [
            {"section": "Calibration.Device", "key": "SOIL_MOIST_CAL_VAL", "value": 20.0},
        ],
    }

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        apply_res = await client.post(
            "/calibration/device/apply",
            json={
                "sensor_id": "soil-0xc4wu",
                "device_kind": "soil",
                "offsets": [{"key": "soil_moisture_offset", "value": 20.0}],
            },
        )
        modal_res = await client.get(
            "/edit-sensor",
            params={"sensor_id": "soil-0xc4wu", "embed": "1"},
        )

    assert apply_res.status_code == 200
    assert apply_res.json()["shadow_synced"] is True
    saved = sensor_mgr.load("soil-0xc4wu")
    assert saved["Calibration"]["Device"]["SOIL_MOIST_CAL_VAL"] == 20.0
    assert saved["Calibration"]["Device"]["SOIL_TEMP_MOIST_VAL"] == 0.0
    assert modal_res.status_code == 200
    html = modal_res.text
    assert 'data-key="soil_moisture_offset"' in html
    assert 'value="20.0"' in html
    assert 'data-key="soil_ph_offset"' in html
    assert 'value="3.0"' in html


@pytest.mark.asyncio
async def test_remote_soil_moisture_calibration_filter_uses_canonical_nodus_key(tmp_path, monkeypatch):
    app, ingest, _system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "soil-0xc4wu",
        {
            "Sensor": {
                "TYPE": "nodus",
                "DEVICE": "soil",
                "SENSOR_ID": "soil-0xc4wu",
            },
            "Calibration": {
                "Device": {
                    "SOIL_TEMP_MOIST_VAL": 0.0,
                    "SOIL_MOIST_CAL_VAL": 20.0,
                }
            },
        },
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/calibration/device/apply",
            json={
                "sensor_id": "soil-0xc4wu",
                "device_kind": "soil",
                "offsets": [{"key": "soil_moisture_offset", "value": 20.0}],
            },
        )

    assert res.status_code == 400
    assert res.json()["message"] == "No calibration changes detected."
    assert ingest.calibration_commands == []


@pytest.mark.asyncio
async def test_soil_ph_buffer_calibration_for_remote_nodus_uses_sample_session_and_updates_shadow(tmp_path, monkeypatch):
    app, ingest, _system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "soil-123",
        {
            "Sensor": {
                "TYPE": "nodus",
                "DEVICE": "soil",
                "SENSOR_ID": "soil-123",
            }
        },
    )
    ingest.next_calibration_result_by_action["soil_ph_session_start"] = {
        "applied": True,
        "started": True,
        "sample_interval_s": 1.0,
        "sample_count": 3,
        "reference_ph": 7.0,
        "status": {
            "status": "in_progress",
            "calibrated": False,
            "sensor_id": "soil-123",
        },
    }
    ingest.next_calibration_result_by_action["apply"] = {
        "applied": True,
        "status": {
            "status": "calibrated",
            "calibrated": True,
            "sensor_id": "soil-123",
        },
    }
    ingest.meta_patches_by_message["test-2"] = {
        "schema": "nodus-meta-patch/v1",
        "device_id": "soil-123",
        "message_id": "test-2",
        "source": "calibration_set",
        "updates": [
            {"section": "Calibration.Device", "key": "SOIL_PH_CAL_VAL", "value": 0.58},
        ],
    }
    ingest.sample_events_by_message["test-1"] = [
        {
            "message_id": "test-1",
            "sensor_id": "soil-123",
            "sample_index": 1,
            "sample_count": 3,
            "raw_ph": 6.40,
            "corrected_ph": 6.40,
            "soil_ph_offset": 0.0,
        },
        {
            "message_id": "test-1",
            "sensor_id": "soil-123",
            "sample_index": 2,
            "sample_count": 3,
            "raw_ph": 6.42,
            "corrected_ph": 6.42,
            "soil_ph_offset": 0.0,
        },
        {
            "message_id": "test-1",
            "sensor_id": "soil-123",
            "sample_index": 3,
            "sample_count": 3,
            "raw_ph": 6.44,
            "corrected_ph": 6.44,
            "soil_ph_offset": 0.0,
        },
    ]

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/calibration/soil/ph-buffer",
            json={
                "sensor_id": "soil-123",
                "buffer_ph": 7.0,
            },
        )

    body = res.json()
    assert res.status_code == 200
    assert body["shadow_synced"] is True
    assert body["soil_ph_offset"] == pytest.approx(0.58)
    assert ingest.calibration_commands[0]["action"] == "soil_ph_session_start"
    assert ingest.calibration_commands[-1]["action"] == "apply"
    sent_offset = ingest.calibration_commands[-1]["payload"]["offsets"][0]
    assert sent_offset["key"] == "soil_ph_offset"
    assert sent_offset["value"] == pytest.approx(0.58)
    saved = sensor_mgr.load("soil-123")
    assert saved["Calibration"]["Device"]["SOIL_PH_CAL_VAL"] == pytest.approx(0.58)


@pytest.mark.asyncio
async def test_local_soil_ph_buffer_calibration_requires_recent_soil_ph_reading(tmp_path, monkeypatch):
    app, _ingest, _system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "soil-123",
        {
            "Sensor": {
                "TYPE": "pi",
                "DEVICE": "soil",
                "SENSOR_ID": "soil-123",
            }
        },
    )
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_values", lambda _sensor_id: {})

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/calibration/soil/ph-buffer",
            json={
                "sensor_id": "soil-123",
                "buffer_ph": 4.0,
            },
        )

    assert res.status_code == 409
    assert "Soil-pH reading" in res.json()["message"]


@pytest.mark.asyncio
async def test_calibration_status_prefers_mqtt_state_for_remote_nodus(tmp_path, monkeypatch):
    app, ingest, _system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "apvpd-test123",
        {
            "Sensor": {
                "TYPE": "nodus",
                "DEVICE": "aqi",
                "SENSOR_ID": "apvpd-test123",
            },
        },
    )
    ingest.calibration_state["apvpd-test123"] = {
        "status": {
            "sensor_id": "apvpd-test123",
            "status": "in_progress",
            "calibrated": False,
            "sample_index": 2,
            "sample_total": 5,
            "temp_offset": 1.25,
            "rh_offset": -2.5,
        }
    }

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get("/calibration-status", params={"sensor_id": "apvpd-test123"})

    body = res.json()
    assert res.status_code == 200
    assert body["calibrated"] == "Calibrating"
    assert body["sample_index"] == 2


@pytest.mark.asyncio
async def test_calibrate_remote_nodus_uses_mqtt_start(tmp_path, monkeypatch):
    app, ingest, _system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "apvpd-test123",
        {
            "Sensor": {
                "TYPE": "nodus",
                "DEVICE": "apvpd",
                "SENSOR_ID": "apvpd-test123",
            }
        },
    )
    ingest.next_calibration_result = {"applied": True, "started": True, "status": {"status": "in_progress", "calibrated": False}}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post("/calibrate", params={"sensor_id": "apvpd-test123"})

    assert res.status_code == 200
    assert res.json()["status"] == "started"
    assert ingest.calibration_commands[-1]["action"] == "start"


@pytest.mark.asyncio
async def test_calibrate_second_sensor_targets_physical_host_and_second_file(
    tmp_path,
    monkeypatch,
):
    app, ingest, _system_root, sensor_root, _switch_root = await _build_app(
        tmp_path,
        monkeypatch,
    )
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "lux-test123",
        {
            "Sensor": {
                "TYPE": "nodus",
                "DEVICE": "lux",
                "SENSOR_ID": "lux-test123",
            },
            "Nodus": {
                "DEVICE_ID": "aht-lux-test123",
                "CONFIG_FILE": "sensor_i2c_2.toml",
            },
        },
    )
    ingest.next_calibration_result = {
        "applied": True,
        "started": True,
        "status": {"status": "in_progress", "calibrated": False},
    }

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        res = await client.post("/calibrate", params={"sensor_id": "lux-test123"})

    assert res.status_code == 200
    command = ingest.calibration_commands[-1]
    assert command["device_id"] == "aht-lux-test123"
    assert command["sensor_id"] == "lux-test123"
    assert command["name"] == "sensor_i2c_2.toml"


@pytest.mark.asyncio
async def test_submit_switch_settings_pushes_remote_updates_for_nodus(tmp_path, monkeypatch):
    app, ingest, system_root, _sensor_root, switch_root = await _build_app(tmp_path, monkeypatch)
    switch_mgr = _REAL_SWITCH_SETTINGS_MANAGER(str(switch_root))
    switch_mgr.save(
        "switch-test123",
        {
            "Switch": {
                "TYPE": "nodus",
                "DEVICE": "switch",
                "SWITCH_DEVICE_ID": "switch-test123",
                "SWITCH_LOCATION": "Old Rack",
                "SWITCH_1_LABEL": "Relay 1",
            }
        },
    )
    _write_system_settings(system_root, "switch-test123", "switch-test123")
    ingest.published_json.clear()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/submit-switch-settings",
            data={
                "switch_id": "switch-test123",
                "location": "Veg Rack",
                "SWITCH_1_LABEL": "Lights",
            },
        )

    assert res.status_code == 303
    assert len(ingest.published_json) == 2
    assert all(len((((row.get("payload") or {}).get("payload") or {}).get("updates") or [])) == 1 for row in ingest.published_json)
    posted = [
        update
        for row in ingest.published_json
        for update in (((row.get("payload") or {}).get("payload") or {}).get("updates") or [])
    ]
    assert any(p["section"] == "Switch" and p["key"] == "SWITCH_LOCATION" and p["value"] == "Veg Rack" for p in posted)
    assert any(p["section"] == "Switch" and p["key"] == "SWITCH_1_LABEL" and p["value"] == "Lights" for p in posted)
    assert not any(p["section"] == "Switch" and p["key"] == "DEVICE" for p in posted)
    assert not any(p["section"] == "Switch" and p["key"] == "SWITCH_DEVICE_ID" for p in posted)
    assert all(p.get("name") == "switch.toml" for p in posted)
    saved = switch_mgr.load("switch-test123")
    assert saved["Switch"]["DEVICE"] == "switch"
    assert saved["Switch"]["SWITCH_DEVICE_ID"] == "switch-test123"


@pytest.mark.asyncio
async def test_submit_switch_settings_waits_for_config_result_before_next_remote_update(tmp_path, monkeypatch):
    app, ingest, system_root, _sensor_root, switch_root = await _build_app(tmp_path, monkeypatch)
    switch_mgr = _REAL_SWITCH_SETTINGS_MANAGER(str(switch_root))
    switch_mgr.save(
        "switch-test123",
        {
            "Switch": {
                "TYPE": "nodus",
                "DEVICE": "switch",
                "SWITCH_DEVICE_ID": "switch-test123",
                "SWITCH_LOCATION": "Old Rack",
                "SWITCH_1_LABEL": "Relay 1",
            }
        },
    )
    _write_system_settings(system_root, "switch-test123", "switch-test123")
    ingest.published_json.clear()

    first_result_released = asyncio.Event()
    second_result_released = asyncio.Event()

    async def _wait_for_config_result(message_id: str, timeout: float = 0):
        if message_id == "cfg-1":
            await first_result_released.wait()
        elif message_id == "cfg-2":
            await second_result_released.wait()
        return {"message_id": message_id, "applied": True, "updated": 1, "error": ""}

    ingest.wait_for_config_result = _wait_for_config_result

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        submit_task = asyncio.create_task(
            client.post(
                "/submit-switch-settings",
                data={
                    "switch_id": "switch-test123",
                    "location": "Veg Rack",
                    "SWITCH_1_LABEL": "Lights",
                },
            )
        )

        await asyncio.sleep(0.05)
        assert len(ingest.published_json) == 1

        first_result_released.set()
        await asyncio.sleep(0.05)
        assert len(ingest.published_json) == 2

        second_result_released.set()
        res = await submit_task

    assert res.status_code == 303


@pytest.mark.asyncio
async def test_device_locations_pushes_for_nodus_sensor_and_switch(tmp_path, monkeypatch):
    app, ingest, system_root, sensor_root, switch_root = await _build_app(tmp_path, monkeypatch)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    switch_mgr = _REAL_SWITCH_SETTINGS_MANAGER(str(switch_root))
    sensor_mgr.save(
        "apvpd-test123",
        {"Sensor": {"TYPE": "nodus", "DEVICE": "aqi", "SENSOR_ID": "apvpd-test123", "LOCATION": "Old"}},
    )
    switch_mgr.save(
        "switch-test123",
        {"Switch": {"TYPE": "nodus", "DEVICE": "switch", "SWITCH_DEVICE_ID": "switch-test123", "SWITCH_LOCATION": "Old"}},
    )
    _write_system_settings(system_root, "apvpd-test123", "apvpd-test123")
    _write_system_settings(system_root, "switch-test123", "switch-test123")
    ingest.published_json.clear()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/device-locations",
            json=[
                {"id": "apvpd-test123", "type": "sensor", "location": "Room A"},
                {"id": "switch-test123", "type": "switch", "location": "Room B"},
            ],
        )

    assert res.status_code == 200
    assert len(ingest.published_json) == 2
    assert all(len((((row.get("payload") or {}).get("payload") or {}).get("updates") or [])) == 1 for row in ingest.published_json)
    posted = [
        update
        for row in ingest.published_json
        for update in (((row.get("payload") or {}).get("payload") or {}).get("updates") or [])
    ]
    assert any(p["section"] == "Sensor" and p["key"] == "LOCATION" and p["value"] == "Room A" for p in posted)
    assert any(p["section"] == "Switch" and p["key"] == "SWITCH_LOCATION" and p["value"] == "Room B" for p in posted)


@pytest.mark.asyncio
async def test_device_locations_serializes_shared_host_nodus_updates(tmp_path, monkeypatch):
    app, ingest, system_root, sensor_root, switch_root = await _build_app(tmp_path, monkeypatch)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    switch_mgr = _REAL_SWITCH_SETTINGS_MANAGER(str(switch_root))
    sensor_mgr.save(
        "apvpd-test123",
        {"Sensor": {"TYPE": "nodus", "DEVICE": "aqi", "SENSOR_ID": "apvpd-test123", "LOCATION": "Old"}},
    )
    switch_mgr.save(
        "switch-test123",
        {"Switch": {"TYPE": "nodus", "DEVICE": "switch", "SWITCH_DEVICE_ID": "switch-test123", "SWITCH_LOCATION": "Old"}},
    )
    _write_system_settings(system_root, "apvpd-test123", "apvpd-test123")
    _write_system_settings(system_root, "switch-test123", "apvpd-test123")
    ingest.published_json.clear()

    first_result_released = asyncio.Event()
    second_result_released = asyncio.Event()

    async def _wait_for_config_result(message_id: str, timeout: float = 0):
        if message_id == "cfg-1":
            await first_result_released.wait()
        elif message_id == "cfg-2":
            await second_result_released.wait()
        return {"message_id": message_id, "applied": True, "updated": 1, "error": ""}

    ingest.wait_for_config_result = _wait_for_config_result

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        save_task = asyncio.create_task(
            client.post(
                "/device-locations",
                json=[
                    {"id": "apvpd-test123", "type": "sensor", "location": "Room A"},
                    {"id": "switch-test123", "type": "switch", "location": "Room B"},
                ],
            )
        )

        await asyncio.sleep(0.05)
        assert len(ingest.published_json) == 1
        assert ingest.published_json[0]["topic"] == "nodus/apvpd-test123/config/set"

        first_result_released.set()
        await asyncio.sleep(0.05)
        assert len(ingest.published_json) == 2
        assert all(row["topic"] == "nodus/apvpd-test123/config/set" for row in ingest.published_json)

        second_result_released.set()
        res = await save_task

    assert res.status_code == 200


@pytest.mark.asyncio
async def test_device_locations_prefers_paired_sensor_host_when_switch_system_host_is_stale(tmp_path, monkeypatch):
    app, ingest, system_root, sensor_root, switch_root = await _build_app(tmp_path, monkeypatch)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    switch_mgr = _REAL_SWITCH_SETTINGS_MANAGER(str(switch_root))
    sensor_mgr.save(
        "apvpd-test123",
        {"Sensor": {"TYPE": "nodus", "DEVICE": "aqi", "SENSOR_ID": "apvpd-test123", "LOCATION": "Old"}},
    )
    switch_mgr.save(
        "switch-test123",
        {"Switch": {"TYPE": "nodus", "DEVICE": "switch", "SWITCH_DEVICE_ID": "switch-test123", "SWITCH_LOCATION": "Old"}},
    )
    _write_system_settings(system_root, "apvpd-test123", "apvpd-test123")
    _write_system_settings(system_root, "switch-test123", "switch-test123")
    ingest.published_json.clear()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/device-locations",
            json=[{"id": "switch-test123", "type": "switch", "location": "Room B"}],
        )

    assert res.status_code == 200
    assert len(ingest.published_json) == 1
    assert ingest.published_json[0]["topic"] == "nodus/apvpd-test123/config/set"


@pytest.mark.asyncio
async def test_device_locations_skips_unchanged_rows_and_only_pushes_modified_nodus_devices(tmp_path, monkeypatch):
    app, ingest, system_root, sensor_root, switch_root = await _build_app(tmp_path, monkeypatch)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    switch_mgr = _REAL_SWITCH_SETTINGS_MANAGER(str(switch_root))
    sensor_mgr.save(
        "apvpd-test123",
        {"Sensor": {"TYPE": "nodus", "DEVICE": "aqi", "SENSOR_ID": "apvpd-test123", "LOCATION": "Room A"}},
    )
    sensor_mgr.save(
        "co2-123",
        {"Sensor": {"TYPE": "nodus", "DEVICE": "co2", "SENSOR_ID": "co2-123", "LOCATION": "Room B"}},
    )
    switch_mgr.save(
        "switch-test123",
        {"Switch": {"TYPE": "nodus", "DEVICE": "switch", "SWITCH_DEVICE_ID": "switch-test123", "SWITCH_LOCATION": "Room C"}},
    )
    _write_system_settings(system_root, "apvpd-test123", "apvpd-test123")
    _write_system_settings(system_root, "co2-123", "co2-123")
    _write_system_settings(system_root, "switch-test123", "apvpd-test123")
    ingest.published_json.clear()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/device-locations",
            json=[
                {"id": "apvpd-test123", "type": "sensor", "location": "Room A"},
                {"id": "co2-123", "type": "sensor", "location": "Veg Tent"},
                {"id": "switch-test123", "type": "switch", "location": "Room C"},
            ],
        )

    assert res.status_code == 200
    body = res.json()
    assert body["updated"] == {"sensor": 1, "switch": 0, "nodus_pushed": 1}
    assert len(ingest.published_json) == 1
    assert ingest.published_json[0]["topic"] == "nodus/co2-123/config/set"


@pytest.mark.asyncio
async def test_device_locations_returns_502_when_nodus_config_apply_fails(tmp_path, monkeypatch):
    app, ingest, system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "apvpd-test123",
        {"Sensor": {"TYPE": "nodus", "DEVICE": "aqi", "SENSOR_ID": "apvpd-test123", "LOCATION": "Old"}},
    )
    _write_system_settings(system_root, "apvpd-test123", "apvpd-test123")
    ingest.next_config_result = {"applied": False, "error": "apply_failed"}
    ingest.published_json.clear()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/device-locations",
            json=[{"id": "apvpd-test123", "type": "sensor", "location": "Room A"}],
        )

    assert res.status_code == 502
    body = res.json()
    assert body["ok"] is False
    assert body["error"] == "nodus_remote_apply_failed"
    assert body["results"][0]["id"] == "apvpd-test123"
    assert body["results"][0]["type"] == "sensor"
    assert body["results"][0]["ok"] is False
    assert body["results"][0]["target_host"] == "apvpd-test123"


@pytest.mark.asyncio
async def test_device_locations_resolves_system_root_from_base_dir_only_settings(tmp_path, monkeypatch):
    app, ingest, system_root, sensor_root, switch_root = await _build_app_base_dir_only(tmp_path, monkeypatch)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    switch_mgr = _REAL_SWITCH_SETTINGS_MANAGER(str(switch_root))
    sensor_mgr.save(
        "co2-123",
        {"Sensor": {"TYPE": "nodus", "DEVICE": "co2", "SENSOR_ID": "co2-123", "LOCATION": "Lab"}},
    )
    switch_mgr.save(
        "switch-test123",
        {"Switch": {"TYPE": "nodus", "DEVICE": "switch", "SWITCH_DEVICE_ID": "switch-test123", "SWITCH_LOCATION": "Lab"}},
    )
    _write_system_settings(system_root, "co2-123", "co2-123")
    _write_system_settings(system_root, "switch-test123", "co2-123")
    ingest.published_json.clear()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/device-locations",
            json=[
                {"id": "co2-123", "type": "sensor", "location": "Office"},
                {"id": "switch-test123", "type": "switch", "location": "Office"},
            ],
        )

    assert res.status_code == 200
    assert len(ingest.published_json) == 2
    assert all(row["topic"] == "nodus/co2-123/config/set" for row in ingest.published_json)


@pytest.mark.asyncio
async def test_submit_switch_settings_prefers_paired_sensor_host_when_switch_system_host_is_stale(tmp_path, monkeypatch):
    app, ingest, system_root, sensor_root, switch_root = await _build_app(tmp_path, monkeypatch)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    switch_mgr = _REAL_SWITCH_SETTINGS_MANAGER(str(switch_root))
    sensor_mgr.save(
        "apvpd-test123",
        {"Sensor": {"TYPE": "nodus", "DEVICE": "apvpd", "SENSOR_ID": "apvpd-test123", "LOCATION": "Old Rack"}},
    )
    switch_mgr.save(
        "switch-test123",
        {
            "Switch": {
                "TYPE": "nodus",
                "DEVICE": "switch",
                "SWITCH_DEVICE_ID": "switch-test123",
                "SWITCH_LOCATION": "Old Rack",
                "SWITCH_1_LABEL": "Relay 1",
            }
        },
    )
    _write_system_settings(system_root, "apvpd-test123", "apvpd-test123")
    _write_system_settings(system_root, "switch-test123", "switch-test123")
    ingest.published_json.clear()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/submit-switch-settings",
            data={
                "switch_id": "switch-test123",
                "location": "Veg Rack",
                "SWITCH_1_LABEL": "Lights",
            },
        )

    assert res.status_code == 303
    assert len(ingest.published_json) == 2
    assert all(row["topic"] == "nodus/apvpd-test123/config/set" for row in ingest.published_json)


@pytest.mark.asyncio
async def test_submit_switch_settings_remote_last_state_uses_config_set(tmp_path, monkeypatch):
    app, ingest, system_root, _sensor_root, switch_root = await _build_app(tmp_path, monkeypatch)
    switch_mgr = _REAL_SWITCH_SETTINGS_MANAGER(str(switch_root))
    switch_mgr.save(
        "switch-test123",
        {
            "Switch": {
                "TYPE": "nodus",
                "DEVICE": "switch",
                "SWITCH_DEVICE_ID": "switch-test123",
                "SWITCH_LOCATION": "Old Rack",
                "SWITCH_1_LABEL": "Relay 1",
                "SWITCH_1_CHANNEL_ID": "S1-sernum",
                "SWITCH_1_LAST_STATE": False,
            }
        },
    )
    _write_system_settings(system_root, "switch-test123", "switch-test123")
    ingest.published_json.clear()
    ingest.switch_commands.clear()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/submit-switch-settings",
            data={
                "switch_id": "switch-test123",
                "location": "Old Rack",
                "SWITCH_1_LABEL": "Relay 1",
                "SWITCH_1_LAST_STATE": "true",
            },
        )

    assert res.status_code == 303
    posted = [
        update
        for row in ingest.published_json
        for update in (((row.get("payload") or {}).get("payload") or {}).get("updates") or [])
    ]
    assert posted == [{"section": "Switch", "key": "SWITCH_1_LAST_STATE", "value": True, "name": "switch.toml"}]
    assert all(row["topic"] == "nodus/switch-test123/config/set" for row in ingest.published_json)
    assert ingest.switch_commands == []
    saved = switch_mgr.load("switch-test123")
    assert saved["Switch"]["SWITCH_1_LAST_STATE"] is True


@pytest.mark.asyncio
async def test_submit_switch_settings_remote_last_state_uses_previous_label_mapping_when_label_changes(tmp_path, monkeypatch):
    app, ingest, system_root, _sensor_root, switch_root = await _build_app(tmp_path, monkeypatch)
    switch_mgr = _REAL_SWITCH_SETTINGS_MANAGER(str(switch_root))
    switch_mgr.save(
        "switch-test123",
        {
            "Switch": {
                "TYPE": "nodus",
                "DEVICE": "switch",
                "SWITCH_DEVICE_ID": "switch-test123",
                "SWITCH_LOCATION": "Old Rack",
                "SWITCH_1_LABEL": "Relay 1",
                "SWITCH_1_CHANNEL_ID": "S1-sernum",
                "SWITCH_1_LAST_STATE": False,
            }
        },
    )
    _write_system_settings(system_root, "switch-test123", "switch-test123")
    ingest.published_json.clear()
    ingest.switch_commands.clear()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/submit-switch-settings",
            data={
                "switch_id": "switch-test123",
                "location": "Old Rack",
                "SWITCH_1_LABEL": "Lights",
                "SWITCH_1_LAST_STATE": "true",
            },
        )

    assert res.status_code == 303
    posted = [
        update
        for row in ingest.published_json
        for update in (((row.get("payload") or {}).get("payload") or {}).get("updates") or [])
    ]
    assert posted == [
        {"section": "Switch", "key": "SWITCH_1_LABEL", "value": "Lights", "name": "switch.toml"},
        {"section": "Switch", "key": "SWITCH_1_LAST_STATE", "value": True, "name": "switch.toml"},
    ]
    assert all(row["topic"] == "nodus/switch-test123/config/set" for row in ingest.published_json)
    assert ingest.switch_commands == []
    saved = switch_mgr.load("switch-test123")
    assert saved["Switch"]["SWITCH_1_LABEL"] == "Lights"
    assert saved["Switch"]["SWITCH_1_LAST_STATE"] is True


@pytest.mark.asyncio
async def test_companion_return_reuses_last_dashboard_shell(tmp_path, monkeypatch):
    app, _ingest, _system_root, _sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    monkeypatch.setattr(app.state.route_state, "dashboard_inventory", None)
    monkeypatch.setattr(app.state.route_state, "dashboard_display_settings", None)
    monkeypatch.setattr(
        app.state.route_state,
        "astro_payload",
        (time.monotonic() + 60.0, {"ok": True, "moon_phase_value": 12.0}),
    )
    month_key = datetime.now().date().replace(day=1).isoformat()
    app.state.route_state.biodynamic_payloads[month_key] = (
        time.monotonic() + 60.0,
        {"ok": True, "calendar": []},
    )
    app.state.route_state.dashboard_html.clear()
    render_calls = []

    def _render_dashboard(*_args, **_kwargs):
        render_calls.append(len(render_calls) + 1)
        return iter([f"<html><body>dashboard-shell-{render_calls[-1]}</body></html>"])

    monkeypatch.setattr(saiWebRoutes, "render_dashboard", _render_dashboard)
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_sensors", lambda: [])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_values_and_timestamps", lambda ids: ({}, {}))
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_switch_identities", lambda: [])
    monkeypatch.setattr(saiWebRoutes.statter, "get_all_stats_fast", lambda: {})

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        first = await client.get("/")
        returned = await client.get("/", params={"dashboard_return": "true"})
        regular = await client.get("/")

    assert first.status_code == 200
    assert returned.status_code == 200
    assert regular.status_code == 200
    assert first.text == "<html><body>dashboard-shell-1</body></html>"
    assert returned.text == first.text
    assert returned.headers["x-sensorius-dashboard-shell"] == "hit"
    assert regular.text == "<html><body>dashboard-shell-2</body></html>"
    assert render_calls == [1, 2]


@pytest.mark.asyncio
async def test_dashboard_json_cache_skips_queries_and_expires_after_completion(tmp_path, monkeypatch):
    app, _ingest, _system_root, _sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    monkeypatch.setattr(app.state.route_state, "dashboard_inventory", None)
    monkeypatch.setattr(app.state.route_state, "dashboard_json", {})
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_sensors", lambda: [])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_switch_identities", lambda: [])
    monkeypatch.setattr(saiWebRoutes.statter, "get_all_stats_fast", lambda: {})
    original_clock = time.monotonic
    offset = [0.0]
    monkeypatch.setattr(time, "monotonic", lambda: original_clock() + offset[0])
    calls = []

    def slow_inventory():
        calls.append(1)
        offset[0] += 10.0
        return []

    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_sensors", slow_inventory)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        first = await client.get("/", params={"json_only": "true"})
        second = await client.get("/", params={"json_only": "true", "sensor_id": "All"})
        assert first.status_code == second.status_code == 200
        assert second.json() == first.json()
        assert first.json()["database_fault"] is None
        assert len(calls) == 1
        saiWebRoutes.data_logger.record_database_fault(sqlite3.DatabaseError("database disk image is malformed"))
        cached_with_fault = await client.get("/", params={"json_only": "true"})
        fault = cached_with_fault.json()["database_fault"]
        assert fault["kind"] == "corruption"
        assert len(calls) == 1
        offset[0] += saiWebRoutes._DASHBOARD_JSON_CACHE_TTL_SEC + 1.0
        expired = await client.get("/", params={"json_only": "true"})
        assert expired.status_code == 200
        assert expired.json()["database_fault"] == fault
        assert len(calls) == 2


def test_dashboard_warming_payloads_are_not_stable_shell_content():
    assert saiWebRoutes._dashboard_payload_is_warming({"reason": "warming"}) is True
    assert saiWebRoutes._dashboard_payload_is_warming({"cache_status": "warming"}) is True
    assert saiWebRoutes._dashboard_payload_is_warming({"ok": True, "moon_phase_value": 12.0}) is False


@pytest.mark.asyncio
async def test_dashboard_sensor_locations_ignore_unknown_live_cache_and_use_toml(tmp_path, monkeypatch):
    app, ingest, _system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    app.state.route_state.sensor_locations.clear()
    app.state.route_state.dashboard_json.clear()
    app.state.sensor_map = app.state.runtime_services.sensor_map = [SimpleNamespace(sensor_id="apvpd-test123", location="Grow Tent")]
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "apvpd-test123",
        {
            "Sensor": {
                "TYPE": "nodus",
                "DEVICE": "aqi",
                "SENSOR_ID": "apvpd-test123",
                "LOCATION": "Grow Tent",
            },
            "Display": {"METRIC_1": "Temperature"},
        },
    )

    ingest.mqtt_clients = ["apvpd-test123"]
    ingest.device_location["sensor/apvpd-test123/data"] = "Unknown"

    now_iso = (datetime.now() - timedelta(minutes=1)).isoformat()
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_sensors", lambda: ["apvpd-test123"])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_timestamp", lambda sid: now_iso if sid == "apvpd-test123" else "")
    monkeypatch.setattr(
        saiWebRoutes.data_logger,
        "get_latest_values_and_timestamps",
        lambda ids: (
            {"apvpd-test123": {"Temperature": 72.0}},
            {"apvpd-test123": now_iso},
        ),
    )
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_switch_identities", lambda: [])
    monkeypatch.setattr(saiWebRoutes.statter, "get_all_stats_fast", lambda: {"apvpd-test123": {}})

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get("/", params={"json_only": "true"})

    assert res.status_code == 200
    body = res.json()
    assert body["locations"]["apvpd-test123"] == "Grow Tent"


@pytest.mark.asyncio
async def test_dashboard_include_extras_astro_payload_is_single_flight_and_nonblocking(tmp_path, monkeypatch):
    app = await _build_route_app_with_settings(
        tmp_path,
        monkeypatch,
        {
            "Astral": {
                "LATITUDE": "32.7900",
                "LONGITUDE": "-108.2749",
                "TIMEZONE": "America/Denver",
            },
            "Time": {"TZ": "America/Denver"},
        },
    )
    app.state.route_state.dashboard_json.clear()
    app.state.route_state.dashboard_inventory = None
    app.state.route_state.astro_payload = None

    build_calls = []

    class _FakeLocationInfo:
        def __init__(self, *, latitude, longitude, **kwargs):
            from astral import Observer

            self.observer = Observer(latitude, longitude)

    class _FakeMoon:
        @staticmethod
        def phase(_day):
            return 5.0

        @staticmethod
        def azimuth(*_args, **_kwargs):
            return 180.0

        @staticmethod
        def elevation(*_args, **_kwargs):
            return 20.0

        @staticmethod
        def julianday_2000(_dt):
            return 0.0

        @staticmethod
        def moon_position(_jd):
            return SimpleNamespace(right_ascension=0.1, declination=0.2)

        @staticmethod
        def moonrise(_obs, date=None, tzinfo=None):
            return datetime.combine(date, datetime.min.time(), tzinfo=tzinfo) + timedelta(hours=7)

        @staticmethod
        def moonset(_obs, date=None, tzinfo=None):
            return datetime.combine(date, datetime.min.time(), tzinfo=tzinfo) + timedelta(hours=19)

    def _slow_sun(_obs, date=None, tzinfo=None):
        build_calls.append(time.monotonic())
        time.sleep(0.2)
        return {
            "sunrise": datetime.combine(date, datetime.min.time(), tzinfo=tzinfo) + timedelta(hours=6),
            "sunset": datetime.combine(date, datetime.min.time(), tzinfo=tzinfo) + timedelta(hours=18),
            "noon": datetime.combine(date, datetime.min.time(), tzinfo=tzinfo) + timedelta(hours=12),
        }

    monkeypatch.setattr(saiWebRoutes, "LocationInfo", _FakeLocationInfo)
    monkeypatch.setattr(saiWebRoutes, "_astral_sun", _slow_sun)
    monkeypatch.setattr(saiWebRoutes, "_astral_elevation", lambda *_a, **_k: 15.0)
    monkeypatch.setattr(saiWebRoutes, "_astral_azimuth", lambda *_a, **_k: 180.0)
    monkeypatch.setattr(saiWebRoutes, "_astral_lmst", lambda *_a, **_k: 0.0)
    monkeypatch.setattr(saiWebRoutes, "_astral_moon", _FakeMoon())
    monkeypatch.setattr(saiWebRoutes, "get_skyfield_runtime_if_installed", lambda: None)
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_sensors", lambda: [])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_values_and_timestamps", lambda ids: ({}, {}))
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_switch_identities", lambda: [])
    monkeypatch.setattr(saiWebRoutes.statter, "get_all_stats_fast", lambda: {})

    started = time.monotonic()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res_one, res_two = await asyncio.gather(
            client.get("/", params={"json_only": "true", "include_extras": "true"}),
            client.get("/", params={"json_only": "true", "include_extras": "true"}),
        )
        elapsed = time.monotonic() - started
        positions = await client.get("/api/sky-positions")

    assert res_one.status_code == 200
    assert res_two.status_code == 200
    assert res_one.json()["astro"]["reason"] == "warming"
    assert res_two.json()["astro"]["reason"] == "warming"
    assert positions.status_code == 200
    assert positions.json()["sunrise"] == "06:00"
    assert positions.json()["sun_points"]
    assert positions.json()["moon_points"]
    days = positions.json()["position_29d"]
    assert len(days) == 29
    assert all(0 <= day["moon_reference_angle"] <= 360 for day in days)
    assert any(day["moon_visible_angle"] != day["moon_reference_angle"] for day in days)
    assert len(build_calls) == 1
    assert elapsed < 0.18


@pytest.mark.asyncio
async def test_dashboard_weewx_status_uses_recent_station_data_when_ingest_unknown(tmp_path, monkeypatch):
    app, ingest, _system_root, _sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    app.state.route_state.dashboard_json.clear()
    app.state.route_state.dashboard_inventory = None
    ingest.get_measure_status = lambda _sid: "unknown"

    now_iso = datetime.now().isoformat()
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_sensors", lambda: ["weewx-station"])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_timestamp", lambda sid: now_iso if sid == "weewx-station" else "")
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_values", lambda sid: {"Temperature_F": 72.1} if sid == "weewx-station" else {})
    monkeypatch.setattr(
        saiWebRoutes.data_logger,
        "get_latest_values_and_timestamps",
        lambda ids: (
            {"weewx-station": {"Temperature_F": 72.1, "Wind Speed": 3.0}},
            {"weewx-station": now_iso},
        ),
    )
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_switch_identities", lambda: [])
    monkeypatch.setattr(saiWebRoutes.statter, "get_all_stats_fast", lambda: {"weewx-station": {}})

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get("/", params={"json_only": "true"})

    assert res.status_code == 200
    assert res.json()["statuses"]["weewx-station"] == "online"


@pytest.mark.asyncio
async def test_dashboard_ecowitt_status_uses_ingest_service_state(tmp_path, monkeypatch):
    app, ingest, _system_root, _sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    app.state.route_state.dashboard_json.clear()
    app.state.route_state.dashboard_inventory = None
    ingest.get_measure_status = lambda _sid: "unknown"

    sensor_id = "ecowitt-e8db840f1543"
    now_iso = datetime.now().isoformat()
    app.state.ecowitt_service = SimpleNamespace(status=lambda: {
        "sensor_id": sensor_id,
        "state": "online",
    })
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_sensors", lambda: [sensor_id])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_timestamp", lambda sid: now_iso if sid == sensor_id else "")
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_values", lambda sid: {"Temperature_F": 72.1} if sid == sensor_id else {})
    monkeypatch.setattr(
        saiWebRoutes.data_logger,
        "get_latest_values_and_timestamps",
        lambda ids: ({sensor_id: {"Temperature_F": 72.1}}, {sensor_id: now_iso}),
    )
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_switch_identities", lambda: [])
    monkeypatch.setattr(saiWebRoutes.statter, "get_all_stats_fast", lambda: {sensor_id: {}})

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get("/", params={"json_only": "true"})

    assert res.status_code == 200
    assert res.json()["statuses"][sensor_id] == "online"


@pytest.mark.asyncio
async def test_dashboard_weewx_all_metric_mode_is_not_limited_to_station_defaults(tmp_path, monkeypatch):
    app, ingest, _system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    monkeypatch.setattr(saiWebRoutes, "saiSettings", _AllMetricFakeSaiSettings)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "weewx-station",
        {
            "Sensor": {
                "TYPE": "weewx",
                "DEVICE": "weewx",
                "SENSOR_ID": "weewx-station",
                "LOCATION": "Weather Station",
            },
            "Display": {
                "METRIC_1": "Temperature_F",
                "METRIC_2": "Rel-Humidity",
                "METRIC_3": "Baro-Pressure",
                "METRIC_4": "Rain",
                "METRIC_5": "Wind Speed",
                "METRIC_6": "Wind Direction",
            },
        },
    )

    app.state.route_state.dashboard_json.clear()
    app.state.route_state.dashboard_inventory = None
    app.state.route_state.dashboard_display_settings = None
    now_iso = datetime.now().isoformat()
    station_values = {
        "Temperature_F": 72.1,
        "Rel-Humidity": 44.0,
        "Baro-Pressure": 1012.4,
        "Rain": 0.02,
        WEEWX_RAIN_24H_METRIC: 0.17,
        "Wind Speed": 3.0,
        "Wind Direction": 180.0,
        "Dew Point_F": 52.0,
        "Rain Rate": 0.01,
    }
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_sensors", lambda: ["weewx-station"])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_timestamp", lambda sid: now_iso)
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_values", lambda sid: dict(station_values))
    monkeypatch.setattr(
        saiWebRoutes.data_logger,
        "get_latest_values_and_timestamps",
        lambda ids: ({sid: dict(station_values) for sid in ids}, {sid: now_iso for sid in ids}),
    )
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_metrics", lambda sid: list(station_values.keys()))
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_switch_identities", lambda: [])
    monkeypatch.setattr(saiWebRoutes.statter, "get_all_stats_fast", lambda: {"weewx-station": {}})
    ingest.mqtt_clients = []

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get("/", params={"json_only": "true"})

    assert res.status_code == 200
    body = res.json()
    assert body["expected_gauge_map"]["weewx-station"] == [
        "Temperature_F",
        "Rel-Humidity",
        "Baro-Pressure",
        "Rain",
        "Wind Speed",
        "Wind Direction",
        "Dew Point_F",
        WEEWX_RAIN_24H_METRIC,
        "Rain Rate",
    ]
    style_map = body["expected_display_style_map"]["weewx-station"]
    assert style_map["METRIC_7"] == "Graph6hr"
    assert style_map["METRIC_8"] == "Graph6hr"
    assert style_map["METRIC_9"] == "Graph6hr"


@pytest.mark.asyncio
async def test_dashboard_global_pick6_keeps_summary_then_appends_known_metrics(tmp_path, monkeypatch):
    app, ingest, _system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "weewx-station",
        {
            "Sensor": {
                "TYPE": "weewx",
                "DEVICE": "weewx",
                "SENSOR_ID": "weewx-station",
                "LOCATION": "Weather Station",
            },
            "Display": {
                "METRIC_1": "Temperature_F",
                "METRIC_2": "Rel-Humidity",
                "METRIC_3": "Rain",
                "METRIC_4": WEEWX_RAIN_24H_METRIC,
                "METRIC_5": "Wind Direction",
                "METRIC_6": "Baro-Pressure",
                "METRIC_DISPLAY_MODE": "All",
                "Style": {
                    "METRIC_1": "Graph24hr",
                    "METRIC_2": "Graph24hr",
                    "METRIC_3": "Gauge",
                    "METRIC_4": "Gauge",
                    "METRIC_5": "Gauge",
                    "METRIC_6": "Graph6hr",
                },
            },
        },
    )

    app.state.route_state.dashboard_json.clear()
    app.state.route_state.dashboard_inventory = None
    app.state.route_state.dashboard_display_settings = None
    now_iso = datetime.now().isoformat()
    station_values = {
        "Temperature_F": 72.1,
        "Rel-Humidity": 44.0,
        "Rain": 0.02,
        WEEWX_RAIN_24H_METRIC: 0.17,
        "Baro-Pressure": 1012.4,
        "Wind Speed": 3.0,
        "Wind Direction": None,
    }
    readings = {"weewx-station": station_values, "ecowitt-test": {"Wind Direction": 180}}
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_sensors", lambda: list(readings))
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_timestamp", lambda sid: now_iso)
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_values", lambda sid: readings.get(sid, {}))
    monkeypatch.setattr(
        saiWebRoutes.data_logger,
        "get_latest_values_and_timestamps",
        lambda ids: ({sid: readings.get(sid, {}) for sid in ids}, {sid: now_iso for sid in ids}),
    )
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_metrics", lambda sid: list(readings.get(sid, {})))
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_switch_identities", lambda: [])
    monkeypatch.setattr(saiWebRoutes.statter, "get_all_stats_fast", lambda: {"weewx-station": {}})
    ingest.mqtt_clients = []

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get("/", params={"json_only": "true"})
        dashboard = await client.get("/")

    assert res.status_code == dashboard.status_code == 200
    body = res.json()
    assert body["expected_gauge_map"]["weewx-station"] == [
        "Temperature_F",
        "Rel-Humidity",
        "Rain",
        WEEWX_RAIN_24H_METRIC,
        "Baro-Pressure",
        "Wind Speed",
    ]
    assert body["expected_gauge_map"]["ecowitt-test"] == ["Wind Direction"]
    assert body["expected_display_style_map"]["weewx-station"]["METRIC_5"] == "Graph6hr"
    assert "id='weewx-station_Wind_Direction_container'" not in dashboard.text
    assert "id='ecowitt-test_Wind_Direction_container'" in dashboard.text


@pytest.mark.asyncio
async def test_dashboard_read_does_not_rewrite_metric_positions_for_offline_sensors(tmp_path, monkeypatch):
    app, ingest, _system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    app.state.route_state.sensor_locations.clear()
    app.state.route_state.dashboard_inventory = None
    app.state.sensor_map = app.state.runtime_services.sensor_map = []
    saiWebRoutes.sensor_map = []
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    for sid in ("aqi-a", "aqi-b", "aqi-c"):
        sensor_mgr.save(
            sid,
            {
                "Sensor": {"TYPE": "nodus", "DEVICE": "aqi", "SENSOR_ID": sid, "LOCATION": sid},
                "Display": {"METRIC_1": "Temperature"},
            },
        )

    _PersistentFakeSaiSettings.STORED_SETTINGS = {
        "MetricPosition": {"aqi-a": 1, "aqi-b": 2, "aqi-c": 3},
    }
    monkeypatch.setattr(saiWebRoutes, "saiSettings", _PersistentFakeSaiSettings)
    monkeypatch.setattr(saiSettingsModule, "saiSettings", _PersistentFakeSaiSettings)

    app.state.route_state.dashboard_json.clear()
    now_iso = (datetime.now() - timedelta(minutes=1)).isoformat()
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_sensors", lambda: ["aqi-a", "aqi-c"])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_timestamp", lambda sid: now_iso if sid in {"aqi-a", "aqi-c"} else "")
    monkeypatch.setattr(
        saiWebRoutes.data_logger,
        "get_latest_values_and_timestamps",
        lambda ids: (
            {sid: {"Temperature": 72.0} for sid in ids},
            {sid: now_iso for sid in ids},
        ),
    )
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_metrics", lambda sid: ["Temperature"])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_switch_identities", lambda: [])
    monkeypatch.setattr(saiWebRoutes.statter, "get_all_stats_fast", lambda: {"aqi-a": {}, "aqi-c": {}})
    ingest.mqtt_clients = []

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get("/", params={"json_only": "true"})

    assert res.status_code == 200
    body = res.json()
    assert body["available"] == ["aqi-a", "aqi-c"]
    assert _PersistentFakeSaiSettings.STORED_SETTINGS["MetricPosition"] == {
        "aqi-a": 1,
        "aqi-b": 2,
        "aqi-c": 3,
    }


@pytest.mark.asyncio
async def test_dashboard_json_sanitizes_sideways_sensor_and_keeps_other_values(tmp_path, monkeypatch):
    app, ingest, _system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    app.state.route_state.dashboard_json.clear()
    app.state.route_state.dashboard_inventory = None
    app.state.sensor_map = app.state.runtime_services.sensor_map = []
    saiWebRoutes.sensor_map = []
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    for sid in ("aqi-a", "aqi-b", "aqi-c"):
        sensor_mgr.save(
            sid,
            {
                "Sensor": {"TYPE": "nodus", "DEVICE": "aqi", "SENSOR_ID": sid, "LOCATION": sid},
                "Display": {"METRIC_1": "Temperature"},
            },
        )

    now_iso = (datetime.now() - timedelta(minutes=1)).isoformat()
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_sensors", lambda: ["aqi-a", "aqi-b", "aqi-c"])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_timestamp", lambda sid: now_iso)
    monkeypatch.setattr(
        saiWebRoutes.data_logger,
        "get_latest_values_and_timestamps",
        lambda ids: (
            {
                "aqi-a": {"Temperature": 72.0},
                "aqi-b": {"Temperature": math.nan},
                "aqi-c": {"Temperature": 74.0},
            },
            {sid: now_iso for sid in ids},
        ),
    )
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_metrics", lambda sid: ["Temperature"])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_switch_identities", lambda: [])
    monkeypatch.setattr(saiWebRoutes.statter, "get_all_stats_fast", lambda: (_ for _ in ()).throw(RuntimeError("stats down")))
    monkeypatch.setattr(saiWebRoutes.statter, "get_24hr_stats", lambda sid: {})
    ingest.mqtt_clients = []

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get("/", params={"json_only": "true"})

    assert res.status_code == 200
    body = res.json()
    assert body["values"]["aqi-a"]["Temperature"] == 72.0
    assert body["values"]["aqi-b"]["Temperature"] is None
    assert body["values"]["aqi-c"]["Temperature"] == 74.0
    assert body["stats"] == {"aqi-a": {}, "aqi-b": {}, "aqi-c": {}}


@pytest.mark.asyncio
async def test_dashboard_json_falls_back_per_sensor_when_bulk_latest_values_fail(tmp_path, monkeypatch):
    app, ingest, _system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    app.state.route_state.dashboard_json.clear()
    app.state.route_state.dashboard_inventory = None
    app.state.sensor_map = app.state.runtime_services.sensor_map = []
    saiWebRoutes.sensor_map = []
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    for sid in ("aqi-a", "aqi-b", "aqi-c"):
        sensor_mgr.save(
            sid,
            {
                "Sensor": {"TYPE": "nodus", "DEVICE": "aqi", "SENSOR_ID": sid, "LOCATION": sid},
                "Display": {"METRIC_1": "Temperature"},
            },
        )

    now_iso = (datetime.now() - timedelta(minutes=1)).isoformat()
    values_by_sid = {
        "aqi-a": {"Temperature": 72.0},
        "aqi-b": RuntimeError("sensor read failed"),
        "aqi-c": {"Temperature": 74.0},
    }

    def _latest_values(sid):
        item = values_by_sid[sid]
        if isinstance(item, Exception):
            raise item
        return dict(item)

    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_sensors", lambda: ["aqi-a", "aqi-b", "aqi-c"])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_timestamp", lambda sid: now_iso)
    monkeypatch.setattr(
        saiWebRoutes.data_logger,
        "get_latest_values_and_timestamps",
        lambda ids: (_ for _ in ()).throw(RuntimeError("bulk latest failed")),
    )
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_values", _latest_values)
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_metrics", lambda sid: ["Temperature"])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_switch_identities", lambda: [])
    monkeypatch.setattr(saiWebRoutes.statter, "get_all_stats_fast", lambda: {"aqi-a": {}, "aqi-b": {}, "aqi-c": {}})
    ingest.mqtt_clients = []

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get("/", params={"json_only": "true"})

    assert res.status_code == 200
    body = res.json()
    assert body["values"]["aqi-a"]["Temperature"] == 72.0
    assert body["values"]["aqi-b"] == {}
    assert body["values"]["aqi-c"]["Temperature"] == 74.0


@pytest.mark.asyncio
async def test_dashboard_metric_position_reorder_preserves_hidden_sensor_slots(tmp_path, monkeypatch):
    app, ingest, _system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    app.state.route_state.sensor_locations.clear()
    app.state.route_state.dashboard_inventory = None
    app.state.sensor_map = app.state.runtime_services.sensor_map = []
    saiWebRoutes.sensor_map = []
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    for sid in ("aqi-a", "aqi-b", "aqi-c"):
        sensor_mgr.save(
            sid,
            {
                "Sensor": {"TYPE": "nodus", "DEVICE": "aqi", "SENSOR_ID": sid, "LOCATION": sid},
                "Display": {"METRIC_1": "Temperature"},
            },
        )

    _PersistentFakeSaiSettings.STORED_SETTINGS = {
        "MetricPosition": {"aqi-a": 1, "aqi-b": 2, "aqi-c": 3},
    }
    monkeypatch.setattr(saiWebRoutes, "saiSettings", _PersistentFakeSaiSettings)
    monkeypatch.setattr(saiSettingsModule, "saiSettings", _PersistentFakeSaiSettings)

    app.state.route_state.dashboard_json.clear()
    now_iso = (datetime.now() - timedelta(minutes=1)).isoformat()
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_sensors", lambda: ["aqi-a", "aqi-c"])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_timestamp", lambda sid: now_iso if sid in {"aqi-a", "aqi-c"} else "")
    monkeypatch.setattr(
        saiWebRoutes.data_logger,
        "get_latest_values_and_timestamps",
        lambda ids: (
            {sid: {"Temperature": 72.0} for sid in ids},
            {sid: now_iso for sid in ids},
        ),
    )
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_metrics", lambda sid: ["Temperature"])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_switch_identities", lambda: [])
    monkeypatch.setattr(saiWebRoutes.statter, "get_all_stats_fast", lambda: {"aqi-a": {}, "aqi-c": {}})
    ingest.mqtt_clients = []

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post("/dashboard/metric-position", json={"sensor_id": "aqi-c", "direction": "up"})

    assert res.status_code == 200
    body = res.json()
    assert body["order"] == ["aqi-c", "aqi-a"]
    assert _PersistentFakeSaiSettings.STORED_SETTINGS["MetricPosition"] == {
        "aqi-c": 1,
        "aqi-b": 2,
        "aqi-a": 3,
    }


@pytest.mark.asyncio
async def test_dashboard_switch_row_position_is_persisted(tmp_path, monkeypatch):
    app, ingest, *_ = await _build_app(tmp_path, monkeypatch)
    app.state.sensor_map = app.state.runtime_services.sensor_map = []
    saiWebRoutes.sensor_map = []
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_sensors", lambda: ["aqi-a"])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_timestamp", lambda sid: datetime.now().isoformat())
    ingest.mqtt_clients = []
    _PersistentFakeSaiSettings.STORED_SETTINGS = {
        "MetricPosition": {"aqi-a": 1, "offline-sensor": 2},
    }
    monkeypatch.setattr(saiWebRoutes, "saiSettings", _PersistentFakeSaiSettings)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post("/dashboard/metric-position", json={
            "sensor_id": "__switches__", "direction": "up", "include_switches": True,
        })
        assert res.status_code == 200
        assert res.json()["order"] == ["__switches__", "aqi-a"]
        assert _PersistentFakeSaiSettings.STORED_SETTINGS["MetricPosition"] == {
            "__switches__": 1, "offline-sensor": 2, "aqi-a": 3,
        }
        top = await client.post("/dashboard/metric-position", json={
            "sensor_id": "__switches__", "direction": "up", "include_switches": True,
        })
        assert top.json()["moved"] is False
        down = await client.post("/dashboard/metric-position", json={
            "sensor_id": "aqi-a", "direction": "up", "include_switches": True,
        })
        assert down.json()["order"] == ["aqi-a", "__switches__"]
        assert _PersistentFakeSaiSettings.STORED_SETTINGS["MetricPosition"]["__switches__"] == 3


@pytest.mark.asyncio
async def test_dashboard_merges_switch_cards_for_same_location(tmp_path, monkeypatch):
    app, ingest, _system_root, sensor_root, switch_root = await _build_app(tmp_path, monkeypatch)
    app.state.route_state.sensor_locations.clear()
    app.state.route_state.dashboard_inventory = None
    app.state.route_state.dashboard_json.clear()
    app.state.sensor_map = app.state.runtime_services.sensor_map = []
    saiWebRoutes.sensor_map = []
    saiWebRoutes.switch_controllers = {}

    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    switch_mgr = _REAL_SWITCH_SETTINGS_MANAGER(str(switch_root))

    sensor_mgr.save(
        "co2-ykdvea",
        {
            "Sensor": {
                "TYPE": "nodus",
                "DEVICE": "aqi",
                "SENSOR_ID": "co2-ykdvea",
                "LOCATION": "OfficeDesk",
            },
            "Display": {"METRIC_1": "CO2"},
        },
    )
    switch_mgr.save(
        "switch-ykdvea",
        {
            "Switch": {
                "TYPE": "nodus",
                "SWITCH_DEVICE_ID": "switch-ykdvea",
                "SWITCH_LOCATION": "OfficeDesk",
                "SWITCH_1_LABEL": "Fan",
                "SWITCH_1_CHANNEL_ID": "S1-ykdvea",
                "SWITCH_1_ENABLE_PIN": "installed",
            },
        },
    )
    switch_mgr.save(
        "switch-zbcalz",
        {
            "Switch": {
                "TYPE": "nodus",
                "SWITCH_DEVICE_ID": "switch-zbcalz",
                "SWITCH_LOCATION": "OfficeDesk",
                "SWITCH_1_LABEL": "Pump",
                "SWITCH_1_CHANNEL_ID": "S1-zbcalz",
                "SWITCH_1_ENABLE_PIN": "installed",
            },
        },
    )

    now_iso = (datetime.now() - timedelta(minutes=1)).isoformat()
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_sensors", lambda: ["co2-ykdvea"])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_timestamp", lambda sid: now_iso if sid == "co2-ykdvea" else "")
    monkeypatch.setattr(
        saiWebRoutes.data_logger,
        "get_latest_values_and_timestamps",
        lambda ids: (
            {"co2-ykdvea": {"CO2": 1271.0}},
            {"co2-ykdvea": now_iso},
        ),
    )
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_metrics", lambda sid: ["CO2"])
    monkeypatch.setattr(
        saiWebRoutes.data_logger,
        "get_switch_identities",
        lambda: [
            {
                "switch_id": "switch-ykdvea",
                "switch_key": "S1-ykdvea::Fan",
                "channel_id": "S1-ykdvea",
                "label": "Fan",
                "location": "OfficeDesk",
            },
            {
                "switch_id": "switch-zbcalz",
                "switch_key": "S1-zbcalz::Pump",
                "channel_id": "S1-zbcalz",
                "label": "Pump",
                "location": "OfficeDesk",
            },
        ],
    )
    monkeypatch.setattr(saiWebRoutes.statter, "get_all_stats_fast", lambda: {"co2-ykdvea": {}})

    ingest.mqtt_clients = ["co2-ykdvea"]
    ingest._switch_state_cache = {
        "switch-ykdvea": {"S1-ykdvea": "on"},
        "switch-zbcalz": {"S1-zbcalz": "off"},
    }
    ingest.nodus_switch_topic_map = {
        "nodus/S1-ykdvea/state": {
            "switch_id": "switch-ykdvea",
            "channel_id": "S1-ykdvea",
            "label": "Fan",
        },
        "nodus/S1-zbcalz/state": {
            "switch_id": "switch-zbcalz",
            "channel_id": "S1-zbcalz",
            "label": "Pump",
        },
    }
    ingest.device_location = {
        "nodus/S1-ykdvea/state": "OfficeDesk",
        "nodus/S1-zbcalz/state": "OfficeDesk",
    }

    _PersistentFakeSaiSettings.STORED_SETTINGS = {}
    monkeypatch.setattr(saiWebRoutes, "saiSettings", _PersistentFakeSaiSettings)
    monkeypatch.setattr(saiSettingsModule, "saiSettings", _PersistentFakeSaiSettings)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get("/")
        moved = await client.post("/dashboard/metric-position", json={
            "sensor_id": "__switches__", "direction": "up", "include_switches": True,
        })
        assert moved.status_code == 200
        assert moved.json()["order"] == ["__switches__", "co2-ykdvea"]
        restored = await client.get("/")
        assert read_config(restored.text)["dashboardRowOrder"] == ["__switches__", "co2-ykdvea"]
        assert "aria-label='Move Switches row up'" in restored.text
        assert "aria-label='Move Switches row down'" in restored.text

    assert res.status_code == 200
    assert res.headers["cache-control"] == "no-store, max-age=0"
    assert res.headers["pragma"] == "no-cache"
    assert res.text.count("class='switch-metric-container'") == 1
    assert "data-switch-ids='switch-ykdvea,switch-zbcalz'" in res.text
    assert "<td>Fan " in res.text or "<td>Fan</td>" in res.text
    assert "<td>Pump " in res.text or "<td>Pump</td>" in res.text


@pytest.mark.asyncio
async def test_dashboard_json_ignores_stale_switch_settings_without_channels(tmp_path, monkeypatch):
    app, ingest, _system_root, sensor_root, switch_root = await _build_app(tmp_path, monkeypatch)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    switch_mgr = _REAL_SWITCH_SETTINGS_MANAGER(str(switch_root))

    sensor_mgr.save(
        "aqi-i2c-1-ff-sensorius",
        {
            "Sensor": {
                "TYPE": "local",
                "DEVICE": "aqi",
                "SENSOR_ID": "aqi-i2c-1-ff-sensorius",
                "LOCATION": "Unknown",
            },
            "Display": {"METRIC_1": "Air Quality"},
        },
    )
    switch_mgr.save(
        "switch-test123",
        {
            "Switch": {
                "TYPE": "nodus",
                "SWITCH_DEVICE_ID": "switch-test123",
                "SWITCH_LOCATION": "Unknown",
            },
        },
    )

    app.state.route_state.dashboard_json.clear()
    app.state.route_state.dashboard_inventory = None
    app.state.route_state.dashboard_display_settings = None
    now_iso = (datetime.now() - timedelta(minutes=1)).isoformat()
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_sensors", lambda: ["aqi-i2c-1-ff-sensorius"])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_timestamp", lambda sid: now_iso if sid == "aqi-i2c-1-ff-sensorius" else "")
    monkeypatch.setattr(
        saiWebRoutes.data_logger,
        "get_latest_values_and_timestamps",
        lambda ids: (
            {"aqi-i2c-1-ff-sensorius": {"Air Quality": 95.0}},
            {"aqi-i2c-1-ff-sensorius": now_iso},
        ),
    )
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_metrics", lambda sid: ["Air Quality"])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_switch_identities", lambda: [])
    monkeypatch.setattr(
        saiWebRoutes.statter,
        "get_all_stats_fast",
        lambda: {"aqi-i2c-1-ff-sensorius": {"Air Quality": {"min": 90.0, "avg": 95.0, "max": 100.0}}},
    )
    ingest.mqtt_clients = ["aqi-i2c-1-ff-sensorius"]

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        html_res = await client.get("/")
        json_res = await client.get("/?json_only=true")

    assert html_res.status_code == 200
    assert json_res.status_code == 200
    assert "class='switch-metric-container'" not in html_res.text
    payload = json_res.json()
    assert payload["available_switches"] == []
    assert payload["renderable_switches"] == []
    assert payload["renderable_switches_view"] == []


@pytest.mark.asyncio
async def test_dashboard_json_reports_switch_only_nodus_discovery_for_layout_refresh(tmp_path, monkeypatch):
    app, ingest, _system_root, _sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)

    app.state.route_state.dashboard_json.clear()
    app.state.route_state.dashboard_inventory = None
    saiWebRoutes.switch_controllers = {}
    app.state.switch_controllers = app.state.runtime_services.switch_controllers = {}

    switch_id = "relay-standalone"
    channel_id = "S1-standalone"
    ingest.get_known_switch_devices = lambda: [switch_id]
    ingest.nodus_switch_topic_map = {
        f"nodus/{channel_id}/state": {
            "switch_id": switch_id,
            "channel_id": channel_id,
            "label": "Pump",
            "kind": "state",
        }
    }
    ingest._switch_state_cache = {switch_id: {channel_id: "off", "Pump": "off"}}
    ingest.device_location = {f"nodus/{channel_id}/state": "Shed"}

    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_sensors", lambda: [])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_values_and_timestamps", lambda ids: ({}, {}))
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_switch_identities", lambda: [])
    monkeypatch.setattr(saiWebRoutes.statter, "get_all_stats_fast", lambda: {})

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get("/?json_only=true")

    assert res.status_code == 200
    body = res.json()
    assert channel_id in body["available_switches"]
    assert switch_id in body["renderable_switches"]
    assert switch_id in body["renderable_switches_view"]


@pytest.mark.asyncio
async def test_dashboard_json_reports_live_nodus_shadow_without_db_rows(tmp_path, monkeypatch):
    app, ingest, _system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "co2-pmoopn",
        {
            "Sensor": {
                "TYPE": "nodus",
                "DEVICE": "co2",
                "SENSOR_ID": "co2-pmoopn",
                "LOCATION": "Propagation Tent",
            },
            "Display": {"METRIC_1": "CO2", "METRIC_2": "Temperature"},
        },
    )

    app.state.route_state.dashboard_json.clear()
    app.state.route_state.dashboard_inventory = None
    app.state.route_state.sensor_ids_payload = None
    app.state.route_state.sensor_ids_until = 0.0
    ingest.nodus_liveness["co2-pmoopn"] = {
        "state": "degraded",
        "last_seen_s": 1.0,
        "last_report_s": None,
    }

    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_sensors", lambda: [])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_timestamp", lambda _sid: "")
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_values_and_timestamps", lambda ids: ({}, {}))
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_metrics", lambda _sid: [])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_switch_identities", lambda: [])
    monkeypatch.setattr(saiWebRoutes.statter, "get_all_stats_fast", lambda: {})

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get("/?json_only=true")
        ids_res = await client.get("/sensor-ids")

    assert res.status_code == 200
    body = res.json()
    assert "co2-pmoopn" in body["available"]
    assert body["expected_gauge_map"]["co2-pmoopn"][:2] == ["CO2", "Temperature"]
    assert ids_res.status_code == 200
    assert "co2-pmoopn" in ids_res.json()


@pytest.mark.asyncio
async def test_dashboard_json_hides_retained_only_nodus_shadow_without_db_rows(tmp_path, monkeypatch):
    app, ingest, _system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "co2-stale",
        {
            "Sensor": {
                "TYPE": "nodus",
                "DEVICE": "co2",
                "SENSOR_ID": "co2-stale",
                "LOCATION": "Propagation Tent",
            },
            "Display": {"METRIC_1": "CO2"},
        },
    )

    app.state.route_state.dashboard_json.clear()
    app.state.route_state.dashboard_inventory = None
    app.state.route_state.sensor_ids_payload = None
    app.state.route_state.sensor_ids_until = 0.0
    ingest.nodus_liveness["co2-stale"] = {
        "state": "unknown",
        "retained_seen_s": 1.0,
        "last_seen_s": None,
        "last_report_s": None,
    }

    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_sensors", lambda: [])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_timestamp", lambda _sid: "")
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_values_and_timestamps", lambda ids: ({}, {}))
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_metrics", lambda _sid: [])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_switch_identities", lambda: [])
    monkeypatch.setattr(saiWebRoutes.statter, "get_all_stats_fast", lambda: {})

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get("/?json_only=true")

    assert res.status_code == 200
    assert "co2-stale" not in res.json()["available"]


@pytest.mark.asyncio
async def test_dashboard_json_ignores_incomplete_switch_identity_without_channel_id(tmp_path, monkeypatch):
    app, ingest, _system_root, _sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)

    app.state.route_state.dashboard_json.clear()
    app.state.route_state.dashboard_inventory = None
    saiWebRoutes.switch_controllers = {}
    app.state.switch_controllers = app.state.runtime_services.switch_controllers = {}

    ingest.get_known_switch_devices = lambda: ["switch-test123"]
    ingest.nodus_switch_topic_map = {}
    ingest._switch_state_cache = {}

    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_sensors", lambda: [])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_values_and_timestamps", lambda ids: ({}, {}))
    monkeypatch.setattr(
        saiWebRoutes.data_logger,
        "get_switch_identities",
        lambda: [
            {
                "switch_id": "switch-test123",
                "switch_key": "switch-test123::Relay 1",
                "channel_id": "",
                "label": "Relay 1",
                "location": "Unknown",
            }
        ],
    )
    monkeypatch.setattr(saiWebRoutes.statter, "get_all_stats_fast", lambda: {})

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get("/?json_only=true")

    assert res.status_code == 200
    body = res.json()
    assert body["available_switches"] == []
    assert body["renderable_switches"] == []
    assert body["renderable_switches_view"] == []


@pytest.mark.asyncio
async def test_dashboard_display_style_prefers_sensor_settings_over_global_default(tmp_path, monkeypatch):
    app, ingest, _system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "apvpd-test123",
        {
            "Sensor": {"TYPE": "nodus", "DEVICE": "aqi", "SENSOR_ID": "apvpd-test123", "LOCATION": "Grow Tent"},
            "Display": {
                "METRIC_1": "Temperature",
                "METRIC_TILE_STYLE": "Chrome",
                "Style": {
                    "METRIC_1": "Graph6hr",
                },
            },
        },
    )

    _PersistentFakeSaiSettings.STORED_SETTINGS = {
        "Display": {"display_style": "Graph24hr"},
    }
    monkeypatch.setattr(saiWebRoutes, "saiSettings", _PersistentFakeSaiSettings)
    monkeypatch.setattr(saiSettingsModule, "saiSettings", _PersistentFakeSaiSettings)

    app.state.route_state.dashboard_json.clear()
    app.state.route_state.dashboard_inventory = None
    now_iso = (datetime.now() - timedelta(minutes=1)).isoformat()
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_sensors", lambda: ["apvpd-test123"])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_timestamp", lambda sid: now_iso)
    monkeypatch.setattr(
        saiWebRoutes.data_logger,
        "get_latest_values_and_timestamps",
        lambda ids: (
            {sid: {"Temperature": 72.0} for sid in ids},
            {sid: now_iso for sid in ids},
        ),
    )
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_metrics", lambda sid: ["Temperature"])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_switch_identities", lambda: [])
    monkeypatch.setattr(saiWebRoutes.statter, "get_all_stats_fast", lambda: {"apvpd-test123": {}})
    ingest.mqtt_clients = []

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get("/", params={"json_only": "true"})

    assert res.status_code == 200
    body = res.json()
    assert body["metric_tile_style_map"]["apvpd-test123"] == "Chrome"
    style_map = body["expected_display_style_map"]["apvpd-test123"]
    assert style_map["METRIC_1"] == "Graph6hr"
    assert style_map["METRIC_2"] == "Gauge"


def test_dashboard_gauge_init_preserves_configured_metric_display_style():
    from sensorius.saiHtml import get_gauge_config
    from testApparatus.webui_contract_helpers import render_dashboard

    ingest = SimpleNamespace(expected_gauge_map={})
    gauge_config = get_gauge_config()
    html = "".join(
        render_dashboard(
            "All",
            None,
            ["co2-ykdvea"],
            {"co2-ykdvea": {"CO2": 718.0}},
            {"co2-ykdvea": {"CO2": {"min": 700.0, "avg": 718.0, "max": 730.0}}},
            ingest,
            gauge_config=gauge_config,
            expected_gauge_map={"co2-ykdvea": ["CO2"]},
            expected_display_style_map={"co2-ykdvea": {"METRIC_1": "Graph24hr"}},
            display_style="Gauge",
        )
    )

    assert "data-display-style='Graph24hr'" in html
    assert "registerContainerStyle(container, 'Gauge')" not in html
    assert "const initialStyle = window.normalizeDisplayStyle(container.dataset.displayStyle" in html


def test_dashboard_dynamic_sensor_settings_gear_uses_bound_sensor_id():
    from sensorius.saiHtml import get_gauge_config
    from testApparatus.webui_contract_helpers import render_dashboard

    ingest = SimpleNamespace(expected_gauge_map={})
    gauge_config = get_gauge_config()
    html = "".join(
        render_dashboard(
            "All",
            None,
            ["co2-ykdvea"],
            {"co2-ykdvea": {"CO2": 718.0}},
            {"co2-ykdvea": {"CO2": {"min": 700.0, "avg": 718.0, "max": 730.0}}},
            ingest,
            gauge_config=gauge_config,
            expected_gauge_map={"co2-ykdvea": ["CO2"]},
            expected_display_style_map={"co2-ykdvea": {"METRIC_1": "Graph24hr"}},
            display_style="Gauge",
        )
    )

    assert "settingsLink.addEventListener('click'" in html
    assert 'onclick="window.editSensorSettings && window.editSensorSettings(sidLower)' not in html


def test_dashboard_biodynamic_calendar_card_has_calendar_button():
    from sensorius.saiHtml import get_gauge_config
    from testApparatus.webui_contract_helpers import render_dashboard

    ingest = SimpleNamespace(expected_gauge_map={})
    gauge_config = get_gauge_config()
    html = "".join(
        render_dashboard(
            "All",
            None,
            ["co2-ykdvea"],
            {"co2-ykdvea": {"CO2": 718.0}},
            {"co2-ykdvea": {"CO2": {"min": 700.0, "avg": 718.0, "max": 730.0}}},
            ingest,
            gauge_config=gauge_config,
            expected_gauge_map={"co2-ykdvea": ["CO2"]},
            expected_display_style_map={"co2-ykdvea": {"METRIC_1": "Gauge"}},
            display_style="Gauge",
        )
    )

    assert "Biodynamic Calendar</div>" in html
    assert "class='bio-open-btn' id='bioOpenBtn'" in html
    assert "title='View Ponoma'" in html
    assert "<span class='bio-open-btn-label'>PONOMA</span>" in html
    assert "<div class='bio-daylight' id='bioDaylightLine'></div>" in html
    assert "daylightEl.textContent = '';" in html
    assert ".bio-open-btn{display:inline-flex;" in html
    assert "#bioBox{width:230px;box-sizing:border-box;overflow:hidden;align-items:stretch;}" in html
    assert "#bioBox .astro-card{width:100%;min-width:0;align-items:stretch;box-sizing:border-box;height:100%;}" in html
    assert "text-transform:uppercase" in html
    assert "window.openBiodynamicCalendar = function(){" in html
    assert "setBioOpenButtonLoading(true);" in html
    assert "window.requestAnimationFrame(function(){" in html
    assert "window.requestAnimationFrame(function(){ window.location.assign('/calendar'); });" in html
    assert "window.addEventListener('pageshow', function(){ setBioOpenButtonLoading(false); });" in html
    assert "fetch('/api/biodynamic-calendar-companion'" not in html
    assert "url.port = '8765'" not in html
    assert "bioOpenBtn.addEventListener('click'" in html
    assert "window.openBiodynamicCalendar) window.openBiodynamicCalendar();" in html
    assert "class='dashboard-content'" in html
    assert "id='dashboardThemeBtn' class='dashboard-header-action'" in html
    assert "/ui_static/icons/dashboard-theme.svg" in html
    assert "id='dashboardThemeView'" in html
    assert "data-dashboard-preview-theme='leaf-crop'" in html
    assert "function openDashboardThemeView(){" in html
    assert "function closeDashboardThemeView(){" in html


def test_dashboard_weather_forecast_card_has_caelus_button():
    from sensorius.saiHtml import get_gauge_config
    from testApparatus.webui_contract_helpers import render_dashboard

    ingest = SimpleNamespace(expected_gauge_map={})
    gauge_config = get_gauge_config()
    html = "".join(
        render_dashboard(
            "All",
            None,
            ["co2-ykdvea"],
            {"co2-ykdvea": {"CO2": 718.0}},
            {"co2-ykdvea": {"CO2": {"min": 700.0, "avg": 718.0, "max": 730.0}}},
            ingest,
            gauge_config=gauge_config,
            expected_gauge_map={"co2-ykdvea": ["CO2"]},
            expected_display_style_map={"co2-ykdvea": {"METRIC_1": "Gauge"}},
            display_style="Gauge",
            weather_forecast_theme="desert",
            dashboard_background_theme="flower",
        )
    )

    assert "<body class='dashboard-page dashboard-theme-flower'>" in html
    assert "24 Hour Forecast</div>" in html
    assert "<dt id='forecastPrecipLabel'>Rain</dt><dd id='forecastPrecipChance'>--</dd>" in html
    assert "class='astro-box forecast-scene-pending' id='weatherForecastBox'" in html
    assert "class='astro-box weather-theme-desert' id='weatherForecastBox'" not in html
    assert "background:var(--forecast-scene-bg)" in html
    assert "background:var(--forecast-button)" in html
    assert "forecast-scene-clear-day" in html
    assert "forecast-scene-clear-night" in html
    assert "forecast-scene-cloudy-day" in html
    assert "forecast-scene-cloudy-night" in html
    assert "forecast-scene-rain-day" in html
    assert "forecast-scene-rain-night" in html
    assert "--forecast-scene-bg:radial-gradient(circle at 82% 17%" in html
    assert "linear-gradient(165deg,#236b96 0%,#3a82a6 58%,#72aec2 100%)" in html
    assert "--forecast-panel:rgba(9,48,69,.82)" in html
    assert "--forecast-ink:#fff;--forecast-muted:#d9eff8" in html
    assert "--forecast-ink:#14252d;--forecast-muted:#31444d" in html
    assert "color:var(--forecast-button-ink)" in html
    assert "Array.isArray(data && data.hourly) ? data.hourly.slice(0, 3)" in html
    assert "precipitation > 0.05" in html
    assert "averageCloud >= 45" in html
    assert "function forecastStationMinutes(data){" in html
    assert "const daybreak = (sunrise - 30 + 1440) % 1440;" in html
    assert "const dusk = (sunset + 30) % 1440;" in html
    assert "isNight = !forecastMinuteInWindow(minutes, daybreak, dusk);" in html
    assert "applyForecastScene(window.__weatherForecastPayload); }, 60000);" in html
    assert "applyForecastScene(data);" in html
    assert "function forecastPrecipitationKind(data, cur){" in html
    assert "return /snow|sleet/.test(text) ? 'Snow' : 'Rain';" in html
    assert "setForecastPrecipitation(data, cur);" in html
    assert "`${Math.round(Math.max(0, Math.min(100, chance)))}% chance`" in html
    assert "Loading forecast..." not in html
    assert "class='forecast-open-btn' id='forecastFiveDayBtn'" in html
    assert "aria-label='Open Caelus weather forecast' title='Caelus Forecast'" in html
    assert "<span class='forecast-open-btn-label'>Caelus Forecast</span>" in html
    assert "<span class='spinner dashboard-card-spinner' aria-hidden='true'></span>" in html
    assert "/api/weather-forecast?days=1" in html
    assert "/api/weather-forecast?days=1&force_refresh=true" in html
    assert "window.location.assign('/weather-forecast')" in html
    assert "window.__weatherForecastProvider = weatherForecastProvider;" in html
    assert "function setWeatherForecastCardLoading(isLoading){" in html
    assert "setDashboardCardLoading('weatherForecastBox', isLoading);" in html
    assert "setWeatherForecastCardLoading(true);" in html
    assert "setWeatherForecastCardLoading(false);" in html
    assert "window.loadWeatherForecast = loadWeatherForecast;" in html
    assert "window.setInterval(function(){ loadWeatherForecast(false, true); }, 300000);" in html
    assert "if (!isBackgroundRefresh) renderWeatherForecast({ ok:false, reason:'forecast_failed' });" in html
    assert "forecastFiveDayBtn.addEventListener('click'" in html
    assert "window.location.assign('/weather-forecast')" in html


def test_dashboard_weather_forecast_none_hides_forecast_card():
    from sensorius.saiHtml import get_gauge_config
    from testApparatus.webui_contract_helpers import render_dashboard

    ingest = SimpleNamespace(expected_gauge_map={})
    gauge_config = get_gauge_config()
    html = "".join(
        render_dashboard(
            "All",
            None,
            ["co2-ykdvea"],
            {"co2-ykdvea": {"CO2": 718.0}},
            {"co2-ykdvea": {"CO2": {"min": 700.0, "avg": 718.0, "max": 730.0}}},
            ingest,
            gauge_config=gauge_config,
            expected_gauge_map={"co2-ykdvea": ["CO2"]},
            expected_display_style_map={"co2-ykdvea": {"METRIC_1": "Gauge"}},
            display_style="Gauge",
            weather_forecast_provider="none",
        )
    )

    assert "24 Hour Forecast</div>" not in html
    assert "id='weatherForecastBox'" not in html
    assert read_config(html)["weatherForecastEnabled"] is False
    assert "if (weatherForecastEnabled && typeof loadWeatherForecast === 'function') {" in html
    assert "window.setInterval(function(){ loadWeatherForecast(false, true); }, 300000);" in html


def test_dashboard_refresh_pauses_during_modal_and_hidden_tab():
    from sensorius.saiHtml import get_gauge_config
    from testApparatus.webui_contract_helpers import render_dashboard

    ingest = SimpleNamespace(expected_gauge_map={})
    gauge_config = get_gauge_config()
    html = "".join(
        render_dashboard(
            "All",
            None,
            ["co2-ykdvea"],
            {"co2-ykdvea": {"CO2": 718.0}},
            {"co2-ykdvea": {"CO2": {"min": 700.0, "avg": 718.0, "max": 730.0}}},
            ingest,
            gauge_config=gauge_config,
            expected_gauge_map={"co2-ykdvea": ["CO2"]},
            expected_display_style_map={"co2-ykdvea": {"METRIC_1": "Graph24hr"}},
            display_style="Gauge",
        )
    )

    assert "function dashboardRefreshPaused() {" in html
    assert "window.ModalBusyCursor.isBusy && window.ModalBusyCursor.isBusy()" in html
    assert "const ignoreVisibility = !!(options && options.ignoreVisibility);" in html
    assert "const ignoreModal = !!(options && options.ignoreModal);" in html
    assert "document.visibilityState === 'hidden'" in html
    assert "return { begin, end, isBusy, untilPaint };" in html
    assert "dashboardRefreshPaused({ ignoreVisibility, ignoreModal })" in html
    assert "if (typeof dashboardRefreshPaused === 'function' && dashboardRefreshPaused()) {" in html


def test_dashboard_micrograph_fetches_are_cached_and_throttled():
    from sensorius.saiHtml import get_gauge_config
    from testApparatus.webui_contract_helpers import render_dashboard

    ingest = SimpleNamespace(expected_gauge_map={})
    gauge_config = get_gauge_config()
    html = "".join(
        render_dashboard(
            "All",
            None,
            ["co2-ykdvea"],
            {"co2-ykdvea": {"CO2": 718.0, "Temperature": 24.1}},
            {
                "co2-ykdvea": {
                    "CO2": {"min": 700.0, "avg": 718.0, "max": 730.0},
                    "Temperature": {"min": 23.0, "avg": 24.1, "max": 25.0},
                }
            },
            ingest,
            gauge_config=gauge_config,
            expected_gauge_map={"co2-ykdvea": ["CO2", "Temperature"]},
            expected_display_style_map={
                "co2-ykdvea": {"METRIC_1": "Graph24hr", "METRIC_2": "Graph6hr"}
            },
            display_style="Gauge",
        )
    )

    assert "window.__micrographDataCache = window.__micrographDataCache || new Map();" in html
    assert "window.__micrographDataInflight = window.__micrographDataInflight || new Map();" in html
    assert "window.__lastMicrographForceRefreshAt = window.__lastMicrographForceRefreshAt || 0;" in html
    assert "async function getMicrographJson(requestKey, url, force)" in html
    assert "const cacheTtlMs = 60000;" in html
    assert "const micrographCacheMaxEntries = 24;" in html
    assert "const micrographCacheMaxBytes = 8 * 1024 * 1024;" in html
    assert "function trimMicrographDataCache(now = Date.now())" in html
    assert "while (cache.size > micrographCacheMaxEntries || totalBytes > micrographCacheMaxBytes)" in html
    assert "const existing = window.__micrographDataInflight.get(requestKey);" in html
    assert "if (!force && (!existingAt || (now - existingAt) < micrographInflightStaleMs)) {" in html
    assert "const MIN_FORCE_INTERVAL_MS = 5000;" in html
    assert "container.dataset.metricClickAt = String(now);" in html
    assert "showMicrographForContainer(container, { force: true });" in html
    assert "showMicrographForContainer(container, { force, ignoreModal });" in html
    assert "window.__needsInitialMicrographRefresh = true;" in html
    assert "window.refreshAllMicrographs(true, { ignoreModal });" in html


def test_dashboard_initial_graph_styles_are_refreshed_by_configured_style():
    from sensorius.saiHtml import get_gauge_config
    from testApparatus.webui_contract_helpers import render_dashboard

    ingest = SimpleNamespace(expected_gauge_map={})
    gauge_config = get_gauge_config()
    html = "".join(
        render_dashboard(
            "All",
            None,
            ["co2-ykdvea"],
            {"co2-ykdvea": {"CO2": 718.0}},
            {"co2-ykdvea": {"CO2": {"min": 700.0, "avg": 718.0, "max": 730.0}}},
            ingest,
            gauge_config=gauge_config,
            expected_gauge_map={"co2-ykdvea": ["CO2"]},
            expected_display_style_map={"co2-ykdvea": {"METRIC_1": "Graph24hr"}},
            display_style="Gauge",
        )
    )

    assert "data-display-style='Graph24hr'" in html
    assert "const desiredStyle = (typeof window.getContainerStyle === 'function')" in html
    assert "desiredStyle === 'Graph6hr' || desiredStyle === 'Graph24hr'" in html
    assert "if (graphVisible && !gaugeVisible)" not in html


def test_dashboard_metric_card_click_cycles_24hr_graph_to_6hr_graph():
    from sensorius.saiHtml import get_gauge_config
    from testApparatus.webui_contract_helpers import render_dashboard

    ingest = SimpleNamespace(expected_gauge_map={})
    gauge_config = get_gauge_config()
    html = "".join(
        render_dashboard(
            "All",
            None,
            ["co2-ykdvea"],
            {"co2-ykdvea": {"Ambient VPD": 1.95}},
            {"co2-ykdvea": {"Ambient VPD": {"min": 1.4, "avg": 2.1, "max": 2.8}}},
            ingest,
            gauge_config=gauge_config,
            expected_gauge_map={"co2-ykdvea": ["Ambient VPD"]},
            expected_display_style_map={"co2-ykdvea": {"METRIC_1": "Graph24hr"}},
            display_style="Gauge",
        )
    )

    assert "if (style === 'Graph24hr')" in html
    assert "nextStyle = 'Graph6hr'" in html
    assert "else if (style === 'Graph6hr')" in html
    assert "nextStyle = 'Gauge'" in html


def test_dashboard_metric_card_reuses_chart_with_updated_graph_options():
    from sensorius.saiHtml import get_gauge_config
    from testApparatus.webui_contract_helpers import render_dashboard

    ingest = SimpleNamespace(expected_gauge_map={})
    gauge_config = get_gauge_config()
    html = "".join(
        render_dashboard(
            "All",
            None,
            ["co2-ykdvea"],
            {"co2-ykdvea": {"Ambient VPD": 1.95}},
            {"co2-ykdvea": {"Ambient VPD": {"min": 1.4, "avg": 2.1, "max": 2.8}}},
            ingest,
            gauge_config=gauge_config,
            expected_gauge_map={"co2-ykdvea": ["Ambient VPD"]},
            expected_display_style_map={"co2-ykdvea": {"METRIC_1": "Graph24hr"}},
            display_style="Gauge",
        )
    )

    assert "xTitleText = '6 Hours'" in html
    assert "chart.options = chartOptions;" in html
    assert "chart.update('none');" in html


def test_dashboard_metric_card_gauge_view_has_canvas_fallback():
    from sensorius.saiHtml import get_gauge_config
    from testApparatus.webui_contract_helpers import render_dashboard

    ingest = SimpleNamespace(expected_gauge_map={})
    gauge_config = get_gauge_config()
    html = "".join(
        render_dashboard(
            "All",
            None,
            ["co2-ykdvea"],
            {"co2-ykdvea": {"Ambient VPD": 1.95}},
            {"co2-ykdvea": {"Ambient VPD": {"min": 1.4, "avg": 2.1, "max": 2.8}}},
            ingest,
            gauge_config=gauge_config,
            expected_gauge_map={"co2-ykdvea": ["Ambient VPD"]},
            expected_display_style_map={"co2-ykdvea": {"METRIC_1": "Gauge"}},
            display_style="Gauge",
        )
    )

    assert "function drawFallbackGauge(canvas, rawValue, config)" in html
    assert "if (typeof Gauge === 'function')" in html
    assert "drawFallbackGauge(canvas, gaugeValue ?? 0, config);" in html
    assert read_config(html)["metricCanvasWidth"] == 260
    assert "canvas.width = Math.round(canvasSize.cssWidth);" in html
    assert "canvas.style.width = '160px';" not in html
    assert "radiusScale: 0.9" in html
    assert "radiusScale: 0.72" not in html
    assert "initGauge on view switch failed" in html


@pytest.mark.asyncio
async def test_dashboard_global_all_mode_uses_system_style_for_extra_metrics(tmp_path, monkeypatch):
    app, ingest, _system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    monkeypatch.setattr(saiWebRoutes, "saiSettings", _AllMetricFakeSaiSettings)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "co2-ykdvea",
        {
            "Sensor": {"TYPE": "nodus", "DEVICE": "co2", "SENSOR_ID": "co2-ykdvea", "LOCATION": "Office"},
            "Display": {
                "METRIC_1": "CO2",
                "METRIC_2": "Temperature",
                "METRIC_3": "Rel-Humidity",
                "METRIC_4": "Ambient VPD",
                "METRIC_5": "Dew Point Deficit",
                "METRIC_6": "DewVPD Risk",
                "Style": {
                    "METRIC_1": "Graph6hr",
                    "METRIC_2": "Gauge",
                    "METRIC_3": "Graph24hr",
                    "METRIC_4": "Gauge",
                    "METRIC_5": "Graph6hr",
                    "METRIC_6": "Gauge",
                },
            },
        },
    )
    saved_sensor_settings = sensor_mgr.load("co2-ykdvea")

    app.state.route_state.dashboard_json.clear()
    app.state.route_state.dashboard_inventory = None
    app.state.route_state.dashboard_display_settings = None
    now_iso = (datetime.now() - timedelta(minutes=1)).isoformat()
    all_values = {
        "CO2": 718.0,
        "Temperature": 25.1,
        "Rel-Humidity": 55.0,
        "Ambient VPD": 1.42,
        "Dew Point Deficit": 6.1,
        "DewVPD Risk": 21.0,
        "Gas": 1234.0,
        "Baro-Pressure": 1007.0,
    }
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_sensors", lambda: ["co2-ykdvea"])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_timestamp", lambda sid: now_iso)
    monkeypatch.setattr(
        saiWebRoutes.data_logger,
        "get_latest_values_and_timestamps",
        lambda ids: ({sid: dict(all_values) for sid in ids}, {sid: now_iso for sid in ids}),
    )
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_metrics", lambda sid: list(all_values.keys()))
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_switch_identities", lambda: [])
    monkeypatch.setattr(saiWebRoutes.statter, "get_all_stats_fast", lambda: {"co2-ykdvea": {}})
    ingest.mqtt_clients = []

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get("/", params={"json_only": "true"})

    assert res.status_code == 200
    body = res.json()
    assert body["expected_gauge_map"]["co2-ykdvea"] == [
        "CO2",
        "Temperature",
        "Rel-Humidity",
        "Ambient VPD",
        "Dew Point Deficit",
        "DewVPD Risk",
        "Gas",
        "Baro-Pressure",
    ]
    style_map = body["expected_display_style_map"]["co2-ykdvea"]
    assert style_map["METRIC_1"] == "Graph6hr"
    assert style_map["METRIC_6"] == "Gauge"
    assert style_map["METRIC_7"] == "Graph6hr"
    assert style_map["METRIC_8"] == "Graph6hr"
    assert sensor_mgr.load("co2-ykdvea") == saved_sensor_settings
    assert ingest.published_json == []


@pytest.mark.asyncio
async def test_dashboard_display_metrics_prefer_sensor_settings_over_ingest_expected_map(tmp_path, monkeypatch):
    app, ingest, _system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_mgr.save(
        "apvpd-test123",
        {
            "Sensor": {
                "TYPE": "nodus",
                "DEVICE": "apvpd",
                "SENSOR_ID": "apvpd-test123",
                "LOCATION": "Grow Tent",
            },
            "Display": {
                "METRIC_1": "Ambient VPD",
                "METRIC_2": "Temperature",
                "METRIC_3": "Rel-Humidity",
                "METRIC_4": "Plant VPD",
                "METRIC_5": "Plant Temperature",
                "METRIC_6": "Plant Rel-Humidity",
            },
        },
    )

    ingest.expected_gauge_map["apvpd-test123"] = [
        "Temperature",
        "Temperature_F",
        "Rel-Humidity",
        "Ambient VPD",
        "Plant Temperature",
        "Plant Temperature_F",
    ]

    app.state.route_state.dashboard_json.clear()
    app.state.route_state.dashboard_inventory = None
    now_iso = (datetime.now() - timedelta(minutes=1)).isoformat()
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_sensors", lambda: ["apvpd-test123"])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_timestamp", lambda sid: now_iso)
    monkeypatch.setattr(
        saiWebRoutes.data_logger,
        "get_latest_values_and_timestamps",
        lambda ids: (
            {
                sid: {
                    "Temperature": 25.45,
                    "Temperature_F": 77.8,
                    "Rel-Humidity": 30.49,
                    "Ambient VPD": 2.262,
                    "Plant Temperature": 25.21,
                    "Plant Temperature_F": 77.4,
                    "Plant Rel-Humidity": 24.75,
                    "Plant VPD": 2.414,
                }
                for sid in ids
            },
            {sid: now_iso for sid in ids},
        ),
    )
    monkeypatch.setattr(
        saiWebRoutes.data_logger,
        "get_available_metrics",
        lambda sid: [
            "Temperature",
            "Temperature_F",
            "Rel-Humidity",
            "Ambient VPD",
            "Plant Temperature",
            "Plant Temperature_F",
            "Plant Rel-Humidity",
            "Plant VPD",
        ],
    )
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_switch_identities", lambda: [])
    monkeypatch.setattr(saiWebRoutes.statter, "get_all_stats_fast", lambda: {"apvpd-test123": {}})
    ingest.mqtt_clients = []

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get("/", params={"json_only": "true"})

    assert res.status_code == 200
    body = res.json()
    assert body["expected_gauge_map"]["apvpd-test123"] == [
        "Ambient VPD",
        "Temperature",
        "Rel-Humidity",
        "Plant VPD",
        "Plant Temperature",
        "Plant Rel-Humidity",
        "Temperature_F",
        "Plant Temperature_F",
    ]

@pytest.mark.asyncio
async def test_remove_device_list_merges_settings_db_and_ingest_ids(tmp_path, monkeypatch):
    app, ingest, system_root, sensor_root, switch_root = await _build_app(tmp_path, monkeypatch)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    switch_mgr = _REAL_SWITCH_SETTINGS_MANAGER(str(switch_root))
    monkeypatch.setenv("SAI_WEB_API_KEY", "test-key")
    monkeypatch.setattr(saiWebRoutes, "_SYS_BASE_DIR", str(system_root))
    monkeypatch.setattr(saiMQTTIngest, "get_current_ingest", lambda: ingest)

    sensor_mgr.save(
        "aqi-settings",
        {
            "Sensor": {"TYPE": "nodus", "DEVICE": "aqi", "SENSOR_ID": "aqi-settings", "LOCATION": "Room A"},
            "Display": {"METRIC_1": "Temperature"},
        },
    )
    switch_mgr.save(
        "switch-settings",
        {
            "Switch": {"DEVICE": "nodus", "SWITCH_DEVICE_ID": "switch-settings", "SWITCH_LOCATION": "Room B"},
        },
    )

    ingest.mqtt_clients = ["aqi-settings", "aqi-live.local"]
    ingest.last_mqtt_seen = {"aqi-live": 100.0}
    ingest._host_ipv4addr = {"aqi-live": "10.0.0.55"}
    monkeypatch.setattr(saiWebRoutes.time, "time", lambda: 125.0)
    history_lookups = []

    def get_available_sensors():
        history_lookups.append("sensors")
        return ["aqi-db", "aqi-settings"]

    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_sensors", get_available_sensors)
    monkeypatch.setattr(
        saiWebRoutes.data_logger,
        "get_switch_identities",
        lambda: [{"switch_id": "switch-db", "switch_key": "switch-db::Fan", "label": "Fan", "location": "Room C"}],
    )

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"x-api-key": "test-key"},
    ) as client:
        initial = await client.get("/remove-device-list?include_history=false")
        assert initial.status_code == 200
        assert initial.json()["devices"] == ["aqi-live", "aqi-settings", "switch-settings"]
        assert initial.json()["device_details"]["aqi-live"]["last_seen_s"] == 25.0
        assert not history_lookups
        res = await client.get("/remove-device-list")

    assert res.status_code == 200
    assert history_lookups == ["sensors"]
    body = res.json()
    assert body["devices"] == [
        "aqi-db",
        "aqi-live",
        "aqi-settings",
        "switch-db",
        "switch-settings",
    ]
    assert body["device_details"]["aqi-live"] == {
        "url": "http://10.0.0.55:8000",
        "last_seen_s": 25.0,
    }
    assert body["device_details"]["switch-db"]["url"] == "http://switch-db.local:8000"
    assert body["device_details"]["switch-db"]["last_seen_s"] is None


@pytest.mark.asyncio
async def test_remove_device_list_groups_dual_sensor_children_under_physical_nodus(
    tmp_path,
    monkeypatch,
):
    app, ingest, system_root, sensor_root, _switch_root = await _build_app(
        tmp_path,
        monkeypatch,
    )
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    monkeypatch.setenv("SAI_WEB_API_KEY", "test-key")
    monkeypatch.setattr(saiWebRoutes, "_SYS_BASE_DIR", str(system_root))
    monkeypatch.setattr(saiMQTTIngest, "get_current_ingest", lambda: ingest)
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_sensors", lambda: [])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_switch_identities", lambda: [])

    for sensor_id, config_file in (
        ("aht-test123", "sensor_i2c.toml"),
        ("lux-test123", "sensor_i2c_2.toml"),
    ):
        sensor_mgr.save(
            sensor_id,
            {
                "Sensor": {
                    "TYPE": "nodus",
                    "DEVICE": sensor_id.split("-", 1)[0],
                    "SENSOR_ID": sensor_id,
                },
                "Nodus": {
                    "DEVICE_ID": "aht-lux-test123",
                    "CONFIG_FILE": config_file,
                },
            },
        )

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"x-api-key": "test-key"},
    ) as client:
        res = await client.get("/remove-device-list")

    assert res.status_code == 200
    body = res.json()
    assert "aht-lux-test123" in body["devices"]
    assert "aht-test123" not in body["devices"]
    assert "lux-test123" not in body["devices"]
    assert body["device_details"]["aht-lux-test123"]["sensors"] == [
        "aht-test123",
        "lux-test123",
    ]

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"x-api-key": "test-key"},
    ) as client:
        res = await client.post("/remove-device", json={"device_ids": ["aht-lux-test123"]})

    assert res.status_code == 200
    related_ids = res.json()["results"]["aht-lux-test123"]["related_ids"]
    assert set(related_ids) == {"aht-lux-test123", "aht-test123", "lux-test123"}
    assert not (sensor_root / "aht-test123").exists()
    assert not (sensor_root / "lux-test123").exists()



@pytest.mark.asyncio
async def test_remove_device_list_uses_last_packet_age_for_direct_i2c_sensor(tmp_path, monkeypatch):
    app, ingest, system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_id = "aqi-i2c-0-sensorius-0"
    monkeypatch.setenv("SAI_WEB_API_KEY", "test-key")
    monkeypatch.setattr(saiWebRoutes, "_SYS_BASE_DIR", str(system_root))
    monkeypatch.setattr(saiMQTTIngest, "get_current_ingest", lambda: ingest)

    sensor_mgr.save(
        sensor_id,
        {
            "Sensor": {"TYPE": "pi", "DEVICE": "aqi", "SENSOR_ID": sensor_id, "LOCATION": "GH Desk"},
            "Display": {"METRIC_1": "Temperature"},
        },
    )
    monkeypatch.setattr(saiWebRoutes.time, "time", lambda: 200.0)
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_sensors", lambda: [])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_switch_identities", lambda: [])
    monkeypatch.setattr(
        saiWebRoutes.data_logger,
        "get_sensor_last_packet_epoch",
        lambda sid, **_kwargs: 125.5 if sid == sensor_id else None,
    )

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"x-api-key": "test-key"},
    ) as client:
        res = await client.get("/remove-device-list")

    assert res.status_code == 200
    body = res.json()
    assert sensor_id in body["devices"]
    assert body["device_details"][sensor_id]["last_seen_s"] == 74.5


@pytest.mark.asyncio
async def test_remove_device_list_allows_same_origin_browser_request_without_api_key_header(tmp_path, monkeypatch):
    app, ingest, system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    monkeypatch.setenv("SAI_WEB_API_KEY", "test-key")
    monkeypatch.setattr(saiWebRoutes, "_SYS_BASE_DIR", str(system_root))
    monkeypatch.setattr(saiMQTTIngest, "get_current_ingest", lambda: ingest)

    sensor_mgr.save(
        "aqi-settings",
        {
            "Sensor": {"TYPE": "nodus", "DEVICE": "aqi", "SENSOR_ID": "aqi-settings", "LOCATION": "Room A"},
            "Display": {"METRIC_1": "Temperature"},
        },
    )
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_sensors", lambda: [])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_switch_identities", lambda: [])

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"referer": "http://test/"},
    ) as client:
        res = await client.get("/remove-device-list")

    assert res.status_code == 200
    body = res.json()
    assert "aqi-settings" in body["devices"]


@pytest.mark.asyncio
@pytest.mark.parametrize("release_persisted", [True, False])
async def test_remove_device_expands_nodus_switch_suffix_cleanup(tmp_path, monkeypatch, release_persisted):
    app, ingest, system_root, sensor_root, switch_root = await _build_app(tmp_path, monkeypatch)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    switch_mgr = _REAL_SWITCH_SETTINGS_MANAGER(str(switch_root))
    monkeypatch.setenv("SAI_WEB_API_KEY", "test-key")
    monkeypatch.setattr(saiWebRoutes, "_SYS_BASE_DIR", str(system_root))
    monkeypatch.setattr(saiWebRoutes, "_SENSOR_BASE_DIR", str(sensor_root))
    monkeypatch.setattr(saiWebRoutes, "_SWITCH_BASE_DIR", str(switch_root))
    monkeypatch.setattr(saiMQTTIngest, "get_current_ingest", lambda: ingest)
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_sensors", lambda: [])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_switch_identities", lambda: [])

    sensor_mgr.save(
        "avpd-zbcalz",
        {
            "Sensor": {"TYPE": "nodus", "DEVICE": "avpd", "SENSOR_ID": "avpd-zbcalz", "LOCATION": "Room A"},
            "Display": {"METRIC_1": "Temperature"},
        },
    )
    switch_mgr.save(
        "switch-zbcalz",
        {
            "Switch": {
                "TYPE": "nodus",
                "DEVICE": "switch",
                "SWITCH_DEVICE_ID": "switch-zbcalz",
                "SWITCH_LOCATION": "Room A",
                "SWITCH_1_LABEL": "Pump",
                "SWITCH_1_CHANNEL_ID": "S1-zbcalz",
            },
        },
    )
    ingest._switch_state_cache["switch-zbcalz"] = {"S1-zbcalz": "off", "Pump": "off"}
    saiWebRoutes.switch_controllers = {
        "switch-zbcalz": SimpleNamespace(
            switch_id="switch-zbcalz",
            channel_id_for_label={"Pump": "S1-zbcalz"},
        )
    }
    app.state.switch_controllers = app.state.runtime_services.switch_controllers = saiWebRoutes.switch_controllers

    if not release_persisted:
        monkeypatch.setattr(ingest, "allow_nodus_devices", lambda *_args, **_kwargs: {"removed": [], "persisted": False})

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"x-api-key": "test-key"},
    ) as client:
        res = await client.post("/remove-device", json={"device_ids": ["switch-zbcalz"]})

    if not release_persisted:
        assert res.status_code == 500
        assert res.json()["error"] == "removed_device_suppression_clear_failed"
        assert "avpd-zbcalz" in ingest._removed_nodus_ids
        assert "switch-zbcalz" in ingest._removed_nodus_ids
        return

    assert res.status_code == 200
    assert not (sensor_root / "avpd-zbcalz").exists()
    assert not (switch_root / "switch-zbcalz").exists()
    cleared_topics = {row["topic"] for row in ingest.client.published if row["payload"] == "" and row["retain"] is True}
    assert "nodus/avpd-zbcalz/meta" in cleared_topics
    assert "nodus/avpd-zbcalz/meta/config" in cleared_topics
    assert "nodus/avpd-zbcalz/automation/sensorius/status" in cleared_topics
    assert "nodus/avpd-zbcalz/automation/sensorius/availability" in cleared_topics
    assert "nodus/switch-zbcalz/meta" in cleared_topics
    assert "nodus/S1-zbcalz/state" in cleared_topics
    assert "avpd-zbcalz" not in ingest._removed_nodus_ids
    assert "switch-zbcalz" not in ingest._removed_nodus_ids
    assert "s1-zbcalz" not in ingest._removed_nodus_ids
    assert "switch-zbcalz" not in ingest._switch_state_cache
    assert saiWebRoutes.switch_controllers == {}
    assert app.state.switch_controllers == {}


@pytest.mark.asyncio
@pytest.mark.parametrize("acknowledged", [True, False])
async def test_remove_device_waits_for_retained_broker_cleanup(tmp_path, monkeypatch, acknowledged):
    app, ingest, _, sensor_root, _ = await _build_app(tmp_path, monkeypatch)
    monkeypatch.setenv("SAI_WEB_API_KEY", "test-key")
    sensor_id = "aqi-old123"
    _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root)).save(
        sensor_id, {"Sensor": {"TYPE": "nodus", "SENSOR_ID": sensor_id}},
    )
    ingest.base_topic = "farm"
    ingest.mirror_nodus = True
    primary_topic = f"nodus/{sensor_id}/meta/config"
    mirror_topic = f"farm/nodus/{sensor_id}/meta/config"
    retained = {mirror_topic, f"farm/nodus/aqi-other1/meta/config"}
    checked = set()
    original_publish = ingest.client.publish

    def publish_primary(topic, **kwargs):
        if topic == primary_topic:
            assert kwargs == {"payload": "", "qos": 1, "retain": True}
            checked.add(topic)
        return original_publish(topic, **kwargs)

    def publish_mirror(topic, *, payload, qos, retain):
        def acknowledge(timeout):
            if topic == mirror_topic:
                assert payload == "" and qos == 1 and retain is True
                assert (sensor_root / sensor_id).exists()
                checked.add(topic)
            if acknowledged:
                retained.discard(topic)

        return SimpleNamespace(
            rc=0, wait_for_publish=acknowledge,
            is_published=lambda: acknowledged or topic != mirror_topic,
        )

    ingest.client.publish = publish_primary
    ingest.ha_client = SimpleNamespace(publish=publish_mirror)

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers={"x-api-key": "test-key"},
    ) as client:
        response = await client.post("/remove-device", json={"device_ids": [sensor_id]})

    assert checked == {primary_topic, mirror_topic}
    assert response.status_code == (200 if acknowledged else 503), response.text
    assert (sensor_root / sensor_id).exists() is not acknowledged
    assert (mirror_topic in retained) is not acknowledged
    assert "farm/nodus/aqi-other1/meta/config" in retained
    assert sensor_id not in ingest._removed_nodus_ids
    if not acknowledged:
        assert response.json()["mqtt"]["topics_failed"] == 1


@pytest.mark.asyncio
async def test_remove_device_only_cleans_linked_aqi_sensor_and_two_channels(tmp_path, monkeypatch):
    logger = saiDataLoggerModule.saiDataLogger(str(tmp_path / "removal.db"))
    app, ingest, system_root, sensor_root, switch_root = await _build_app(tmp_path, monkeypatch, data_logger=logger)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    switch_mgr = _REAL_SWITCH_SETTINGS_MANAGER(str(switch_root))
    monkeypatch.setenv("SAI_WEB_API_KEY", "test-key")
    monkeypatch.setattr(saiWebRoutes, "_SYS_BASE_DIR", str(system_root))
    monkeypatch.setattr(saiWebRoutes, "_SENSOR_BASE_DIR", str(sensor_root))
    monkeypatch.setattr(saiWebRoutes, "_SWITCH_BASE_DIR", str(switch_root))
    monkeypatch.setattr(saiMQTTIngest, "get_current_ingest", lambda: ingest)

    sensor_mgr.save(
        "aqi-x943fm",
        {
            "Sensor": {"TYPE": "nodus", "DEVICE": "aqi", "SENSOR_ID": "aqi-x943fm", "LOCATION": "TestLab"},
            "Display": {"METRIC_1": "Air Quality"},
        },
    )
    switch_mgr.save(
        "switch-x943fm",
        {
            "Switch": {
                "TYPE": "nodus",
                "DEVICE": "switch",
                "SWITCH_DEVICE_ID": "switch-x943fm",
                "SWITCH_LOCATION": "TestLab",
                "SWITCH_1_LABEL": "Fan",
                "SWITCH_1_CHANNEL_ID": "S1-x943fm",
                "SWITCH_2_LABEL": "Pump",
                "SWITCH_2_CHANNEL_ID": "S2-x943fm",
                "SWITCH_3_CHANNEL_ID": "S3-",
            },
        },
    )

    _write_system_settings(system_root, "switch-x943fm", "aqi-x943fm.local")
    timestamp = "2026-06-27T16:00:00-06:00"
    other_sensors = ("co2-x943fm", "aht-x943fm")
    for sensor_id in other_sensors:
        sensor_mgr.save(sensor_id, {"Sensor": {"TYPE": "nodus", "SENSOR_ID": sensor_id}})
    for sensor_id in ("aqi-x943fm", *other_sensors):
        logger.log_readings(timestamp, sensor_id, {"Temperature": 24.0})

    # These keys have the same serial or start with a real channel ID.
    keep_key = "S1-x943fm-other::Valve"
    for key in ("switch-x943fm::S1-x943fm", "S2-x943fm::Pump", keep_key):
        logger.log_switch_event(key, True, timestamp=timestamp)
    logger.upsert_switch_identity(
        switch_key="switch-x943fm::S2-x943fm", switch_id="switch-x943fm", label="Pump", location="TestLab",
    )

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"x-api-key": "test-key"},
    ) as client:
        res = await client.post("/remove-device", json={"device_ids": ["aqi-x943fm", "switch-x943fm"]})

    assert res.status_code == 200, res.text
    result = res.json()["results"]["aqi-x943fm"]
    related_ids = {"aqi-x943fm", "switch-x943fm", "S1-x943fm", "S2-x943fm"}
    assert set(result["related_ids"]) == set(result["db"]["ids_purged"]) == related_ids
    assert set(result["suppression"]["added"]) == {value.lower() for value in related_ids}
    assert result["cleanup_targets"] == ["aqi-x943fm"]
    assert set(logger.get_available_sensors()) == set(other_sensors)
    assert logger.get_switch_identities() == []
    with sqlite3.connect(logger.db_path) as conn:
        assert conn.execute("SELECT switch_key FROM sw_events").fetchall() == [(keep_key,)]
    assert all((sensor_root / sensor_id).exists() for sensor_id in other_sensors)
    assert not (sensor_root / "aqi-x943fm").exists()
    assert not (switch_root / "switch-x943fm").exists()
    cleared_topics = {row["topic"] for row in ingest.client.published if row["payload"] == "" and row["retain"] is True}
    assert "nodus/aqi-x943fm/meta" in cleared_topics
    assert "nodus/aqi-x943fm/meta/switch" in cleared_topics
    assert "nodus/aqi-x943fm/status/heartbeat" in cleared_topics
    assert "nodus/aqi-x943fm/event/calibration_status" in cleared_topics
    assert "nodus/switch-x943fm/meta" in cleared_topics
    assert "nodus/S1-x943fm/state" in cleared_topics
    assert "nodus/S2-x943fm/state" in cleared_topics
    nodus_topic_ids = {topic.split("/")[1] for topic in cleared_topics if topic.startswith("nodus/")}
    assert nodus_topic_ids == related_ids
    assert "nodus/S1-x943fm/availability" in cleared_topics
    assert "nodus/S1-x943fm/config/ack" in cleared_topics
    assert "aqi-x943fm" not in ingest._removed_nodus_ids
    assert "switch-x943fm" not in ingest._removed_nodus_ids
    assert "s1-x943fm" not in ingest._removed_nodus_ids


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("selected_ids", "cleanup_target"),
    [
        (["aht-1jm5s1", "switch-1jm5s1"], "aht-1jm5s1"),
        (["switch-1jm5s1", "aht-1jm5s1"], "switch-1jm5s1"),
    ],
)
async def test_remove_device_groups_selected_sensor_and_switch_and_releases_suppression(
    tmp_path,
    monkeypatch,
    selected_ids,
    cleanup_target,
):
    app, ingest, system_root, sensor_root, switch_root = await _build_app(tmp_path, monkeypatch)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    switch_mgr = _REAL_SWITCH_SETTINGS_MANAGER(str(switch_root))
    monkeypatch.setenv("SAI_WEB_API_KEY", "test-key")
    monkeypatch.setattr(saiWebRoutes, "_SYS_BASE_DIR", str(system_root))
    monkeypatch.setattr(saiWebRoutes, "_SENSOR_BASE_DIR", str(sensor_root))
    monkeypatch.setattr(saiWebRoutes, "_SWITCH_BASE_DIR", str(switch_root))
    monkeypatch.setattr(saiMQTTIngest, "get_current_ingest", lambda: ingest)
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_sensors", lambda: [])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_switch_identities", lambda: [])

    sensor_mgr.save(
        "aht-1jm5s1",
        {
            "Sensor": {"TYPE": "nodus", "DEVICE": "aht", "SENSOR_ID": "aht-1jm5s1", "LOCATION": "Desklab"},
            "Display": {"METRIC_1": "Temperature"},
        },
    )
    switch_mgr.save(
        "switch-1jm5s1",
        {
            "Switch": {
                "TYPE": "nodus",
                "DEVICE": "switch",
                "SWITCH_DEVICE_ID": "switch-1jm5s1",
                "SWITCH_LOCATION": "Desklab",
                "SWITCH_1_LABEL": "Fan",
                "SWITCH_1_CHANNEL_ID": "S1-1jm5s1",
            },
        },
    )

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"x-api-key": "test-key"},
    ) as client:
        res = await client.post(
            "/remove-device",
            json={"device_ids": selected_ids},
        )

    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    assert not (sensor_root / "aht-1jm5s1").exists()
    assert not (switch_root / "switch-1jm5s1").exists()
    assert "aht-1jm5s1" not in ingest._removed_nodus_ids
    assert "switch-1jm5s1" not in ingest._removed_nodus_ids
    assert body["results"]["aht-1jm5s1"] == body["results"]["switch-1jm5s1"]
    assert body["results"]["aht-1jm5s1"]["cleanup_targets"] == [cleanup_target]
    assert body["results"]["aht-1jm5s1"]["remaining_ids"] == []
    assert body["results"]["aht-1jm5s1"]["suppression_release"]["persisted"] is True
    assert body["results"]["aht-1jm5s1"]["suppression"]["active"] is False


@pytest.mark.parametrize("background", [False, True])
@pytest.mark.asyncio
async def test_remove_direct_i2c_sensor_purges_active_database_rows(tmp_path, monkeypatch, background):
    app, ingest, system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    sensor_id = "avpd-i2c-0-sensorius-0"
    monkeypatch.setenv("SAI_WEB_API_KEY", "test-key")
    monkeypatch.setattr(saiWebRoutes, "_SYS_BASE_DIR", str(system_root))
    monkeypatch.setattr(saiWebRoutes, "_SENSOR_BASE_DIR", str(sensor_root))
    monkeypatch.setattr(saiMQTTIngest, "get_current_ingest", lambda: ingest)

    sensor_mgr.save(
        sensor_id,
        {
            "Sensor": {
                "TYPE": "pi",
                "DEVICE": "avpd",
                "SENSOR_ID": sensor_id,
                "LOCATION": "Bench",
            },
            "Display": {"METRIC_1": "Temperature"},
        },
    )
    monkeypatch.setattr(saiDataLoggerModule.saiDataLogger, "_schema_ready", False)
    logger = saiDataLoggerModule.saiDataLogger(str(tmp_path / "active-sensorius.db"))
    monkeypatch.setattr(saiWebRoutes, "data_logger", logger)
    app.state.data_logger = app.state.runtime_services.data_logger = logger
    logger.log_readings("2026-06-27T16:00:00-06:00", sensor_id, {"Temperature": 24.0})
    logger.log_sensor_event(
        sensor_id,
        saiDataLoggerModule.SENSOR_EVENT_TYPE_LIVENESS,
        state="offline",
        timestamp="2026-06-27T16:01:00-06:00",
        source="test",
    )

    if background:
        purging = asyncio.Event()
        allow_purge = threading.Event()
        loop = asyncio.get_running_loop()
        purge = logger.purge_sensor_data

        def pause_purge(device_id):
            loop.call_soon_threadsafe(purging.set)
            assert allow_purge.wait(5)
            return purge(device_id)

        monkeypatch.setattr(logger, "purge_sensor_data", pause_purge)

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"x-api-key": "test-key"},
    ) as client:
        res = await client.post(
            "/remove-device", params={"background": str(background).lower()}, json={"device_ids": [sensor_id]},
        )
        if background:
            assert res.status_code == 202
            status_url = f"/remove-device/jobs/{res.json()['job_id']}"
            try:
                await asyncio.wait_for(purging.wait(), timeout=5)
                pending = (await client.get(status_url)).json()
                assert pending["state"] == "running"
                assert pending["message"] == f"Deleting saved history for {sensor_id} (1 of 1)"
                duplicate = await client.post("/remove-device", json={"device_ids": [sensor_id]})
                assert duplicate.status_code == 409
            finally:
                allow_purge.set()
            async with asyncio.timeout(5):
                while (await client.get(status_url)).json()["state"] == "running":
                    await asyncio.sleep(0.01)
            assert (await client.get(status_url)).json()["state"] == "complete"
        else:
            assert res.status_code == 200
            assert res.json()["results"][sensor_id]["db"]["rows_deleted"] == 2
    assert not (sensor_root / sensor_id).exists()
    assert logger.get_available_sensors() == []
    with sqlite3.connect(logger.db_path) as conn:
        readings = conn.execute("SELECT COUNT(*) FROM readings WHERE sensor_id = ?", (sensor_id,)).fetchone()[0]
        events = conn.execute("SELECT COUNT(*) FROM sensor_events WHERE sensor_id = ?", (sensor_id,)).fetchone()[0]
    assert readings == 0
    assert events == 0
    logger.close()


@pytest.mark.asyncio
async def test_switch_status_keeps_confirmed_state_and_exposes_pending_request(tmp_path, monkeypatch):
    app, ingest, _system_root, _sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    app.state.route_state.switch_status_payload = None
    app.state.route_state.switch_status_until = 0.0
    saiWebRoutes.switch_controllers = {}

    commands = saiMQTTIngest.MQTTCommandLifecycle()
    ingest.get_switch_command_status = commands.get_switch_command_status
    ingest._switch_state_cache = {"switch-ykdvea": {"S1-ykdvea": "off"}}
    ingest._pending_set = {
        ("switch-ykdvea", "Fan"): {
            "ts": time.time(),
            "state": True,
            "channel_id": "S1-ykdvea",
        }
    }

    commands._pending_set = ingest._pending_set

    monkeypatch.setattr(
        saiWebRoutes.data_logger,
        "get_switch_identities",
        lambda: [
            {
                "switch_id": "switch-ykdvea",
                "switch_key": "S1-ykdvea::Fan",
                "channel_id": "S1-ykdvea",
                "label": "Fan",
                "location": "OfficeDesk",
            }
        ],
    )
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_switch_state", lambda _switch_key: "Off")
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_last_switch_events", lambda *_a, **_k: [])

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get("/switch-status-update")

    assert res.status_code == 200
    body = res.json()
    assert body["switch-ykdvea::Fan"]["state"] is False
    assert body["switch-ykdvea::Fan"]["pending"] is True
    assert body["switch-ykdvea::Fan"]["requested_state"] is True


@pytest.mark.asyncio
async def test_switch_toggle_returns_recent_events_for_immediate_ui_refresh(tmp_path, monkeypatch):
    app, _ingest, _system_root, _sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    app.state.route_state.switch_status_payload = None
    app.state.route_state.switch_status_until = 0.0

    class _Ctrl:
        switch_id = "desk-hub"
        location = "OfficeDesk"

        def __init__(self):
            self.last_state = {"Fan": False}
            self.last_set_time = {"Fan": 0.0}

        def get_switch_names(self):
            return ["Fan"]

        def get_state(self, label):
            return bool(self.last_state[label])

        def set_state(self, label, on, force=False):
            self.last_state[label] = bool(on)
            return True

        def _switch_key(self, label):
            return f"S1-ykdvea::{label}"

        def get_auto_off_status(self, label):
            return {
                "timer_seconds": 0,
                "timer_enabled": False,
                "timer_deadline_epoch": None,
                "timer_remaining_s": 0,
            }

    monkeypatch.setitem(app.state.runtime_services.switch_controllers, "desk-hub", _Ctrl())
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_switch_identities", lambda: [])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_switch_state", lambda _switch_key: "Off")
    monkeypatch.setattr(
        saiWebRoutes.data_logger,
        "get_last_switch_events",
        lambda *_a, **_k: [("On", "2026-03-31 11:30:03", "ui")],
    )

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"referer": "http://test/"},
    ) as client:
        res = await client.post("/switch/toggle?switch_name=Fan&switch_id=desk-hub")

    assert res.status_code == 200
    body = res.json()
    assert body["state"] is True
    assert body["events"] == ["On 2026-03-31 11:30:03 (manual)"]
    assert body["time"] == ""


@pytest.mark.asyncio
async def test_switch_toggle_channel_fallback_returns_requested_state(tmp_path, monkeypatch):
    app, ingest, _system_root, _sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    app.state.route_state.switch_status_payload = None
    app.state.route_state.switch_status_until = 0.0
    saiWebRoutes.switch_controllers = {}
    app.state.switch_controllers = app.state.runtime_services.switch_controllers = {}

    ingest._switch_state_cache = {"switch-ykdvea": {"S1-ykdvea": "on", "Fan": "on"}}
    ingest.nodus_liveness["switch-ykdvea"] = {"state": "online"}
    monkeypatch.setattr(
        saiWebRoutes.data_logger,
        "get_switch_identities",
        lambda: [
            {
                "switch_id": "switch-ykdvea",
                "switch_key": "S1-ykdvea::Fan",
                "channel_id": "S1-ykdvea",
                "label": "Fan",
                "location": "OfficeDesk",
            }
        ],
    )
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_switch_state", lambda _switch_key: None)

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"referer": "http://test/"},
    ) as client:
        res = await client.post("/switch/toggle?switch_name=Fan&switch_id=S1-ykdvea")

    assert res.status_code == 200
    body = res.json()
    assert ingest.switch_commands[-1]["switch_id"] == "switch-ykdvea"
    assert ingest.switch_commands[-1]["channel_id"] == "S1-ykdvea"
    assert ingest.switch_commands[-1]["new_state"] is False
    assert ingest.switch_commands[-1]["reason"] == "manual"
    assert body["state"] is False


@pytest.mark.asyncio
async def test_switch_toggle_remote_controller_prefers_live_state_over_stale_db(tmp_path, monkeypatch):
    app, ingest, _system_root, _sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    app.state.route_state.switch_status_payload = None
    app.state.route_state.switch_status_until = 0.0

    class _RemoteCtrl:
        switch_id = "switch-ykdvea"
        location = "OfficeDesk"
        switch_topics = {"Fan": "nodus/S1-ykdvea/config/set"}
        channel_id_for_label = {"Fan": "S1-ykdvea"}

        def __init__(self):
            self.last_state = {"Fan": True}
            self.last_set_time = {"Fan": 0.0}

        def get_switch_names(self):
            return ["Fan"]

        def get_state(self, label):
            return bool(self.last_state[label])

        def sync_manual_toggle_result(self, label, is_on, *, previous_state):
            self.last_state[label] = bool(is_on)

        def _switch_key(self, label):
            return f"S1-ykdvea::{label}"

        def get_auto_off_status(self, label):
            return {
                "timer_seconds": 0,
                "timer_enabled": False,
                "timer_deadline_epoch": None,
                "timer_remaining_s": 0,
            }

    ctrl = _RemoteCtrl()
    monkeypatch.setitem(app.state.runtime_services.switch_controllers, "switch-ykdvea", ctrl)
    ingest.nodus_liveness["switch-ykdvea"] = {"state": "online"}
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_switch_identities", lambda: [])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_switch_state", lambda _switch_key: "Off")
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_last_switch_events", lambda *_a, **_k: [])

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"referer": "http://test/"},
    ) as client:
        res = await client.post("/switch/toggle?switch_name=Fan&switch_id=switch-ykdvea")

    assert res.status_code == 200
    body = res.json()
    assert ingest.switch_commands[-1]["switch_id"] == "switch-ykdvea"
    assert ingest.switch_commands[-1]["channel_label"] == "Fan"
    assert ingest.switch_commands[-1]["new_state"] is False
    assert body["state"] is True
    assert body["pending"] is True
    assert body["requested_state"] is False
    assert ctrl.last_state["Fan"] is True


@pytest.mark.asyncio
async def test_advanced_automations_list_filters_to_requested_switch_id(tmp_path, monkeypatch):
    app, _ingest, _system_root, _sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)

    class _FakeAutomationManager:
        def __init__(self, _base_dir):
            pass

        def load(self, _switch_id):
            return {
                "Advanced": {
                    "desk-fan-rule": {
                        "enabled": True,
                        "script_json": (
                            '{"name":"Desk Fan","actions":[{"switch_key":"desk-hub::S1-desk"}]}'
                        ),
                    },
                    "grow-rule": {
                        "enabled": True,
                        "script_json": (
                            '{"name":"Grow Rack","actions":[{"switch_key":"grow-hub::S1-grow"}]}'
                        ),
                    },
                    "legacy-local-rule": {
                        "enabled": False,
                        "script_json": (
                            '{"name":"Legacy Local","actions":[{"switch_key":"Fan"}]}'
                        ),
                    },
                }
            }

        def get_legacy_rule_ids(self, _switch_id):
            return {"legacy-local-rule"}

    monkeypatch.setattr("sensorius.saiAutomationManager.AutomationManager", _FakeAutomationManager)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get("/advanced/automations?switch_id=desk-hub")

    assert res.status_code == 200
    body = res.json()
    assert body["switch_id"] == "desk-hub"
    assert [item["rule_id"] for item in body["items"]] == ["desk-fan-rule", "legacy-local-rule"]
    assert [item["legacy"] for item in body["items"]] == [False, True]


@pytest.mark.asyncio
async def test_system_automation_save_reloads_action_target_controller(tmp_path, monkeypatch):
    app, _ingest, _system_root, _sensor_root, switch_root = await _build_app(
        tmp_path, monkeypatch
    )

    import sensorius.saiAutomationManager as automation_module

    real_automation_manager = automation_module.AutomationManager

    class _TmpAutomationManager(real_automation_manager):
        def __init__(self, _base_dir="switch_settings"):
            super().__init__(str(switch_root))

    monkeypatch.setattr(
        automation_module, "AutomationManager", _TmpAutomationManager
    )

    switch_mgr = _REAL_SWITCH_SETTINGS_MANAGER(str(switch_root))
    switch_mgr.save(
        "switch-8y47n1",
        {
            "Switch": {
                "TYPE": "nodus",
                "SWITCH_DEVICE_ID": "switch-8y47n1",
                "SWITCH_LOCATION": "Greenhouse",
                "SWITCH_1_LABEL": "Water",
                "SWITCH_1_CHANNEL_ID": "S1-8y47n1",
            },
        },
    )

    class _TargetController:
        switch_id = "switch-8y47n1"
        sensor = None

        def __init__(self):
            self.values = {"soil-8y47n1": {"Soil Moisture": 17.0}}
            self.override_script = {"Water": True}
            self._rules_cache = {"mtime": 123.0, "enabled": False}
            self.evaluations = []

        def _evaluate_and_apply_advanced(self, current_values_map):
            self.evaluations.append(current_values_map)

        def get_switch_names(self):
            return ["Water"]

        def get_state(self, label):
            return False

    target_ctrl = _TargetController()
    controllers = {"switch-8y47n1": target_ctrl}
    saiWebRoutes.switch_controllers = controllers
    app.state.switch_controllers = app.state.runtime_services.switch_controllers = controllers
    app.state.supervisor = app.state.runtime_services.supervisor = SimpleNamespace(
        _task_names={"switch-8y47n1 Controladora Monitor"}
    )

    payload = {
        "switch_id": "__system__",
        "rule_id": "water-greenhouse-on",
        "enabled": "true",
        "script_json": (
            '{"name":"Water Greenhouse On","enabled":true,'
            '"conditions":[{"type":"sensor","sensor":"soil-8y47n1",'
            '"metric":"Soil Moisture","op":"<","value":20,"hyst":1}],'
            '"actions":[{"type":"switch","switch_key":"switch-8y47n1::Water",'
            '"set":true,"revert_action":"previous_state","delay_s":0}]}'
        ),
    }

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        res = await client.post("/submit-advanced-trigger", json=payload)

    assert res.status_code == 200
    assert res.json()["ok"] is True
    assert target_ctrl._rules_cache["mtime"] is None
    assert target_ctrl.evaluations == [
        {"soil-8y47n1": {"Soil Moisture": 17.0}}
    ]

    saved = _TmpAutomationManager().load("__system__")
    script = saved["Advanced"]["water-greenhouse-on"]["script_json"]
    assert '"switch_key":"switch-8y47n1::Water"' in script


@pytest.mark.asyncio
async def test_bd_none_automation_round_trip_preserves_executor(tmp_path, monkeypatch):
    app, _ingest, _system_root, _sensor_root, switch_root = await _build_app(
        tmp_path, monkeypatch
    )

    import sensorius.saiAutomationManager as automation_module

    real_automation_manager = automation_module.AutomationManager

    class _TmpAutomationManager(real_automation_manager):
        def __init__(self, _base_dir="switch_settings"):
            super().__init__(str(switch_root))

    monkeypatch.setattr(
        automation_module, "AutomationManager", _TmpAutomationManager
    )

    payload = {
        "switch_id": "sensoria-hub-0",
        "rule_id": "bd-none",
        "enabled": "true",
        "script_json": (
            '{"name":"BD Transitions","enabled":true,'
            '"conditions":[{"type":"bd_transitions",'
            '"executor_switch_id":"sensoria-hub-0"}],'
            '"actions":[{"type":"none",'
            '"executor_switch_id":"sensoria-hub-0"}]}'
        ),
    }

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        res = await client.post("/submit-advanced-trigger", json=payload)

    assert res.status_code == 200
    assert res.json()["ok"] is True
    saved = _TmpAutomationManager().load("sensoria-hub-0")
    script = json.loads(saved["Advanced"]["bd-none"]["script_json"])
    assert script["conditions"] == [{
        "type": "bd_transitions",
        "sensor": "",
        "metric": "",
        "op": ">",
        "value": None,
        "hyst": None,
        "start": "",
        "end": "",
        "astral_event": "sunrise",
        "offset_min": 0,
        "days": None,
        "duration_min": None,
        "freq_hours": None,
        "period_min": None,
        "anchor_epoch": None,
        "executor_switch_id": "sensoria-hub-0",
    }]
    assert script["actions"] == [{
        "type": "none",
        "executor_switch_id": "sensoria-hub-0",
    }]


@pytest.mark.asyncio
async def test_nodus_wifi_inventory_reports_only_live_devices_as_eligible(tmp_path, monkeypatch):
    app, ingest, _system_root, _sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    ingest.mqtt_clients = ["apvpd-live123", "co2-offline123"]
    ingest.nodus_liveness = {
        "apvpd-live123": {"state": "online", "last_seen_s": 1.5},
        "co2-offline123": {"state": "offline", "last_seen_s": 95.0},
    }

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers={"sec-fetch-site": "same-origin"}
    ) as client:
        response = await client.get("/api/nodus-wifi/devices")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store, max-age=0"
    payload = response.json()
    assert payload["eligible_count"] == 1
    by_id = {row["device_id"]: row for row in payload["devices"]}
    assert by_id["apvpd-live123"]["eligible"] is True
    assert by_id["co2-offline123"]["eligible"] is False
    assert by_id["co2-offline123"]["reason"] == "device is offline"


@pytest.mark.asyncio
async def test_nodus_wifi_inventory_excludes_retained_only_removed_switch(tmp_path, monkeypatch):
    app, ingest, _system_root, _sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    ingest.mqtt_clients = ["co2-live123"]
    ingest.nodus_liveness = {"co2-live123": {"state": "online", "last_seen_s": 1.5}}
    ingest.device_status["switch-stale1"] = "offline"
    ingest.nodus_firmware_versions["switch-stale1"] = "v0.26.180.1"

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers={"sec-fetch-site": "same-origin"}
    ) as client:
        response = await client.get("/api/nodus-wifi/devices")

    assert response.status_code == 200
    assert [row["device_id"] for row in response.json()["devices"]] == ["co2-live123"]


@pytest.mark.asyncio
async def test_nodus_wifi_current_credentials_are_transient_and_not_cacheable(tmp_path, monkeypatch):
    app, _ingest, _system_root, _sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    monkeypatch.setattr(
        saiAddDevice,
        "resolve_pi_wifi_credentials",
        lambda: ("Current Network", "current-secret"),
    )

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers={"sec-fetch-site": "same-origin"}
    ) as client:
        response = await client.get("/api/nodus-wifi/current")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store, max-age=0"
    assert response.headers["pragma"] == "no-cache"
    assert response.json() == {
        "ok": True,
        "ssid": "Current Network",
        "password": "current-secret",
        "password_available": True,
    }


@pytest.mark.asyncio
async def test_nodus_wifi_update_stages_all_devices_before_restart(tmp_path, monkeypatch):
    app, ingest, _system_root, _sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    ingest.mqtt_clients = ["apvpd-live123", "co2-live456"]
    ingest.nodus_liveness = {
        "apvpd-live123": {"state": "online"},
        "co2-live456": {"state": "online"},
    }

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers={"sec-fetch-site": "same-origin"}
    ) as client:
        response = await client.post(
            "/api/nodus-wifi/update",
            json={
                "ssid": "Replacement Network",
                "password": "replacement-secret",
                "device_ids": ["apvpd-live123", "co2-live456"],
            },
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["staged"] == 2
    assert payload["restarting"] == 2
    assert "replacement-secret" not in response.text
    assert len(ingest.published_json) == 6
    assert [row["payload"]["restart"] for row in ingest.published_json] == [False, False, False, False, True, True]
    for row in ingest.published_json[:4]:
        assert row["retain"] is False
        assert len(row["payload"]["payload"]["updates"]) == 1
    updates_by_device = {}
    for row in ingest.published_json[:4]:
        updates_by_device.setdefault(row["topic"], []).append(row["payload"]["payload"]["updates"][0])
    assert updates_by_device == {
        "nodus/apvpd-live123/config/set": [
            {"section": "Network", "key": "SSID", "value": "Replacement Network"},
            {"section": "Network", "key": "PASSWORD", "value": "replacement-secret"},
        ],
        "nodus/co2-live456/config/set": [
            {"section": "Network", "key": "SSID", "value": "Replacement Network"},
            {"section": "Network", "key": "PASSWORD", "value": "replacement-secret"},
        ],
    }


@pytest.mark.asyncio
async def test_nodus_wifi_update_restarts_only_successfully_staged_devices(tmp_path, monkeypatch):
    app, ingest, _system_root, _sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    ingest.mqtt_clients = ["apvpd-live123", "co2-live456"]
    ingest.nodus_liveness = {
        "apvpd-live123": {"state": "online"},
        "co2-live456": {"state": "online"},
    }

    async def _result_for_message(message_id: str, timeout: float = 0):
        if message_id == "cfg-3":
            return {"message_id": message_id, "applied": False, "error": "write_failed"}
        return {"message_id": message_id, "applied": True, "updated": 2, "error": ""}

    ingest.wait_for_config_result = _result_for_message

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers={"sec-fetch-site": "same-origin"}
    ) as client:
        response = await client.post(
            "/api/nodus-wifi/update",
            json={
                "ssid": "Replacement Network",
                "password": "replacement-secret",
                "device_ids": ["apvpd-live123", "co2-live456"],
            },
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is False
    assert payload["staged"] == 1
    assert payload["restarting"] == 1
    assert [row["payload"]["restart"] for row in ingest.published_json] == [False, False, False, True]
    config_topics = [row["topic"] for row in ingest.published_json if row["payload"]["restart"] is False]
    assert config_topics.count("nodus/apvpd-live123/config/set") == 2
    assert config_topics.count("nodus/co2-live456/config/set") == 1
    by_id = {row["device_id"]: row for row in payload["results"]}
    assert by_id["apvpd-live123"]["status"] == "restarting"
    assert by_id["co2-live456"]["status"] == "failed"


@pytest.mark.asyncio
async def test_nodus_wifi_update_rejects_invalid_credentials_without_publish(tmp_path, monkeypatch):
    app, ingest, _system_root, _sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    ingest.mqtt_clients = ["apvpd-live123"]
    ingest.nodus_liveness = {"apvpd-live123": {"state": "online"}}

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers={"sec-fetch-site": "same-origin"}
    ) as client:
        response = await client.post(
            "/api/nodus-wifi/update",
            json={"ssid": "Replacement Network", "password": "short", "device_ids": ["apvpd-live123"]},
        )

    assert response.status_code == 400
    assert ingest.published_json == []
    assert response.headers["cache-control"] == "no-store, max-age=0"


def test_nodus_wifi_update_ui_is_transient_and_revealable():
    source = Path(__file__).resolve().parents[1] / "ui_templates" / "modals" / "system_settings.html"
    template = source.read_text(encoding="utf-8")

    assert 'data-target="pane-wifi">Wi-Fi Settings</button>' not in template
    assert "<summary>{{ tr('Nodus Wifi Update') }}</summary>" in template
    assert "<summary>{{ tr('Network Settings') }}</summary>" in template
    expected_order = (
        'data-runtime-section="system-astral"',
        'data-runtime-section="system-display"',
        'data-runtime-section="system-general"',
        'data-runtime-section="system-wifi"',
    )
    assert [template.index(item) for item in expected_order] == sorted(
        template.index(item) for item in expected_order
    )
    assert 'id="nodus-wifi-ssid" value="" autocomplete="off"' in template
    assert 'type="password" id="nodus-wifi-password" value="" autocomplete="new-password"' in template
    assert 'id="nodus-wifi-password-toggle">Show</button>' in template
    assert "Stage replacement Wi-Fi credentials on every currently connected Nodus." not in template
    assert '<div class="integration-state-title nodus-wifi-device-title">' in template
    assert '<span>Nodus Devices</span>' in template
    assert "Physical Nodus devices" not in template
    assert 'updateButton.disabled = nodusWifiRequestActive || !hasEligibleDevice || !ssid || !password' in template
    assert 'ev.target.id === "nodus-wifi-ssid" || ev.target.id === "nodus-wifi-password"' in template
    assert 'clearNodusWifiCredentials();' in template
    assert 'fetch("/api/nodus-wifi/current"' in template
    assert 'fetch("/api/nodus-wifi/update"' in template
    assert 'statePanel.classList.remove("ok", "fail")' in template
    assert 'if (loadFailed || !rows.length || !healthy.length) statePanel.classList.add("fail")' in template
    assert 'else if (healthy.length === rows.length) statePanel.classList.add("ok")' in template
    assert 'renderNodusWifiDevices([], true)' in template
    assert 'loadNodusWifiDevices({silent: true})' in template
    assert 'if (!nodusWifiRequestActive) await loadNodusWifiDevices({silent: true})' in template
    assert '}, 5000);' in template
    assert 'if (silent) return nodusWifiDevices' in template
    assert 'stopNodusWifiAutoRefresh();' in template
    assert 'id="nodus-wifi-confirm-dialog"' in template
    assert 'id="nodus-wifi-confirm-accept">{{ tr(\'Update Devices\') }}</button>' in template
    assert 'await confirmNodusWifiUpdate(ssid, targets)' in template
    assert 'Stage Wi-Fi network “${ssid}” on ${targets.length}' in template
    assert 'const confirmed = window.confirm(' not in template[template.index('async function updateNodusWifiCredentials()'):]


def test_nodus_config_debug_summary_redacts_password_values():
    ingest = object.__new__(saiMQTTIngest.saiMQTTIngest)
    summary = ingest._summarize_nodus_config_payload(
        {
            "payload": {
                "updates": [
                    {"section": "Network", "key": "SSID", "value": "Replacement Network"},
                    {"section": "Network", "key": "PASSWORD", "value": "replacement-secret"},
                ]
            }
        }
    )

    assert "Replacement Network" in summary
    assert "replacement-secret" not in summary
    assert "<redacted>" in summary


def test_wifi_credential_helpers_do_not_log_plaintext_passwords():
    source = Path(__file__).resolve().parents[1] / "sensorius" / "saiAddDevice.py"
    module_text = source.read_text(encoding="utf-8")

    assert 'psk: {psk}' not in module_text
    assert '/itaot-init payload={raw_payload' not in module_text


@pytest.mark.asyncio
async def test_dashboard_json_refreshes_pressure_calibration_context(tmp_path, monkeypatch):
    app, ingest, _system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    monkeypatch.setattr(app.state.route_state, "dashboard_json", {})
    monkeypatch.setattr(saiWebRoutes, "_DASHBOARD_JSON_CACHE_TTL_SEC", 0)
    monkeypatch.setattr(app.state.route_state, "dashboard_inventory", None)
    sid = "avpd-test123"
    ingest.mqtt_clients = [sid]
    mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    doc = {
        "Sensor": {"TYPE": "nodus", "DEVICE": "avpd", "SENSOR_ID": sid},
        "Display": {"METRIC_1": "Baro-Pressure"},
        "Calibration": {"Device": {"ALTITUDE_METERS": 0}},
    }
    mgr.save(sid, doc)
    stamp = datetime.now().isoformat()
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_sensors", lambda: [sid])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_timestamp", lambda _sid: stamp)
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_values_and_timestamps",
                        lambda ids: ({sid: {"Baro-Pressure": 1038.27}}, {sid: stamp}))
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_switch_identities", lambda: [])
    monkeypatch.setattr(saiWebRoutes.statter, "get_all_stats_fast", lambda: {sid: {}})

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        for altitude in [0, 1783, 0]:
            doc["Calibration"]["Device"]["ALTITUDE_METERS"] = altitude
            mgr.save(sid, doc)
            response = await client.get("/", params={"json_only": "true"})
            assert response.status_code == 200
            body = response.json()
            assert "pressure_altitude" in body
            assert body["pressure_sensor_context"][sid] == {
                "device": "avpd", "altitude": altitude, "weewx": False,
            }
            assert body["values"][sid]["Baro-Pressure"] == 1038.27


@pytest.mark.asyncio
async def test_severe_weather_condition_round_trip_and_cached_api(tmp_path, monkeypatch):
    app, _ingest, _system_root, _sensor_root, switch_root = await _build_app(tmp_path, monkeypatch)
    import sensorius.saiAutomationManager as automation_module
    real_manager = automation_module.AutomationManager

    class TmpManager(real_manager):
        def __init__(self, _base_dir="switch_settings"):
            super().__init__(str(switch_root))

    monkeypatch.setattr(automation_module, "AutomationManager", TmpManager)
    payload = {"switch_id": "sensoria-hub-0", "rule_id": "nws-weather", "enabled": "true",
               "script_json": json.dumps({"name": "Severe Weather", "enabled": True,
                    "conditions": [{"type": "severe_weather"}],
                    "actions": [{"type": "none", "executor_switch_id": "sensoria-hub-0"}]})}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/submit-advanced-trigger", json=payload)
        assert response.status_code == 200
        assert response.json()["ok"]
        status = await client.get("/api/weather-alerts")
        assert status.status_code == 200
        assert status.json()["active"] is False
        assert status.headers["cache-control"] == "no-store"
    script = json.loads(TmpManager().load("sensoria-hub-0")["Advanced"]["nws-weather"]["script_json"])
    assert script["conditions"][0]["type"] == "severe_weather"
    assert script["actions"][0]["type"] == "none"


@pytest.mark.asyncio
async def test_weather_alert_api_replays_and_persists_dismissal(tmp_path, monkeypatch, request):
    logger = saiDataLoggerModule.saiDataLogger(tmp_path / "weather-api.db")
    request.addfinalizer(logger.close)
    app, *_ = await _build_app(tmp_path, monkeypatch, data_logger=logger)
    from testApparatus.test_weather_alerts import Settings, feature
    from sensorius.saiWeatherAlerts import WeatherAlertService
    service = WeatherAlertService(settings=Settings(), data_logger=logger)
    service._location = (39.7, -104.9)
    service.ingest({'features': [feature()]})
    service.queue_alert({'weather_event_ids': ['event-1'], 'type': 'automation_notification'}, 'actor-a')
    monkeypatch.setattr(app.state.runtime_services.data_logger, "weather_alert_service", service, raising=False)
    async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as client:
        response = await client.get('/api/weather-alerts')
        alert_id = response.json()['pending_alerts'][0]['weather_alert_id']
        response = await client.post(f'/api/weather-alerts/{alert_id}/dismiss')
        assert response.status_code == 200
        assert (await client.get('/api/weather-alerts')).json()['pending_alerts'] == []
        assert (await client.post('/api/weather-alerts/unknown/dismiss')).status_code == 404
    saved = logger.load_weather_alert_state()
    assert saved['event-1']['alerts'][alert_id]['dismissed']


@pytest.mark.asyncio
async def test_ecowitt_sensor_info_uses_gateway_ip_and_live_battery(tmp_path, monkeypatch):
    monkeypatch.setenv("SAI_WEB_API_KEY", "test-key")
    from sensorius.saiEcowitt import EcowittGatewayIngest
    from testApparatus.test_ecowitt_ingest import _Settings as GatewaySettings

    app, _ingest, _system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    app.state.templates = Environment(loader=FileSystemLoader(str(Path(__file__).resolve().parent.parent / "ui_templates")))
    sid = "ecowitt-aabbccddeeff"
    _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root)).save(sid, {
        "Sensor": {"TYPE": "station", "DEVICE": "ecowitt", "SENSOR_ID": sid},
        "Display": {"METRIC_1": "Temperature"},
    })
    settings = GatewaySettings()
    settings.values.update({("Ecowitt", "ENABLED"): True, ("Ecowitt", "GATEWAY_URL"): "http://gw.local", ("Ecowitt", "SENSOR_ID"): sid})
    gateway = EcowittGatewayIngest(settings=settings, data_logger=saiWebRoutes.data_logger)
    gateway._record_health([{"type": "0", "battery": "1", "registered": True, "signal": 3}], {"wifi_ip": "192.0.2.10"}, "http://gw.local")
    gateway._status["state"] = "online"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test", headers={"x-api-key": "test-key"}) as client:
        response = await client.get("/edit-sensor", params={"sensor_id": sid, "embed": "1"})
        assert response.status_code == 200
        assert 'data-stat-value="gateway-ip">192.0.2.10</strong>' in response.text
        assert 'data-stat-value="battery-status">LOW</strong>' in response.text
        response = await client.get("/sensor-settings/statistics", params={"sensor_id": sid})
        assert response.status_code == 200
        assert response.json()["battery_status"] == "LOW"
        gateway.disable()
        response = await client.get("/sensor-settings/statistics", params={"sensor_id": sid})
        assert response.json()["battery_status"] == "UNKNOWN"


@pytest.mark.asyncio
@pytest.mark.parametrize("kind,event,expected_status", [
    ("bd_transitions", "earth", 200), ("bd_transitions", "all", 200),
    ("lunar_events", "full_moon", 200), ("lunar_events", "all", 200),
    ("lunar_events", "earth", 400), ("bd_transitions", "full_moon", 400),
    ("unknown", "all", 400), ("season", "all", 200), ("season", "samhain", 200),
    ("season", "spring_equilux", 200), ("season", "full_moon", 400),
])
async def test_calendar_condition_save_validates_filters_and_removes_offset(tmp_path, monkeypatch, kind, event, expected_status):
    app, _ingest, _system_root, _sensor_root, switch_root = await _build_app(tmp_path, monkeypatch)
    import sensorius.saiAutomationManager as module
    real_manager = module.AutomationManager
    class Manager(real_manager):
        def __init__(self, _base_dir="switch_settings"):
            super().__init__(str(switch_root))
    monkeypatch.setattr(module, "AutomationManager", Manager)
    payload = {"switch_id": "sensoria-hub-0", "rule_id": "calendar", "enabled": "true", "script_json": json.dumps({
        "name": "Calendar", "enabled": True,
        "conditions": [{"type": "calendar", "calendar_kind": kind, "calendar_event": event, "offset_min": 120}],
        "actions": [{"type": "none", "executor_switch_id": "sensoria-hub-0"}],
    })}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/submit-advanced-trigger", json=payload)
    assert response.status_code == expected_status
    if expected_status == 200:
        script = json.loads(Manager().load("sensoria-hub-0")["Advanced"]["calendar"]["script_json"])
        condition = script["conditions"][0]
        assert condition["calendar_kind"] == kind
        assert condition["calendar_event"] == event
        assert condition["offset_min"] == 0
        assert condition["executor_switch_id"] == "sensoria-hub-0"


@pytest.mark.asyncio
@pytest.mark.parametrize("local,expected_status", [
    ("2026-10-31T15:30", 200), ("2026-03-08T02:30", 400),
    ("2026-11-01T01:30", 400), ("", 400), ("2026-10-31", 400),
])
async def test_calendar_datetime_save_resolves_timezone_and_validates_dst(tmp_path, monkeypatch, local, expected_status):
    app, _ingest, _system_root, _sensor_root, switch_root = await _build_app(tmp_path, monkeypatch)
    import sensorius.saiAutomationManager as module
    real_manager = module.AutomationManager
    class Manager(real_manager):
        def __init__(self, _base_dir="switch_settings"):
            super().__init__(str(switch_root))
    monkeypatch.setattr(module, "AutomationManager", Manager)
    payload = {"switch_id": "sensoria-hub-0", "rule_id": "scheduled", "enabled": "true", "script_json": json.dumps({
        "name": "Scheduled event", "enabled": True,
        "conditions": [{"type": "calendar", "calendar_kind": "date_time", "calendar_local": local,
                        "calendar_timezone": "America/Denver", "calendar_at": "2000-01-01T00:00:00+00:00", "offset_min": 60}],
        "actions": [{"type": "none", "executor_switch_id": "sensoria-hub-0"}],
    })}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/submit-advanced-trigger", json=payload)
    assert response.status_code == expected_status
    if expected_status == 200:
        condition = json.loads(Manager().load("sensoria-hub-0")["Advanced"]["scheduled"]["script_json"])["conditions"][0]
        assert condition["calendar_at"] == "2026-10-31T15:30:00-06:00"
        assert condition["calendar_local"] == local
        assert condition["calendar_timezone"] == "America/Denver"
        assert condition["offset_min"] == 0


@pytest.mark.asyncio
async def test_dashboard_order_settings_persist_independently_and_reject_invalid(tmp_path, monkeypatch):
    app = await _build_route_app_with_settings(tmp_path, monkeypatch, {})
    headers = {"Accept": "application/json", "X-Requested-With": "XMLHttpRequest"}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/submit-pi-setup", data={
            "sensor_row_order": "existing", "switch_row_order": "location_device",
        }, headers=headers)
        assert response.status_code == 200
        assert _RouteFakeSaiSettings.STORED_SETTINGS["Display"] == {
            "sensor_row_order": "existing", "switch_row_order": "location_device",
        }
        response = await client.post("/submit-pi-setup", data={
            "switch_row_order": "existing",
        }, headers=headers)
        assert response.status_code == 200
        assert _RouteFakeSaiSettings.STORED_SETTINGS["Display"]["sensor_row_order"] == "existing"
        assert _RouteFakeSaiSettings.STORED_SETTINGS["Display"]["switch_row_order"] == "existing"
        response = await client.post("/submit-pi-setup", data={
            "sensor_row_order": "unsupported",
        }, headers=headers)
        assert response.status_code == 400
        assert _RouteFakeSaiSettings.STORED_SETTINGS["Display"]["sensor_row_order"] == "existing"


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["location_device", "existing"])
async def test_dashboard_sensor_order_matches_json_and_manual_movement(tmp_path, monkeypatch, mode):
    app, ingest, _system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    sensor_mgr = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    locations = {"aqi-a": "Zulu", "aqi-z": "attic", "aqi-b": "Attic"}
    for sid, location in locations.items():
        sensor_mgr.save(sid, {
            "Sensor": {"TYPE": "nodus", "DEVICE": "aqi", "SENSOR_ID": sid, "LOCATION": location},
            "Display": {"METRIC_1": "Temperature"},
        })
    _PersistentFakeSaiSettings.STORED_SETTINGS = {
        "Display": {"sensor_row_order": mode},
        "MetricPosition": {"aqi-z": 1, "__switches__": 2, "aqi-a": 3, "aqi-b": 4},
    }
    monkeypatch.setattr(saiWebRoutes, "saiSettings", _PersistentFakeSaiSettings)
    app.state.sensor_map = app.state.runtime_services.sensor_map = []
    saiWebRoutes.sensor_map = []
    now_iso = datetime.now().isoformat()
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_sensors", lambda: list(locations))
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_timestamp", lambda sid: now_iso)
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_latest_values_and_timestamps", lambda ids: (
        {sid: {"Temperature": 20} for sid in ids}, {sid: now_iso for sid in ids},
    ))
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_available_metrics", lambda sid: ["Temperature"])
    monkeypatch.setattr(saiWebRoutes.data_logger, "get_switch_identities", lambda: [])
    monkeypatch.setattr(saiWebRoutes.statter, "get_all_stats_fast", lambda: {})
    app.state.route_state.sensor_locations.clear()
    app.state.route_state.dashboard_inventory = None
    app.state.route_state.dashboard_display_settings = None
    app.state.route_state.dashboard_json.clear()
    ingest.mqtt_clients = []
    expected = ["aqi-b", "__switches__", "aqi-z", "aqi-a"] if mode == "location_device" else ["aqi-z", "__switches__", "aqi-a", "aqi-b"]
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/", params={"json_only": 1})
        assert response.status_code == 200
        assert response.json()["dashboard_row_order"] == expected
        assert response.json()["available"] == [sid for sid in expected if sid != "__switches__"]
        response = await client.post("/dashboard/metric-position", json={
            "sensor_id": expected[-1], "direction": "up", "include_switches": True,
        })
        expected[-1], expected[-2] = expected[-2], expected[-1]
        assert response.status_code == 200
        assert response.json()["order"] == expected
        assert _PersistentFakeSaiSettings.STORED_SETTINGS["Display"]["sensor_row_order"] == "existing"
        response = await client.get("/", params={"json_only": 1})
        assert response.json()["dashboard_row_order"] == expected


@pytest.mark.asyncio
async def test_manual_switch_card_order_persists_and_preserves_hidden_locations(tmp_path, monkeypatch):
    app = await _build_route_app_with_settings(tmp_path, monkeypatch, {
        "Display": {"switch_card_order": ["attic", "offline", "garden"], "sensor_row_order": "location_device"},
    })
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/dashboard/switch-order", json={"order": ["garden", "attic"]})
        assert response.status_code == 200
        assert response.json()["order"] == ["garden", "attic", "offline"]
        assert _RouteFakeSaiSettings.STORED_SETTINGS["Display"] == {
            "switch_card_order": ["garden", "attic", "offline"],
            "switch_row_order": "existing", "sensor_row_order": "location_device",
        }
        for body in ({}, {"order": "bad"}, {"order": [None]}, {"order": [""]}, []):
            response = await client.post("/dashboard/switch-order", json=body)
            assert response.status_code == 400
        assert _RouteFakeSaiSettings.STORED_SETTINGS["Display"]["switch_card_order"] == ["garden", "attic", "offline"]


@pytest.mark.asyncio
@pytest.mark.parametrize("style,expected", [("Theme", "Theme"), ("Chrome", "Chrome"), ("Brass", "Brass"), ("Mahogany & Brass", "Mahogany & Brass"), ("unsupported", "Theme")])
async def test_sensor_tile_finish_persists_and_reopens(tmp_path, monkeypatch, style, expected):
    app, _ingest, _system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    app.state.templates = Environment(loader=FileSystemLoader(str(Path(__file__).resolve().parent.parent / "ui_templates")))
    manager = _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root))
    manager.save("apvpd-test123", {"Sensor": {"TYPE": "local", "DEVICE": "aqi", "SENSOR_ID": "apvpd-test123"}, "Display": {"METRIC_1": "Temperature", "Style": {"METRIC_1": "Graph24hr"}}})
    assert manager.get_metric_tile_style("apvpd-test123") == "Theme"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/submit-sensor-settings", data={"sensor_id": "apvpd-test123", "metric_tile_style": style}, headers={"Accept": "application/json"})
        assert response.status_code == 200
        reopened = await client.get("/edit-sensor", params={"sensor_id": "apvpd-test123", "embed": "1"})
    assert reopened.status_code == 200, reopened.text
    from html import escape
    assert f'<option value="{escape(expected)}" selected>{escape(expected)}</option>' in reopened.text
    saved = manager.load("apvpd-test123")
    assert saved["Display"]["METRIC_TILE_STYLE"] == expected
    assert saved["Display"]["METRIC_1"] == "Temperature"
    assert saved["Display"]["Style"]["METRIC_1"] == "Graph24hr"


@pytest.mark.asyncio
@pytest.mark.parametrize("style,expected", [("Theme", "Theme"), ("Chrome", "Chrome"), ("Brass", "Brass"), ("Mahogany & Brass", "Mahogany & Brass"), ("unsupported", "Theme")])
async def test_switch_tile_style_is_local_and_shared_by_location(tmp_path, monkeypatch, style, expected):
    app, ingest, _system_root, _sensor_root, switch_root = await _build_app(tmp_path, monkeypatch)
    app.state.templates = Environment(loader=FileSystemLoader(str(Path(__file__).resolve().parent.parent / "ui_templates")))
    manager = _REAL_SWITCH_SETTINGS_MANAGER(str(switch_root))
    for switch_id, location in [("switch-a", "Grow Tent"), ("switch-b", "grow tent"), ("switch-c", "Garden")]:
        manager.save(switch_id, {"Switch": {"TYPE": "nodus", "SWITCH_DEVICE_ID": switch_id, "SWITCH_LOCATION": location, "SWITCH_1_LABEL": "Fan", "SWITCH_1_CHANNEL_ID": f"{switch_id}-1", "SWITCH_1_LAST_STATE": True}, "Display": {"OTHER_SETTING": "preserve"}})
    before = {sid: manager.load(sid)["Switch"] for sid in ("switch-a", "switch-b", "switch-c")}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/submit-switch-settings", data={"switch_id": "switch-a", "location": "Grow Tent", "SWITCH_1_LABEL": "Fan", "switch_tile_style": style}, headers={"Accept": "application/json"})
        assert response.status_code == 200, response.text
        assert response.json()["switch_tile_style_map"] == {"grow tent": expected}
        reopened = await client.get("/edit-switch", params={"switch_id": "switch-b", "embed": 1})
        assert reopened.status_code == 200, reopened.text
    from html import escape
    assert f'<option value="{escape(expected)}" selected>{escape(expected)}</option>' in reopened.text
    assert manager.get_tile_style("switch-a") == expected
    assert manager.get_tile_style("switch-b") == expected
    assert manager.get_tile_style("switch-c") == "Theme"
    assert manager.get_tile_styles_by_location()["grow tent"] == expected
    assert not ingest.published_json
    for switch_id in before:
        saved = manager.load(switch_id)
        assert saved["Switch"] == before[switch_id]
        assert saved["Display"]["OTHER_SETTING"] == "preserve"
    manager.save("switch-new", {"Switch": {"TYPE": "nodus", "SWITCH_DEVICE_ID": "switch-new", "SWITCH_LOCATION": "Grow Tent"}})
    assert manager.get_tile_style("switch-new") == expected


@pytest.mark.asyncio
async def test_sensor_modal_defers_history_and_calibration_queries(tmp_path, monkeypatch):
    monkeypatch.setenv("SAI_WEB_API_KEY", "test-key")
    from sensorius.saiCalibration import CalibrationManager

    app, _ingest, _system_root, sensor_root, _switch_root = await _build_app(tmp_path, monkeypatch)
    app.state.templates = Environment(loader=FileSystemLoader(str(Path(__file__).resolve().parent.parent / "ui_templates")))
    sid = "aqi-lazy"
    _REAL_SENSOR_SETTINGS_MANAGER(str(sensor_root)).save(sid, {
        "Sensor": {"TYPE": "local", "DEVICE": "aqi", "SENSOR_ID": sid},
        "Display": {"METRIC_1": "Temperature"},
    })
    calls = []

    def packet_count(*args, **kwargs):
        calls.append("statistics")
        return 123

    def candidates(self):
        calls.append("calibration")
        return [sid, "reference"]

    monkeypatch.setattr(saiWebRoutes.data_logger, "get_sensor_packet_count", packet_count)
    monkeypatch.setattr(CalibrationManager, "get_calibratable_sensors", candidates)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/sensor-settings/calibration-candidates")
        assert response.status_code == 401
        assert not calls
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test", headers={"x-api-key": "test-key"}) as client:
        response = await client.get("/edit-sensor", params={"sensor_id": sid, "embed": 1, "defer_details": 1})
        assert response.status_code == 200, response.text
        assert 'data-stats-loaded="0"' in response.text
        assert 'data-candidates-state="pending"' in response.text
        assert not calls
        response = await client.get("/sensor-settings/statistics", params={"sensor_id": sid}, headers={"X-Requested-With": "XMLHttpRequest"})
        assert response.status_code == 200
        assert response.json()["data_packets_received"] == 123
        assert calls == ["statistics"]
        response = await client.get("/sensor-settings/calibration-candidates", headers={"X-Requested-With": "XMLHttpRequest"})
        assert response.status_code == 200
        assert response.json() == {"ok": True, "sensor_ids": [sid, "reference"]}
        assert calls == ["statistics", "calibration"]
        response = await client.get("/edit-sensor", params={"sensor_id": sid, "embed": 1})
        assert response.status_code == 200
        assert 'data-stats-loaded="1"' in response.text
        assert 'data-candidates-state="ready"' in response.text
        assert calls == ["statistics", "calibration", "statistics", "calibration"]


@pytest.mark.asyncio
@pytest.mark.parametrize("section,theme,target,key", [
    *[("sensorius", theme, "Display", "background_theme")
      for theme in ("leaf", "root", "leaf-crop", "leaf_crop", "flower", "fruit")],
    *[("caelus", theme, "WeatherForecast", "THEME")
      for theme in ("pollinator", "garden", "island", "river", "desert")],
    *[("biodynamic", theme, "Display", "biodynamic_calendar_theme")
      for theme in ("auto", "garden_tools", "spring", "summer", "autumn", "winter")],
])
async def test_theme_viewer_saves_only_selected_setting(tmp_path, monkeypatch, section, theme, target, key):
    initial = {"Display": {"gauge_size": "Small", "background_theme": "leaf"},
               "WeatherForecast": {"THEME": "pollinator", "PROVIDER": "met_no"}}
    monkeypatch.setattr(_RouteFakeSaiSettings, "DEFAULT_BASE_DIR", str(tmp_path / "system_settings"), raising=False)
    app = await _build_route_app_with_settings(tmp_path, monkeypatch, initial)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/api/themes/selection", data={"section": section, "theme": theme})
    assert response.status_code == 200
    expected_theme = "leaf_crop" if theme == "leaf-crop" else theme
    assert response.json()["theme"] == expected_theme
    initial.setdefault(target, {})[key] = expected_theme
    assert _RouteFakeSaiSettings.STORED_SETTINGS == initial


@pytest.mark.asyncio
@pytest.mark.parametrize("section,theme", [("invalid", "flower"), ("sensorius", "river"), ("caelus", "auto"), ("biodynamic", "custom:missing:image")])
async def test_theme_viewer_rejects_invalid_selection(tmp_path, monkeypatch, section, theme):
    initial = {"Display": {"background_theme": "leaf"}}
    monkeypatch.setattr(_RouteFakeSaiSettings, "DEFAULT_BASE_DIR", str(tmp_path / "system_settings"), raising=False)
    app = await _build_route_app_with_settings(tmp_path, monkeypatch, initial)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/api/themes/selection", data={"section": section, "theme": theme})
    assert response.status_code == 400
    assert _RouteFakeSaiSettings.STORED_SETTINGS == initial


@pytest.mark.asyncio
@pytest.mark.parametrize("section,target,key", [
    ("sensorius", "Display", "background_theme"),
    ("caelus", "WeatherForecast", "THEME"),
    ("biodynamic", "Display", "biodynamic_calendar_theme"),
])
async def test_theme_viewer_custom_selection_is_scoped_to_its_section(tmp_path, monkeypatch, section, target, key):
    initial = {"Display": {"background_theme": "leaf", "gauge_size": "Small"},
               "WeatherForecast": {"THEME": "pollinator", "METRIC_TILE_STYLE": "Brass"}}
    monkeypatch.setattr(_RouteFakeSaiSettings, "DEFAULT_BASE_DIR", str(tmp_path / "system_settings"), raising=False)
    app = await _build_route_app_with_settings(tmp_path, monkeypatch, initial)
    image = io.BytesIO()
    Image.new("RGB", (640, 360), "#8bbf8b").save(image, "PNG")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        created = await client.post(
            "/api/themes",
            data={"section": section, "name": "Theme endpoint audit", "image_names": "Garden", "palettes": "pale_water"},
            files={"images": ("garden.png", image.getvalue(), "image/png")},
        )
        assert created.status_code == 200
        selection = created.json()["theme"]["images"][0]["selection"]
        saved = await client.post("/api/themes/selection", data={"section": section, "theme": selection})
        assert saved.status_code == 200
        assert saved.json()["theme"] == selection
        initial.setdefault(target, {})[key] = selection
        assert _RouteFakeSaiSettings.STORED_SETTINGS == initial
        for other in {"sensorius", "caelus", "biodynamic"} - {section}:
            rejected = await client.post("/api/themes/selection", data={"section": other, "theme": selection})
            assert rejected.status_code == 400
            assert _RouteFakeSaiSettings.STORED_SETTINGS == initial


@pytest.mark.asyncio
@pytest.mark.parametrize("style", ["Theme", "Chrome", "Brass", "Mahogany & Brass"])
async def test_caelus_metric_finish_saves_independently(tmp_path, monkeypatch, style):
    initial = {"Display": {"background_theme": "flower", "gauge_size": "Small"},
               "WeatherForecast": {"THEME": "garden", "METRIC_TILE_STYLE": "Theme"}}
    monkeypatch.setattr(_RouteFakeSaiSettings, "DEFAULT_BASE_DIR", str(tmp_path / "system_settings"), raising=False)
    app = await _build_route_app_with_settings(tmp_path, monkeypatch, initial)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/submit-pi-setup", data={"weather_forecast_metric_tile_style": style},
                                     headers={"Accept": "application/json", "X-Requested-With": "XMLHttpRequest"})
    assert response.status_code == 200
    initial["WeatherForecast"]["METRIC_TILE_STYLE"] = style
    assert _RouteFakeSaiSettings.STORED_SETTINGS == initial


@pytest.mark.asyncio
async def test_caelus_metric_finish_rejects_invalid_value_without_writes(tmp_path, monkeypatch):
    initial = {"Display": {"background_theme": "flower"}, "WeatherForecast": {"METRIC_TILE_STYLE": "Brass"}}
    monkeypatch.setattr(_RouteFakeSaiSettings, "DEFAULT_BASE_DIR", str(tmp_path / "system_settings"), raising=False)
    app = await _build_route_app_with_settings(tmp_path, monkeypatch, initial)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/submit-pi-setup", data={"weather_forecast_metric_tile_style": "Unsupported"},
                                     headers={"Accept": "application/json", "X-Requested-With": "XMLHttpRequest"})
    assert response.status_code == 400
    assert _RouteFakeSaiSettings.STORED_SETTINGS == initial


@pytest.mark.asyncio
async def test_soil_derived_save_paces_single_keys_and_requires_confirmation(tmp_path, monkeypatch):
    app, ingest, _, _, _ = await _build_app(tmp_path, monkeypatch)
    sensor = "soil-test123"
    host = "nodus-test123"
    group = "SoilStress"
    channel = "CH2"
    section = f"{group}.{channel}"
    celsius = {
        "SSI_TEMP_LOW_CRIT_C": 15, "SSI_TEMP_LOW_OK_C": 18,
        "SSI_TEMP_HIGH_OK_C": 24, "SSI_TEMP_HIGH_CRIT_C": 30,
        "SSI_MOISTURE_WEIGHT_PCT": 0, "SSI_TEMP_WEIGHT_PCT": 55,
    }
    current = {
        **celsius, "SSI_TEMP_LOW_CRIT_C": 5, "SSI_TEMP_LOW_OK_C": 10,
        "SSI_MOISTURE_WEIGHT_PCT": 100, "SSI_TEMP_WEIGHT_PCT": 0,
    }
    channels = {channel: {"groups": {group: current}}}
    advertises_calibration = False

    def get_soil(_sid):
        return channels if advertises_calibration else {}

    monkeypatch.setattr(ingest, "get_nodus_soil_derived", get_soil, raising=False)
    monkeypatch.setattr(ingest, "resolve_nodus_sensor_target", lambda sid: {
        "sensor_id": sid, "device_id": host, "config_file": "sensor_soil.toml",
    }, raising=False)

    events = []
    failure = None
    publish = ingest.publish_nodus_calibration

    def publish_key(*args, **kwargs):
        publication = publish(*args, **kwargs)
        events.append(("set", publication["message_id"]))
        return publication

    async def ack(message_id, **_kwargs):
        events.append(("ack", message_id))
        return {"message_id": message_id, "device_id": host, "accepted": True}

    async def result(message_id, **_kwargs):
        events.append(("result", message_id))
        key = ingest.calibration_commands[-1]["payload"]["key"]
        return {
            "message_id": message_id, "device_id": host, "sensor_id": sensor,
            "name": "sensor_soil.toml", "section": section, "key": key,
            "applied": failure != ("rejected", key), "updated": 1,
            "persistence_mode": "volatile" if failure == "volatile" else "persisted",
        }

    async def patch(message_id, **_kwargs):
        events.append(("patch", message_id))
        if failure == "missing_patch":
            return None
        command = ingest.calibration_commands[-1]
        assert command["message_id"] == message_id
        update = command["payload"]
        current[update["key"]] = update["value"]
        return {
            "schema": "nodus-meta-patch/v1", "device_id": host, "source": "calibration_set",
            "message_id": message_id,
            "updates": [{"sensor_id": sensor, "name": "sensor_soil.toml", **update}],
        }

    monkeypatch.setattr(ingest, "publish_nodus_calibration", publish_key)
    monkeypatch.setattr(ingest, "wait_for_calibration_ack", ack)
    monkeypatch.setattr(ingest, "wait_for_calibration_result", result)
    monkeypatch.setattr(ingest, "wait_for_nodus_meta_patch", patch)
    fahrenheit = {
        key: value * 1.8 + 32 if key.endswith("_C") else value for key, value in celsius.items()
    }
    body = {
        "sensor_id": sensor, "channel": channel, "group": group,
        "temperature_unit": "°F", "values": fahrenheit,
    }
    endpoint = "/calibration/soil/derived"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        invalid = {**fahrenheit, "SSI_TEMP_LOW_OK_C": 600}
        invalid_response = await client.post(endpoint, json={**body, "values": invalid})
        assert invalid_response.status_code == 400
        assert invalid_response.json()["message"] == (
            "Temperature thresholds must be ordered from low critical to high critical."
        )
        oversized = {**fahrenheit, "SSI_TEMP_LOW_OK_C": 10**400}
        oversized_response = await client.post(endpoint, json={**body, "values": oversized})
        assert oversized_response.status_code == 400
        assert oversized_response.json()["message"] == "Provide finite numeric values for the selected metric."
        assert (await client.post(endpoint, json={**body, "channel": "CH1"})).status_code == 409
        assert (await client.post(endpoint, json=body)).status_code == 409
        assert not ingest.calibration_commands

        advertises_calibration = True
        failure = "volatile"
        assert (await client.post(endpoint, json=body)).status_code == 502
        assert len(ingest.calibration_commands) == 1

        failure = "missing_patch"
        pending = await client.post(endpoint, json=body)
        assert pending.status_code == 202
        assert "1 of 4" in pending.json()["message"]
        assert len(ingest.calibration_commands) == 2

        failure = ("rejected", "SSI_TEMP_LOW_CRIT_C")
        rejected = await client.post(endpoint, json=body)
        assert rejected.status_code == 409
        assert "1 of 4" in rejected.json()["message"]
        assert len(ingest.calibration_commands) == 4
        assert current["SSI_TEMP_LOW_OK_C"] == 18
        assert current["SSI_TEMP_LOW_CRIT_C"] == 5

        failure = None
        events.clear()
        response = await client.post(endpoint, json=body)
        assert response.status_code == 200
        assert response.json()["values"] == celsius
        successful_commands = ingest.calibration_commands[4:]
        expected_keys = ["SSI_TEMP_LOW_CRIT_C", "SSI_TEMP_WEIGHT_PCT", "SSI_MOISTURE_WEIGHT_PCT"]
        assert len(successful_commands) == len(expected_keys)
        for command, key in zip(successful_commands, expected_keys):
            assert (command["device_id"], command["sensor_id"], command["name"], command["action"]) == (
                host, sensor, "sensor_soil.toml", "soil_derived_apply",
            )
            assert command["payload"] == {"section": section, "key": key, "value": celsius[key]}
        assert events == [
            (phase, command["message_id"])
            for command in successful_commands for phase in ("set", "ack", "result", "patch")
        ]

        assert (await client.post(endpoint, json=body)).status_code == 200
        assert len(ingest.calibration_commands) == 7


@pytest.mark.asyncio
async def test_weather_settings_validate_and_clear_garden_preferences(tmp_path, monkeypatch):
    monkeypatch.setattr(_RouteFakeSaiSettings, "DEFAULT_BASE_DIR", str(tmp_path / "system_settings"), raising=False)
    initial = {"WeatherForecast": {"PROVIDER": "met_no"}}
    app = await _build_route_app_with_settings(tmp_path, monkeypatch, initial)
    headers = {"Accept": "application/json"}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        rejected = await client.post("/submit-pi-setup", headers=headers, data={
            "weather_forecast_first_frost": "10-21", "weather_forecast_last_frost": "02-30",
        })
        assert rejected.status_code == 400
        assert _RouteFakeSaiSettings.STORED_SETTINGS == initial
        saved = await client.post("/submit-pi-setup", headers=headers, data={
            "weather_forecast_first_frost": "10-21", "weather_forecast_last_frost": "04-21",
            "weather_forecast_season_mode": "neutral",
        })
        assert saved.status_code == 200
        assert _RouteFakeSaiSettings.STORED_SETTINGS["WeatherForecast"] == {
            "PROVIDER": "met_no", "FIRST_FROST": "10-21", "LAST_FROST": "04-21", "GARDEN_SEASON_MODE": "neutral",
        }
        cleared = await client.post("/submit-pi-setup", headers=headers, data={"weather_forecast_last_frost": ""})
        assert cleared.status_code == 200
        assert _RouteFakeSaiSettings.STORED_SETTINGS["WeatherForecast"]["LAST_FROST"] == ""
        assert _RouteFakeSaiSettings.STORED_SETTINGS["WeatherForecast"]["FIRST_FROST"] == "10-21"


@pytest.mark.asyncio
async def test_garden_validation_uses_public_messages_for_both_response_formats(tmp_path, monkeypatch):
    from sensorius.biodynamic_calendar.garden import FROST_DATE_ERROR

    def reject_frost_date(_value):
        raise ValueError("internal garden validation diagnostics")

    monkeypatch.setattr(_RouteFakeSaiSettings, "DEFAULT_BASE_DIR", str(tmp_path / "system_settings"), raising=False)
    monkeypatch.setattr(saiWebRoutes, "GARDEN_PREFERENCES", (
        ("first_frost", "FIRST_FROST", reject_frost_date, "", FROST_DATE_ERROR),
    ))
    initial = {"Display": {"language_mode": "english"}, "WeatherForecast": {"PROVIDER": "met_no"}}
    app = await _build_route_app_with_settings(tmp_path, monkeypatch, initial)
    data = {"weather_forecast_first_frost": "02-30"}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        plain = await client.post("/submit-pi-setup", data=data)
        structured = await client.post("/submit-pi-setup", data=data, headers={"Accept": "application/json"})

    assert plain.status_code == structured.status_code == 400
    assert plain.text == FROST_DATE_ERROR
    assert structured.json() == {"ok": False, "error": FROST_DATE_ERROR}
    assert _RouteFakeSaiSettings.STORED_SETTINGS == initial
