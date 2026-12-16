"""Read and configure a Universal Weather Node over its REST interface.

The adapter converts firmware-reported units to Sensorius storage units and
keeps unauthenticated weather reads separate from Digest-authenticated writes.
"""

import math
from enum import Enum
from urllib.parse import urlsplit, urlunsplit

import httpx

from ..weather_adapters.metrics import derive_outdoor_air_metrics


MIN_CYCLE_SEC = 10
MAX_CYCLE_SEC = 600
UNIT_SYSTEMS = {"metric": "0", "imperial": "1"}
_WIND_TO_MPH = {"mph": 1.0, "m/s": 2.2369362921, "km/h": 0.6213711922}
_PRESSURE_TO_HPA = {"hPa": 1.0, "inHg": 33.8638866667}
_RAIN_TO_INCHES = {"in": 1.0, "mm": 1 / 25.4}


class UWNErrorCode(Enum):
    """Fixed messages for UWN errors shown to an operator."""

    INVALID_URL = "Enter a valid Universal Weather Node URL."
    BASE_URL_REQUIRED = "Use the node's HTTP or HTTPS base URL without credentials, a path, or a query."
    READ_FAILED = "Could not read UWN data. Check the node URL and connection."
    INVALID_JSON = "The node did not return valid UWN JSON."
    UNSUPPORTED_API = "The node did not report a supported UWN API version."
    INCOMPLETE_INFO = "The node returned an incomplete UWN device description."
    INVALID_REPORTED_CYCLE = "The node reported an invalid measurement cycle."
    INVALID_CYCLE = "Measurement cycle must be a whole number from 10 to 600 seconds."
    INVALID_UNITS = "Select Metric or Imperial units."
    PASSWORD_REQUIRED = "Enter the node's admin password to change its settings."
    SETTINGS_REQUEST_UNCONFIRMED = "The node did not confirm the settings request. Check its current settings before retrying."
    LOGIN_REJECTED = "The node rejected the admin login. Check its password and web settings."
    SETTINGS_REJECTED = "The node rejected the settings. Check its current configuration."
    SETTINGS_UNCONFIRMED = "The node did not confirm both settings. Check its current configuration."
    ID_IN_USE = "A selected UWN ID is already assigned to another sensor."
    INVALID_ENABLED = "Select whether to enable UWN polling."
    INVALID_POLL_INTERVAL = "Data retrieval interval must be a whole number from 5 to 3600 seconds."
    NO_SENSOR_SELECTION = "Select at least one discovered UWN sensor."
    INVALID_SENSOR_ID = "A selected UWN sensor has an invalid internal ID."
    SENSOR_MISSING = "A selected sensor is missing. Find UWN sensors again before saving."
    DUPLICATE_SUFFIX = "Selected sensors have the same six-character ID. Select only one of them."
    DATABASE_WRITE_FAILED = "UWN readings could not be saved to the database."


class UWNError(ValueError):
    """A UWN request or response failure with a stable reason."""

    def __init__(self, code: UWNErrorCode):
        super().__init__(code.value)
        self.code = code


def public_uwn_error(error: UWNError) -> str:
    """Select a fixed public message without serializing exception details."""
    for code in UWNErrorCode:
        if error.code is code:
            return code.value
    return "UWN operation failed. Check the Sensorius log."


def normalize_node_url(value: object) -> str:
    """Accept a base HTTP(S) URL with an optional port and no embedded credentials."""
    raw = value.strip() if isinstance(value, str) else ""
    if not raw or any(char.isspace() or ord(char) < 32 for char in raw) or "\\" in raw:
        raise UWNError(UWNErrorCode.INVALID_URL)
    try:
        url = urlsplit(raw)
        valid_port = url.port is None or url.port > 0
    except ValueError as exc:
        raise UWNError(UWNErrorCode.INVALID_URL) from exc
    if (url.scheme not in {"http", "https"} or not url.hostname or url.username is not None
            or not valid_port or url.path not in {"", "/"} or "?" in raw or "#" in raw):
        raise UWNError(UWNErrorCode.BASE_URL_REQUIRED)
    return urlunsplit((url.scheme, url.netloc, "", "", ""))


def _number(value: object) -> float | None:
    if type(value) in {int, float}:
        try:
            number = float(value)
        except OverflowError:
            return None
        if math.isfinite(number):
            return number
    return None


def _rain_inches(value: object, unit: object) -> float | None:
    number = _number(value)
    factor = _RAIN_TO_INCHES.get(str(unit))
    return number * factor if number is not None and number >= 0 and factor is not None else None


