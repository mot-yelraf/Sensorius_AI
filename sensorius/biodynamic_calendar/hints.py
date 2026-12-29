"""Generate biodynamic planting and day-hint guidance.

Hint selection combines daily calendar attributes into concise explanatory
lines while keeping the result deterministic for identical inputs.
"""

from __future__ import annotations

from datetime import date, datetime
import math
import re

from .garden import GardenDay
from .summary_messages import SummaryMessage as Message, SummaryValue as Value


LEGACY_GROUNDING_REMINDER = "Suggestion: prioritize actual plant health, irrigation status, weather, and disease pressure over calendar timing."
_GROUNDING_REMINDER = "Suggestion: Check plant health, irrigation, weather, and disease pressure before following calendar timing."
_PLANT_PART_LABELS = {
    "root": "Root",
    "roots": "Root",
    "leaf": "Leaf",
    "leaves": "Leaf",
    "leafy": "Leaf",
    "flower": "Flower",
    "flowers": "Flower",
    "fruit": "Fruit",
    "fruits": "Fruit",
    "seed": "Fruit",
    "seeds": "Fruit",
}
_COMMON_PLANT_PART_TERMS = {
    "arugula": "Leaf",
    "basil": "Leaf",
    "beet": "Root",
    "broccoli": "Flower",
    "cabbage": "Leaf",
    "carrot": "Root",
    "cauliflower": "Flower",
    "celery": "Leaf",
    "chard": "Leaf",
    "cilantro": "Leaf",
    "cucumber": "Fruit",
    "dill": "Leaf",
    "eggplant": "Fruit",
    "garlic": "Root",
    "kale": "Leaf",
    "lavender": "Flower",
    "lettuce": "Leaf",
    "melon": "Fruit",
    "onion": "Root",
    "parsley": "Leaf",
    "pea": "Fruit",
    "pepper": "Fruit",
    "peppermint": "Leaf",
    "potato": "Root",
    "potatoes": "Root",
    "radish": "Root",
    "spinach": "Leaf",
    "squash": "Fruit",
    "tomato": "Fruit",
    "tomatoes": "Fruit",
    "turnip": "Root",
    "zucchini": "Fruit",
}


def _normalize_crop_stage(crop_stage: str | None) -> str:
    stage = str(crop_stage or "general").strip().lower()
    return stage if stage in {"immature", "seedling", "veg", "maturing", "mature", "harvest", "general"} else "general"


