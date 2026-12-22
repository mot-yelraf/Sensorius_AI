"""Verify Ecowitt identity migration with real settings and SQLite history.

The tests use recorded LAN API shapes and isolated runtime storage.
"""

from datetime import datetime, timezone
import json

import pytest

from sensorius.saiAutomationManager import AutomationManager
from sensorius.saiDataLogger import saiDataLogger
from sensorius.saiEcowitt import EcowittError, EcowittGatewayIngest, ensure_ecowitt_sensor_settings
from sensorius.saiEcowittIdentity import EcowittIdentityConflict, migrate_ecowitt_device_ids
from sensorius.saiHomeAssistantMqtt import (
    HomeAssistantTopicMap, build_sensor_metric_discovery_payload, build_switch_channel_discovery_payload,
)
from sensorius.saiSensorSettingsManager import SensorSettingsManager
from sensorius.saiSwitchSettingsManager import SwitchSettingsManager
from testApparatus.test_ecowitt_ingest import _Settings


GATEWAY = "ecowitt-aabbccddeeff"
LEGACY_SOIL = "soil-ecowitt-aabbccddeeff-00f1"
LEGACY_PLUG = "ecowitt-aabbccddeeff-ac1100-000008d1"
OLD_CHANNEL = f"{LEGACY_PLUG}-1"
WEATHER = "ecowitt-12924"
SOIL = "ecowitt-00f1"
PLUG = "ecowitt-2257"
INVENTORY = [{"type": "0", "id": "12924", "registered": True}]


