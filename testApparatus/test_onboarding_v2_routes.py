"""Pytest coverage for onboarding V2 web routes and platform branching.

These tests validate session creation, AP-join behavior, broker rewriting, and
manual-join requirements across the onboarding V2 route handlers.
"""

from __future__ import annotations

import os
import sys
import time
import subprocess
from pathlib import Path

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import sensorius.saiWebRoutes as saiWebRoutes
from sensorius import saiAddDevice
from sensorius.saiOnboardingStore import OnboardingSessionStore, OnboardingStates
from sensorius.saiOnboardingToken import OnboardingTokenManager


class _DummyFastStats:
    def __init__(self, *_args, **_kwargs):
        pass

    async def start(self):
        return

    def stop(self):
        return


class _FakeSettings:
    def __init__(self):
        self._vals = {
            ("SensorNetwork", "BROKER"): "sensorius-broker.local",
            ("MQTT", "PORT"): 1883,
            ("MQTT", "USERNAME"): "",
            ("MQTT", "PASSWORD"): "",
            ("MQTT", "USE_TLS"): False,
            ("Onboarding", "HELLO_TIMEOUT_SEC"): 30,
            ("Onboarding", "ACK_TIMEOUT_SEC"): 5,
            ("Onboarding", "RESULT_TIMEOUT_SEC"): 20,
            ("Onboarding", "CONFIG_SET_MAX_ATTEMPTS"): 2,
            ("Onboarding", "CONFIG_SET_BACKOFF_MS"): 50,
            ("Time", "TZ"): "America/Denver",
            ("Time", "TZ_OFFSET"): -21600,
            ("Time", "TZ_NAME"): "MDT",
            ("Time", "NTP_SERVER"): "us.pool.ntp.org",
            ("Time", "NTP_SERVER_IP"): "132.163.96.6",
        }

    def get_all_sensor_ids(self):
        return []

    def get_setting(self, section, key, default=None):
        return self._vals.get((section, key), default)


class _FakeIngest:
    def __init__(self):
        self.handler = None
        self.published: list[tuple[str, dict]] = []
        self.allowed: list[str] = []
        self.retained_refreshes: list[str] = []

    def set_onboarding_event_handler(self, handler):
        self.handler = handler

    def publish_json(self, topic: str, obj: dict, qos: int = 0, retain: bool = False, use_ha_client: bool = True):
        self.published.append((topic, dict(obj)))
        return True

    def allow_nodus_devices(self, device_ids, *, persist: bool = True):
        self.allowed.extend(str(item) for item in device_ids)
        return {"removed": list(device_ids), "persisted": persist}

    def refresh_nodus_retained_metadata(self, device_id: str = ""):
        self.retained_refreshes.append(str(device_id))
        return {"ok": True, "topics": ["nodus/+/meta", "nodus/+/meta/switch"]}


class _FakeNetMgr:
    pass


class _FakeGcMgr:
    pass


@pytest.fixture(autouse=True)
def _default_platform_linux(monkeypatch):
    monkeypatch.setattr(saiWebRoutes.platform, "system", lambda: "Linux")
    monkeypatch.setattr(
        "sensorius.saiAddDevice.get_itaot_meta",
        lambda *a, **k: {"ok": True, "status_code": 200, "body": {"device_id": "apvpd-test123"}, "error": ""},
    )
    monkeypatch.setattr(saiWebRoutes.subprocess, "run", lambda *a, **k: _cp(stdout="10.0.0.246"))


def _cp(returncode: int = 0, stdout: str = "", stderr: str = "") -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr=stderr)


@pytest.mark.asyncio
async def test_scan_nodus_setup_marks_macos_miss_inconclusive(tmp_path, monkeypatch):
    monkeypatch.setattr(saiWebRoutes, "FastStats", _DummyFastStats)

    class _TmpStore(OnboardingSessionStore):
        def __init__(self, base_dir: str = "system_settings"):
            super().__init__(base_dir=str(tmp_path))

    monkeypatch.setattr("sensorius.saiWebOnboarding.OnboardingSessionStore", _TmpStore)
    monkeypatch.setattr(saiWebRoutes.platform, "system", lambda: "Darwin")
    monkeypatch.setattr("sensorius.saiAddDevice.PICOW_AP_SSID", "Nodus_Setup")
    monkeypatch.setattr("sensorius.saiAddDevice.PICOW_AP_PASSWORD", "password")
    monkeypatch.setattr("sensorius.saiAddDevice._get_current_ssid", lambda: "ExampleWiFi")

    async def _fake_to_thread(func, *args, **kwargs):
        if not args and not kwargs:
            return func(*args, **kwargs)
        return False, "ok", []

    monkeypatch.setattr(saiWebRoutes.asyncio, "to_thread", _fake_to_thread)

    app = FastAPI()
    settings = _FakeSettings()
    ingest = _FakeIngest()
    await saiWebRoutes.register_routes(app, settings, _FakeNetMgr(), _FakeGcMgr(), ingest)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get("/scan-nodus-setup")
        assert res.status_code == 200
        body = res.json()
        assert body.get("found") is False
        assert body.get("platform") == "Darwin"
        assert body.get("password") == "password"
        assert body.get("current_ssid") == ""
        assert body.get("manual_join_required") is True
        assert "home Wi-Fi credentials" in body.get("message", "")


@pytest.mark.asyncio
async def test_scan_nodus_setup_linux_rescans_wifi_interface(tmp_path, monkeypatch):
    monkeypatch.setattr(saiWebRoutes, "FastStats", _DummyFastStats)

    class _TmpStore(OnboardingSessionStore):
        def __init__(self, base_dir: str = "system_settings"):
            super().__init__(base_dir=str(tmp_path))

    monkeypatch.setattr("sensorius.saiWebOnboarding.OnboardingSessionStore", _TmpStore)
    monkeypatch.setattr(saiWebRoutes.platform, "system", lambda: "Linux")
    monkeypatch.setattr("sensorius.saiAddDevice.PICOW_AP_SSID", "Nodus_Setup")
    monkeypatch.setattr("sensorius.saiAddDevice.PICOW_AP_PASSWORD", "password")
    monkeypatch.setattr("sensorius.saiAddDevice._wifi_interface_name", lambda: "wlan0")
    monkeypatch.setattr("sensorius.saiAddDevice._get_current_ssid", lambda: "ExampleWiFi")

    seen_cmds: list[list[str]] = []

    def _fake_run(cmd, capture_output=False, text=False, timeout=None):
        seen_cmds.append(list(cmd))
        if cmd[:4] == ["nmcli", "dev", "wifi", "rescan"]:
            return _cp(stdout="")
        if cmd[:5] == ["nmcli", "-t", "-f", "SSID", "dev"] and "ifname" in cmd:
            return _cp(stdout="ExampleWiFi\nNodus-1002\nNodus_Setup\nNodus-1001\n")
        return _cp(stdout="ExampleWiFi\n")

    monkeypatch.setattr(saiWebRoutes.subprocess, "run", _fake_run)

    app = FastAPI()
    settings = _FakeSettings()
    ingest = _FakeIngest()
    await saiWebRoutes.register_routes(app, settings, _FakeNetMgr(), _FakeGcMgr(), ingest)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get("/scan-nodus-setup")
        assert res.status_code == 200
        body = res.json()
        assert body.get("found") is True
        assert body.get("platform") == "Linux"
        assert body.get("ssids") == ["Nodus-1001", "Nodus-1002", "Nodus_Setup"]
        assert body.get("ssid") == "Nodus-1001"

    assert ["nmcli", "dev", "wifi", "rescan", "ifname", "wlan0"] in seen_cmds
    assert any(cmd[:6] == ["nmcli", "-t", "-f", "SSID", "dev", "wifi"] and "wlan0" in cmd for cmd in seen_cmds)


