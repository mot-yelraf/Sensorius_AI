"""Exercise UWN HTTP discovery, setup, and SQLite weather ingest."""

from contextlib import closing
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from urllib.parse import parse_qs

import httpx
import pytest
from fastapi import APIRouter, FastAPI

from sensorius.saiDataLogger import saiDataLogger
from sensorius.saiRuntimeServices import RuntimeServices
from sensorius.saiSensorSettingsManager import SensorSettingsManager
from sensorius.saiSettings import saiSettings
from sensorius.saiUWN import UniversalWeatherNodeIngest
from sensorius.saiWebWeatherDevices import register_weather_device_routes
from sensorius.sensor_modules.station_uwn import UWNError, UWNErrorCode, normalize_node_url


@pytest.mark.asyncio
async def test_uwn_routes_and_ingest_preserve_logical_sensor_ids_and_readings(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    settings = saiSettings(base_dir=str(tmp_path / "system_settings"), device_id="hub", apply_live=False)
    logger = saiDataLogger(str(tmp_path / "readings.db"))
    state = {"cycle": 30, "system": "metric"}
    sensor = {
        "internalId": "L12ABCD", "customId": "garden", "id": "C0FFEE01", "model": "WS90",
        "ageSec": 0, "temp": 20.0, "humidityPct": 60, "windSpeed": 3.6, "rainTotal": 25.4, "batteryOk": True,
    }
    changes = []

    def node(request):
        if request.url.path == "/api/info":
            imperial = state["system"] == "imperial"
            return httpx.Response(200, json={
                "apiVersion": 1, "device": {"name": "Garden"}, "firmware": {"version": "4.1.6"},
                "measurement": {"cycleSec": state["cycle"]},
                "units": {"temp": "F" if imperial else "C", "wind": "mph" if imperial else "km/h",
                          "rain": "in" if imperial else "mm", "system": state["system"]},
            })
        if request.url.path == "/api/data":
            return httpx.Response(200, json={"apiVersion": 1, "nextCycleInSec": 11, "rfSensors": [
                sensor, {"internalId": "A7", "protocol": "MQTT", "ageSec": 0, "temp": 10, "batteryOk": True},
                {"id": "12345678", "temp": 99},
            ]})
        assert request.url.path == "/api/settings" and request.method == "POST"
        if "authorization" not in request.headers:
            return httpx.Response(401, headers={
                "WWW-Authenticate": 'Digest realm="UWN", nonce="one", qop="auth", algorithm=MD5',
            })
        assert request.headers["authorization"].startswith('Digest username="admin"')
        form = parse_qs(request.content.decode())
        assert form == {"form": ["1"], "measuresec": ["60"], "unitsys": ["1"]}
        changes.append(form)
        state.update(cycle=60, system="imperial")
        return httpx.Response(303, headers={"Location": "/api/settings?saved=1"})

    service = UniversalWeatherNodeIngest(settings=settings, data_logger=logger, transport=httpx.MockTransport(node))
    services = RuntimeServices(data_logger=logger, uwn_service=service)
    app = FastAPI()
    router = APIRouter()
    invalidations = []
    register_weather_device_routes(
        router, services=services, settings_factory=lambda: settings,
        require_protected_access=lambda request, require_csrf: None,
        invalidate_dashboard_caches=lambda: invalidations.append(True),
    )
    app.include_router(router)
    payload = {"node_url": "http://uwn.test/", "enabled": True, "selected_ids": ["L12ABCD", "A7"]}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://hub.test") as client:
        result = await client.post("/uwn/discover", json=payload)
        assert result.status_code == 200
        assert [item["sensor_id"] for item in result.json()["sensors"]] == ["UWN-12ABCD", "UWN-A7"]
        saved = await client.post("/uwn/save", json=payload)
        assert saved.json()["selected_ids"] == ["L12ABCD", "A7"]
        assert saved.json()["poll_interval_sec"] == 60
        assert service.active_sensor_ids() == ["uwn-12abcd", "uwn-a7"]
        assert saved.json()["reporting_ids"] == []
        assert invalidations == [True]
        assert SensorSettingsManager().load("uwn-12abcd")["Sensor"]["STATION_SOURCE_ID"] == "L12ABCD"

        async with service._client() as node_client:
            assert await service._poll(node_client) == 60
        status = (await client.get("/uwn/status")).json()
        assert status["reporting_ids"] == ["uwn-12abcd", "uwn-a7"]
        assert status["battery_statuses"] == {"uwn-12abcd": "OK"}
        values = logger.get_latest_values("uwn-12abcd")
        assert values["Temperature"] == 20.0
        assert values["Wind Speed"] == pytest.approx(2.236936292)
        assert values["Rain Total"] == pytest.approx(1.0)
        assert "Rain" not in values

        async with service._client() as node_client:
            sensor["batteryOk"] = False
            await service._poll(node_client)
            assert service.status()["battery_statuses"] == {"uwn-12abcd": "LOW"}
            sensor["ageSec"] = 300
            await service._poll(node_client)
            assert service.status()["battery_statuses"] == {"uwn-12abcd": "UNKNOWN"}
            sensor["ageSec"] = 0
            sensor.pop("batteryOk")
            await service._poll(node_client)
            assert service.status()["battery_statuses"] == {"uwn-12abcd": "UNKNOWN"}

        sensor["id"] = "C0FFEE02"
        received = datetime.now(timezone.utc) + timedelta(seconds=10)
        next_sample = {**sensor, "rainTotal": 27.94, "stale": ["wind"]}
        assert await service._write_sensor("L12ABCD", next_sample, {"temp": "C", "rain": "mm", "wind": "km/h"}, received)
        assert await service._write_sensor("L12ABCD", next_sample, {"temp": "C", "rain": "mm", "wind": "km/h"}, received)
        assert logger.get_latest_values("uwn-12abcd")["Rain"] == pytest.approx(0.1)
        assert logger.get_latest_values("uwn-12abcd").get("Wind Speed") is None

        configured = await client.post("/uwn/configure", json={
            "node_url": "http://uwn.test", "cycle_sec": 60, "unit_system": "imperial", "password": "one-time-test",
        })
        assert configured.json() == {"ok": True, "cycle_sec": 60, "unit_system": "imperial"}
        assert len(changes) == 1
        invalid = await client.post("/uwn/save", json={**payload, "poll_interval_sec": 4})
        assert invalid.status_code == 400
        assert (await client.get("/uwn/status")).json()["poll_interval_sec"] == 60
        saved = await client.post("/uwn/save", json={**payload, "poll_interval_sec": 120})
        assert saved.json()["poll_interval_sec"] == 120
        async with service._client() as node_client:
            assert await service._poll(node_client) == 120
        assert "one-time-test" not in (tmp_path / "system_settings" / "hub" / "settings.toml").read_text()
        assert (await client.post("/uwn/save", json={"enabled": False})).json()["enabled"] is False
        assert service.active_sensor_ids() == []
        assert (await client.get("/uwn/status")).json()["poll_interval_sec"] == 120
        assert logger.get_latest_values("uwn-12abcd")["Temperature"] == 20

        async def failed_discovery(_):
            error = UWNError(UWNErrorCode.READ_FAILED)
            error.args = ("Internal diagnostic details",)
            raise error from RuntimeError("Internal transport failure")

        monkeypatch.setattr(service, "discover", failed_discovery)
        response = await client.post("/uwn/discover", json=payload)
        assert response.status_code == 400
        assert response.json() == {"ok": False, "error": "Could not read UWN data. Check the node URL and connection."}


@pytest.mark.parametrize("url", ["https://admin:secret@uwn.test", "http://uwn.test/api/data", "ftp://uwn.test", "http://uwn.test:0"])
def test_uwn_url_rejects_credentials_paths_and_unsupported_transports(url):
    with pytest.raises(UWNError):
        normalize_node_url(url)


@pytest.mark.asyncio
async def test_dashboard_payload_includes_only_reported_uwn_batteries(tmp_path, monkeypatch):
    from testApparatus.test_nodus_settings_schema_writes import _build_app

    radio_id = "uwn-e037c5"
    network_id = "uwn-000001"
    with closing(saiDataLogger(str(tmp_path / "readings.db"))) as logger:
        app, _, _, sensor_root, _ = await _build_app(tmp_path, monkeypatch, data_logger=logger)
        app.state.runtime_services.uwn_service = SimpleNamespace(status=lambda: {
            "reporting_ids": [radio_id, network_id],
            "battery_statuses": {radio_id: "LOW"},
        })
        manager = SensorSettingsManager(str(sensor_root))
        for sid in (radio_id, network_id):
            manager.save(sid, {
                "Sensor": {"TYPE": "station", "DEVICE": "uwn", "LOCATION": "Weather Station"},
                "Display": {"METRIC_1": "Temperature"},
            })
            assert logger.log_readings(datetime.now(timezone.utc).isoformat(), sid, {"Temperature": 21})
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/?json_only=true")
            assert response.status_code == 200
            payload = response.json()
            assert payload["battery_statuses"] == {radio_id: "LOW"}
            assert payload["statuses"][radio_id] == payload["statuses"][network_id] == "online"
