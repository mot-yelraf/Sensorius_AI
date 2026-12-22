"""Exercise Ecowitt soil discovery, separate acquisition, and retained identities.

Gateway responses follow the LAN API shape while settings and readings use
isolated TOML and SQLite files.
"""

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI

from sensorius.saiDataLogger import saiDataLogger
from sensorius.saiEcowitt import EcowittError, EcowittGatewayIngest
from sensorius.saiSensorSettingsManager import SensorSettingsManager
from sensorius.sensor_modules.station_ecowitt import ecowitt_device_id
from testApparatus.test_ecowitt_ingest import _Settings
from testApparatus.test_ecowitt_routes import _FastStats, _Settings as RouteSettings


@pytest.fixture
def gateway(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    service = EcowittGatewayIngest(settings=_Settings(), data_logger=saiDataLogger(str(tmp_path / "readings.db")))
    other_channels = [
        {"id": f"C{index}", "img": "wh51", "type": str(code), "idst": "1", "signal": "0", "name": "Bed"}
        for index, code in enumerate((15, 16, 17, 58), 2)
    ]
    inventory = [{"id": "A1", "type": "14", "img": "wh51", "name": "Moisture bed"}, *other_channels]
    live = {
        "common_list": [{"id": "0x02", "val": "68", "unit": "F"}],
        "ch_soil": [{"channel": "1", "humidity": "35%"}, {"channel": "9", "humidity": "18%"}],
        "ch_ec": [{"channel": "2", "humidity": "45%", "temp": "77.0", "unit": "F", "ec": "800 µS/cm"}],
    }

    async def reply(_client, _url, endpoint, **params):
        return {
            "get_version": {"version": "GW2000A_V3.3.2", "platform": "ecowitt"},
            "get_network_info": {"mac": "AA:BB:CC:DD:EE:FF"},
            "get_sensors_info": [{"id": "E8", "type": "0", "img": "wh69"}] if params.get("page") == 1 else inventory,
            "get_livedata_info": live,
            "get_rain_totals": {"rainFallPriority": "0"},
        }[endpoint]

    monkeypatch.setattr(service, "_get_json", reply)
    return service, inventory, live


@pytest.mark.asyncio
async def test_discovery_selection_and_independent_readings(gateway):
    service, inventory, live = gateway
    discovery = await service.discover("http://gateway.test")
    assert [(row["id"], row["model"], row["channel"], row["reporting"]) for row in discovery["soil_sensors"]] == [
        ("A1", "WH51", 1, True), ("C2", "WH52", 2, True), ("C3", "WH51", 3, False),
        ("C4", "WH51", 4, False), ("C5", "WH51", 9, True),
    ]
    assert discovery["soil_sensor_ids"] == ["A1", "C2", "C3", "C4", "C5"]
    assert next(row for row in discovery["inventory"] if row["id"] == "C2")["model"] == "WH52"
    service.save_configuration(discovery, 3600, 15, soil_sensor_ids=["A1", "C2", "C3"])
    assert service.soil_interval_sec == 1800
    assert service.poll_interval_sec == 3600
    assert service.smart_plug_interval_sec == 15
    assert service.status()["soil_sensor_ids"] == ["A1", "C2", "C3"]
    assert (await service.discover("http://gateway.test"))["soil_sensor_ids"] == ["A1", "C2", "C3"]
    gateway_id = discovery["sensor_id"]
    moisture_id, ec_id, offline_id = (ecowitt_device_id(rf_id) for rf_id in service.soil_sensor_ids)
    assert service.active_soil_sensor_ids() == [moisture_id, ec_id, offline_id]

    manager = SensorSettingsManager("sensor_settings")
    assert manager.get_display_metrics(moisture_id) == ["Soil Moisture"]
    assert manager.get_display_metrics(ec_id) == ["Soil Moisture", "Soil Temp_C", "Soil EC"]
    manager.update_setting(ec_id, "Sensor.LOCATION", "South bed")
    await service.poll_once()
    assert not service.data_logger.get_latest_values(ec_id)
    assert "Soil Moisture CH1" not in service.data_logger.get_latest_values(gateway_id)
    await service.poll_soil_once()
    assert service.data_logger.get_latest_values(moisture_id)["Soil Moisture"] == 35
    values = service.data_logger.get_latest_values(ec_id)
    assert {name: values[name] for name in ("Soil Moisture", "Soil Temp_C", "Soil EC")} == {
        "Soil Moisture": 45, "Soil Temp_C": 25, "Soil EC": 0.8,
    }
    assert not service.data_logger.get_latest_values(offline_id)
    assert not service.data_logger.get_latest_values(ecowitt_device_id("C5"))

    inventory[1]["type"] = "17"
    inventory[3]["type"] = "15"
    live["ch_ec"][0].update(channel="4", ec="950")
    live["ch_ec"].append({"channel": "3", "humidity": "0%", "temp": "-2.0", "unit": "C", "ec": "0 uS/cm"})
    await service.poll_soil_once()
    assert service.data_logger.get_latest_values(ec_id)["Soil EC"] == 0.95
    assert manager.get_setting(ec_id, "Sensor.LOCATION") == "South bed"
    assert manager.get_setting(offline_id, "Sensor.MODEL") == "WH52"
    assert manager.get_display_metrics(offline_id) == ["Soil Moisture", "Soil Temp_C", "Soil EC"]
    assert service.data_logger.get_latest_values(offline_id)["Soil EC"] == 0
    service.save_configuration(discovery, 3600, soil_sensor_ids=discovery["soil_sensor_ids"])
    await service.poll_soil_once()
    assert len(service.active_soil_sensor_ids()) == 5
    assert service.data_logger.get_latest_values(ecowitt_device_id("C5"))["Soil Moisture"] == 18
    service.disable()
    assert service.active_soil_sensor_ids() == []
    assert service.data_logger.get_latest_values(ec_id)["Soil EC"] == 0.95


@pytest.mark.asyncio
@pytest.mark.parametrize("selection", [["A1", "A1"], ["FFFF"], "A1"])
async def test_save_rejects_invalid_probe_selection_before_writing(gateway, selection):
    service, _, _ = gateway
    discovery = await service.discover("http://gateway.test")
    with pytest.raises(EcowittError, match="distinct soil sensors"):
        service.save_configuration(discovery, 300, soil_sensor_ids=selection)
    assert not service.enabled
    assert not SensorSettingsManager().list_ids()


@pytest.mark.asyncio
@pytest.mark.parametrize("interval", [59, 3601, "60.5", True])
async def test_save_rejects_invalid_soil_interval(gateway, interval):
    service, _, _ = gateway
    discovery = await service.discover("http://gateway.test")
    with pytest.raises(EcowittError, match="60 to 3600 seconds"):
        service.save_configuration(discovery, 300, soil_interval_sec=interval)


@pytest.mark.asyncio
async def test_soil_worker_tracks_its_interval_and_applies_edits(gateway, monkeypatch):
    service, _, _ = gateway
    discovery = await service.discover("http://gateway.test")
    service.save_configuration(discovery, 3600, soil_interval_sec=120)
    now = 0
    polled = []

    async def poll():
        polled.append(now)

    async def sleep(seconds):
        nonlocal now
        now += seconds
        if now == 60:
            service.settings.values[("Ecowitt", "SOIL_INTERVAL_SEC")] = 60
        if now == 130:
            service.disable()
        if now == 190:
            raise asyncio.CancelledError

    monkeypatch.setattr(service, "poll_soil_once", poll)
    monkeypatch.setattr("sensorius.saiEcowitt.time", SimpleNamespace(monotonic=lambda: now))
    monkeypatch.setattr("sensorius.saiEcowitt.asyncio.sleep", sleep)
    with pytest.raises(asyncio.CancelledError):
        await service.run_soil_sensors()
    assert polled == [0, 60, 120]


@pytest.mark.asyncio
async def test_gateway_with_only_soil_data_remains_available(gateway):
    service, _, live = gateway
    del live["common_list"]
    discovery = await service.discover("http://gateway.test")
    assert next(row for row in discovery["inventory"] if row["id"] == "E8")["reporting"] is False
    service.save_configuration(discovery, 300, soil_sensor_ids=["C2"])
    assert not await service.poll_once()
    assert service.status()["connected"]
    assert not service.data_logger.get_latest_values(service.sensor_id)
    await service.poll_soil_once()
    assert service.data_logger.get_latest_values(service.active_soil_sensor_ids()[0])["Soil EC"] == 0.8


@pytest.mark.asyncio
async def test_weather_selection_filters_by_registered_channel(gateway):
    service, inventory, live = gateway
    inventory.extend([{"id": "D1", "type": "6"}, {"id": "D2", "type": "7"}])
    live["ch_aisle"] = [
        {"channel": "1", "temp": "15", "unit": "C"},
        {"channel": "2", "temp": "18", "unit": "C"},
    ]
    discovery = await service.discover("http://gateway.test")
    assert discovery["weather_sensor_ids"] == ["E8", "D1", "D2"]
    service.save_configuration(discovery, 300, weather_sensor_ids=["D2"], soil_sensor_ids=[])
    assert service.status()["weather_sensor_ids"] == ["D2"]
    assert (await service.discover("http://gateway.test"))["weather_sensor_ids"] == ["D2"]
    assert await service.poll_once()
    values = service.data_logger.get_latest_values(service.sensor_id)
    assert values["WH31 CH2 Temperature"] == 18
    assert "WH31 CH1 Temperature" not in values
    assert "Temperature" not in values
    service.save_configuration(discovery, 300, weather_sensor_ids=[], soil_sensor_ids=[])
    assert not await service.poll_once()
    assert (await service.discover("http://gateway.test"))["weather_sensor_ids"] == []


@pytest.mark.asyncio
async def test_dashboard_exposes_selected_probes_between_poll_cycles(gateway, monkeypatch):
    from sensorius import saiWebRoutes as routes

    service, _, _ = gateway
    discovery = await service.discover("http://gateway.test")
    service.save_configuration(discovery, 300, soil_interval_sec=3600, soil_sensor_ids=["C2", "C3"])
    current_id, unseen_id = service.active_soil_sensor_ids()
    retired_id = ecowitt_device_id("A1")
    SensorSettingsManager().save(retired_id, {"Sensor": {"DEVICE": "ecowitt_soil"}})
    stamp = (datetime.now(timezone.utc) - timedelta(minutes=35)).isoformat()
    service.data_logger.log_readings(stamp, current_id, {"Soil Moisture": 45, "Soil Temp_C": 25, "Soil EC": 0.8})
    service.data_logger.log_readings(stamp, retired_id, {"Soil Moisture": 30})

    monkeypatch.setattr(routes, "FastStats", _FastStats)
    app = FastAPI()
    app.state.data_logger = service.data_logger
    app.state.ecowitt_service = service
    await routes.register_routes(app, RouteSettings(), object(), object(),
                                 SimpleNamespace(get_known_devices=lambda: [], expected_gauge_map={}))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://test") as client:
        response = await client.get("/", params={"json_only": "true"})
    assert response.status_code == 200, response.text
    payload = response.json()
    assert set(payload["available"]) == {current_id, unseen_id}
    assert payload["statuses"] == {current_id: "online", unseen_id: "offline"}
    assert payload["expected_gauge_map"][current_id][:3] == ["Soil Moisture", "Soil Temperature", "Soil EC"]
    assert payload["values"][current_id]["Soil EC"] == 0.8
