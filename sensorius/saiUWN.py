"""Discover and poll selected sensors from a Universal Weather Node.

The node owns radio pairing and sensor identities. Sensorius stores the full
logical ID for validation and uses its six-character suffix in station IDs.
"""

import asyncio
import re
import time
from datetime import datetime, timedelta, timezone

import httpx

from .saiSensorSettingsManager import SensorSettingsManager
from .saiUtils import printDM
from .saiWeatherStation import ensure_station_settings
from .sensor_modules.station_uwn import (
    UWNError, UWNErrorCode, UniversalWeatherNodeClient, normalize_node_url, parse_measurements, public_uwn_error,
)
from .weather_adapters.observations import Observation, persist_observation


TASK_NAME = "Universal Weather Node Ingest"
DEFAULT_POLL_INTERVAL_SEC = 60
_MIN_POLL_INTERVAL_SEC = 5
_MAX_POLL_INTERVAL_SEC = 3600
_MAX_SENSORS = 64
_STALE_SECONDS = 300
_INFO_REFRESH_SEC = 300
_NETWORK_PROTOCOLS = frozenset({"mqtt", "rest", "ttn"})
_STALE_FIELDS = {
    "temp": ("temp",), "humidity": ("humidityPct",), "pressure": ("pressure",),
    "wind": ("windSpeed", "windGust", "windDirDeg"), "rain": ("rainTotal", "rainToday"),
    "uv": ("uvIndex",), "light": ("lightLux", "solarWm2"),
}
_DISPLAY_ORDER = (
    "Temperature_F", "Rel-Humidity", "Wind Speed", "Wind Direction", "Rain Day",
    "Absolute Baro-Pressure", "Wind Gust", "Light Intensity", "Solar Radiation",
    "UV Index", "Soil Moisture", "Soil EC", "Rain Total", "Leaf Wetness", "Lightning Count",
    "Lightning Distance", "Leak Status", "CO2", "PM2.5", "PM10", "PM1", "PM4",
)


def _internal_id(value: object) -> str:
    return value if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}", value) else ""


def _sensor_id(internal_id: str) -> str:
    return f"uwn-{internal_id[-6:].lower()}"


def _valid_poll_interval(value: object) -> bool:
    return type(value) is int and _MIN_POLL_INTERVAL_SEC <= value <= _MAX_POLL_INTERVAL_SEC


def _radio_sensors(data: dict) -> dict[str, dict]:
    items = data.get("rfSensors")
    if not isinstance(items, list):
        return {}
    return {
        identity: sensor for sensor in items[:_MAX_SENSORS]
        if isinstance(sensor, dict) and (identity := _internal_id(sensor.get("internalId")))
    }


def _fresh_fields(sensor: dict) -> dict:
    stale = sensor.get("stale")
    if not isinstance(stale, list) or not stale:
        return sensor
    fields = {
        field for group in stale if isinstance(group, str)
        for field in _STALE_FIELDS.get(group, ())
    }
    return {key: value for key, value in sensor.items() if key not in fields}