@pytest.fixture
def old_installation(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    settings = _Settings()
    settings.set_many_in_memory([
        ("Ecowitt", "ENABLED", True), ("Ecowitt", "SENSOR_ID", GATEWAY),
        ("Ecowitt", "GATEWAY_URL", "http://gateway.test"),
        ("Ecowitt", "SOIL_SENSOR_IDS", ["00F1"]),
        ("Ecowitt", "SMART_PLUGS_JSON", json.dumps([{"id": 2257}])),
        ("WeatherForecast", "CURRENT_SENSOR_ID", GATEWAY),
        ("GraphModal", "SAVED_SETUPS_JSON", json.dumps({"Garden": {"sensor1_select": LEGACY_SOIL,
                                                                 "switch_select": LEGACY_PLUG}})),
    ])
    sensors = SensorSettingsManager()
    ensure_ecowitt_sensor_settings(GATEWAY, inventory=INVENTORY, manager=sensors)
    sensors.update_setting(GATEWAY, "Sensor.LOCATION", "Weather mast")
    sensors.save(LEGACY_SOIL, {"Sensor": {"TYPE": "station", "DEVICE": "ecowitt_soil", "SENSOR_ID": LEGACY_SOIL,
                                           "MODEL": "WH52", "LOCATION": "North bed"},
                               "Display": {"METRIC_1": "Soil EC"}})
    switches = SwitchSettingsManager()
    switches.save(LEGACY_PLUG, {"Switch": {"TYPE": "ecowitt", "DEVICE": "AC1100", "SWITCH_DEVICE_ID": LEGACY_PLUG,
                                           "ECOWITT_GATEWAY_ID": GATEWAY, "ECOWITT_DEVICE_ID": 2257,
                                           "SWITCH_1_LABEL": "Pump", "SWITCH_1_CHANNEL_ID": OLD_CHANNEL}})
    script = {"conditions": [{"sensor": LEGACY_SOIL, "metric": "Soil Moisture"}],
              "actions": [{"switch_key": f"{LEGACY_PLUG}::{OLD_CHANNEL}", "set": True}]}
    AutomationManager().save("ecowitt", {"Advanced": {"watering": {"enabled": True, "script_json": json.dumps(script)}}})
    with saiDataLogger(str(tmp_path / "readings.db")) as logger:
        stamp = datetime.now(timezone.utc)
        source_id = f"ecowitt:{GATEWAY}:http://gateway.test:traditional"
        assert logger.log_readings(stamp, GATEWAY, {"Temperature": 17}, rain_checkpoint=(source_id, 1.25, stamp))
        assert logger.log_readings(stamp, LEGACY_SOIL, {"Soil Moisture": 42})
        logger.log_sensor_event(GATEWAY, "liveness", state="online", timestamp=stamp)
        old_key = f"{LEGACY_PLUG}::{OLD_CHANNEL}"
        logger.upsert_switch_identity(switch_key=old_key, switch_id=LEGACY_PLUG, label="Pump", location="North bed")
        logger.log_switch_event(old_key, True, sensor_id=f"Switch_{LEGACY_PLUG}")
        yield settings, sensors, switches, logger


def test_migration_retries_and_preserves_history_settings_and_automations(old_installation, monkeypatch):
    settings, sensors, switches, logger = old_installation
    migrate_history = logger.migrate_ecowitt_devices

    def interrupted(*args):
        raise OSError("simulated interrupted migration")

    monkeypatch.setattr(logger, "migrate_ecowitt_devices", interrupted)
    with pytest.raises(OSError, match="interrupted"):
        migrate_ecowitt_device_ids(settings, logger)
    assert GATEWAY in sensors.list_ids() and WEATHER in sensors.list_ids()
    assert logger.get_latest_values(GATEWAY)["Temperature"] == 17

    monkeypatch.setattr(logger, "migrate_ecowitt_devices", migrate_history)
    migrate_ecowitt_device_ids(settings, logger)
    migrate_ecowitt_device_ids(settings, logger)
    assert sensors.list_ids() == [SOIL, WEATHER]
    assert switches.list_switches() == [PLUG]
    assert sensors.get_setting(WEATHER, "Sensor.LOCATION") == "Weather mast"
    assert sensors.get_setting(SOIL, "Sensor.LOCATION") == "North bed"
    assert sensors.get_display_metrics(SOIL) == ["Soil EC"]
    assert switches.get_setting(PLUG, "Switch.SWITCH_1_CHANNEL_ID") == OLD_CHANNEL
    assert settings.get_setting("Ecowitt", "SENSOR_ID") == WEATHER
    assert settings.get_setting("Ecowitt", "GATEWAY_ID") == GATEWAY
    assert settings.get_setting("WeatherForecast", "CURRENT_SENSOR_ID") == WEATHER
    assert json.loads(settings.get_setting("GraphModal", "SAVED_SETUPS_JSON"))["Garden"] == {
        "sensor1_select": SOIL, "switch_select": PLUG,
    }
    assert logger.get_latest_values(WEATHER)["Temperature"] == 17
    assert logger.get_latest_values(SOIL)["Soil Moisture"] == 42
    assert logger.get_rain_counter_checkpoint(WEATHER)[:2] == (f"ecowitt:{WEATHER}:http://gateway.test:traditional", 1.25)
    assert set(logger.get_available_sensors()) == {WEATHER, SOIL}
    new_key = f"{PLUG}::{OLD_CHANNEL}"
    assert logger.get_latest_switch_state(new_key) == "On"
    assert len(logger.get_last_switch_events(new_key, sensor_id=f"Switch_{PLUG}", limit=10)) == 1
    assert {record["switch_id"] for record in logger.get_switch_identities()} == {PLUG}
    with logger._open_conn() as conn:
        assert conn.execute("SELECT sensor_id FROM sensor_events").fetchone()[0] == WEATHER
    script = json.loads(AutomationManager().load("ecowitt")["Advanced"]["watering"]["script_json"])
    assert script["conditions"][0]["sensor"] == SOIL
    assert script["actions"][0]["switch_key"] == new_key
    assert AutomationManager().get_advanced_state_for_switch_key(PLUG, new_key)["enabled_any"]

    topic_map = HomeAssistantTopicMap(node_id="hub")
    weather_discovery, weather = build_sensor_metric_discovery_payload(
        topic_map=topic_map, sensor_id=WEATHER, sensor_name=WEATHER, metric_name="Temperature",
        discovery_id=sensors.get_setting(WEATHER, "Sensor.ECOWITT_PREVIOUS_ID"),
    )
    assert weather_discovery == topic_map.sensor_discovery_topic(f"{GATEWAY}__temperature")
    assert weather["unique_id"] == f"sensorius__{GATEWAY}__temperature"
    assert weather["state_topic"] == topic_map.sensor_state_topic(WEATHER)
    plug_discovery, plug = build_switch_channel_discovery_payload(
        topic_map=topic_map, switch_id=PLUG, channel_id=OLD_CHANNEL, channel_label="Pump", device_name=PLUG,
        discovery_id=switches.get_setting(PLUG, "Switch.ECOWITT_PREVIOUS_ID"),
    )
    assert plug_discovery == topic_map.switch_discovery_topic(f"{LEGACY_PLUG}__{OLD_CHANNEL}")
    assert plug["unique_id"] == f"sensorius__{LEGACY_PLUG}__{OLD_CHANNEL}"
    assert plug["command_topic"] == topic_map.switch_command_topic(PLUG, OLD_CHANNEL)


def test_save_migrates_weather_history_when_first_discovery_finds_the_array(old_installation):
    settings, sensors, _, logger = old_installation
    sensors.update_setting(GATEWAY, "Sensor.INVENTORY_JSON", "[]")
    migrate_ecowitt_device_ids(settings, logger)
    assert settings.get_setting("Ecowitt", "SENSOR_ID") == GATEWAY
    service = EcowittGatewayIngest(settings=settings, data_logger=logger)
    service.save_configuration({"gateway_id": GATEWAY, "sensor_id": WEATHER, "inventory": INVENTORY}, 300)
    assert service.sensor_id == WEATHER
    assert service.gateway_id == GATEWAY
    assert logger.get_latest_values(WEATHER)["Temperature"] == 17
    assert sensors.get_setting(WEATHER, "Sensor.LOCATION") == "Weather mast"


def test_migration_keeps_both_devices_untouched_if_reported_ids_collide(old_installation):
    settings, sensors, switches, logger = old_installation
    sensors.update_setting(GATEWAY, "Sensor.INVENTORY_JSON", json.dumps([{"type": "0", "id": "2257"}]))
    with pytest.raises(EcowittIdentityConflict, match=PLUG):
        migrate_ecowitt_device_ids(settings, logger)
    assert logger.get_latest_values(GATEWAY)["Temperature"] == 17
    assert switches.list_switches() == [LEGACY_PLUG]


def test_migration_refuses_to_join_unowned_history(old_installation):
    settings, _, _, logger = old_installation
    stamp = datetime.now(timezone.utc)
    logger.log_readings(stamp, WEATHER, {"Temperature": 28})
    with pytest.raises(EcowittIdentityConflict, match=WEATHER):
        migrate_ecowitt_device_ids(settings, logger)
    assert logger.get_latest_values(GATEWAY)["Temperature"] == 17
    assert logger.get_latest_values(WEATHER)["Temperature"] == 28


def test_save_detects_duplicate_ids_before_materializing_any_device(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    logger = saiDataLogger(str(tmp_path / "readings.db"))
    service = EcowittGatewayIngest(settings=_Settings(), data_logger=logger)
    discovery = {"sensor_id": PLUG, "gateway_id": GATEWAY, "smart_plugs": [{"id": 2257}]}
    with pytest.raises(EcowittError, match="conflicting IDs"):
        service.save_configuration(discovery, 300)
    assert not SensorSettingsManager().list_ids()
    assert not SwitchSettingsManager().list_switches()