def test_add_device_ui_selects_discovered_ap_and_reloads_dashboard_after_success():
    source = Path(__file__).resolve().parents[1] / "ui_templates" / "modals" / "system_settings.html"
    text = source.read_text(encoding="utf-8")

    assert 'id="add-device-network" name="target_ap"' in text
    assert '<details class="integration-block" id="add-nodus-section" data-runtime-section="add-nodus">' in text
    assert '<summary>Nodus Device</summary>' in text
    assert '<details class="integration-block" id="add-ecowitt-section" data-runtime-section="add-ecowitt">' in text
    assert "weather_station_summary('ecowitt', tr('Ecowitt Gateway'))" in text
    assert 'id="ecowitt-gateway-url" name="ecowitt_gateway_url"' in text
    assert 'id="ecowitt-polling-interval" name="ecowitt_polling_interval"' in text
    assert 'fd.set("target_ap", selectedSetupNetwork)' in text
    assert 'id="add-mac-local-ssid"' in text
    assert 'id="add-mac-local-password"' in text
    assert 'fd.set("local_ssid", localSsid)' in text
    assert 'fd.set("local_password", localPassword)' in text
    assert 'fetch("/onboard-device/v2/prepare"' in text
    assert 'fd.set("session_id", onboardSessionId)' in text
    assert "Scan failed. Click Retry to scan again." in text
    assert "const fd = new FormData();" in text
    assert "new FormData(formEl)" not in text
    assert "Array.isArray(js?.ssids)" in text
    online_block = text[text.index('if (state === "ONLINE")'):text.index('if (state === "FAILED")')]
    assert "scheduleDashboardReloadAfterOnboarding();" in online_block
    assert "startAddScan();" not in online_block
    assert "if (onboardDashboardReloadScheduled) return;" in text
    assert 'setAddScanStatus("Device onboarded successfully. Updating dashboard...");' in text
    assert "window.setTimeout(() => window.location.reload(), 750);" in text


@pytest.mark.asyncio
async def test_v2_start_and_session_and_retry(tmp_path, monkeypatch):
    monkeypatch.setattr(saiWebRoutes, "FastStats", _DummyFastStats)

    class _TmpStore(OnboardingSessionStore):
        def __init__(self, base_dir: str = "system_settings"):
            super().__init__(base_dir=str(tmp_path))

    monkeypatch.setattr("sensorius.saiWebOnboarding.OnboardingSessionStore", _TmpStore)

    orig_issue = OnboardingTokenManager.issue_token

    def _issue_known(self, *, session_id: str, expected_device_id: str = "", ttl_sec=None):
        out = orig_issue(self, session_id=session_id, expected_device_id=expected_device_id, ttl_sec=ttl_sec)
        out["token"] = "token-known"
        return out

    monkeypatch.setattr(OnboardingTokenManager, "issue_token", _issue_known)
    monkeypatch.setattr("sensorius.saiAddDevice.connect_to_sensor_ap", lambda *a, **k: True)
    monkeypatch.setattr("sensorius.saiAddDevice.get_itaot_meta", lambda *a, **k: {"ok": True, "status_code": 200, "body": {"device_id": "aqi-test-1"}, "error": ""})
    monkeypatch.setattr("sensorius.saiAddDevice.resolve_pi_wifi_credentials", lambda: ("MyWiFi", "my-password"))
    monkeypatch.setattr("sensorius.saiAddDevice.post_itaot_init", lambda *a, **k: {"ok": True, "status_code": 200, "body": {"accepted": True, "rebooting": True}, "error": ""})
    monkeypatch.setattr("sensorius.saiAddDevice.reconnect_to_network", lambda ssid, password="", **_kwargs: (True, ssid))
    monkeypatch.setattr(saiWebRoutes.subprocess, "run", lambda *a, **k: _cp(stdout="10.0.0.246 192.168.4.1"))

    app = FastAPI()
    settings = _FakeSettings()
    ingest = _FakeIngest()
    await saiWebRoutes.register_routes(app, settings, _FakeNetMgr(), _FakeGcMgr(), ingest)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post("/onboard-device/v2/start", data={"hostname": "aqi-test-1"})
        assert res.status_code == 200
        body = res.json()
        assert body.get("ok") is True
        sid = body.get("session_id")
        assert sid

        sess = await client.get(f"/onboard-device/v2/session/{sid}")
        assert sess.status_code == 200
        sess_doc = sess.json()
        assert sess_doc.get("state") == "WAITING_MQTT_HELLO"
        assert sess_doc.get("local_ssid") == "MyWiFi"

        retry = await client.post(f"/onboard-device/v2/retry/{sid}")
        assert retry.status_code == 200
        assert retry.json().get("ok") is True


@pytest.mark.asyncio
async def test_v2_start_resolves_local_wifi_before_ap_connect(tmp_path, monkeypatch):
    monkeypatch.setattr(saiWebRoutes, "FastStats", _DummyFastStats)

    class _TmpStore(OnboardingSessionStore):
        def __init__(self, base_dir: str = "system_settings"):
            super().__init__(base_dir=str(tmp_path))

    monkeypatch.setattr("sensorius.saiWebOnboarding.OnboardingSessionStore", _TmpStore)

    calls: list[str] = []

    def _resolve():
        calls.append("resolve")
        return "MyWiFi", "my-password"

    def _connect(*_args, **_kwargs):
        calls.append("connect")
        return True

    def _reconnect(ssid: str, password: str = "", **_kwargs):
        calls.append(f"reconnect:{ssid}")
        return True, ssid

    monkeypatch.setattr("sensorius.saiAddDevice.resolve_pi_wifi_credentials", _resolve)
    monkeypatch.setattr("sensorius.saiAddDevice.connect_to_sensor_ap", _connect)
    monkeypatch.setattr("sensorius.saiAddDevice.reconnect_to_network", _reconnect)
    monkeypatch.setattr("sensorius.saiAddDevice.get_itaot_meta", lambda *a, **k: {"ok": True, "status_code": 200, "body": {"device_id": "aqi-test-order"}, "error": ""})
    monkeypatch.setattr("sensorius.saiAddDevice.post_itaot_init", lambda *a, **k: {"ok": True, "status_code": 200, "body": {"accepted": True, "rebooting": True}, "error": ""})
    monkeypatch.setattr(saiWebRoutes.subprocess, "run", lambda *a, **k: _cp(stdout="10.0.0.246"))

    app = FastAPI()
    settings = _FakeSettings()
    ingest = _FakeIngest()
    await saiWebRoutes.register_routes(app, settings, _FakeNetMgr(), _FakeGcMgr(), ingest)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post("/onboard-device/v2/start", data={"hostname": "aqi-test-order"})
        assert res.status_code == 200

    assert calls[:3] == ["resolve", "connect", "reconnect:MyWiFi"]


def test_linux_onboarding_resolves_credentials_from_active_wifi_profile(monkeypatch):
    monkeypatch.setattr(saiAddDevice.platform, "system", lambda: "Linux")
    monkeypatch.setattr(saiAddDevice, "_wifi_interface_name", lambda: "wlan0")
    password = r"saved:WiFi\password"

    def check_output(cmd, **_kwargs):
        if cmd == ["nmcli", "-t", "-f", "UUID,DEVICE", "connection", "show", "--active"]:
            return "wired-profile:eth0\nwifi-profile:wlan0\n"
        assert cmd == [
            "nmcli", "--show-secrets", "--escape", "no", "--get-values",
            "802-11-wireless.ssid,802-11-wireless-security.psk",
            "connection", "show", "uuid", "wifi-profile",
        ]
        return f"Home:WiFi\n{password}\n"

    monkeypatch.setattr(saiAddDevice.subprocess, "check_output", check_output)
    assert saiAddDevice.resolve_pi_wifi_credentials() == ("Home:WiFi", password)


