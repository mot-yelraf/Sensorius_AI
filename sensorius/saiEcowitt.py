"""Discover Ecowitt gateways and poll their LAN APIs read-only.

The service materializes station settings, normalizes observations, and feeds
the shared data logger while remaining restartable by the task supervisor.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import re
import subprocess
import time
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .saiWebContracts import DashboardBroadcast
from urllib.parse import urlsplit, urlunsplit

import httpx

from .weather_adapters.observations import Observation, RainPolicy, ChannelCapability, persist_observation
from .saiSensorSettingsManager import SensorSettingsManager
from .saiWeatherStation import StationReportingHealth
from .saiEcowittRecovery import request_in_fresh_process
from .saiEcowittIdentity import EcowittIdentityConflict, migrate_ecowitt_device_ids
from .saiUtils import debug_enabled, printDM
from .sensor_modules.station_ecowitt import (
    DEFAULT_POLL_INTERVAL_SEC,
    DEFAULT_SOIL_INTERVAL_SEC,
    ECOWITT_DISPLAY_METRICS,
    ECOWITT_DISPLAY_STYLES,
    MAX_POLL_INTERVAL_SEC,
    MIN_POLL_INTERVAL_SEC,
    SOIL_METRICS,
    ecowitt_soil_inventory,
    ecowitt_device_id,
    ecowitt_weather_id,
    filter_ecowitt_weather,
    normalize_ecowitt_livedata,
    gateway_family,
    normalize_sensor_inventory,
    normalized_gateway_sensor_id,
    rain_reset_hour_from_totals,
    rain_source_from_totals,
    weather_array_battery_status,
)

MODULE = "saiEcowitt"
DEBUG = debug_enabled(MODULE)
TASK_NAME = "Ecowitt Gateway Ingest"
SOIL_TASK_NAME = "Ecowitt Soil Sensors"
HEARTBEAT_INTERVAL_SEC = 20.0
REQUEST_TIMEOUT_SEC = 5.0
MAX_RESPONSE_BYTES = 512 * 1024
RECOVERY_FAILURE_THRESHOLD = 3
SOIL_INTERVAL_ERROR = "Soil sensor retrieval interval must be a whole number from 60 to 3600 seconds."
SOIL_SELECTION_ERROR = "Select distinct soil sensors discovered on this gateway."
WEATHER_SELECTION_ERROR = "Select distinct weather sensors discovered on this gateway."
PLUG_SELECTION_ERROR = "Select distinct smart plugs discovered on this gateway."


def _selected_ids(selection: Any, available: list, error: str) -> list:
    available_ids = set(available)
    expected_type = type(available[0]) if available else str
    if (not isinstance(selection, list)
            or any(type(device_id) is not expected_type or device_id not in available_ids for device_id in selection)
            or len(set(selection)) != len(selection)):
        raise EcowittError(error)
    return selection


def _weather_ids(inventory: list[dict]) -> list[str]:
    return list(dict.fromkeys(row["id"] for row in inventory if row.get("model") not in {"WH51", "WH52"}))


def _sensor_page_count(value: Any) -> int:
    # The LAN API advertises the total on newer firmware. Bound network work
    # to the gateway's sensor slot count even if the response is malformed.
    digits = str(value).strip()
    return max(1, min(72, int(digits))) if re.fullmatch(r"[0-9]{1,2}", digits) else 2


def gateway_ip_address(network: Any, base_url: str) -> str:
    """Extract only the gateway IP, never network credentials or router IP."""
    network = network if isinstance(network, dict) else {}
    for candidate in (urlsplit(base_url).hostname, network.get("wifi_ip"), network.get("ethIP")):
        try:
            address = ipaddress.ip_address(candidate or "")
            if not address.is_unspecified:
                return str(address)
        except ValueError:
            continue
    return "Unknown"


def ecowitt_sensor_health(data_logger: Any, sensor_id: str) -> dict[str, Any]:
    """Return current array health for the configured gateway-backed station."""
    result = {"battery_status": "UNKNOWN", "gateway_ip": "Unknown"}
    service = getattr(data_logger, "ecowitt_service", None)
    if service is None or sensor_id != service.sensor_id:
        return result
    snapshot = service.status()
    result["battery_status"] = snapshot["battery_status"]
    result["gateway_ip"] = snapshot["gateway_ip"]
    result.update({key: snapshot[key] for key in ("uptime_started_epoch", "uptime_empty_label") if key in snapshot})
    arrays = [sensor for sensor in snapshot.get("inventory", [])
              if sensor.get("registered") and sensor.get("type") in {"0", "2", "48"}]
    signals = [sensor.get("signal") for sensor in arrays if sensor.get("signal") is not None]
    result["signal_strength_label"] = (
        ", ".join(f"{signal}/4" for signal in signals) + " (outdoor RF)"
        if snapshot.get("observation_fresh") and signals else "Unavailable"
    )
    return result


class EcowittError(RuntimeError):
    """Operator-visible Ecowitt validation or protocol error."""


def normalize_gateway_url(value: Any) -> str:
    """Validate and normalize a plain-HTTP gateway base URL."""
    raw = str(value or "").strip()
    if not raw:
        raise EcowittError("Ecowitt gateway URL is required.")
    try:
        parsed = urlsplit(raw)
    except ValueError as exc:
        raise EcowittError("Ecowitt gateway URL is invalid.") from exc
    if parsed.scheme.lower() != "http":
        raise EcowittError("Ecowitt gateway URL must use plain HTTP.")
    if not parsed.hostname or parsed.username or parsed.password:
        raise EcowittError("Ecowitt gateway URL must contain a host and no credentials.")
    if parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
        raise EcowittError("Enter only the gateway base URL without a path, query, or fragment.")
    try:
        port = parsed.port
    except ValueError as exc:
        raise EcowittError("Ecowitt gateway URL contains an invalid port.") from exc
    host = parsed.hostname
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    netloc = f"{host}:{port}" if port else host
    return urlunsplit(("http", netloc, "", "", ""))


def _inventory_json(inventory: list[dict[str, Any]]) -> str:
    return json.dumps(inventory, separators=(",", ":"), sort_keys=True)


def migrate_ecowitt_display_defaults(
    sensor_id: str,
    *,
    manager: SensorSettingsManager | None = None,
) -> bool:
    """Replace only obsolete Ecowitt-owned display defaults for an existing station."""
    sid = str(sensor_id or "").strip()
    if not sid:
        return False
    mgr = manager or SensorSettingsManager("sensor_settings")
    try:
        doc = mgr.load(sid) or OrderedDict()
    except FileNotFoundError:
        return False
    display = doc.get("Display") if isinstance(doc, dict) else None
    if not isinstance(display, dict) or display.get("METRIC_6") != "Baro-Pressure":
        return False
    display["METRIC_6"] = "Gateway Baro-Pressure"
    mgr.save(sid, doc)
    return True


def ensure_ecowitt_sensor_settings(
    sensor_id: str,
    *,
    inventory: list[dict[str, Any]],
    gateway_model: str = "Ecowitt Gateway",
    manager: SensorSettingsManager | None = None,
) -> None:
    """Materialize the Ecowitt station settings without replacing user display choices."""
    mgr = manager or SensorSettingsManager("sensor_settings")
    try:
        doc = mgr.load(sensor_id) or OrderedDict()
        existed = True
    except FileNotFoundError:
        doc = OrderedDict()
        existed = False
    if not isinstance(doc, OrderedDict):
        doc = OrderedDict(doc)

    sensor = doc.get("Sensor")
    if not isinstance(sensor, dict):
        sensor = OrderedDict()
        doc["Sensor"] = sensor
    sensor.update({
        "TYPE": "station",
        "DEVICE": "ecowitt",
        "SENSOR_ID": sensor_id,
        "STATION_MODEL": str(gateway_model or "Ecowitt Gateway").strip(),
        "INVENTORY_JSON": _inventory_json(inventory),
    })
    sensor.setdefault("LOCATION", "Weather Station")

    display = doc.get("Display")
    if not isinstance(display, dict):
        display = OrderedDict()
        doc["Display"] = display
    if not existed:
        for idx, metric in enumerate(ECOWITT_DISPLAY_METRICS, start=1):
            display[f"METRIC_{idx}"] = metric
        display[SensorSettingsManager.DISPLAY_METRIC_MODE_KEY] = SensorSettingsManager.DISPLAY_METRIC_MODE_PICK6
    elif display.get("METRIC_6") == "Baro-Pressure":
        # Early Ecowitt settings reused the WeeWX default even though GW1100
        # pressure is reported by the gateway's WH25 block.
        display["METRIC_6"] = "Gateway Baro-Pressure"
    styles = display.get("Style")
    if not isinstance(styles, dict):
        styles = OrderedDict()
        display["Style"] = styles
    for idx, style in enumerate(ECOWITT_DISPLAY_STYLES, start=1):
        styles.setdefault(f"METRIC_{idx}", style)
    mgr.save(sensor_id, doc)


def _ensure_soil_settings(sensor_id: str, probe: dict, manager: SensorSettingsManager) -> None:
    try:
        doc = manager.load(sensor_id)
    except FileNotFoundError:
        doc = OrderedDict()
    sensor = doc.setdefault("Sensor", OrderedDict())
    if sensor and sensor.get("DEVICE") != "ecowitt_soil":
        raise EcowittError("Discovered Ecowitt devices have conflicting IDs.")
    model = probe["model"]
    prior_model = sensor.get("MODEL")
    if prior_model == "WH52":
        model = prior_model
    if prior_model == model:
        return
    sensor.update(TYPE="station", DEVICE="ecowitt_soil", SENSOR_ID=sensor_id, MODEL=model)
    sensor.setdefault("LOCATION", f"Soil CH{probe['channel']}")
    display = doc.setdefault("Display", OrderedDict())
    if not prior_model or (display.get("METRIC_1") == SOIL_METRICS[0] and not any(
            display.get(f"METRIC_{i}") for i in range(2, 7))):
        metrics = SOIL_METRICS if model == "WH52" else SOIL_METRICS[:1]
        for index, metric in enumerate(metrics, 1):
            display.setdefault(f"METRIC_{index}", metric)
    manager.save(sensor_id, doc)


class EcowittGatewayIngest:
    """Discover and poll one Ecowitt gateway through its local HTTP API."""

    def __init__(self, *, settings, data_logger, supervisor=None):
        self.settings = settings
        self.data_logger = data_logger
        self.data_logger.ecowitt_service = self
        self._health = StationReportingHealth(data_logger, retry_seconds=0)
        self._last_reading_mono = None
        self._last_reading_source = ""
        self.supervisor = supervisor
        self.switch_controllers = {}
        self.identity_error = ""
        self.dashboard_broadcast: DashboardBroadcast | None = None
        self._request_lock = asyncio.Lock()
        self.configuration_lock = asyncio.Lock()
        self._weather_poll_requested = asyncio.Event()
        self._soil_poll_requested = asyncio.Event()
        self._plug_poll_requested = asyncio.Event()
        self._last_rain_day: float | None = None
        self._last_rain_timestamp: str = ""
        self._rain_sensor_id = ""
        self._rain_source = ""
        self._rain_reset_hour = 0
        self._last_rain_config_refresh_mono = 0.0
        self._rain_config_identity = None
        self._rain_settings = None
        self._status: dict[str, Any] = {
            "state": "disabled",
            "label": "Ecowitt integration disabled",
            "last_gateway_success": "",
            "last_accepted_reading": "",
            "last_error": "",
            "rain_config_error": "",
            "inventory": [],
            "gateway_model": "",
            "sensor_id": "",
        }
        self._last_error_log_mono = 0.0
        self._migrated_sensor_id = ""
        self._health_checked_mono = 0.0
        self._health_gateway_url = ""
        self._connection_failures: dict[tuple, int] = {}
        self._connection_errors: dict[tuple, str] = {}
        self._recovery_endpoints: set[tuple] = set()

    def _feed_watchdog(self, *, error: bool = False) -> None:
        if self.supervisor and hasattr(self.supervisor, "feedthedogs"):
            self.supervisor.feedthedogs(TASK_NAME, error=error)

    def request_poll(self) -> None:
        """Wake the acquisition workers after the saved configuration is active."""
        self._weather_poll_requested.set()
        self._soil_poll_requested.set()
        self._plug_poll_requested.set()

    @staticmethod
    async def _wait_for_poll(requested: asyncio.Event, timeout: float) -> None:
        try:
            await asyncio.wait_for(requested.wait(), timeout)
        except TimeoutError:
            pass

    async def _sleep_with_heartbeat(self, seconds: float) -> None:
        remaining = max(0.0, float(seconds))
        while remaining > 0 and not self._weather_poll_requested.is_set():
            self._feed_watchdog()
            chunk = min(HEARTBEAT_INTERVAL_SEC, remaining)
            await self._wait_for_poll(self._weather_poll_requested, chunk)
            remaining -= chunk

    @property
    def enabled(self) -> bool:
        return not self.identity_error and bool(self.settings.get_setting("Ecowitt", "ENABLED", False, reload_if_changed=True))

    @property
    def gateway_url(self) -> str:
        return str(self.settings.get_setting("Ecowitt", "GATEWAY_URL", "", reload_if_changed=True) or "").strip()

    @property
    def sensor_id(self) -> str:
        return str(self.settings.get_setting("Ecowitt", "SENSOR_ID", "", reload_if_changed=True) or "").strip()

    @property
    def gateway_id(self) -> str:
        """Return the gateway MAC identity independently of its outdoor array."""
        stored = self.settings.get_setting("Ecowitt", "GATEWAY_ID", "", reload_if_changed=True)
        return str(stored or self.sensor_id).strip()

    @property
    def poll_interval_sec(self) -> float:
        try:
            value = float(self.settings.get_setting(
                "Ecowitt", "POLL_INTERVAL_SEC", DEFAULT_POLL_INTERVAL_SEC, reload_if_changed=True
            ) or DEFAULT_POLL_INTERVAL_SEC)
        except Exception:
            value = DEFAULT_POLL_INTERVAL_SEC
        return max(MIN_POLL_INTERVAL_SEC, min(MAX_POLL_INTERVAL_SEC, value))

    @staticmethod
    def _soil_interval(value: Any) -> int:
        try:
            interval = int(value)
        except (TypeError, ValueError, OverflowError) as exc:
            raise EcowittError(SOIL_INTERVAL_ERROR) from exc
        if str(value).strip() != str(interval) or not MIN_POLL_INTERVAL_SEC <= interval <= MAX_POLL_INTERVAL_SEC:
            raise EcowittError(SOIL_INTERVAL_ERROR)
        return interval

    @property
    def soil_interval_sec(self) -> int:
        """Return the shared interval for configured soil probes."""
        try:
            return self._soil_interval(self.settings.get_setting(
                "Ecowitt", "SOIL_INTERVAL_SEC", DEFAULT_SOIL_INTERVAL_SEC, reload_if_changed=True))
        except EcowittError:
            return DEFAULT_SOIL_INTERVAL_SEC

    @property
    def soil_sensor_ids(self) -> list[str]:
        """Return saved RF identities, scoped to the configured gateway."""
        ids = self.settings.get_setting("Ecowitt", "SOIL_SENSOR_IDS", [], reload_if_changed=True)
        if not isinstance(ids, list):
            return []
        valid_ids = (probe_id.upper() for probe_id in ids
                     if isinstance(probe_id, str) and re.fullmatch(r"[0-9a-fA-F]{1,8}", probe_id))
        return list(dict.fromkeys(valid_ids))

    @property
    def weather_sensor_ids(self) -> list[str] | None:
        """Return the RF selection, with None preserving legacy unfiltered polling."""
        ids = self.settings.get_setting("Ecowitt", "WEATHER_SENSOR_IDS", None, reload_if_changed=True)
        return ids if isinstance(ids, list) else None

    @property
    def smart_plug_ids(self) -> list[int] | None:
        """Return selected AC1100 IDs, with None preserving legacy switch settings."""
        ids = self.settings.get_setting("Ecowitt", "SMART_PLUG_IDS", None, reload_if_changed=True)
        return ids if isinstance(ids, list) else None

    def plug_selected(self, gateway_id: str, device_id: int) -> bool:
        """Return whether the plug belongs to the configured gateway and selection."""
        selected = self.smart_plug_ids
        return gateway_id == self.gateway_id and (selected is None or device_id in selected)

    async def _read_inventory(self, client: httpx.AsyncClient, base_url: str, page_count: int) -> list[dict]:
        pages = [await self._get_json(client, base_url, "get_sensors_info", page=page)
                 for page in range(1, page_count + 1)]
        return normalize_sensor_inventory(pages)

    @property
    def _inventory_pages(self) -> int:
        return _sensor_page_count(self.settings.get_setting("Ecowitt", "SENSOR_ID_PAGES", 2, reload_if_changed=True))

    def active_soil_sensor_ids(self) -> list[str]:
        """Return dashboard IDs for the selected probes while polling is enabled."""
        gateway_id = self.gateway_id
        if not self.enabled or not re.fullmatch(r"ecowitt-[0-9a-f]{12}", gateway_id):
            return []
        return [ecowitt_device_id(probe_id) for probe_id in self.soil_sensor_ids]

    def active_weather_sensor_id(self) -> str:
        """Return the enabled weather station while its first reading is pending."""
        return self.sensor_id if self.enabled and self.weather_sensor_ids != [] else ""

    async def _get_json(self, client: httpx.AsyncClient, base_url: str, endpoint: str, **params) -> Any:
        # Forget failures from former gateway addresses instead of growing state.
        for old_key in tuple(self._connection_failures):
            if old_key[0] != base_url:
                self._connection_failures.pop(old_key, None)
                self._connection_errors.pop(old_key, None)
                self._recovery_endpoints.discard(old_key)
        key = (base_url, endpoint, tuple(sorted(params.items())))
        try:
            response = await client.get(f"{base_url}/{endpoint}", params=params or None)
            response.raise_for_status()
        except (httpx.TimeoutException, httpx.ConnectError) as exc:
            failures = self._connection_failures.get(key, 0) + 1
            self._connection_failures[key] = failures
            detail = f"Gateway request failed for {endpoint}: {type(exc).__name__}: {exc}"
            self._connection_errors[key] = detail
            if failures < RECOVERY_FAILURE_THRESHOLD:
                raise EcowittError(detail) from exc
            if key not in self._recovery_endpoints:
                printDM(f"{detail}; trying fresh-process recovery", location=MODULE, level="warning")
                self._recovery_endpoints.add(key)
            try:
                return await asyncio.to_thread(request_in_fresh_process, base_url, endpoint, params)
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as recovery_exc:
                raise EcowittError(f"{detail}; fresh-process recovery failed: {recovery_exc}") from recovery_exc
        except httpx.HTTPStatusError as exc:
            self._clear_connection_failure(key)
            raise EcowittError(f"Gateway returned HTTP {exc.response.status_code} for {endpoint}.") from exc
        except httpx.HTTPError as exc:
            raise EcowittError(f"Gateway request failed for {endpoint}.") from exc
        self._clear_connection_failure(key)
        if len(response.content) > MAX_RESPONSE_BYTES:
            raise EcowittError(f"Gateway response for {endpoint} was unexpectedly large.")
        try:
            return response.json()
        except ValueError as exc:
            raise EcowittError(f"Gateway returned invalid JSON for {endpoint}.") from exc

    def _clear_connection_failure(self, key: tuple) -> None:
        self._connection_failures.pop(key, None)
        self._connection_errors.pop(key, None)
        if key in self._recovery_endpoints:
            self._recovery_endpoints.discard(key)
            printDM(f"Gateway direct connection restored for {key[1]}", location=MODULE)

    async def discover(self, gateway_url: Any) -> dict[str, Any]:
        """Validate a gateway and return identity, inventory, and live-data metadata."""
        base_url = normalize_gateway_url(gateway_url)
        async with self._request_lock:
            timeout = httpx.Timeout(REQUEST_TIMEOUT_SEC)
            async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
                version = await self._get_json(client, base_url, "get_version")
                network = await self._get_json(client, base_url, "get_network_info")
                page_count = _sensor_page_count(version.get("sensorid_page")) if isinstance(version, dict) else 2
                inventory = await self._read_inventory(client, base_url, page_count)
                live = await self._get_json(client, base_url, "get_livedata_info")
                rain_totals = await self._get_json(client, base_url, "get_rain_totals")
                from .saiEcowittSwitch import discover_smart_plugs, supports_smart_plugs
                smart_plugs = []
                if isinstance(version, dict) and supports_smart_plugs(version.get("version")):
                    smart_plugs = await discover_smart_plugs(client, base_url)

        if not isinstance(version, dict) or not isinstance(network, dict) or not isinstance(live, dict):
            raise EcowittError("Gateway response schema is not supported.")
        platform_name = str(version.get("platform", "") or "").strip().lower()
        version_text = str(version.get("version", "") or "").strip()
        if platform_name and platform_name != "ecowitt":
            raise EcowittError("The device does not identify itself as an Ecowitt gateway.")
        gateway_id = normalized_gateway_sensor_id(network.get("mac"))
        sensor_id = ecowitt_weather_id(inventory) or (self.sensor_id if gateway_id == self.gateway_id else gateway_id)
        source = rain_source_from_totals(rain_totals if isinstance(rain_totals, dict) else {})
        reset_hour = rain_reset_hour_from_totals(rain_totals if isinstance(rain_totals, dict) else {})
        soil_sensors, _ = self._annotate_inventory(inventory, live)
        saved = self.settings.get_setting("Ecowitt", "SOIL_SENSOR_IDS", None, reload_if_changed=True)
        probe_ids = [probe["id"] for probe in soil_sensors]
        same_gateway = gateway_id == self.gateway_id
        selected = ([probe_id for probe_id in self.soil_sensor_ids if probe_id in probe_ids]
                    if same_gateway and isinstance(saved, list) else probe_ids)
        weather_ids = _weather_ids(inventory)
        plug_ids = [plug["id"] for plug in smart_plugs]
        saved_weather = self.weather_sensor_ids
        saved_plugs = self.smart_plug_ids
        values = normalize_ecowitt_livedata(live, rain_source=source)
        result = {
            "ok": True,
            "gateway_url": base_url,
            "gateway_id": gateway_id,
            "sensor_id": sensor_id,
            "gateway_model": version_text or "Ecowitt Gateway",
            "gateway_family": gateway_family(version_text),
            "firmware": version_text,
            "gateway_ip": gateway_ip_address(network, base_url),
            "inventory": inventory,
            "sensor_id_pages": page_count,
            "weather_sensor_ids": [sid for sid in weather_ids if sid in saved_weather]
            if same_gateway and saved_weather is not None else weather_ids,
            "soil_sensors": soil_sensors,
            "soil_sensor_ids": selected,
            "smart_plugs": smart_plugs,
            "smart_plug_ids": [sid for sid in plug_ids if sid in saved_plugs]
            if same_gateway and saved_plugs is not None else plug_ids,
            "rain_source": source,
            "rain_reset_hour": reset_hour,
            "live_metric_count": len(values),
            "live_metrics": sorted(values),
        }
        return result

    def _annotate_inventory(self, inventory: list[dict], live: Any) -> tuple[list[dict], dict[str, dict]]:
        soil_sensors, readings = ecowitt_soil_inventory(inventory, live)
        soil_by_id = {(probe["type"], probe["id"]): probe for probe in soil_sensors}
        live_sections = {key for key, value in live.items() if isinstance(value, list) and value} if isinstance(live, dict) else set()
        for sensor in inventory:
            probe = soil_by_id.get((sensor["type"], sensor["id"]))
            if probe:
                sensor.update(probe)
            else:
                sensor["reporting"] = self._sensor_reporting(sensor, live_sections)
        return soil_sensors, readings

    @staticmethod
    def _sensor_reporting(sensor: dict[str, Any], live_sections: set[str]) -> bool:
        try:
            sensor_type = int(str(sensor.get("type", "") or "-1"))
        except ValueError:
            sensor_type = -1
        if sensor_type in range(6, 14):
            return "ch_aisle" in live_sections
        if sensor_type in range(14, 22) or sensor_type in range(58, 66):
            return False
        if sensor_type in range(22, 26):
            return "ch_pm25" in live_sections
        if sensor_type == 26:
            return "lightning" in live_sections
        if sensor_type in range(27, 31):
            return "ch_leak" in live_sections
        if sensor_type in range(31, 39):
            return "ch_temp" in live_sections
        if sensor_type == 39:
            return "co2" in live_sections
        if sensor_type in range(40, 48):
            return "ch_leaf" in live_sections
        if sensor_type in range(66, 70):
            return "ch_lds" in live_sections
        return bool(live_sections.intersection({"common_list", "rain", "piezoRain", "wh25"}))

    def save_configuration(self, discovery: dict[str, Any], poll_interval_sec: Any,
                           smart_plug_interval_sec: Any = 30, soil_interval_sec: Any = DEFAULT_SOIL_INTERVAL_SEC,
                           soil_sensor_ids: Any = None, weather_sensor_ids: Any = None,
                           smart_plug_ids: Any = None) -> None:
        """Persist gateway selections and materialize the selected devices."""
        if self.identity_error:
            raise EcowittError("Discovered Ecowitt devices have conflicting IDs.")
        try:
            interval = int(poll_interval_sec)
        except Exception as exc:
            raise EcowittError("Retrieval interval must be a whole number of seconds.") from exc
        if interval < MIN_POLL_INTERVAL_SEC or interval > MAX_POLL_INTERVAL_SEC:
            raise EcowittError(
                f"Retrieval interval must be between {MIN_POLL_INTERVAL_SEC} and {MAX_POLL_INTERVAL_SEC} seconds."
            )
        from .saiEcowittSwitch import query_interval, save_smart_plugs
        plug_interval = query_interval(smart_plug_interval_sec)
        soil_interval = self._soil_interval(soil_interval_sec)
        probes = {probe["id"]: probe for probe in discovery.get("soil_sensors", [])}
        selected_soil = _selected_ids(discovery.get("soil_sensor_ids", []) if soil_sensor_ids is None
                                      else soil_sensor_ids, list(probes), SOIL_SELECTION_ERROR)
        sensor_id = str(discovery.get("sensor_id", "") or "").strip()
        gateway_id = str(discovery.get("gateway_id") or sensor_id)
        inventory = discovery.get("inventory") if isinstance(discovery.get("inventory"), list) else []
        weather_ids = _weather_ids(inventory)
        selected_weather = _selected_ids(discovery.get("weather_sensor_ids", weather_ids) if weather_sensor_ids is None
                                         else weather_sensor_ids, weather_ids, WEATHER_SELECTION_ERROR)
        plugs = discovery.get("smart_plugs", [])
        plug_device_ids = [plug["id"] for plug in plugs]
        selected_plugs = _selected_ids(discovery.get("smart_plug_ids", plug_device_ids) if smart_plug_ids is None
                                       else smart_plug_ids, plug_device_ids, PLUG_SELECTION_ERROR)
        manager = SensorSettingsManager("sensor_settings")
        from .saiSwitchSettingsManager import SwitchSettingsManager
        switches = SwitchSettingsManager("switch_settings")
        requested = [(sensor_id, "ecowitt"), *((ecowitt_device_id(probe_id), "ecowitt_soil") for probe_id in selected_soil)]
        plug_ids = [ecowitt_device_id(plug_id) for plug_id in selected_plugs]
        all_ids = [device_id for device_id, _ in requested] + plug_ids
        if not all(all_ids) or len(set(all_ids)) != len(all_ids):
            raise EcowittError("Discovered Ecowitt devices have conflicting IDs.")
        for device_id, device in requested:
            if switches.load(device_id):
                raise EcowittError("Discovered Ecowitt devices have conflicting IDs.")
            try:
                existing = manager.load(device_id).get("Sensor", {})
            except FileNotFoundError:
                continue
            if existing.get("DEVICE") != device:
                raise EcowittError("Discovered Ecowitt devices have conflicting IDs.")
        for plug_id in plug_ids:
            existing = (switches.load(plug_id) or {}).get("Switch", {})
            if plug_id in manager.list_ids() or (existing and (
                    existing.get("TYPE") != "ecowitt" or existing.get("ECOWITT_GATEWAY_ID") != gateway_id)):
                raise EcowittError("Discovered Ecowitt devices have conflicting IDs.")
        try:
            migrate_ecowitt_device_ids(self.settings, self.data_logger, discovery=discovery)
        except EcowittIdentityConflict as exc:
            raise EcowittError("Discovered Ecowitt devices have conflicting IDs.") from exc
        ensure_ecowitt_sensor_settings(
            sensor_id,
            inventory=inventory,
            gateway_model=str(discovery.get("gateway_model", "") or "Ecowitt Gateway"),
        )
        for probe_id in selected_soil:
            _ensure_soil_settings(ecowitt_device_id(probe_id), probes[probe_id], manager)
        save_smart_plugs({**discovery, "smart_plugs": [plug for plug in plugs if plug["id"] in selected_plugs]}, switches)
        self.settings.set_many_in_memory([
            ("Ecowitt", "ENABLED", True),
            ("Ecowitt", "GATEWAY_URL", str(discovery.get("gateway_url", "") or "")),
            ("Ecowitt", "GATEWAY_ID", gateway_id),
            ("Ecowitt", "POLL_INTERVAL_SEC", interval),
            ("Ecowitt", "WEATHER_SENSOR_IDS", selected_weather),
            ("Ecowitt", "SOIL_INTERVAL_SEC", soil_interval),
            ("Ecowitt", "SOIL_SENSOR_IDS", selected_soil),
            ("Ecowitt", "SMART_PLUG_INTERVAL_SEC", plug_interval),
            ("Ecowitt", "SMART_PLUG_IDS", selected_plugs),
            ("Ecowitt", "SMART_PLUGS_JSON", _inventory_json(plugs)),
            ("Ecowitt", "SENSOR_ID", sensor_id),
            ("Ecowitt", "SENSOR_ID_PAGES", discovery.get("sensor_id_pages", 2)),
            ("Ecowitt", "INVENTORY_JSON", _inventory_json(inventory)),
            ("Ecowitt", "RAIN_SOURCE", str(discovery.get("rain_source", "traditional") or "traditional")),
            ("Ecowitt", "RAIN_RESET_HOUR", int(discovery.get("rain_reset_hour", 0) or 0)),
        ])
        self.settings.save_settings()
        self._record_health(inventory, {}, self.gateway_url)
        self._status.update(
            state="online", label="Ecowitt integration enabled", last_error="", inventory=inventory,
            last_gateway_success=datetime.now(timezone.utc).isoformat(), sensor_id=sensor_id,
            gateway_model=discovery.get("gateway_model", ""), gateway_ip=discovery.get("gateway_ip"),
            rain_source=discovery.get("rain_source", "traditional"),
            rain_reset_hour=discovery.get("rain_reset_hour", 0),
            live_metrics=discovery.get("live_metrics", []),
        )

    def disable(self) -> None:
        """Disable polling while preserving station settings and historical readings."""
        self.settings.replace_setting("Ecowitt", "ENABLED", False)
        self._status.update({"state": "disabled", "label": "Ecowitt integration disabled"})

    def status(self) -> dict[str, Any]:
        """Return a safe runtime/configuration snapshot for the web UI."""
        result = dict(self._status)
        result.update({
            "enabled": self.enabled,
            "gateway_url": self.gateway_url,
            "gateway_id": self.gateway_id,
            "poll_interval_sec": self.poll_interval_sec,
            "soil_interval_sec": self.soil_interval_sec,
            "soil_sensor_ids": self.soil_sensor_ids,
            "smart_plug_interval_sec": self.smart_plug_interval_sec,
            "smart_plugs": self.smart_plug_status(),
            "smart_plug_ids": self.smart_plug_ids,
            "sensor_id": self.sensor_id or result.get("sensor_id", ""),
            "recovery_active": self.enabled and any(
                key[0] == self.gateway_url.rstrip("/") for key in self._recovery_endpoints
            ),
            "connection_error": "; ".join(
                detail for key, detail in self._connection_errors.items()
                if key[0] == self.gateway_url.rstrip("/")
            ),
        })
        if not result.get("inventory"):
            try:
                stored = self.settings.get_setting("Ecowitt", "INVENTORY_JSON", "[]", reload_if_changed=True)
                parsed = json.loads(str(stored or "[]"))
                if isinstance(parsed, list):
                    result["inventory"] = parsed
            except Exception:
                pass
        result["soil_sensors"] = [sensor for sensor in result["inventory"]
                                  if isinstance(sensor, dict) and sensor.get("model") in {"WH51", "WH52"}]
        result["weather_sensor_ids"] = self.weather_sensor_ids
        if not result["enabled"]:
            result.update({"state": "disabled", "label": "Ecowitt integration disabled"})
        if self.identity_error:
            result["last_error"] = self.identity_error
        same_gateway = self._health_gateway_url == self.gateway_url.rstrip("/")
        fresh = (
            self._health_checked_mono > 0
            and time.monotonic() - self._health_checked_mono <= max(180, self.poll_interval_sec * 3)
        )
        if not same_gateway or not fresh or result["state"] != "online":
            result["battery_status"] = "UNKNOWN"
        result.setdefault("battery_status", "UNKNOWN")
        reporting = result["enabled"] and result["state"] == "online" and fresh and same_gateway
        result.update(
            source_id=f"ecowitt:{result['sensor_id']}:{self.gateway_url}",
            connected=result["enabled"] and result["state"] == "online",
            observation_fresh=reporting,
            station={"reporting": reporting, "battery_status": result["battery_status"]},
            sensors=result.get("inventory", []),
            gateway_family=gateway_family(result.get("gateway_model")),
        )
        result["gateway_ip"] = (result.get("gateway_ip") if same_gateway else None) or gateway_ip_address({}, self.gateway_url)
        reporting_fresh = (
            result["enabled"] and result["state"] == "online"
            and self._last_reading_mono is not None
            and time.monotonic() - self._last_reading_mono <= max(180, self.poll_interval_sec * 3)
            and self._last_reading_source == result["source_id"]
        )
        monitored = self._health.decorate({**result, "station": {"reporting": reporting_fresh}})
        result.update({key: monitored[key] for key in ("uptime_started_epoch", "uptime_empty_label")})
        return result

    def _record_health(self, inventory: list[dict], network: Any, base_url: str) -> None:
        self._status.update(
            battery_status=weather_array_battery_status(inventory),
            gateway_ip=gateway_ip_address(network, base_url),
        )
        self._health_checked_mono = time.monotonic()
        self._health_gateway_url = base_url

    def _restore_rain_checkpoint(self, sensor_id: str) -> None:
        if self._rain_sensor_id == sensor_id:
            return
        self._rain_sensor_id = sensor_id
        self._last_rain_day = None
        self._last_rain_timestamp = ""
        try:
            latest = self.data_logger.get_latest_values(sensor_id) or {}
            if latest.get("Rain Day") is not None:
                self._last_rain_day = float(latest["Rain Day"])
                self._last_rain_timestamp = str(self.data_logger.get_latest_timestamp(sensor_id) or "")
        except Exception:
            pass

    def _add_interval_rain(self, values: dict[str, float], sensor_id: str) -> str | None:
        """Calculate interval rain against persisted data and return the proposed timestamp."""
        current = values.get("Rain Day")
        if current is None:
            return
        self._restore_rain_checkpoint(sensor_id)
        local_tz = getattr(self.data_logger, "local_tz", None) or timezone.utc
        now = datetime.now(local_tz)
        previous = self._last_rain_day
        previous_timestamp = self._last_rain_timestamp
        if previous is None:
            return now.isoformat()
        crossed_reset = False
        try:
            prior_dt = datetime.fromisoformat(previous_timestamp)
            if prior_dt.tzinfo is None:
                prior_dt = prior_dt.replace(tzinfo=now.tzinfo)
            prior_local = prior_dt.astimezone(now.tzinfo)
            candidate = prior_local.replace(hour=self._rain_reset_hour, minute=0, second=0, microsecond=0)
            if candidate <= prior_local:
                candidate += timedelta(days=1)
            crossed_reset = candidate <= now
        except Exception:
            pass
        if crossed_reset:
            values["Rain"] = round(float(current), 3)
        elif current >= previous:
            values["Rain"] = round(float(current) - previous, 3)
        else:
            values["Rain"] = 0.0
        return now.isoformat()

    async def read(self) -> Observation:
        """Acquire one bounded HTTP snapshot in stable Sensorius storage units."""
        base_url = normalize_gateway_url(self.gateway_url)
        sensor_id = self.sensor_id
        if not sensor_id:
            raise EcowittError("Ecowitt gateway must be discovered before polling.")
        identity = (base_url, sensor_id)
        source = str(self.settings.get_setting("Ecowitt", "RAIN_SOURCE", "", reload_if_changed=True) or "")
        reset_hour = self.settings.get_setting("Ecowitt", "RAIN_RESET_HOUR", 0, reload_if_changed=True)
        rain_settings = (source, reset_hour)
        weather_ids = self.weather_sensor_ids
        inventory = []
        if identity != self._rain_config_identity or rain_settings != self._rain_settings:
            self._rain_config_identity = identity
            self._rain_settings = rain_settings
            self._rain_source = source if source in {"none", "traditional", "piezo"} else ""
            try:
                self._rain_reset_hour = max(0, min(23, int(reset_hour or 0)))
            except (TypeError, ValueError):
                self._rain_reset_hour = 0
            self._last_rain_config_refresh_mono = 0.0
        async with self._request_lock:
            async with httpx.AsyncClient(timeout=httpx.Timeout(REQUEST_TIMEOUT_SEC), follow_redirects=False) as client:
                live = await self._get_json(client, base_url, "get_livedata_info")
                self._status["battery_status"] = "UNKNOWN"
                try:
                    inventory = await self._read_inventory(client, base_url, self._inventory_pages)
                    self._annotate_inventory(inventory, live)
                    self._record_health(inventory, {}, base_url)
                    self._status["inventory"] = inventory
                except EcowittError:
                    if weather_ids is not None:
                        raise  # A stale channel registration could attribute data to the wrong sensor.
                    pass  # Optional health metadata must not interrupt weather readings.
                try:
                    network = await self._get_json(client, base_url, "get_network_info")
                    self._status["gateway_ip"] = gateway_ip_address(network, base_url)
                except EcowittError:
                    self._status["gateway_ip"] = gateway_ip_address({}, base_url)
                refresh_rain_config = (
                    self._rain_source not in {"none", "traditional", "piezo"}
                    or self._last_rain_config_refresh_mono <= 0.0
                    or time.monotonic() - self._last_rain_config_refresh_mono >= 86400.0
                )
                if refresh_rain_config:
                    try:
                        rain_totals = await self._get_json(client, base_url, "get_rain_totals")
                        if not isinstance(rain_totals, dict):
                            raise EcowittError("Gateway rain configuration schema is not supported.")
                        self._rain_source = rain_source_from_totals(rain_totals)
                        self._rain_reset_hour = rain_reset_hour_from_totals(rain_totals)
                        self._last_rain_config_refresh_mono = time.monotonic()
                        self._status["rain_config_error"] = ""
                    except EcowittError as exc:
                        self._status["rain_config_error"] = str(exc)
        if not isinstance(live, dict):
            raise EcowittError("Gateway live-data response schema is not supported.")
        if weather_ids is not None:
            live = filter_ecowitt_weather(live, inventory, weather_ids)
        elif isinstance(self.settings.get_setting("Ecowitt", "SOIL_SENSOR_IDS", None, reload_if_changed=True), list):
            live = {key: value for key, value in live.items() if key not in {"ch_soil", "ch_ec"}}
        # Unknown source must not select the wrong rain array during an outage.
        values = normalize_ecowitt_livedata(
            live, rain_source=self._rain_source or "none"
        )
        if not values and weather_ids is None and not self.soil_sensor_ids:
            raise EcowittError("Gateway returned no supported live sensor values.")
        self._status["last_gateway_success"] = datetime.now(timezone.utc).isoformat()
        now = datetime.now(timezone.utc)
        return Observation(
            source_id=f"ecowitt:{sensor_id}:{base_url}", observed_at=now, received_at=now,
            measurements=values,
            rain=RainPolicy(kind="daily" if self._rain_source != "none" else "none",
                            channel_id=self._rain_source or "none", reset_hour=self._rain_reset_hour),
        )

    def capabilities(self) -> tuple[ChannelCapability, ...]:
        """Declare live parser fields; inventory determines available channels."""
        from .sensor_modules.station_ecowitt import ECOWITT_GAUGE_CONFIG
        return (ChannelCapability("station", tuple(ECOWITT_GAUGE_CONFIG) + (
            "Temperature", "Temperature_F", "Rel-Humidity", "Humidity", "Ambient VPD",
            "Wind Speed", "Wind Direction", "Rain", "Light Intensity",
            "Gateway Temperature", "Gateway Temperature_F", "Gateway Rel-Humidity",
        )),)

    async def poll_once(self) -> bool:
        """Persist a normalized observation while retaining established rain behavior."""
        sensor_id = self.sensor_id
        observation = await self.read()
        current_source = f"ecowitt:{self.sensor_id}:{self.gateway_url.rstrip('/')}"
        if observation.source_id != current_source:
            return False
        values = observation.measurements
        if not values:
            self._status.update(state="online", label="Ecowitt gateway reachable. Waiting for weather data.",
                                last_error="", sensor_id=sensor_id, live_metric_count=0, live_metrics=[])
            await self._health.update(sensor_id, {"enabled": self.enabled, "station": {"reporting": False}})
            return False
        rain_timestamp = self._add_interval_rain(values, sensor_id)
        written = await persist_observation(self.data_logger, sensor_id, observation)
        if written is not True:
            raise EcowittError("Ecowitt readings could not be saved to the database.")
        if rain_timestamp is not None:
            self._last_rain_day = float(values["Rain Day"])
            self._last_rain_timestamp = rain_timestamp
        now = datetime.now(timezone.utc).isoformat()
        self._status.update({
            "state": "online",
            "label": "Receiving Ecowitt weather data",
            "last_accepted_reading": now,
            "last_error": "",
            "sensor_id": sensor_id,
            "live_metric_count": len(values),
            "live_metrics": sorted(values),
            "rain_source": self._rain_source,
        })
        self._last_reading_mono = time.monotonic()
        self._last_reading_source = observation.source_id
        await self._health.update(sensor_id, {"enabled": self.enabled, "station": {"reporting": True}})
        return True

    async def run(self) -> None:
        """Poll forever while allowing live settings changes."""
        while True:
            self._weather_poll_requested.clear()
            self._feed_watchdog()
            if not self.enabled or not self.gateway_url:
                self._status.update({"state": "disabled", "label": "Ecowitt integration disabled"})
                await self._health.update(self.sensor_id, self.status())
                await self._sleep_with_heartbeat(self.poll_interval_sec)
                continue
            try:
                async with self.configuration_lock:
                    if self.enabled and self.gateway_url:
                        self._weather_poll_requested.clear()
                        sensor_id = self.sensor_id
                        if sensor_id and self._migrated_sensor_id != sensor_id:
                            await asyncio.to_thread(migrate_ecowitt_display_defaults, sensor_id)
                            self._migrated_sensor_id = sensor_id
                        await self.poll_once()
                self._feed_watchdog()
            except Exception as exc:
                self._feed_watchdog(error=True)
                message = str(exc) if isinstance(exc, EcowittError) else "Ecowitt polling failed."
                self._status.update({"state": "offline", "label": "Ecowitt gateway unavailable", "last_error": message})
                await self._health.update(self.sensor_id, self.status())
                now_mono = time.monotonic()
                if now_mono - self._last_error_log_mono >= 300.0:
                    self._last_error_log_mono = now_mono
                    printDM(message, location=MODULE, level="warning")
            await self._sleep_with_heartbeat(self.poll_interval_sec)

    async def poll_soil_once(self) -> None:
        """Read the selected probes together and store each under its own sensor ID."""
        selected = self.soil_sensor_ids
        gateway_id, gateway_url = self.gateway_id, self.gateway_url
        if not self.enabled or not selected or not gateway_url or not re.fullmatch(r"ecowitt-[0-9a-f]{12}", gateway_id):
            return
        base_url = normalize_gateway_url(gateway_url)
        async with self._request_lock:
            async with httpx.AsyncClient(timeout=httpx.Timeout(REQUEST_TIMEOUT_SEC), follow_redirects=False) as client:
                inventory = await self._read_inventory(client, base_url, self._inventory_pages)
                live = await self._get_json(client, base_url, "get_livedata_info")
        if not isinstance(live, dict):
            raise EcowittError("Gateway live-data response schema is not supported.")
        if not self.enabled or (self.gateway_id, self.gateway_url) != (gateway_id, gateway_url):
            return
        probes, readings = self._annotate_inventory(inventory, live)
        self._status["inventory"] = inventory
        sampled_at = datetime.now(timezone.utc).isoformat()
        manager = SensorSettingsManager("sensor_settings")
        for probe in probes:
            probe_id = probe["id"]
            if not self.enabled or (self.gateway_id, self.gateway_url) != (gateway_id, gateway_url):
                return
            if probe_id not in selected or probe_id not in self.soil_sensor_ids or probe_id not in readings:
                continue
            sensor_id = ecowitt_device_id(probe_id)
            await asyncio.to_thread(_ensure_soil_settings, sensor_id, probe, manager)
            if not await asyncio.to_thread(self.data_logger.log_readings, sampled_at, sensor_id, readings[probe_id]):
                raise EcowittError("Ecowitt soil readings could not be saved to the database.")

    async def run_soil_sensors(self) -> None:
        """Poll soil on its own schedule while applying live gateway settings."""
        identity = None
        last_attempt = None
        while True:
            requested = self._soil_poll_requested.is_set()
            self._soil_poll_requested.clear()
            if self.supervisor:
                self.supervisor.feedthedogs(SOIL_TASK_NAME)
            current = (self.gateway_url, self.sensor_id, self.soil_sensor_ids) if self.enabled else None
            if current != identity:
                identity = current
                last_attempt = None
                self._status.pop("soil_error", None)
            if (current and all(current) and
                    (requested or last_attempt is None or time.monotonic() - last_attempt >= self.soil_interval_sec)):
                last_attempt = time.monotonic()
                try:
                    async with self.configuration_lock:
                        self._soil_poll_requested.clear()
                        await self.poll_soil_once()
                except Exception as exc:
                    message = str(exc) if isinstance(exc, EcowittError) else "Ecowitt soil polling failed."
                    self._status["soil_error"] = message
                    printDM(message, location=MODULE, level="warning")
                else:
                    self._status.pop("soil_error", None)
            await self._wait_for_poll(self._soil_poll_requested, 5)

    @property
    def smart_plug_interval_sec(self) -> int:
        """Return the independent 15–60 second plug polling interval."""
        from .saiEcowittSwitch import query_interval
        try:
            return query_interval(self.settings.get_setting(
                "Ecowitt", "SMART_PLUG_INTERVAL_SEC", 30, reload_if_changed=True))
        except EcowittError:
            return 30

    def smart_plug_status(self) -> list[dict]:
        """Return saved device identities enriched with confirmed runtime status."""
        try:
            plugs = json.loads(str(self.settings.get_setting(
                "Ecowitt", "SMART_PLUGS_JSON", "[]", reload_if_changed=True) or "[]"))
        except (ValueError, TypeError):
            plugs = []
        if not isinstance(plugs, list):
            return []
        result = []
        for plug in plugs:
            if not isinstance(plug, dict) or type(plug.get("id")) is not int:
                continue
            row = {**plug, "online": False}
            sid = ecowitt_device_id(plug['id'])
            ctrl = self.switch_controllers.get(sid)
            if ctrl and ctrl.selected:
                row.update(online=ctrl.available, state=ctrl.get_state(ctrl.get_switch_names()[0])
                           if ctrl.confirmed else None, error=ctrl.last_error)
            result.append(row)
        return result

    async def activate_smart_plugs(self) -> None:
        """Attach saved plugs to the live dashboard and shared automation monitors."""
        from .saiEcowittSwitch import EcowittSwitchController
        from .saiSwitch import build_switch_controller
        from .saiSwitchSettingsManager import SwitchSettingsManager
        manager = SwitchSettingsManager("switch_settings")
        ids = await asyncio.to_thread(manager.list_switches)
        for sid in ids:
            doc = await asyncio.to_thread(manager.load, sid)
            sw = (doc or {}).get("Switch", {})
            if sw.get("TYPE") != "ecowitt":
                continue
            ctrl = self.switch_controllers.get(sid)
            if ctrl is None:
                ctrl = build_switch_controller(switch_settings=doc, supervisor=self.supervisor,
                                               data_logger=self.data_logger,
                                               dashboard_broadcast=self.dashboard_broadcast)
                self.switch_controllers[sid] = ctrl
                if self.supervisor:
                    self.supervisor.add(ctrl.run_controladora_monitor, ctrl.sensor,
                                        name=f"{sid} Controladora Monitor",
                                        fatal_on_timeout=False, fatal_on_error=False)
            if isinstance(ctrl, EcowittSwitchController):
                ctrl.service = self

    async def run_smart_plugs(self) -> None:
        """Poll saved plugs independently of the weather retrieval interval."""
        from .saiEcowittSwitch import IOT_TASK_NAME
        while True:
            self._plug_poll_requested.clear()
            if self.enabled:
                for ctrl in list(self.switch_controllers.values()):
                    if getattr(ctrl, "is_ecowitt", False) and ctrl.selected:
                        if self.supervisor:
                            self.supervisor.feedthedogs(IOT_TASK_NAME)
                        await ctrl.poll_status()
            remaining = self.smart_plug_interval_sec
            while remaining > 0 and not self._plug_poll_requested.is_set():
                if self.supervisor:
                    self.supervisor.feedthedogs(IOT_TASK_NAME)
                chunk = min(5, remaining)
                await self._wait_for_poll(self._plug_poll_requested, chunk)
                remaining -= chunk
