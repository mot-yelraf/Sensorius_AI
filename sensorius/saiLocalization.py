"""Resolve interface language and regional formatting for each viewer.

The installation stores a language mode. In System mode the web request supplies
the display preferences, independently of the hub timezone and measurement units.
"""

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

DEFAULT_LOCALE = "en-US"
LANGUAGE_MODES = ("system", "english")
CATALOGS = {
    "ar": "ar",
    "de": "de-DE",
    "es": "es-419",
    "fr": "fr-CA",
    "hi": "hi-IN",
    "it": "it-IT",
    "ja": "ja-JP",
    "nl": "nl-NL",
    "pl": "pl-PL",
    "pt": "pt-BR",
    "uk": "uk-UA",
    "zh": "zh-Hans-CN",
}
_CATALOG_PATH = Path(__file__).resolve().parents[1] / "ui_static" / "locales"
_PREFERENCE = re.compile(
    r"(?P<language>[a-z]{2,8})(?:-(?P<script>[a-z]{4}))?"
    r"(?:-(?P<region>[a-z]{2}|[0-9]{3}))?"
    r"(?:\s*;\s*q=(?P<quality>0(?:\.[0-9]{0,3})?|1(?:\.0{0,3})?))?",
    re.IGNORECASE | re.ASCII,
)


@lru_cache
def _catalog(language: str) -> dict[str, str]:
    if language == DEFAULT_LOCALE:
        return {}
    return json.loads((_CATALOG_PATH / f"{language}.json").read_text(encoding="utf-8"))


@dataclass(frozen=True)
class DisplayLocale:
    """A bundled interface catalog and a regional formatting preference."""

    language: str = DEFAULT_LOCALE
    region: str = DEFAULT_LOCALE

    @property
    def direction(self) -> str:
        """Return the reading direction of the interface catalog."""
        return "rtl" if self.language == "ar" else "ltr"

    def translate(self, message: str, **values: object) -> str:
        """Translate a complete message using English as the fallback."""
        translated = _catalog(self.language).get(message, message)
        return translated.format(**values) if values else translated

    def short_label(self, message: str) -> str:
        """Use a catalog’s shorter label when space and context allow it."""
        messages = _catalog(self.language)
        return messages.get(f"{message} (short)", messages.get(message, message))

    def bootstrap(self) -> dict:
        """Supply shared messages and regional preferences to browser assets."""
        return {"region": self.region, "messages": _catalog(self.language)}

    def headers(self) -> dict[str, str]:
        """Return the HTTP headers for request-local HTML."""
        return {"Content-Language": self.language, "Vary": "Accept-Language"}


def normalize_language_mode(value: object) -> str:
    """Return the mode to use for existing or newly seeded installations."""
    return value if value in LANGUAGE_MODES else "system"


def resolve_display_locale(mode: str, accept_language: str) -> DisplayLocale:
    """Use the highest-priority concrete browser preference in System mode."""
    if normalize_language_mode(mode) == "english":
        return DisplayLocale()
    preferences = []
    for item in accept_language.split(","):
        match = _PREFERENCE.fullmatch(item.strip())
        if match and (quality := float(match["quality"] or 1)) > 0:
            preferences.append((quality, match))
    if not preferences:
        return DisplayLocale()

    _, preference = max(preferences, key=lambda item: item[0])
    base = preference["language"].lower()
    script = (preference["script"] or "").title()
    region = (preference["region"] or "").upper()
    language = CATALOGS.get(base, DEFAULT_LOCALE)
    if base == "zh" and (script == "Hant" or (not script and region in {"HK", "MO", "TW"})):
        language = DEFAULT_LOCALE
    if region or script:
        formatting_tag = "-".join(part for part in (base, script, region) if part)
    else:
        formatting_tag = language
    return DisplayLocale(language, formatting_tag)