@pytest.mark.parametrize("matches", [True, False])
def test_linux_onboarding_activates_matching_saved_setup_profile(monkeypatch, matches):
    monkeypatch.setattr(saiAddDevice.platform, "system", lambda: "Linux")
    monkeypatch.setattr(saiAddDevice, "_wifi_interface_name", lambda: "wlan0")
    monkeypatch.setattr(saiAddDevice, "_ssid_visible_linux", lambda *_args: True)
    password = "configured-secret"
    stored_password = password if matches else "previous-secret"

    def check_output(cmd, **_kwargs):
        assert cmd[-4:] == ["connection", "show", "id", "Nodus-1002"]
        return f"saved-profile\nNodus-1002\n{stored_password}\n"

    monkeypatch.setattr(saiAddDevice.subprocess, "check_output", check_output)
    calls = []
    monkeypatch.setattr(saiAddDevice.subprocess, "run", lambda cmd, **_kwargs: calls.append(cmd))

    assert saiAddDevice.connect_to_sensor_ap("Nodus-1002", password)
    if matches:
        assert calls == [["nmcli", "--wait", "12", "connection", "up", "uuid", "saved-profile", "ifname", "wlan0"]]
    else:
        assert calls == [
            ["nmcli", "dev", "disconnect", "wlan0"],
            ["nmcli", "dev", "wifi", "connect", "Nodus-1002", "ifname", "wlan0", "password", password],
        ]


@pytest.mark.asyncio
async def test_v2_prepare_session_is_reused_by_start(tmp_path, monkeypatch):
    monkeypatch.setattr(saiWebRoutes, "FastStats", _DummyFastStats)

    class _TmpStore(OnboardingSessionStore):
        def __init__(self, base_dir: str = "system_settings"):
            super().__init__(base_dir=str(tmp_path))

    monkeypatch.setattr("sensorius.saiWebOnboarding.OnboardingSessionStore", _TmpStore)
    monkeypatch.setattr("sensorius.saiAddDevice.connect_to_sensor_ap", lambda *a, **k: True)
    monkeypatch.setattr("sensorius.saiAddDevice.resolve_pi_wifi_credentials", lambda: ("MyWiFi", "my-password"))
    monkeypatch.setattr("sensorius.saiAddDevice.post_itaot_init", lambda *a, **k: {"ok": True, "status_code": 200, "body": {"accepted": True}, "error": ""})
    monkeypatch.setattr("sensorius.saiAddDevice.reconnect_to_network", lambda ssid, password="", **_kwargs: (True, ssid))

    app = FastAPI()
    settings = _FakeSettings()
    ingest = _FakeIngest()
    await saiWebRoutes.register_routes(app, settings, _FakeNetMgr(), _FakeGcMgr(), ingest)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        prepared = await client.post("/onboard-device/v2/prepare")
        assert prepared.status_code == 200
        sid = str(prepared.json().get("session_id") or "")
        assert sid

        started = await client.post("/onboard-device/v2/start", data={"session_id": sid, "target_ap": "Nodus-frank"})
        assert started.status_code == 200
        assert started.json().get("session_id") == sid

        session = await client.get(f"/onboard-device/v2/session/{sid}")
        assert session.status_code == 200
        assert session.json().get("state") == "WAITING_MQTT_HELLO"


@pytest.mark.asyncio
async def test_v2_start_prefers_itaot_meta_device_id_and_hub_mdns_broker(tmp_path, monkeypatch):
    monkeypatch.setattr(saiWebRoutes, "FastStats", _DummyFastStats)

    class _TmpStore(OnboardingSessionStore):
        def __init__(self, base_dir: str = "system_settings"):
            super().__init__(base_dir=str(tmp_path))

    monkeypatch.setattr("sensorius.saiWebOnboarding.OnboardingSessionStore", _TmpStore)
    monkeypatch.setattr(saiWebRoutes.socket, "gethostname", lambda: "sensoria-hub-0")
    monkeypatch.setattr("sensorius.saiAddDevice.connect_to_sensor_ap", lambda *a, **k: True)
    monkeypatch.setattr("sensorius.saiAddDevice.resolve_pi_wifi_credentials", lambda: ("ExampleWiFi", "my-password"))
    monkeypatch.setattr("sensorius.saiAddDevice.get_itaot_meta", lambda *a, **k: {"ok": True, "status_code": 200, "body": {"device_id": "aqi-meta-123"}, "error": ""})
    monkeypatch.setattr("sensorius.saiAddDevice.reconnect_to_network", lambda ssid, password="", **_kwargs: (True, ssid))
    init_payloads: list[dict] = []

    def _post(payload, **_kwargs):
        init_payloads.append(dict(payload))
        return {"ok": True, "status_code": 200, "body": {"accepted": True, "rebooting": True}, "error": ""}

    monkeypatch.setattr("sensorius.saiAddDevice.post_itaot_init", _post)

    app = FastAPI()
    settings = _FakeSettings()
    settings._vals[("SensorNetwork", "BROKER")] = "localhost"
    ingest = _FakeIngest()
    await saiWebRoutes.register_routes(app, settings, _FakeNetMgr(), _FakeGcMgr(), ingest)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post("/onboard-device/v2/start", data={"hostname": "sensoria-hub-0"})
        assert res.status_code == 200

    assert init_payloads
    assert init_payloads[0]["hostname"] == "aqi-meta-123"
    assert init_payloads[0]["mqtt"]["broker_host"] == "sensoria-hub-0.local"
    assert init_payloads[0]["time"] == {
        "TZ": "America/Denver",
        "TZ_OFFSET": -21600,
        "TZ_NAME": "MDT",
        "NTP_SERVER": "us.pool.ntp.org",
        "NTP_SERVER_IP": "132.163.96.6",
    }


@pytest.mark.asyncio
async def test_v2_start_rewrites_ip_broker_to_hub_mdns(tmp_path, monkeypatch):
    monkeypatch.setattr(saiWebRoutes, "FastStats", _DummyFastStats)

    class _TmpStore(OnboardingSessionStore):
        def __init__(self, base_dir: str = "system_settings"):
            super().__init__(base_dir=str(tmp_path))

    monkeypatch.setattr("sensorius.saiWebOnboarding.OnboardingSessionStore", _TmpStore)
    monkeypatch.setattr(saiWebRoutes.socket, "gethostname", lambda: "sensoria-hub-0")
    monkeypatch.setattr("sensorius.saiAddDevice.connect_to_sensor_ap", lambda *a, **k: True)
    monkeypatch.setattr("sensorius.saiAddDevice.resolve_pi_wifi_credentials", lambda: ("ExampleWiFi", "my-password"))
    monkeypatch.setattr("sensorius.saiAddDevice.get_itaot_meta", lambda *a, **k: {"ok": True, "status_code": 200, "body": {"device_id": "aqi-meta-123"}, "error": ""})
    monkeypatch.setattr("sensorius.saiAddDevice.reconnect_to_network", lambda ssid, password="", **_kwargs: (True, ssid))

    init_payloads: list[dict] = []

    def _post(payload, **_kwargs):
        init_payloads.append(dict(payload))
        return {"ok": True, "status_code": 200, "body": {"accepted": True, "rebooting": True}, "error": ""}

    monkeypatch.setattr("sensorius.saiAddDevice.post_itaot_init", _post)

    app = FastAPI()
    settings = _FakeSettings()
    settings._vals[("SensorNetwork", "BROKER")] = "192.168.4.17"
    ingest = _FakeIngest()
    await saiWebRoutes.register_routes(app, settings, _FakeNetMgr(), _FakeGcMgr(), ingest)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post("/onboard-device/v2/start", data={"hostname": "sensoria-hub-0"})
        assert res.status_code == 200

    assert init_payloads
    assert init_payloads[0]["mqtt"]["broker_host"] == "sensoria-hub-0.local"