class UniversalWeatherNodeIngest:
    """Manage one node connection and supervise polling for its selected sensors."""

    def __init__(self, *, settings, data_logger, supervisor=None, transport=None):
        self.settings = settings
        self.data_logger = data_logger
        self.supervisor = supervisor
        self.data_logger.uwn_service = self
        self._transport = transport
        self._lock = asyncio.Lock()
        self._wake = asyncio.Event()
        self._node_info = None
        self._info_fetched_at = 0.0
        self._node_url = ""
        self._state = "waiting"
        self._message = "Waiting for UWN weather data."
        self._reporting_ids: set[str] = set()
        self._battery_reports: dict[str, tuple[str, float]] = {}
        self._last_sample: dict[str, datetime] = {}
        self._last_metrics: dict[str, set[str]] = {}
        self._rain_checkpoints: dict[str, tuple | None] = {}

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=5.0, trust_env=False, follow_redirects=False, transport=self._transport)

    def _config(self, *, reload=False) -> tuple[bool, str, tuple[str, ...], int]:
        section = self.settings.get_section("UWN", reload_if_changed=reload)
        ids = section.get("SENSOR_INTERNAL_IDS", [])
        ids = tuple(dict.fromkeys(filter(None, map(_internal_id, ids)))) if isinstance(ids, list) else ()
        interval = section.get("POLL_INTERVAL_SEC")
        return (
            section.get("ENABLED") is True, str(section.get("NODE_URL", "")), ids[:_MAX_SENSORS],
            interval if _valid_poll_interval(interval) else DEFAULT_POLL_INTERVAL_SEC,
        )

    def status(self) -> dict:
        """Return saved selections and current reporting state without contacting the node."""
        enabled, url, identities, interval = self._config()
        reporting_ids = self._reporting_ids if enabled and url == self._node_url else set()
        now = time.monotonic()
        battery_statuses = {}
        if url == self._node_url:
            battery_reports = self._battery_reports
            for identity in identities:
                if identity in battery_reports:
                    battery, expires = battery_reports[identity]
                    sid = _sensor_id(identity)
                    battery_statuses[sid] = battery if sid in reporting_ids and now < expires else "UNKNOWN"
        return {
            "enabled": enabled, "node_url": url, "selected_ids": list(identities),
            "poll_interval_sec": interval,
            "state": self._state if enabled else "disabled",
            "message": self._message if enabled else "UWN polling is disabled.",
            "reporting_ids": sorted(reporting_ids), "battery_statuses": battery_statuses,
        }

    def active_sensor_ids(self) -> list[str]:
        """Return enabled selections before their first station packet arrives."""
        enabled, url, identities, _ = self._config(reload=True)
        return [_sensor_id(identity) for identity in identities] if enabled and url else []

    @staticmethod
    def _discovery(info: dict, data: dict) -> dict:
        sensors = []
        for identity, sensor in _radio_sensors(data).items():
            model = str(sensor.get("model") or sensor.get("protocol") or "Universal Weather Node")
            sensors.append({
                "internal_id": identity, "sensor_id": _sensor_id(identity).upper(), "model": model,
                "name": str(sensor.get("displayName") or sensor.get("customId") or model),
                "metrics": list(parse_measurements(sensor, info["units"])),
            })
        device = info["device"]
        return {
            "name": str(device.get("name") or device.get("hostname") or "Universal Weather Node"),
            "firmware": str(info["firmware"].get("version") or ""),
            "cycle_sec": info["measurement"]["cycleSec"], "unit_system": info["units"].get("system"),
            "sensors": sensors,
        }

    async def discover(self, value: object) -> dict:
        """Find logical sensors and read the node's current settings."""
        url = normalize_node_url(value)
        async with self._lock, self._client() as client:
            node = UniversalWeatherNodeClient(client, url)
            return self._discovery(await node.info(), await node.data())

    def _save(self, url: str, selected: list[dict], enabled: bool, interval: int) -> None:
        section = self.settings.get_section("UWN", reload_if_changed=True).copy()
        if enabled:
            manager = SensorSettingsManager("sensor_settings")
            for sensor in selected:
                identity = sensor["internal_id"]
                try:
                    current = manager.load(_sensor_id(identity)).get("Sensor", {})
                except FileNotFoundError:
                    continue
                if current.get("DEVICE") != "uwn" or current.get("STATION_SOURCE_ID") != identity:
                    raise UWNError(UWNErrorCode.ID_IN_USE)
            for sensor in selected:
                identity = sensor["internal_id"]
                if sensor["model"] is None:
                    continue
                defaults = [metric for metric in _DISPLAY_ORDER if metric in sensor["metrics"]][:6]
                ensure_station_settings(
                    _sensor_id(identity), device="uwn", model=sensor["model"],
                    metrics=defaults, manager=manager, source_id=identity,
                )
            section.update(NODE_URL=url, SENSOR_INTERNAL_IDS=[sensor["internal_id"] for sensor in selected])
        section["ENABLED"] = enabled
        section["POLL_INTERVAL_SEC"] = interval
        staged = self.settings.settings.copy()
        staged["UWN"] = section
        self.settings.save_settings(staged)
        self.settings.get_section("UWN", reload_if_changed=True)

    async def save_configuration(self, payload: dict) -> dict:
        """Recheck selected sensors before saving the node URL and starting polling."""
        enabled = payload.get("enabled")
        if type(enabled) is not bool:
            raise UWNError(UWNErrorCode.INVALID_ENABLED)
        async with self._lock:
            _, previous_url, previous_ids, previous_interval = await asyncio.to_thread(self._config, reload=True)
            interval = payload.get("poll_interval_sec", previous_interval)
            if not _valid_poll_interval(interval):
                raise UWNError(UWNErrorCode.INVALID_POLL_INTERVAL)
            url, selected = "", []
            if enabled:
                url = normalize_node_url(payload.get("node_url"))
                supplied = payload.get("selected_ids")
                if not isinstance(supplied, list) or not 1 <= len(supplied) <= _MAX_SENSORS:
                    raise UWNError(UWNErrorCode.NO_SENSOR_SELECTION)
                identities = list(dict.fromkeys(map(_internal_id, supplied)))
                if "" in identities:
                    raise UWNError(UWNErrorCode.INVALID_SENSOR_ID)
                async with self._client() as client:
                    node = UniversalWeatherNodeClient(client, url)
                    info = await node.info()
                    inventory = {sensor["internal_id"]: sensor for sensor in self._discovery(info, await node.data())["sensors"]}
                missing = [identity for identity in identities if identity not in inventory]
                if missing and (url != previous_url or any(identity not in previous_ids for identity in missing)):
                    raise UWNError(UWNErrorCode.SENSOR_MISSING)
                if len({_sensor_id(identity) for identity in identities}) != len(identities):
                    raise UWNError(UWNErrorCode.DUPLICATE_SUFFIX)
                selected = [inventory.get(identity, {
                    "internal_id": identity, "sensor_id": _sensor_id(identity).upper(),
                    "model": None, "metrics": [],
                }) for identity in identities]
            await asyncio.to_thread(self._save, url, selected, enabled, interval)
            self._node_info = None
            self._state = "waiting"
            self._message = "Waiting for UWN weather data."
            self._reporting_ids.clear()
            self._last_sample.clear()
            self._last_metrics.clear()
            self._rain_checkpoints.clear()
            self._wake.set()
            return self.status()

    async def configure_node(self, payload: dict) -> dict:
        """Change only explicitly supported device settings using a one-time password."""
        url = normalize_node_url(payload.get("node_url"))
        async with self._lock, self._client() as client:
            node = UniversalWeatherNodeClient(client, url)
            await node.info()
            info = await node.configure(
                password=payload.get("password"), cycle_sec=payload.get("cycle_sec"), unit_system=payload.get("unit_system"),
            )
            if url == self._node_url:
                self._node_info = info
                self._info_fetched_at = time.monotonic()
                self._wake.set()
            return {"cycle_sec": info["measurement"]["cycleSec"], "unit_system": info["units"]["system"]}

    async def _write_sensor(self, identity: str, sensor: dict, units: dict, received: datetime) -> bool:
        age = sensor.get("ageSec")
        if type(age) is not int or not 0 <= age < _STALE_SECONDS:
            return False
        fresh = _fresh_fields(sensor)
        values = parse_measurements(fresh, units)
        counter = values.get("Rain Total")
        if not values:
            return False
        sensor_id = _sensor_id(identity)
        observed_at = received - timedelta(seconds=age)
        if sensor_id not in self._last_sample:
            timestamp = await asyncio.to_thread(self.data_logger.get_latest_timestamp, sensor_id)
            if timestamp:
                self._last_sample[sensor_id] = datetime.fromisoformat(timestamp).astimezone(timezone.utc)
        previous_sample = self._last_sample.get(sensor_id)
        if previous_sample and observed_at <= previous_sample + timedelta(seconds=1):
            return True

        checkpoint = None
        if counter is not None:
            if sensor_id not in self._rain_checkpoints:
                self._rain_checkpoints[sensor_id] = await asyncio.to_thread(self.data_logger.get_rain_counter_checkpoint, sensor_id)
            previous = self._rain_checkpoints[sensor_id]
            if previous and previous[0] == identity and observed_at > previous[2] and counter >= previous[1]:
                values["Rain"] = round(counter - previous[1], 6)
            checkpoint = (identity, counter, observed_at)
        observation = Observation(identity, observed_at, received, values)
        if sensor_id not in self._last_metrics:
            previous_values = await asyncio.to_thread(self.data_logger.get_latest_values, sensor_id)
            self._last_metrics[sensor_id] = set(previous_values or {})
        written = await persist_observation(
            self.data_logger, sensor_id, observation,
            unavailable_metrics=self._last_metrics[sensor_id] - values.keys(), rain_checkpoint=checkpoint,
        )
        if not written:
            raise UWNError(UWNErrorCode.DATABASE_WRITE_FAILED)
        self._last_sample[sensor_id] = observed_at
        self._last_metrics[sensor_id] = set(values)
        if checkpoint:
            self._rain_checkpoints[sensor_id] = checkpoint
        return True

    async def _poll(self, client: httpx.AsyncClient) -> float:
        async with self._lock:
            enabled, url, identities, interval = await asyncio.to_thread(self._config, reload=True)
            if not enabled or not url or not identities:
                self._reporting_ids.clear()
                return 30
            node = UniversalWeatherNodeClient(client, normalize_node_url(url))
            if url != self._node_url:
                self._battery_reports = {}
            if url != self._node_url or self._node_info is None or time.monotonic() - self._info_fetched_at >= _INFO_REFRESH_SEC:
                self._node_info = await node.info()
                self._info_fetched_at = time.monotonic()
                self._node_url = url
            data = await node.data()
            received = datetime.now(timezone.utc)
            received_monotonic = time.monotonic()
            radios = _radio_sensors(data)
            reporting = set()
            battery_reports = {}
            for identity in identities:
                sensor = radios.get(identity, {})
                protocol = str(sensor.get("protocol") or "").lower()
                battery_ok = sensor.get("batteryOk")
                if protocol not in _NETWORK_PROTOCOLS and (type(battery_ok) is bool or identity in self._battery_reports):
                    battery_reports[identity] = ("UNKNOWN", 0.0)
                if not sensor or not await self._write_sensor(identity, sensor, self._node_info["units"], received):
                    continue
                reporting.add(_sensor_id(identity))
                if identity in battery_reports and type(battery_ok) is bool:
                    battery_reports[identity] = (
                        "OK" if battery_ok else "LOW", received_monotonic + _STALE_SECONDS - sensor["ageSec"],
                    )
            self._battery_reports = battery_reports
            self._reporting_ids = reporting
            self._state = "online" if reporting else "waiting"
            self._message = "Receiving UWN weather data." if reporting else "Waiting for selected UWN sensors to report."
            return interval

    async def run(self) -> None:
        """Poll at the configured interval with bounded retry delays."""
        retry = 10
        async with self._client() as client:
            while True:
                self._wake.clear()
                try:
                    delay = await self._poll(client)
                    retry = 10
                except Exception as exc:
                    if self._state != "offline":
                        printDM(f"UWN polling failed: {exc}", location=__name__, level="warning")
                    self._node_info = None
                    self._state = "offline"
                    self._reporting_ids.clear()
                    self._message = public_uwn_error(exc) if isinstance(exc, UWNError) else "UWN polling failed. Check the Sensorius log."
                    delay, retry = retry, min(retry * 2, 60)
                while delay > 0 and not self._wake.is_set():
                    if self.supervisor is not None:
                        self.supervisor.feedthedogs(TASK_NAME)
                    try:
                        await asyncio.wait_for(self._wake.wait(), timeout=min(5, delay))
                    except TimeoutError:
                        delay -= 5