def _truthy(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    if isinstance(value, (int, float)):
        return value != 0
    return str(value).strip().lower() in {"1", "true", "yes", "y", "on", "stress", "stressed"}


def _safe_float(value: object) -> float | None:
    try:
        out = float(value)
    except Exception:
        return None
    return out if math.isfinite(out) else None


def _safe_int(value: object, default: int = 0) -> int:
    try:
        out = int(float(str(value).strip()))
    except Exception:
        return default
    return out


def _parse_iso_date(value: object) -> date | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.strptime(text[:10], "%Y-%m-%d").date()
    except Exception:
        return None


def _normalize_plant_part_label(value: object) -> str:
    text = str(value or "").strip().lower()
    if not text:
        return ""
    for word in re.findall(r"\b\w+\b", text):
        if word in _PLANT_PART_LABELS:
            return _PLANT_PART_LABELS[word]
        if word == "fruiting":
            return "Fruit"
    return ""


def _planting_label(planting: dict[str, object]) -> str:
    name = str(planting.get("name") or planting.get("plant") or planting.get("crop") or "Unnamed planting").strip()
    variety = str(planting.get("variety") or "").strip()
    if variety and variety.lower() not in name.lower():
        return f"{name} ({variety})"
    return name


def _planting_part(planting: dict[str, object]) -> str:
    for key in ("plant_part", "biodynamic_part", "part"):
        explicit = _normalize_plant_part_label(planting.get(key))
        if explicit:
            return explicit
    for key in ("name", "plant", "crop", "plant_type", "type", "variety"):
        identity = planting.get(key)
        if key in {"plant_type", "type"}:
            part = _normalize_plant_part_label(identity)
            if part:
                return part
        for word in re.findall(r"\b\w+\b", str(identity or "").lower()):
            part = _COMMON_PLANT_PART_TERMS.get(word) or _COMMON_PLANT_PART_TERMS.get(word.removesuffix("s"))
            if part:
                return part
    return ""


def _planting_method(planting: dict[str, object]) -> str:
    method = str(planting.get("start_method") or planting.get("method") or planting.get("started_as") or "").strip().lower()
    if "transplant" in method:
        return "transplant"
    if "seed" in method or "sow" in method:
        return "seed"
    return "start"


def _is_cannabis_planting(planting: dict[str, object]) -> bool:
    haystack = " ".join(
        str(planting.get(key) or "")
        for key in ("name", "plant", "crop", "variety", "plant_type", "type")
    ).lower()
    return bool({"cannabis", "hemp", "marijuana", "marihuana"}.intersection(re.findall(r"\b\w+\b", haystack)))


def _planting_stage_for_day(planting: dict[str, object], target_date: date) -> str:
    schedule = planting.get("stage_schedule")
    if isinstance(schedule, dict) and schedule:
        for stage, window in schedule.items():
            if not isinstance(window, dict):
                continue
            first = _parse_iso_date(window.get("start"))
            last = _parse_iso_date(window.get("end"))
            if first is not None and last is not None and first <= target_date < last:
                return stage if stage in {"seedling", "immature", "mature", "harvest"} else "general"
        return "general"
    start = _parse_iso_date(planting.get("start_date"))
    harvest = _parse_iso_date(planting.get("expected_harvest_date") or planting.get("harvest_date"))
    harvest_window = max(0, min(_safe_int(planting.get("harvest_window_days"), 3), 60))
    if start is not None and target_date < start:
        return "general"
    if harvest is not None:
        days_to_harvest = (harvest - target_date).days
        if -harvest_window <= days_to_harvest <= 0:
            return "harvest"
        if days_to_harvest < -harvest_window:
            return "mature"
    if start is None:
        return "general"
    days_since_start = (target_date - start).days
    if _is_cannabis_planting(planting):
        immature_days = 21 if _planting_method(planting) == "seed" else 14
        return "immature" if days_since_start <= immature_days else "mature"
    seedling_days = 21 if _planting_method(planting) == "seed" else 10
    if days_since_start <= seedling_days:
        return "seedling"
    if harvest is not None and harvest > start:
        progress = days_since_start / max(1, (harvest - start).days)
        if progress >= 0.78:
            return "maturing"
    return "veg"


def _planting_entries_for_day(plantings: list[dict[str, object]] | None, target_date: date) -> list[dict[str, object]]:
    if not isinstance(plantings, list):
        return []
    entries: list[dict[str, object]] = []
    for idx, planting in enumerate(plantings):
        if not isinstance(planting, dict):
            continue
        start = _parse_iso_date(planting.get("start_date"))
        harvest = _parse_iso_date(planting.get("expected_harvest_date") or planting.get("harvest_date"))
        if start is None and harvest is None:
            continue
        priority = 999
        reason = ""
        days_from_start: int | None = None
        days_to_harvest: int | None = None
        if start is not None:
            days_from_start = (target_date - start).days
            if days_from_start == 0:
                priority, reason = 0, "start_due"
            elif -7 <= days_from_start < 0:
                priority, reason = 30 + abs(days_from_start), "upcoming_start"
            elif 0 < days_from_start <= 21:
                priority, reason = 40 + days_from_start, "recent_start"
        if harvest is not None:
            days_to_harvest = (harvest - target_date).days
            harvest_window = max(0, min(_safe_int(planting.get("harvest_window_days"), 3), 60))
            if days_to_harvest == 0 and priority > 0:
                priority, reason = 0, "harvest_due"
            elif 0 < days_to_harvest <= 14 and 10 + days_to_harvest < priority:
                priority, reason = 10 + days_to_harvest, "upcoming_harvest"
            elif -harvest_window <= days_to_harvest < 0 and 15 + abs(days_to_harvest) < priority:
                priority, reason = 15 + abs(days_to_harvest), "harvest_window"
        if reason == "" and start is not None and start <= target_date and (harvest is None or target_date <= harvest):
            priority, reason = 80, "active"
        if reason == "":
            continue
        entries.append(
            {
                "planting": planting,
                "start": start,
                "harvest": harvest,
                "priority": priority,
                "reason": reason,
                "days_from_start": days_from_start,
                "days_to_harvest": days_to_harvest,
                "stage": _planting_stage_for_day(planting, target_date),
                "part": _planting_part(planting),
                "method": _planting_method(planting),
                "index": idx,
            }
        )
    return sorted(entries, key=lambda row: (int(row["priority"]), int(row["index"])))


def _days_away_phrase(days: int | None, *, past: str) -> str | Message | Value:
    if days is None:
        return ""
    if days == 0:
        return Value("label", "today")
    count = abs(days)
    if days > 0:
        text = "in {days} day" if count == 1 else "in {days} days"
    elif past == "ago":
        text = "{days} day ago" if count == 1 else "{days} days ago"
    else:
        text = "{days} day past expected harvest" if count == 1 else "{days} days past expected harvest"
    return Message(text, days=Value("number", count))


_REST_EVENTS = {"lunar_node": "Lunar node", "perigee": "Perigee"}
_FOCUS_SUGGESTIONS = {
    "root": "Check root crops for harvest readiness and inspect the soil before cultivation.",
    "leaf": "Check soil moisture and look for leaf damage before tending greens.",
    "flower": "Check which blooms are ready to pick and look for pollinator activity.",
    "fruit": "Check fruit for ripeness and save seed only when it is mature.",
}
_PLANNING_SUGGESTIONS = {
    "root": "Check stored root crops or plan beds for a later planting.",
    "leaf": "Check established greens under cover or plan a later sowing.",
    "flower": "Check plants under cover or plan flowers for a later planting.",
    "fruit": "Check stored fruit or sort saved seed.",
}
_CONDITIONAL_FRUIT = "If your fruiting crops are producing, check for ripeness and save seed only when mature."


SEASONAL_FROST_CAUTION = "Caution: Within your typical frost season. Check local conditions, protect tender plants, and wait to sow or transplant tender crops outdoors if frost threatens."
UNKNOWN_FROST_CAUTION = "Caution: Overnight frost risk unknown. Check local conditions before planting outdoors."


_STAGE_HINTS = {
    "root": {
        "immature": "suitable for immature-stage establishment checks, gentle irrigation review, and avoiding unnecessary root disturbance.",
        "seedling": "suitable for transplant timing, root establishment checks, and gentle media moisture review.",
        "veg": "suitable for soil cultivation, root-zone feeding, compost teas, and drainage checks.",
        "maturing": "suitable for stabilizing irrigation and avoiding unnecessary root disturbance.",
        "mature": "suitable for root crop harvest, storage checks, and restrained soil work.",
        "harvest": "suitable for root crop lifting, curing, sorting, and storage preparation.",
    },
    "leaf": {
        "immature": "suitable for immature-stage establishment checks, moisture consistency, and early leaf health review.",
        "seedling": "suitable for moisture consistency, gentle hardening, and early leaf health checks.",
        "veg": "suitable for leafy growth support, irrigation tuning, foliar feeding, and canopy inspection.",
        "maturing": "suitable for maintaining canopy function without pushing excess soft growth.",
        "mature": "suitable for leafy harvest, quality checks, and disease scouting.",
        "harvest": "suitable for harvesting leafy greens and herbs when freshness is the priority.",
    },
    "flower": {
        "immature": "suitable for immature-stage establishment checks and structure observation; avoid forcing flower-stage decisions too early.",
        "seedling": "suitable for observing early vigor; avoid forcing bloom too early.",
        "veg": "suitable for pruning, trellising, airflow work, and pre-flower structure.",
        "maturing": "suitable for bloom support, pollinator observation, and gentle flower-stage inputs.",
        "mature": "suitable for flower harvest, aroma checks, seed-set observation, and pollination review.",
        "harvest": "suitable for harvesting flowers, herbs, and aromatic crops for quality.",
    },
    "fruit": {
        "immature": "suitable for immature-stage establishment checks, early vigor observation, and gentle training only if plants are stable.",
        "seedling": "suitable for planning fruiting crop placement and checking early vigor.",
        "veg": "suitable for training fruiting plants, trellising, and balanced feeding.",
        "maturing": "suitable for fruit set checks, ripening support, and avoiding stress swings.",
        "mature": "suitable for fruit harvest, seed saving, ripeness checks, and quality assessment.",
        "harvest": "suitable for fruit, seed, and grain harvest when flavor and storage quality matter.",
    },
}


def _focus_activity(part: str, stage: str, garden: GardenDay | None, planning: bool) -> str:
    if stage in _STAGE_HINTS[part]:
        return _STAGE_HINTS[part][stage]
    if planning:
        return _PLANNING_SUGGESTIONS[part]
    if garden is not None and part == "fruit":
        return _CONDITIONAL_FRUIT
    return _FOCUS_SUGGESTIONS[part]


def _clock_window(segment: dict[str, object]) -> Message:
    return Message("{start} to {end}", start=Value("clock", str(segment["start"])),
                   end=Value("clock", str(segment["end"])))


def _timed_rows(day: dict, key: str) -> list[dict[str, object]]:
    rows = day.get(key)
    if not isinstance(rows, list):
        return []
    return [
        row for row in rows
        if isinstance(row, dict) and row.get("start") and row.get("end") and row["start"] != row["end"]
    ]


def _rest_messages(day: dict, segments: list[dict[str, object]]) -> list[Message]:
    events = _timed_rows(day, "lunar_events")
    messages = []
    for kind, label in _REST_EVENTS.items():
        windows = [event for event in events if event.get("type") == kind]
        if not windows:
            windows = [row for row in segments if row.get("kind") == "off" and row.get("off_kind") == kind]
        if windows:
            messages.extend(Message(
                "Caution: Traditional Rest period ({event}): {window}. Defer optional sowing during this window.",
                event=Value("label", label), window=_clock_window(window),
            ) for window in windows)
        elif _truthy(day.get(kind)):
            messages.append(Message(
                "Caution: Traditional Rest period ({event}). Check the calendar before optional sowing.",
                event=Value("label", label),
            ))
    return messages


def _planting_alignment(
    day_part: str, planting_part: str, windows: list[dict[str, object]], has_segments: bool,
) -> Message:
    if not planting_part:
        return Message("Use the configured crop timing as the practical anchor.")
    if has_segments or day_part == "rest":
        matching = [
            _clock_window(row) for row in windows
            if str(row["plant_part"]).lower() == planting_part.lower()
        ]
        if matching:
            return Message("{part} focus window: {windows}.",
                           part=Value("label", planting_part), windows=matching)
        return Message("No {part} focus window on this date.", part=Value("label", planting_part))
    if day_part not in _FOCUS_SUGGESTIONS:
        return Message("Use the configured crop timing as the practical anchor.")
    if planting_part.lower() == day_part:
        return Message("{part} focus aligns with this {day} day.",
                       part=Value("label", planting_part), day=Value("label", day_part.title()))
    return Message("{part} focus does not match this {day} day; use plant health and schedule pressure first.",
                   part=Value("label", planting_part), day=Value("label", day_part.title()))


def _planting_hint_messages(
    day: dict[str, object],
    plantings: list[dict[str, object]] | None,
    windows: list[dict[str, object]],
    has_segments: bool,
) -> list[str | Message]:
    target_date = _parse_iso_date(day.get("date"))
    if target_date is None:
        return []
    configured = [row for row in (plantings or []) if isinstance(row, dict)]
    if not configured:
        return []
    entries = _planting_entries_for_day(plantings, target_date)
    if not entries:
        return ["Plant Plan: no configured seed, transplant, or harvest dates are close to the selected day."]

    day_part = str(day.get("dominant_plant_part") or "").strip().lower()
    lines: list[str | Message] = []
    display_count = max(5, sum(entry["priority"] == 0 for entry in entries))
    for entry in entries[:display_count]:
        planting = entry["planting"]
        label = _planting_label(planting)
        action = {"transplant": "transplant", "seed": "sow"}.get(entry["method"], "start")
        part = str(entry.get("part") or "")
        alignment = _planting_alignment(day_part, part, windows, has_segments)
        reason = str(entry.get("reason") or "")
        days_from_start = entry.get("days_from_start") if isinstance(entry.get("days_from_start"), int) else None
        days_to_harvest = entry.get("days_to_harvest") if isinstance(entry.get("days_to_harvest"), int) else None
        if reason in {"start_due", "harvest_due"}:
            if reason == "start_due":
                lines.append(Message("Plant Plan: Scheduled for this date: {action} {plant}. {alignment}",
                                     action=Value("label", action), plant=label, alignment=alignment))
            if days_to_harvest == 0:
                lines.append(Message(
                    "Plant Plan: {plant} reaches its expected harvest date on the selected day. Check ripeness before picking. {alignment}",
                    plant=label, alignment=alignment,
                ))
        elif reason == "upcoming_start":
            days_until_start = abs(days_from_start) if days_from_start is not None else None
            phrase = _days_away_phrase(days_until_start, past="ago")
            lines.append(Message(
                "Plant Plan: {plant} is scheduled to {action} {when}; use this day for bed, media, label, and water planning.",
                plant=label, action=Value("label", action), when=phrase,
            ))
        elif reason == "recent_start":
            days_since_start = max(0, days_from_start) if days_from_start is not None else None
            phrase = Message(
                "{days} day ago" if days_since_start == 1 else "{days} days ago",
                days=Value("number", days_since_start),
            ) if days_since_start is not None else Value("label", "recently")
            stage = str(entry.get("stage") or "")
            stage_note = ""
            if stage != "general":
                stage_template = " and is in {stage} stage" if planting.get("stage_schedule") else " (estimated stage: {stage})"
                stage_note = Message(stage_template, stage=Value("label", stage))
            lines.append(Message(
                "Plant Plan: {plant} was started {when}{stage}; check establishment, moisture consistency, and early vigor. {alignment}",
                plant=label, when=phrase, stage=stage_note, alignment=alignment,
            ))
        elif reason == "upcoming_harvest":
            phrase = _days_away_phrase(days_to_harvest, past="ago")
            lines.append(Message(
                "Plant Plan: {plant} has an expected harvest {when}. Check ripeness before picking.",
                plant=label, when=phrase,
            ))
        elif reason == "harvest_window":
            phrase = _days_away_phrase(days_to_harvest, past="past expected harvest")
            lines.append(Message(
                "Plant Plan: {plant} is {when}; inspect maturity and quality before waiting for a better calendar window.",
                plant=label, when=phrase,
            ))
        else:
            stage = str(entry.get("stage") or "general")
            stage_template = (
                "Plant Plan: {plant} is in {stage} stage. {alignment}" if planting.get("stage_schedule")
                else "Plant Plan: {plant} (estimated stage: {stage}). {alignment}"
            )
            lines.append(Message(stage_template, plant=label, stage=Value("label", stage), alignment=alignment))

        location = str(planting.get("location") or planting.get("bed") or "").strip()
        attributes = str(planting.get("attributes") or planting.get("notes") or "").strip()
        details = "; ".join(part for part in (f"location: {location}" if location else "", attributes) if part)
        if details:
            lines.append(Message("Plant Attributes: {plant}: {details}", plant=label, details=details[:180]))
    if len(entries) > display_count:
        lines.append(Message("Plant Plan: {count} additional configured plantings are near this date.",
                             count=Value("number", len(entries) - display_count)))
    return lines


def get_hint_lines_for_day(
    day: dict | None,
    crop_stage: str | None = None,
    plant_state: dict | None = None,
    plantings: list[dict[str, object]] | None = None,
    *,
    garden: GardenDay | None = None,
) -> list[str]:
    """Return concise English planting guidance for one biodynamic day record."""
    return list(map(str, _hint_messages_for_day(day, crop_stage, plant_state, plantings, garden=garden)))


def _hint_messages_for_day(
    day: dict | None,
    crop_stage: str | None = None,
    plant_state: dict | None = None,
    plantings: list[dict[str, object]] | None = None,
    *,
    garden: GardenDay | None = None,
) -> list[str | Message]:
    lines: list[str | Message] = ["Biodynamic Hints"]
    if not isinstance(day, dict):
        lines.append("Suggestion: no biodynamic hint available for this day.")
        return lines

    part = str(day.get("dominant_plant_part") or "").strip().lower()
    segments = _timed_rows(day, "segments")
    focus_windows = [
        row for row in segments
        if row.get("kind") != "off" and str(row.get("plant_part") or "").lower() in _FOCUS_SUGGESTIONS
    ]
    lines.extend(_rest_messages(day, segments))
    state = plant_state if isinstance(plant_state, dict) else {}
    if _truthy(state.get("stress")):
        lines.append("Plant Condition: stress is reported; delay non-essential biodynamic timing actions until the plant stabilizes.")
    vpd = (
        _safe_float(state.get("vpd"))
        or _safe_float(state.get("plant_vpd"))
        or _safe_float(state.get("Plant VPD"))
        or _safe_float(state.get("ambient_vpd"))
        or _safe_float(state.get("Ambient VPD"))
    )
    if vpd is not None and vpd > 1.8:
        lines.append("Plant Condition: VPD is above 1.8; prioritize climate and irrigation correction before calendar-driven actions.")

    has_transitions = len({str(row["plant_part"]).lower() for row in focus_windows}) > 1 or (
        bool(focus_windows) and len(focus_windows) < len(segments)
    )
    stage = _normalize_crop_stage(crop_stage)
    active = bool(focus_windows) or (not segments and part != "rest")
    sheltered = _truthy(state.get("protected"))
    winter = garden is not None and garden.season == "Winter"
    planning = bool(garden and (winter or garden.short_day) and stage == "general" and not sheltered)
    if garden is not None:
        if active and not sheltered:
            lines.append(SEASONAL_FROST_CAUTION if garden.seasonal_frost else UNKNOWN_FROST_CAUTION)
        if garden.season:
            lines.append(Message("Timing: Local season: {season}.", season=Value("label", garden.season)))
        if garden.short_day:
            lines.append(Message("Timing: Short day with {minutes} minutes of daylight.",
                                 minutes=Value("number", garden.daylight_minutes)))
    if has_transitions:
        for row in focus_windows:
            window_part = str(row["plant_part"]).title()
            activity = _focus_activity(window_part.lower(), stage, garden, planning)
            lines.append(Message("Timing: {part} focus window: {window}. {activity}",
                                 part=Value("label", window_part), window=_clock_window(row),
                                 activity=Message(activity)))
    elif focus_windows or not segments:
        if focus_windows:
            part = str(focus_windows[0]["plant_part"]).lower()
        if part in _FOCUS_SUGGESTIONS:
            lines.append("Suggestion: " + _focus_activity(part, stage, garden, planning))
        elif part != "rest":
            sign = str(day.get("dominant_sign") or "").strip()
            if sign and sign != "--":
                lines.append(Message("Suggestion: use {sign} Moon as a planning cue rather than a rigid rule.",
                                     sign=Value("label", sign)))
            else:
                lines.append("Suggestion: no biodynamic hint available for this day.")

    if active:
        moon_direction = str(day.get("moon_direction") or "").strip().lower()
        if moon_direction == "ascending":
            if winter:
                lines.append("Timing: Biodynamic tradition associates the ascending Moon with grafting and picking fruit. Use this window to plan those jobs for suitable conditions.")
            else:
                lines.append("Timing: Biodynamic tradition associates the ascending Moon with grafting and picking fruit.")
        elif moon_direction == "descending":
            if winter:
                lines.append("Timing: Biodynamic tradition associates the descending Moon with compost work. Tend the pile if it is workable.")
            else:
                lines.append("Timing: Biodynamic tradition associates the descending Moon with transplanting and compost work.")
                if garden is not None and not sheltered:
                    lines.append("Suggestion: Transplant outdoors when the crop is ready, the soil is workable, and temperatures suit the crop.")

    lines.extend(_planting_hint_messages(day, plantings, focus_windows, bool(segments)))
    lines.append(_GROUNDING_REMINDER)
    return lines


def _hint_lines_for_day(day: dict | None) -> list[str]:
    return get_hint_lines_for_day(day)