@pytest.mark.asyncio
async def test_v2_start_on_macos_requires_manual_join_without_network_mutation(tmp_path, monkeypatch):
    monkeypatch.setattr(saiWebRoutes, "FastStats", _DummyFastStats)

    class _TmpStore(OnboardingSessionStore):
        def __init__(self, base_dir: str = "system_settings"):
            super().__init__(base_dir=str(tmp_path))

    monkeypatch.setattr("sensorius.saiWebOnboarding.OnboardingSessionStore", _TmpStore)
    monkeypatch.setattr(saiWebRoutes.platform, "system", lambda: "Darwin")
    monkeypatch.setattr("sensorius.saiAddDevice.mac_wifi_is_on_nodus_subnet", lambda: False)
    monkeypatch.setattr("sensorius.saiAddDevice.PICOW_AP_SSID", "Nodus_Setup")
    monkeypatch.setattr("sensorius.saiAddDevice.PICOW_AP_PASSWORD", "password")
    connect_calls: list[tuple[str, str, int]] = []

    def _fake_connect(ssid, password, *, attempts=3):
        connect_calls.append((ssid, password, attempts))
        return True

    monkeypatch.setattr("sensorius.saiAddDevice.connect_to_sensor_ap", _fake_connect)
    app = FastAPI()
    settings = _FakeSettings()
    ingest = _FakeIngest()
    await saiWebRoutes.register_routes(app, settings, _FakeNetMgr(), _FakeGcMgr(), ingest)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/onboard-device/v2/start",
            data={"device_id": "aqi-auto-join", "target_ap": "Nodus-1002", "local_ssid": "ExampleWiFi", "local_password": "pw"},
        )
        assert res.status_code == 409
        assert res.json().get("error") == "manual_ap_join_required"

    assert connect_calls == []


@pytest.mark.asyncio
async def test_v2_start_on_macos_uses_existing_manual_join(tmp_path, monkeypatch):
    monkeypatch.setattr(saiWebRoutes, "FastStats", _DummyFastStats)

    class _TmpStore(OnboardingSessionStore):
        def __init__(self, base_dir: str = "system_settings"):
            super().__init__(base_dir=str(tmp_path))

    monkeypatch.setattr("sensorius.saiWebOnboarding.OnboardingSessionStore", _TmpStore)
    monkeypatch.setattr(saiWebRoutes.platform, "system", lambda: "Darwin")
    monkeypatch.setattr("sensorius.saiAddDevice.mac_wifi_is_on_nodus_subnet", lambda: True)
    monkeypatch.setattr("sensorius.saiAddDevice.connect_to_sensor_ap", lambda *a, **k: (_ for _ in ()).throw(AssertionError("should not connect on macOS")))
    monkeypatch.setattr("sensorius.saiAddDevice.get_itaot_meta", lambda *a, **k: {"ok": True, "status_code": 200, "body": {"device_id": "aqi-manual-join-ok"}, "error": ""})
    monkeypatch.setattr("sensorius.saiAddDevice.post_itaot_init", lambda *a, **k: {"ok": True, "status_code": 200, "body": {"accepted": True, "rebooting": True}, "error": ""})
    monkeypatch.setattr("sensorius.saiAddDevice.wait_for_macos_local_network", lambda **_kwargs: (True, "10.0.0.220"))
    monkeypatch.setattr(saiWebRoutes.subprocess, "run", lambda *a, **k: _cp(stdout="10.0.0.246"))

    app = FastAPI()
    settings = _FakeSettings()
    ingest = _FakeIngest()
    await saiWebRoutes.register_routes(app, settings, _FakeNetMgr(), _FakeGcMgr(), ingest)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/onboard-device/v2/start",
            data={"hostname": "aqi-manual-join-ok", "local_ssid": "ExampleWiFi", "local_password": "pw"},
        )
        assert res.status_code == 200
        assert res.json().get("ok") is True


@pytest.mark.asyncio
async def test_v2_start_on_macos_requires_explicit_home_wifi(tmp_path, monkeypatch):
    monkeypatch.setattr(saiWebRoutes, "FastStats", _DummyFastStats)

    class _TmpStore(OnboardingSessionStore):
        def __init__(self, base_dir: str = "system_settings"):
            super().__init__(base_dir=str(tmp_path))

    monkeypatch.setattr("sensorius.saiWebOnboarding.OnboardingSessionStore", _TmpStore)
    monkeypatch.setattr(saiWebRoutes.platform, "system", lambda: "Darwin")
    monkeypatch.setattr("sensorius.saiAddDevice.mac_wifi_is_on_nodus_subnet", lambda: True)
    monkeypatch.setattr(
        "sensorius.saiAddDevice.resolve_pi_wifi_credentials",
        lambda: (_ for _ in ()).throw(AssertionError("macOS must not read Wi-Fi credentials")),
    )
    monkeypatch.setattr(
        "sensorius.saiAddDevice.get_itaot_meta",
        lambda *a, **k: {"ok": True, "status_code": 200, "body": {"device_id": "aqi-manual"}, "error": ""},
    )

    app = FastAPI()
    settings = _FakeSettings()
    ingest = _FakeIngest()
    await saiWebRoutes.register_routes(app, settings, _FakeNetMgr(), _FakeGcMgr(), ingest)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post("/onboard-device/v2/start")
        assert res.status_code == 400
        assert res.json().get("error") == "missing_local_ssid"


@pytest.mark.asyncio
async def test_v2_restart_creates_new_session(tmp_path, monkeypatch):
    monkeypatch.setattr(saiWebRoutes, "FastStats", _DummyFastStats)

    class _TmpStore(OnboardingSessionStore):
        def __init__(self, base_dir: str = "system_settings"):
            super().__init__(base_dir=str(tmp_path))

    monkeypatch.setattr("sensorius.saiWebOnboarding.OnboardingSessionStore", _TmpStore)
    monkeypatch.setattr("sensorius.saiAddDevice.connect_to_sensor_ap", lambda *a, **k: True)
    monkeypatch.setattr("sensorius.saiAddDevice.get_itaot_meta", lambda *a, **k: {"ok": True, "status_code": 200, "body": {"device_id": "apvpd-test123"}, "error": ""})
    monkeypatch.setattr("sensorius.saiAddDevice.resolve_pi_wifi_credentials", lambda: ("MyWiFi", "my-password"))
    monkeypatch.setattr("sensorius.saiAddDevice.post_itaot_init", lambda *a, **k: {"ok": True, "status_code": 200, "body": {"accepted": True, "rebooting": True}, "error": ""})
    monkeypatch.setattr("sensorius.saiAddDevice.reconnect_to_network", lambda ssid, password="", **_kwargs: (True, ssid))
    monkeypatch.setattr(saiWebRoutes.subprocess, "run", lambda *a, **k: _cp(stdout="10.0.0.246"))

    app = FastAPI()
    settings = _FakeSettings()
    ingest = _FakeIngest()
    await saiWebRoutes.register_routes(app, settings, _FakeNetMgr(), _FakeGcMgr(), ingest)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        start = await client.post("/onboard-device/v2/start", data={"device_id": "apvpd-test123"})
        assert start.status_code == 200
        sid = start.json().get("session_id")
        assert sid

        restart = await client.post(f"/onboard-device/v2/restart/{sid}")
        assert restart.status_code == 200
        rb = restart.json()
        assert rb.get("ok") is True
        assert rb.get("session_id")
        assert rb.get("session_id") != sid
        assert rb.get("state") == "AP_DISCOVERED"


