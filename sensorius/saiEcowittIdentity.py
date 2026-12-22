"""Migrate gateway-scoped Ecowitt identities to device-reported IDs.

Settings are copied before the transactional history rewrite. The destination
records its previous ID so a restarted migration can safely finish its work.
"""

from copy import deepcopy
import json
import re

from .saiAutomationManager import AutomationManager
from .saiSensorSettingsManager import SensorSettingsManager
from .saiSwitchSettingsManager import SwitchSettingsManager
from .sensor_modules.station_ecowitt import ecowitt_device_id, ecowitt_weather_id


class EcowittIdentityConflict(ValueError):
    """An Ecowitt ID is already owned by a different configured device."""


def _decode_json(raw, default):
    try:
        value = json.loads(raw)
    except (ValueError, TypeError):
        return default
    return value if isinstance(value, type(default)) else default


def _replace_references(value, mapping):
    if isinstance(value, str):
        parent, delimiter, suffix = value.partition("::")
        return mapping[parent.casefold()] + delimiter + suffix if parent.casefold() in mapping else value
    if isinstance(value, list):
        return [_replace_references(item, mapping) for item in value]
    if isinstance(value, dict):
        return {_replace_references(key, mapping): _replace_references(item, mapping) for key, item in value.items()}
    return value


def _rewrite_references(settings, mapping):
    automation = AutomationManager()
    original = automation.load("ecowitt")
    updated = deepcopy(original)
    for section in ("Advanced", "Scripts"):
        for rule in updated.get(section, {}).values():
            if isinstance(rule, dict) and isinstance(rule.get("script_json"), str):
                script = _decode_json(rule["script_json"], {})
                replacement = _replace_references(script, mapping)
                if replacement != script:
                    rule["script_json"] = json.dumps(replacement, separators=(",", ":"))
    if updated != original:
        automation.save("ecowitt", updated)

    updates = []
    for section, key, default in (
        ("WeatherForecast", "CURRENT_SENSOR_ID", ""),
        ("GraphModal", "SAVED_SETUPS_JSON", {}),
        ("Notifications", "RULES_JSON", []),
    ):
        raw = settings.get_setting(section, key, None, reload_if_changed=True)
        if raw is None:
            continue
        value = raw if isinstance(default, str) else _decode_json(raw, default)
        replacement = _replace_references(value, mapping)
        if replacement != value:
            updates.append((section, key, replacement if isinstance(default, str)
                            else json.dumps(replacement, separators=(",", ":"))))
    get_section = getattr(settings, "get_section", None)
    if callable(get_section):
        positions = get_section("MetricPosition", reload_if_changed=True)
        for old, new in mapping.items():
            if old in positions:
                updates.append(("MetricPosition", new, positions.pop(old)))
    return updates


def migrate_ecowitt_device_ids(settings, data_logger, *, discovery=None) -> None:
    """Migrate saved Ecowitt devices with known IDs, including older history."""
    sensor_manager = SensorSettingsManager("sensor_settings")
    switch_manager = SwitchSettingsManager("switch_settings")
    current_id = settings.get_setting("Ecowitt", "SENSOR_ID", "", reload_if_changed=True)
    gateway_id = settings.get_setting("Ecowitt", "GATEWAY_ID", "", reload_if_changed=True)
    legacy_gateway = re.compile(r"ecowitt-[0-9a-f]{12}", re.I)
    legacy_soil = re.compile(r"soil-(ecowitt-[0-9a-f]{12})-([0-9a-f]{1,8})", re.I)
    legacy_switch = re.compile(r"ecowitt-[0-9a-f]{12}-ac1100-[0-9a-f]{8}", re.I)
    plans = []
    for old in sensor_manager.list_ids():
        if discovery and old != discovery.get("gateway_id"):
            continue
        soil = legacy_soil.fullmatch(old)
        if not soil and not legacy_gateway.fullmatch(old):
            continue
        doc = sensor_manager.load(old)
        sensor = doc.get("Sensor", {})
        if soil and sensor.get("DEVICE") == "ecowitt_soil":
            plans.append(("Sensor", old, ecowitt_device_id(soil[2]), sensor_manager, doc, soil[1]))
        elif not soil and sensor.get("DEVICE") == "ecowitt":
            inventory = _decode_json(sensor.get("INVENTORY_JSON"), [])
            if discovery and discovery.get("gateway_id") == old:
                inventory = discovery.get("inventory", [])
            elif old == current_id and not ecowitt_weather_id(inventory):
                inventory = _decode_json(settings.get_setting("Ecowitt", "INVENTORY_JSON", "[]"), [])
            if new := ecowitt_weather_id(inventory):
                plans.append(("Sensor", old, new, sensor_manager, doc, old))
    if discovery is None:
        for old in switch_manager.list_switches():
            if not legacy_switch.fullmatch(old):
                continue
            doc = switch_manager.load(old) or {}
            switch = doc.get("Switch", {})
            if switch.get("TYPE") == "ecowitt" and (new := ecowitt_device_id(switch.get("ECOWITT_DEVICE_ID"))):
                plans.append(("Switch", old, new, switch_manager, doc, switch.get("ECOWITT_GATEWAY_ID", "")))
    if not plans:
        return

    claimed = set()
    sensor_ids = {sid.casefold(): sid for sid in sensor_manager.list_ids()}
    switch_ids = {sid.casefold(): sid for sid in switch_manager.list_switches()}
    sensor_history = {sid.casefold() for sid in data_logger.get_available_sensors()}
    switch_history = {row["switch_id"].casefold() for row in data_logger.get_switch_identities()}
    for kind, old, new, manager, _, _ in plans:
        other_ids = set(switch_ids) | switch_history if kind == "Sensor" else set(sensor_ids) | sensor_history
        if new in claimed or new in other_ids:
            raise EcowittIdentityConflict(f"Ecowitt device ID {new} is already in use.")
        claimed.add(new)
        existing_ids = sensor_ids if kind == "Sensor" else switch_ids
        history = sensor_history if kind == "Sensor" else switch_history
        existing = existing_ids.get(new)
        if existing and (existing != new or manager.load(existing).get(kind, {}).get("ECOWITT_PREVIOUS_ID") != old):
            raise EcowittIdentityConflict(f"Ecowitt device ID {new} is already in use.")
        if not existing and new in history:
            raise EcowittIdentityConflict(f"Ecowitt device ID {new} is already in use.")

    sensors = {}
    switches = {}
    for kind, old, new, manager, doc, linked_gateway in plans:
        if new not in (sensor_ids if kind == "Sensor" else switch_ids):
            migrated = deepcopy(doc)
            header = migrated[kind]
            header["ECOWITT_PREVIOUS_ID"] = old
            header["ECOWITT_GATEWAY_ID"] = linked_gateway
            header["SENSOR_ID" if kind == "Sensor" else "SWITCH_DEVICE_ID"] = new
            manager.save(new, migrated)
        (sensors if kind == "Sensor" else switches)[old] = new

    data_logger.migrate_ecowitt_devices(sensors, switches)
    updates = _rewrite_references(settings, {old.casefold(): new for old, new in {**sensors, **switches}.items()})
    if current_id in sensors:
        updates.extend([("Ecowitt", "GATEWAY_ID", gateway_id or current_id),
                        ("Ecowitt", "SENSOR_ID", sensors[current_id])])
    if updates:
        settings.set_many_in_memory(updates)
        settings.save_settings()
    for kind, old, _, manager, _, _ in plans:
        if kind == "Sensor":
            manager.delete_sensor(old)
        else:
            manager.delete_switch(old)