def parse_measurements(data: dict, units: dict) -> dict[str, float]:
    """Normalize available UWN radio readings without filling missing fields."""
    result = {}
    temperature_unit = data.get("tempUnit", units.get("temp"))
    temp = _number(data.get("temp"))
    if temp is not None and temperature_unit in ("C", "F"):
        celsius = temp if temperature_unit == "C" else (temp - 32) / 1.8
        result["Temperature"] = round(celsius, 2)
        result["Temperature_F"] = round(celsius * 1.8 + 32, 1)

    for field, metric, max_value in (
        ("humidityPct", "Rel-Humidity", 100), ("windDirDeg", "Wind Direction", 360),
        ("uvIndex", "UV Index", math.inf), ("lightLux", "Light Intensity", math.inf),
        ("solarWm2", "Solar Radiation", math.inf), ("soilMoisturePct", "Soil Moisture", 100),
        ("leafWetnessPct", "Leaf Wetness", 100), ("lightningToday", "Lightning Count", math.inf),
        ("pm1", "PM1", math.inf), ("pm25", "PM2.5", math.inf), ("pm4", "PM4", math.inf),
        ("pm10", "PM10", math.inf), ("co2Ppm", "CO2", math.inf),
    ):
        value = _number(data.get(field))
        if value is not None and 0 <= value <= max_value:
            result[metric] = value % 360 if field == "windDirDeg" else value

    for field, metric, unit_field, quantity, factors in (
        ("windSpeed", "Wind Speed", "windUnit", "wind", _WIND_TO_MPH),
        ("windGust", "Wind Gust", "windUnit", "wind", _WIND_TO_MPH),
        ("pressure", "Absolute Baro-Pressure", "pressureUnit", "pressure", _PRESSURE_TO_HPA),
    ):
        value = _number(data.get(field))
        factor = factors.get(str(data.get(unit_field, units.get(quantity))))
        if value is not None and value >= 0 and factor is not None and math.isfinite(value * factor):
            result[metric] = value * factor

    rain_unit = data.get("rainUnit", units.get("rain"))
    for field, metric in (("rainToday", "Rain Day"), ("rainTotal", "Rain Total")):
        value = _rain_inches(data.get(field), rain_unit)
        if value is not None:
            result[metric] = value
    for field, metric, scale in (
        ("conductivityUsCm", "Soil EC", 0.001), ("lightningDistKm", "Lightning Distance", 0.6213711922),
    ):
        value = _number(data.get(field))
        if value is not None and value >= 0:
            result[metric] = value * scale
    if isinstance(data.get("leak"), bool):
        result["Leak Status"] = float(data["leak"])
    derive_outdoor_air_metrics(result)
    return result


class UniversalWeatherNodeClient:
    """Use the documented version-one endpoints of a single UWN device."""

    def __init__(self, client: httpx.AsyncClient, base_url: str):
        self.client = client
        self.base_url = base_url

    async def _read(self, endpoint: str) -> dict:
        try:
            response = await self.client.get(f"{self.base_url}/api/{endpoint}")
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise UWNError(UWNErrorCode.READ_FAILED) from exc
        try:
            payload = response.json()
        except ValueError as exc:
            raise UWNError(UWNErrorCode.INVALID_JSON) from exc
        if not isinstance(payload, dict) or type(payload.get("apiVersion")) is not int or payload["apiVersion"] != 1:
            raise UWNError(UWNErrorCode.UNSUPPORTED_API)
        return payload

    async def info(self) -> dict:
        """Read and validate the device description."""
        info = await self._read("info")
        if not all(isinstance(info.get(key), dict) for key in ("device", "firmware", "measurement", "units")):
            raise UWNError(UWNErrorCode.INCOMPLETE_INFO)
        cycle = info["measurement"].get("cycleSec")
        if type(cycle) is not int or not MIN_CYCLE_SEC <= cycle <= MAX_CYCLE_SEC:
            raise UWNError(UWNErrorCode.INVALID_REPORTED_CYCLE)
        return info

    async def data(self) -> dict:
        """Read the latest completed UWN measurement cycle."""
        return await self._read("data")

    async def configure(self, *, password: str, cycle_sec: int, unit_system: str) -> dict:
        """Apply live cycle and unit settings and verify them through the read API."""
        if type(cycle_sec) is not int or not MIN_CYCLE_SEC <= cycle_sec <= MAX_CYCLE_SEC:
            raise UWNError(UWNErrorCode.INVALID_CYCLE)
        if not isinstance(unit_system, str) or unit_system not in UNIT_SYSTEMS:
            raise UWNError(UWNErrorCode.INVALID_UNITS)
        if not isinstance(password, str) or not password:
            raise UWNError(UWNErrorCode.PASSWORD_REQUIRED)
        try:
            response = await self.client.post(
                f"{self.base_url}/api/settings", auth=httpx.DigestAuth("admin", password),
                data={"form": "1", "measuresec": str(cycle_sec), "unitsys": UNIT_SYSTEMS[unit_system]},
            )
        except httpx.HTTPError as exc:
            raise UWNError(UWNErrorCode.SETTINGS_REQUEST_UNCONFIRMED) from exc
        if response.status_code in {401, 403}:
            raise UWNError(UWNErrorCode.LOGIN_REJECTED)
        if response.status_code not in {200, 303}:
            raise UWNError(UWNErrorCode.SETTINGS_REJECTED)
        info = await self.info()
        if info["measurement"]["cycleSec"] != cycle_sec or info["units"].get("system") != unit_system:
            raise UWNError(UWNErrorCode.SETTINGS_UNCONFIRMED)
        return info