@pytest.mark.asyncio
async def test_v2_start_init_failed_marks_failed(tmp_path, monkeypatch):
    monkeypatch.setattr(saiWebRoutes, "FastStats", _DummyFastStats)

    class _TmpStore(OnboardingSessionStore):
        def __init__(self, base_dir: str = "system_settings"):
            super().__init__(base_dir=str(tmp_path))

    monkeypatch.setattr("sensorius.saiWebOnboarding.OnboardingSessionStore", _TmpStore)
    monkeypatch.setattr("sensorius.saiAddDevice.connect_to_sensor_ap", lambda *a, **k: True)
    monkeypatch.setattr("sensorius.saiAddDevice.resolve_pi_wifi_credentials", lambda: ("MyWiFi", "my-password"))
    monkeypatch.setattr("sensorius.saiAddDevice.post_itaot_init", lambda *a, **k: {"ok": False, "status_code": 500, "body": None, "error": "boom"})

    app = FastAPI()
    settings = _FakeSettings()
    ingest = _FakeIngest()
    await saiWebRoutes.register_routes(app, settings, _FakeNetMgr(), _FakeGcMgr(), ingest)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post("/onboard-device/v2/start", data={"hostname": "aqi-test-fail"})
        assert res.status_code == 502
        body = res.json()
        assert body.get("error") == "INIT_FAILED"
        sid = body.get("session_id")
        assert sid

        sess = await client.get(f"/onboard-device/v2/session/{sid}")
        assert sess.status_code == 200
        assert sess.json().get("state") == "FAILED"


@pytest.mark.asyncio
async def test_v2_start_meta_fetch_failed_marks_failed(tmp_path, monkeypatch):
    monkeypatch.setattr(saiWebRoutes, "FastStats", _DummyFastStats)

    class _TmpStore(OnboardingSessionStore):
        def __init__(self, base_dir: str = "system_settings"):
            super().__init__(base_dir=str(tmp_path))

    monkeypatch.setattr("sensorius.saiWebOnboarding.OnboardingSessionStore", _TmpStore)
    monkeypatch.setattr("sensorius.saiAddDevice.connect_to_sensor_ap", lambda *a, **k: True)
    monkeypatch.setattr("sensorius.saiAddDevice.resolve_pi_wifi_credentials", lambda: ("MyWiFi", "my-password"))
    monkeypatch.setattr("sensorius.saiAddDevice.get_itaot_meta", lambda *a, **k: {"ok": False, "status_code": 500, "body": None, "error": "boom"})

    app = FastAPI()
    settings = _FakeSettings()
    ingest = _FakeIngest()
    await saiWebRoutes.register_routes(app, settings, _FakeNetMgr(), _FakeGcMgr(), ingest)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post("/onboard-device/v2/start", data={"hostname": "aqi-test-fail"})
        assert res.status_code == 502
        body = res.json()
        assert body.get("error") == "meta_fetch_failed"
        sid = body.get("session_id")
        assert sid

        sess = await client.get(f"/onboard-device/v2/session/{sid}")
        assert sess.status_code == 200
        assert sess.json().get("state") == "FAILED"


@pytest.mark.asyncio
async def test_v2_start_init_failed_restores_previous_ssid(tmp_path, monkeypatch):
    monkeypatch.setattr(saiWebRoutes, "FastStats", _DummyFastStats)

    class _TmpStore(OnboardingSessionStore):
        def __init__(self, base_dir: str = "system_settings"):
            super().__init__(base_dir=str(tmp_path))

    monkeypatch.setattr("sensorius.saiWebOnboarding.OnboardingSessionStore", _TmpStore)
    monkeypatch.setattr("sensorius.saiAddDevice.connect_to_sensor_ap", lambda *a, **k: True)
    monkeypatch.setattr("sensorius.saiAddDevice.resolve_pi_wifi_credentials", lambda: ("ExampleWiFi", "my-password"))
    monkeypatch.setattr("sensorius.saiAddDevice.post_itaot_init", lambda *a, **k: {"ok": False, "status_code": 500, "body": None, "error": "boom"})

    reconnect_calls: list[tuple[str, str]] = []

    def _reconnect(ssid: str, password: str = "", **_kwargs):
        reconnect_calls.append((ssid, password))
        return True, ssid

    monkeypatch.setattr("sensorius.saiAddDevice.reconnect_to_network", _reconnect)

    app = FastAPI()
    settings = _FakeSettings()
    ingest = _FakeIngest()
    await saiWebRoutes.register_routes(app, settings, _FakeNetMgr(), _FakeGcMgr(), ingest)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post("/onboard-device/v2/start", data={"hostname": "aqi-test-fail"})
        assert res.status_code == 502

    assert reconnect_calls == [("ExampleWiFi", "my-password")]


@pytest.mark.asyncio
async def test_v2_start_on_macos_init_failure_does_not_mutate_wifi(tmp_path, monkeypatch):
    monkeypatch.setattr(saiWebRoutes, "FastStats", _DummyFastStats)

    class _TmpStore(OnboardingSessionStore):
        def __init__(self, base_dir: str = "system_settings"):
            super().__init__(base_dir=str(tmp_path))

    monkeypatch.setattr("sensorius.saiWebOnboarding.OnboardingSessionStore", _TmpStore)
    monkeypatch.setattr(saiWebRoutes.platform, "system", lambda: "Darwin")
    monkeypatch.setattr("sensorius.saiAddDevice.mac_wifi_is_on_nodus_subnet", lambda: True)
    monkeypatch.setattr("sensorius.saiAddDevice.PICOW_AP_SSID", "Nodus_Setup")
    monkeypatch.setattr("sensorius.saiAddDevice.post_itaot_init", lambda *a, **k: {"ok": False, "status_code": 500, "body": None, "error": "boom"})

    reconnect_calls: list[tuple[str, str]] = []

    def _reconnect(ssid: str, password: str = "", **_kwargs):
        reconnect_calls.append((ssid, password))
        return True, ssid

    monkeypatch.setattr("sensorius.saiAddDevice.reconnect_to_network", _reconnect)

    app = FastAPI()
    settings = _FakeSettings()
    ingest = _FakeIngest()
    await saiWebRoutes.register_routes(app, settings, _FakeNetMgr(), _FakeGcMgr(), ingest)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/onboard-device/v2/start",
            data={"hostname": "aqi-manual-join-fail", "local_ssid": "ExampleWiFi", "local_password": "pw"},
        )
        assert res.status_code == 502

    assert reconnect_calls == []


@pytest.mark.asyncio
async def test_v2_start_on_macos_init_timeout_waits_for_mqtt_hello(tmp_path, monkeypatch):
    monkeypatch.setattr(saiWebRoutes, "FastStats", _DummyFastStats)

    class _TmpStore(OnboardingSessionStore):
        def __init__(self, base_dir: str = "system_settings"):
            super().__init__(base_dir=str(tmp_path))

    monkeypatch.setattr("sensorius.saiWebOnboarding.OnboardingSessionStore", _TmpStore)
    monkeypatch.setattr(saiWebRoutes.platform, "system", lambda: "Darwin")
    monkeypatch.setattr("sensorius.saiAddDevice.mac_wifi_is_on_nodus_subnet", lambda: True)
    monkeypatch.setattr(
        "sensorius.saiAddDevice.get_itaot_meta",
        lambda *a, **k: {
            "ok": True,
            "status_code": 200,
            "body": {"device_id": "avpd-va41ka"},
            "error": "",
        },
    )
    monkeypatch.setattr(
        "sensorius.saiAddDevice.post_itaot_init",
        lambda *a, **k: {
            "ok": False,
            "indeterminate": True,
            "status_code": 0,
            "body": None,
            "error": "read timeout",
        },
    )
    monkeypatch.setattr(
        "sensorius.saiAddDevice.wait_for_macos_local_network",
        lambda *a, **k: (True, "10.0.0.220"),
    )

    app = FastAPI()
    settings = _FakeSettings()
    ingest = _FakeIngest()
    await saiWebRoutes.register_routes(app, settings, _FakeNetMgr(), _FakeGcMgr(), ingest)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/onboard-device/v2/start",
            data={"local_ssid": "PeaceHill", "local_password": "pw"},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["state"] == OnboardingStates.WAITING_MQTT_HELLO
        assert body["init_response_indeterminate"] is True

        session = await client.get(f"/onboard-device/v2/session/{body['session_id']}")
        assert session.status_code == 200
        assert session.json()["state"] == OnboardingStates.WAITING_MQTT_HELLO
        assert session.json()["init_response_indeterminate"] is True

        stored = _TmpStore().get_session(body["session_id"])
        token = saiWebRoutes.saiSettings.deobfuscate_secret(
            stored["onboard_token_secret"]
        )
        ingest.handler(
            {
                "event_type": "onboarding_hello",
                "device_id": "avpd-va41ka",
                "payload": {"onboard_token": token},
            }
        )

        confirmed = await client.get(
            f"/onboard-device/v2/session/{body['session_id']}"
        )
        assert confirmed.json()["state"] == OnboardingStates.WAITING_CONFIG_ACK
        assert ingest.allowed == ["avpd-va41ka"]
        assert ingest.retained_refreshes == ["avpd-va41ka"]


@pytest.mark.asyncio
async def test_v2_start_success_restores_previous_ssid_before_waiting_for_hello(tmp_path, monkeypatch):
    monkeypatch.setattr(saiWebRoutes, "FastStats", _DummyFastStats)

    class _TmpStore(OnboardingSessionStore):
        def __init__(self, base_dir: str = "system_settings"):
            super().__init__(base_dir=str(tmp_path))

    monkeypatch.setattr("sensorius.saiWebOnboarding.OnboardingSessionStore", _TmpStore)
    monkeypatch.setattr("sensorius.saiAddDevice.connect_to_sensor_ap", lambda *a, **k: True)
    monkeypatch.setattr("sensorius.saiAddDevice.resolve_pi_wifi_credentials", lambda: ("ExampleWiFi", "pw"))
    monkeypatch.setattr("sensorius.saiAddDevice.get_itaot_meta", lambda *a, **k: {"ok": True, "status_code": 200, "body": {"device_id": "aqi-waiting"}, "error": ""})
    monkeypatch.setattr("sensorius.saiAddDevice.post_itaot_init", lambda *a, **k: {"ok": True, "status_code": 200, "body": {"accepted": True, "rebooting": True}, "error": ""})

    reconnect_calls: list[tuple[str, str]] = []

    def _reconnect(ssid: str, password: str = "", **_kwargs):
        reconnect_calls.append((ssid, password))
        return True, ssid

    monkeypatch.setattr("sensorius.saiAddDevice.reconnect_to_network", _reconnect)

    app = FastAPI()
    settings = _FakeSettings()
    ingest = _FakeIngest()
    await saiWebRoutes.register_routes(app, settings, _FakeNetMgr(), _FakeGcMgr(), ingest)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post("/onboard-device/v2/start", data={"hostname": "aqi-waiting"})
        assert res.status_code == 200
        body = res.json()
        assert body.get("state") == "WAITING_MQTT_HELLO"
        assert body.get("local_ssid") == "ExampleWiFi"

    assert reconnect_calls == [("ExampleWiFi", "pw")]


@pytest.mark.asyncio
async def test_v2_start_success_fails_when_local_wifi_restore_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(saiWebRoutes, "FastStats", _DummyFastStats)

    class _TmpStore(OnboardingSessionStore):
        def __init__(self, base_dir: str = "system_settings"):
            super().__init__(base_dir=str(tmp_path))

    monkeypatch.setattr("sensorius.saiWebOnboarding.OnboardingSessionStore", _TmpStore)
    monkeypatch.setattr("sensorius.saiAddDevice.connect_to_sensor_ap", lambda *a, **k: True)
    monkeypatch.setattr("sensorius.saiAddDevice.resolve_pi_wifi_credentials", lambda: ("ExampleWiFi", "pw"))
    monkeypatch.setattr("sensorius.saiAddDevice.get_itaot_meta", lambda *a, **k: {"ok": True, "status_code": 200, "body": {"device_id": "aqi-restore-fail"}, "error": ""})
    monkeypatch.setattr("sensorius.saiAddDevice.post_itaot_init", lambda *a, **k: {"ok": True, "status_code": 200, "body": {"accepted": True, "rebooting": True}, "error": ""})
    monkeypatch.setattr("sensorius.saiAddDevice.reconnect_to_network", lambda ssid, password="", **_kwargs: (False, ssid))

    app = FastAPI()
    settings = _FakeSettings()
    ingest = _FakeIngest()
    await saiWebRoutes.register_routes(app, settings, _FakeNetMgr(), _FakeGcMgr(), ingest)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post("/onboard-device/v2/start", data={"hostname": "aqi-restore-fail"})
        assert res.status_code == 502
        body = res.json()
        assert body.get("error") == "local_wifi_restore_failed"


@pytest.mark.asyncio
async def test_v2_start_ap_connect_failed_marks_failed_session(tmp_path, monkeypatch):
    monkeypatch.setattr(saiWebRoutes, "FastStats", _DummyFastStats)

    class _TmpStore(OnboardingSessionStore):
        def __init__(self, base_dir: str = "system_settings"):
            super().__init__(base_dir=str(tmp_path))

    monkeypatch.setattr("sensorius.saiWebOnboarding.OnboardingSessionStore", _TmpStore)
    monkeypatch.setattr("sensorius.saiAddDevice.connect_to_sensor_ap", lambda *a, **k: False)
    monkeypatch.setattr("sensorius.saiAddDevice.resolve_pi_wifi_credentials", lambda: ("MyWiFi", "my-password"))
    reconnect_calls: list[tuple[str, str]] = []

    def _reconnect(ssid: str, password: str = "", **_kwargs):
        reconnect_calls.append((ssid, password))
        return True, ssid

    monkeypatch.setattr("sensorius.saiAddDevice.reconnect_to_network", _reconnect)

    app = FastAPI()
    settings = _FakeSettings()
    ingest = _FakeIngest()
    await saiWebRoutes.register_routes(app, settings, _FakeNetMgr(), _FakeGcMgr(), ingest)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post("/onboard-device/v2/start", data={"hostname": "aqi-ap-fail"})
        assert res.status_code == 502
        body = res.json()
        assert body.get("error") == "ap_connect_failed"
        sid = body.get("session_id")
        assert sid

        sess = await client.get(f"/onboard-device/v2/session/{sid}")
        assert sess.status_code == 200
        assert sess.json().get("state") == "FAILED"

    assert reconnect_calls == [("MyWiFi", "my-password")]


@pytest.mark.parametrize(
    ("can_control_network", "credentials", "status_code", "reason"),
    [
        (False, ("MyWiFi", "my-password"), 403, "network_control_not_authorized"),
        (True, ("", ""), 400, "missing_local_ssid"),
        (True, ("MyWiFi", ""), 400, "missing_local_password"),
    ],
)
@pytest.mark.asyncio
async def test_v2_start_keeps_linux_wifi_connected_when_preflight_fails(
    tmp_path, monkeypatch, can_control_network, credentials, status_code, reason,
):
    monkeypatch.setattr(saiWebRoutes, "FastStats", _DummyFastStats)

    class _TmpStore(OnboardingSessionStore):
        def __init__(self, base_dir: str = "system_settings"):
            super().__init__(base_dir=str(tmp_path))

    monkeypatch.setattr("sensorius.saiWebOnboarding.OnboardingSessionStore", _TmpStore)
    monkeypatch.setattr(saiAddDevice.platform, "system", lambda: "Linux")
    monkeypatch.setattr("sensorius.saiAddDevice.connect_to_sensor_ap", lambda *a, **k: (_ for _ in ()).throw(AssertionError("should not connect")))
    monkeypatch.setattr(saiAddDevice, "resolve_pi_wifi_credentials", lambda: credentials)
    monkeypatch.setattr(saiAddDevice, "linux_network_control_permission_status", lambda: (can_control_network, "network_control=auth"))

    app = FastAPI()
    settings = _FakeSettings()
    ingest = _FakeIngest()
    await saiWebRoutes.register_routes(app, settings, _FakeNetMgr(), _FakeGcMgr(), ingest)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post("/onboard-device/v2/start", data={"hostname": "aqi-ap-permission"})
        assert res.status_code == status_code
        body = res.json()
        assert body.get("error") == reason
        assert "NetworkManager" in body.get("detail", "")

        sess = await client.get(f"/onboard-device/v2/session/{body.get('session_id')}")
        assert sess.status_code == 200
        assert sess.json().get("failure_reason") == reason


@pytest.mark.asyncio
async def test_v2_hello_matches_token_valid_session_when_multiple_active(tmp_path, monkeypatch):
    monkeypatch.setattr(saiWebRoutes, "FastStats", _DummyFastStats)

    class _TmpStore(OnboardingSessionStore):
        def __init__(self, base_dir: str = "system_settings"):
            super().__init__(base_dir=str(tmp_path))

    monkeypatch.setattr("sensorius.saiWebOnboarding.OnboardingSessionStore", _TmpStore)

    def _issue_deterministic(self, *, session_id: str, expected_device_id: str = "", ttl_sec=None):
        ttl = max(60, int(ttl_sec if ttl_sec is not None else self.default_ttl_sec))
        token = f"tok-{session_id[:10]}"
        token_hash = self.hash_token(token)
        exp = time.time() + ttl
        session = self.store.create_session(
            session_id=session_id,
            onboard_token_hash=token_hash,
            onboard_token_secret=saiWebRoutes.saiSettings.obfuscate_secret(token),
            token_expires_at=exp,
            expected_device_id=expected_device_id,
        )
        return {
            "token": token,
            "token_hash": token_hash,
            "expires_at": exp,
            "session": session,
        }

    monkeypatch.setattr(OnboardingTokenManager, "issue_token", _issue_deterministic)
    monkeypatch.setattr("sensorius.saiAddDevice.connect_to_sensor_ap", lambda *a, **k: True)
    monkeypatch.setattr("sensorius.saiAddDevice.resolve_pi_wifi_credentials", lambda: ("MyWiFi", "my-password"))
    monkeypatch.setattr("sensorius.saiAddDevice.post_itaot_init", lambda *a, **k: {"ok": True, "status_code": 200, "body": {"accepted": True, "rebooting": True}, "error": ""})
    monkeypatch.setattr("sensorius.saiAddDevice.reconnect_to_network", lambda ssid, password="", **_kwargs: (True, ssid))

    app = FastAPI()
    settings = _FakeSettings()
    ingest = _FakeIngest()
    await saiWebRoutes.register_routes(app, settings, _FakeNetMgr(), _FakeGcMgr(), ingest)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        s1 = await client.post("/onboard-device/v2/start", data={"device_id": "apvpd-test123"})
        s2 = await client.post("/onboard-device/v2/start", data={"device_id": "apvpd-test123"})
        assert s1.status_code == 200
        assert s2.status_code == 200
        sid1 = str(s1.json().get("session_id") or "")
        sid2 = str(s2.json().get("session_id") or "")
        assert sid1 and sid2 and sid1 != sid2

        token_for_sid2 = f"tok-{sid2[:10]}"
        assert callable(ingest.handler)
        ingest.handler(
            {
                "event_type": "onboarding_hello",
                "device_id": "apvpd-test123",
                "payload": {"onboard_token": token_for_sid2},
            }
        )

        sess1 = await client.get(f"/onboard-device/v2/session/{sid1}")
        sess2 = await client.get(f"/onboard-device/v2/session/{sid2}")
        assert sess1.status_code == 200
        assert sess2.status_code == 200
        assert sess1.json().get("state") != "FAILED"
        assert sess2.json().get("state") == "WAITING_CONFIG_ACK"


@pytest.mark.asyncio
async def test_v2_config_set_includes_onboard_token_and_settings_payload(tmp_path, monkeypatch):
    monkeypatch.setattr(saiWebRoutes, "FastStats", _DummyFastStats)

    class _TmpStore(OnboardingSessionStore):
        def __init__(self, base_dir: str = "system_settings"):
            super().__init__(base_dir=str(tmp_path))

    monkeypatch.setattr("sensorius.saiWebOnboarding.OnboardingSessionStore", _TmpStore)

    def _issue_deterministic(self, *, session_id: str, expected_device_id: str = "", ttl_sec=None):
        ttl = max(60, int(ttl_sec if ttl_sec is not None else self.default_ttl_sec))
        token = f"tok-{session_id[:10]}"
        token_hash = self.hash_token(token)
        exp = time.time() + ttl
        session = self.store.create_session(
            session_id=session_id,
            onboard_token_hash=token_hash,
            onboard_token_secret=saiWebRoutes.saiSettings.obfuscate_secret(token),
            token_expires_at=exp,
            expected_device_id=expected_device_id,
        )
        return {
            "token": token,
            "token_hash": token_hash,
            "expires_at": exp,
            "session": session,
        }

    monkeypatch.setattr(OnboardingTokenManager, "issue_token", _issue_deterministic)
    monkeypatch.setattr("sensorius.saiAddDevice.connect_to_sensor_ap", lambda *a, **k: True)
    monkeypatch.setattr("sensorius.saiAddDevice.resolve_pi_wifi_credentials", lambda: ("MyWiFi", "my-password"))
    monkeypatch.setattr("sensorius.saiAddDevice.post_itaot_init", lambda *a, **k: {"ok": True, "status_code": 200, "body": {"accepted": True, "rebooting": True}, "error": ""})
    monkeypatch.setattr("sensorius.saiAddDevice.reconnect_to_network", lambda ssid, password="", **_kwargs: (True, ssid))

    app = FastAPI()
    settings = _FakeSettings()
    ingest = _FakeIngest()
    await saiWebRoutes.register_routes(app, settings, _FakeNetMgr(), _FakeGcMgr(), ingest)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        start = await client.post("/onboard-device/v2/start", data={"device_id": "apvpd-test123"})
        assert start.status_code == 200
        sid = str(start.json().get("session_id") or "")
        assert sid
        token = f"tok-{sid[:10]}"

        ingest.handler(
            {
                "event_type": "onboarding_hello",
                "device_id": "apvpd-test123",
                "payload": {"onboard_token": token},
            }
        )

        assert ingest.published
        topic, envelope = ingest.published[-1]
        assert topic == "nodus/apvpd-test123/config/set"
        assert envelope.get("onboard_token") == token
        payload = envelope.get("payload")
        assert isinstance(payload, dict)
        assert "settings" in payload
        assert isinstance(payload.get("settings"), dict)
        assert payload["settings"].get("Time") == {
            "TZ": "America/Denver",
            "TZ_OFFSET": -21600,
            "TZ_NAME": "MDT",
            "NTP_SERVER": "us.pool.ntp.org",
            "NTP_SERVER_IP": "132.163.96.6",
        }


@pytest.mark.asyncio
async def test_v2_ack_rejected_marks_failed(tmp_path, monkeypatch):
    monkeypatch.setattr(saiWebRoutes, "FastStats", _DummyFastStats)

    class _TmpStore(OnboardingSessionStore):
        def __init__(self, base_dir: str = "system_settings"):
            super().__init__(base_dir=str(tmp_path))

    monkeypatch.setattr("sensorius.saiWebOnboarding.OnboardingSessionStore", _TmpStore)

    def _issue_deterministic(self, *, session_id: str, expected_device_id: str = "", ttl_sec=None):
        ttl = max(60, int(ttl_sec if ttl_sec is not None else self.default_ttl_sec))
        token = f"tok-{session_id[:10]}"
        token_hash = self.hash_token(token)
        exp = time.time() + ttl
        session = self.store.create_session(
            session_id=session_id,
            onboard_token_hash=token_hash,
            onboard_token_secret=saiWebRoutes.saiSettings.obfuscate_secret(token),
            token_expires_at=exp,
            expected_device_id=expected_device_id,
        )
        return {
            "token": token,
            "token_hash": token_hash,
            "expires_at": exp,
            "session": session,
        }

    monkeypatch.setattr(OnboardingTokenManager, "issue_token", _issue_deterministic)
    monkeypatch.setattr("sensorius.saiAddDevice.connect_to_sensor_ap", lambda *a, **k: True)
    monkeypatch.setattr("sensorius.saiAddDevice.resolve_pi_wifi_credentials", lambda: ("MyWiFi", "my-password"))
    monkeypatch.setattr("sensorius.saiAddDevice.post_itaot_init", lambda *a, **k: {"ok": True, "status_code": 200, "body": {"accepted": True, "rebooting": True}, "error": ""})
    monkeypatch.setattr("sensorius.saiAddDevice.reconnect_to_network", lambda ssid, password="", **_kwargs: (True, ssid))

    app = FastAPI()
    settings = _FakeSettings()
    ingest = _FakeIngest()
    await saiWebRoutes.register_routes(app, settings, _FakeNetMgr(), _FakeGcMgr(), ingest)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        start = await client.post("/onboard-device/v2/start", data={"device_id": "apvpd-test123"})
        sid = str(start.json().get("session_id") or "")
        token = f"tok-{sid[:10]}"
        ingest.handler({"event_type": "onboarding_hello", "device_id": "apvpd-test123", "payload": {"onboard_token": token}})

        _topic, envelope = ingest.published[-1]
        msg_id = str(envelope.get("message_id") or "")
        assert msg_id
        ingest.handler(
            {
                "event_type": "onboarding_config_ack",
                "device_id": "apvpd-test123",
                "payload": {"message_id": msg_id, "accepted": False, "error": "config_rejected"},
            }
        )

        sess = await client.get(f"/onboard-device/v2/session/{sid}")
        assert sess.status_code == 200
        body = sess.json()
        assert body.get("state") == "FAILED"
        assert body.get("failure_reason") == "config_rejected"


@pytest.mark.asyncio
async def test_v2_ack_correlates_by_message_id_with_same_device(tmp_path, monkeypatch):
    monkeypatch.setattr(saiWebRoutes, "FastStats", _DummyFastStats)

    class _TmpStore(OnboardingSessionStore):
        def __init__(self, base_dir: str = "system_settings"):
            super().__init__(base_dir=str(tmp_path))

    monkeypatch.setattr("sensorius.saiWebOnboarding.OnboardingSessionStore", _TmpStore)

    def _issue_deterministic(self, *, session_id: str, expected_device_id: str = "", ttl_sec=None):
        ttl = max(60, int(ttl_sec if ttl_sec is not None else self.default_ttl_sec))
        token = f"tok-{session_id[:10]}"
        token_hash = self.hash_token(token)
        exp = time.time() + ttl
        session = self.store.create_session(
            session_id=session_id,
            onboard_token_hash=token_hash,
            onboard_token_secret=saiWebRoutes.saiSettings.obfuscate_secret(token),
            token_expires_at=exp,
            expected_device_id=expected_device_id,
        )
        return {
            "token": token,
            "token_hash": token_hash,
            "expires_at": exp,
            "session": session,
        }

    monkeypatch.setattr(OnboardingTokenManager, "issue_token", _issue_deterministic)
    monkeypatch.setattr("sensorius.saiAddDevice.connect_to_sensor_ap", lambda *a, **k: True)
    monkeypatch.setattr("sensorius.saiAddDevice.resolve_pi_wifi_credentials", lambda: ("MyWiFi", "my-password"))
    monkeypatch.setattr("sensorius.saiAddDevice.post_itaot_init", lambda *a, **k: {"ok": True, "status_code": 200, "body": {"accepted": True, "rebooting": True}, "error": ""})
    monkeypatch.setattr("sensorius.saiAddDevice.reconnect_to_network", lambda ssid, password="", **_kwargs: (True, ssid))

    app = FastAPI()
    settings = _FakeSettings()
    ingest = _FakeIngest()
    await saiWebRoutes.register_routes(app, settings, _FakeNetMgr(), _FakeGcMgr(), ingest)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        s1 = await client.post("/onboard-device/v2/start", data={"device_id": "apvpd-test123"})
        s2 = await client.post("/onboard-device/v2/start", data={"device_id": "apvpd-test123"})
        sid1 = str(s1.json().get("session_id") or "")
        sid2 = str(s2.json().get("session_id") or "")
        tok1 = f"tok-{sid1[:10]}"
        tok2 = f"tok-{sid2[:10]}"

        ingest.handler({"event_type": "onboarding_hello", "device_id": "apvpd-test123", "payload": {"onboard_token": tok1}})
        _topic1, env1 = ingest.published[-1]
        msg1 = str(env1.get("message_id") or "")
        ingest.handler({"event_type": "onboarding_hello", "device_id": "apvpd-test123", "payload": {"onboard_token": tok2}})
        _topic2, env2 = ingest.published[-1]
        msg2 = str(env2.get("message_id") or "")
        assert msg1 and msg2 and msg1 != msg2

        ingest.handler(
            {
                "event_type": "onboarding_config_ack",
                "device_id": "apvpd-test123",
                "payload": {"message_id": msg2, "accepted": True},
            }
        )

        sess1 = await client.get(f"/onboard-device/v2/session/{sid1}")
        sess2 = await client.get(f"/onboard-device/v2/session/{sid2}")
        assert sess1.status_code == 200
        assert sess2.status_code == 200
        assert sess1.json().get("state") == "WAITING_CONFIG_ACK"
        assert sess2.json().get("state") == "WAITING_CONFIG_RESULT"


@pytest.mark.asyncio
async def test_v2_start_disabled_by_feature_flag(tmp_path, monkeypatch):
    monkeypatch.setattr(saiWebRoutes, "FastStats", _DummyFastStats)

    class _TmpStore(OnboardingSessionStore):
        def __init__(self, base_dir: str = "system_settings"):
            super().__init__(base_dir=str(tmp_path))

    class _FlagOffSettings(_FakeSettings):
        def __init__(self):
            super().__init__()
            self._vals[("Onboarding", "ONBOARDING_V2_MQTT")] = False

    monkeypatch.setattr("sensorius.saiWebOnboarding.OnboardingSessionStore", _TmpStore)
    app = FastAPI()
    settings = _FlagOffSettings()
    ingest = _FakeIngest()
    await saiWebRoutes.register_routes(app, settings, _FakeNetMgr(), _FakeGcMgr(), ingest)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post("/onboard-device/v2/start", data={"device_id": "apvpd-test123"})
        assert res.status_code == 409
        assert res.json().get("error") == "onboarding_v2_disabled"
