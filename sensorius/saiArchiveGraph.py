"""Merge active and archived Graphum data with bounded query memory.

Each request keeps a stable live snapshot and opens only the files overlapping
one window at a time. Archive row identities disambiguate equal timestamps.
"""

from contextlib import ExitStack, closing
from dataclasses import dataclass
from datetime import date, datetime, timezone
import heapq
from itertools import groupby
import math
from pathlib import Path
import threading

from .saiDatabaseArchive import (
    ARCHIVE_ERRORS, DAILY_NAME, DAY, TIME_SQL, WEEKLY_NAME, Period, archive_period, read_only,
)
from .saiMetricNames import convert_metric_value, metric_query_names

WINDOW_SECONDS = 7 * 86400
MAX_ARCHIVE_GRAPH_DAYS = 3660


@dataclass(frozen=True)
class ArchiveEntry:
    """Cache the header and selector metadata for a published SQLite revision."""

    path: Path
    period: Period
    days: tuple = ()
    sensors: tuple = ()
    switches: tuple = ()
    unreadable: bool = False


class ArchiveGraph:
    """Discover local archives and combine their history with the live database."""

    def __init__(self, archives):
        self.archives = archives
        self._cache = {}
        self._lock = threading.Lock()

    def _read_entry(self, path, daily):
        match = (DAILY_NAME if daily else WEEKLY_NAME).fullmatch(path.name)
        if not match:
            return None
        try:
            first = date.fromisoformat(match[1]) if daily else date.fromisocalendar(int(match[1]), int(match[2]), 1)
        except ValueError:
            return None
        zone = self.archives.zone()
        try:
            with closing(read_only(path, immutable=True)) as db:
                period = archive_period(db, path.name, self.archives.hub_id)
                dates = tuple(date.fromisoformat(day) for (day,) in db.execute("SELECT day FROM covered_days"))
                sensors = tuple(db.execute("SELECT DISTINCT sensor_id, metric FROM readings"))
                switches = tuple(db.execute("SELECT DISTINCT switch_id, label FROM switch_ids"))
            return ArchiveEntry(path, period, dates, sensors, switches)
        except ARCHIVE_ERRORS:
            return ArchiveEntry(path, Period(first, zone, 1 if daily else 7), unreadable=True)

    def catalog(self) -> tuple[ArchiveEntry, ...]:
        """Read changed headers only, preserving a warning for unreadable files."""
        updated = {}
        with self._lock:
            for folder, daily in ((self.archives.daily, True), (self.archives.directory, False)):
                for path in folder.glob("sensorius-*.sqlite3"):
                    try:
                        stat = path.stat()
                    except FileNotFoundError:
                        continue
                    stamp = (stat.st_ino, stat.st_mtime_ns, stat.st_size)
                    cached = self._cache.get(path)
                    entry = cached[1] if cached and cached[0] == stamp else self._read_entry(path, daily)
                    if entry:
                        updated[path] = (stamp, entry)
            self._cache = updated
        return tuple(entry for _, entry in updated.values())

    def options(self) -> dict:
        """Return archive availability and selectors for retired hardware."""
        sensors, switches = {}, {}
        entries = self.catalog()
        for entry in entries:
            for sensor, metric in entry.sensors:
                sensors.setdefault(sensor, set()).add(metric)
            for switch, label in entry.switches:
                switches.setdefault(switch, set()).add(label)
        return {
            "available": bool(entries),
            "sensors": {key: sorted(values) for key, values in sensors.items()},
            "switches": {key: sorted(values) for key, values in switches.items()},
        }

    def request(self, live, start: float, end: float):
        """Pin live history and create a request-scoped archive reader."""
        live.execute("BEGIN")
        generation = live.execute("SELECT generation FROM archive_generation").fetchone()[0]
        return ArchiveGraphRequest(self, live, generation, self.catalog(), start, end)


def _converted_readings(cursor, priority, stored_metric, metric):
    for epoch, origin, row_id, stamp, value in cursor:
        yield epoch, origin, row_id, priority, stamp, convert_metric_value(value, stored_metric, metric)


def _reading_stream(db, generation, priority, sensor, metric, low, high, legacy):
    where_time = f"ts_epoch IS NULL AND {TIME_SQL}" if legacy else "ts_epoch"
    stored_epoch = TIME_SQL if legacy else "ts_epoch"
    origin_params = () if generation is None else (generation,)
    for stored_metric in metric_query_names(metric):
        cursor = db.execute(
            f"""SELECT {stored_epoch}, {'generation' if generation is None else '?'}, id, timestamp, value
                FROM readings
                WHERE sensor_id=? COLLATE NOCASE AND metric=? COLLATE NOCASE
                  AND {where_time} >= ? AND {stored_epoch} < ?
                ORDER BY 1, 2, 3""",
            (*origin_params, sensor, stored_metric, low, high),
        )
        yield _converted_readings(cursor, priority, stored_metric, metric)


def _switch_stream(db, generation, priority, switch_id, label, low, high, legacy):
    where_time = f"e.ts_epoch IS NULL AND {TIME_SQL}" if legacy else "e.ts_epoch"
    stored_epoch = TIME_SQL if legacy else "e.ts_epoch"
    origin_params = () if generation is None else (generation,)
    return ((epoch, origin, row_id, priority, stamp, value) for epoch, origin, row_id, stamp, value in db.execute(
        f"""SELECT {stored_epoch}, {'e.generation' if generation is None else '?'}, e.id, e.timestamp, e.state
            FROM sw_events AS e JOIN switch_ids AS i ON e.switch_key=i.switch_key
            WHERE i.switch_id=? COLLATE NOCASE AND i.label=? COLLATE NOCASE
              AND {where_time} >= ? AND {stored_epoch} < ?
            ORDER BY 1, 2, 3""",
        (*origin_params, switch_id, label, low, high),
    ))


class ArchiveGraphRequest:
    """Read one Graphum request across active, weekly, and daily history."""

    def __init__(self, graph, live, generation, entries, start, end):
        self.graph = graph
        self.live = live
        self.generation = generation
        self.entries = entries
        self.start = start
        self.end = end
        self.warnings = set()
        self._check_coverage()

    def has_overlap(self) -> bool:
        """Return whether any archived window overlaps the live query."""
        return any(entry.period.start <= self.end and entry.period.end > self.start for entry in self.entries)

    def _check_coverage(self):
        zone = self.graph.archives.zone()
        start_day = datetime.fromtimestamp(self.start, zone).date()
        end_day = datetime.fromtimestamp(self.end, zone).date()
        earliest_live = self.live.execute("""
            SELECT MIN(epoch) FROM (
                SELECT MIN(ts_epoch) AS epoch FROM readings
                UNION ALL SELECT MIN(ts_epoch) FROM sw_events
            )
        """).fetchone()[0]
        if earliest_live is not None:
            end_day = min(end_day, datetime.fromtimestamp(earliest_live, zone).date() - DAY)
        available = {day for entry in self.entries for day in entry.days}
        if any(start_day + i * DAY not in available for i in range((end_day - start_day).days + 1)):
            self.warnings.add("Some dates in the selected range have no local archive.")

    def _guard_archive_stream(self, stream, path):
        try:
            yield from stream
        except ARCHIVE_ERRORS:
            self.warnings.add(f"Could not read archive {path.name}.")

    def _open_window(self, stack, low, high):
        with self.graph.archives.publication_lock:
            candidates = [entry for entry in self.entries if entry.period.start < high and entry.period.end > low]
            if any(not entry.path.exists() and entry.period.days == 1 for entry in candidates):
                # A daily file disappears only after the replacement weekly file is ready.
                self.entries = self.graph.catalog()
                candidates = [entry for entry in self.entries if entry.period.start < high and entry.period.end > low]
            opened = []
            for entry in candidates:
                try:
                    if entry.unreadable:
                        raise ValueError("Invalid archive")
                    archive = stack.enter_context(closing(read_only(entry.path, immutable=True)))
                    archive_period(archive, entry.path.name, self.graph.archives.hub_id)
                    opened.append((entry, archive))
                except ARCHIVE_ERRORS:
                    self.warnings.add(f"Could not read archive {entry.path.name}.")
            return opened

    def _rows(self, selection, read):
        low = self.start
        stop = math.nextafter(self.end, math.inf)
        while low < stop:
            high = min(low + WINDOW_SECONDS, stop)
            with ExitStack() as stack:
                streams = list(read(self.live, self.generation, 2, *selection, low, high))
                windows = self._open_window(stack, low, high)
                for entry, archive in windows:
                    try:
                        streams.extend(
                            self._guard_archive_stream(rows, entry.path)
                            for rows in read(archive, None, int(entry.period.days == 1), *selection, low, high)
                        )
                    except ARCHIVE_ERRORS:
                        self.warnings.add(f"Could not read archive {entry.path.name}.")
                rows = heapq.merge(*streams, key=lambda row: row[:3])
                for _, copies in groupby(rows, key=lambda row: row[:3]):
                    row = max(copies, key=lambda row: row[3])
                    yield row[0], row[4], row[5]
            low = high

    def series(self, sensor, metric, limit):
        """Merge a metric across databases and bound the plotted point count."""
        def read(db, generation, priority, sensor_id, name, low, high):
            yield from _reading_stream(db, generation, priority, sensor_id, name, low, high, False)
            yield from _reading_stream(db, generation, priority, sensor_id, name, low, high, True)

        rows = self._rows((sensor, metric), read)
        return _sample_history(rows, metric, self.start, self.end, limit)

    def switches(self, switch_id, label, limit):
        """Read switch transitions and carry the last preceding state into view."""
        def read(db, generation, priority, sid, name, low, high):
            for legacy in (False, True):
                yield _switch_stream(db, generation, priority, sid, name, low, high, legacy)

        def preceding(db, start):
            row = db.execute(
                f"""SELECT {TIME_SQL}, e.state
                    FROM sw_events AS e JOIN switch_ids AS i ON e.switch_key=i.switch_key
                    WHERE i.switch_id=? COLLATE NOCASE AND i.label=? COLLATE NOCASE
                      AND {TIME_SQL} < ? ORDER BY 1 DESC, e.id DESC LIMIT 1""",
                (switch_id, label, start),
            ).fetchone()
            return row

        latest = preceding(self.live, self.start)
        for entry in sorted(self.entries, key=lambda item: item.period.end, reverse=True):
            if entry.period.start >= self.start:
                continue
            if latest and entry.period.end <= latest[0]:
                break
            try:
                with closing(read_only(entry.path, immutable=True)) as db:
                    candidate = preceding(db, self.start)
                    if candidate and (not latest or candidate[0] > latest[0]):
                        latest = candidate
            except ARCHIVE_ERRORS:
                self.warnings.add(f"Could not read archive {entry.path.name}.")

        def transitions():
            state = None
            if latest:
                state = int(latest[1])
                instant = datetime.fromtimestamp(self.start, timezone.utc).isoformat()
                yield self.start, instant, state
            for epoch, stamp, value in self._rows((switch_id, label), read):
                bit = int(value == 1 or str(value).lower() in ("1", "true", "on"))
                if bit != state:
                    yield epoch, stamp, bit
                    state = bit

        timestamps, states = _sample_history(transitions(), "", self.start, self.end, limit)
        return list(zip(timestamps, states))


def _sample_history(rows, metric, start, end, limit):
    """Keep short series intact and sample longer series in bounded time buckets."""
    name = metric.lower().replace("_", " ").strip()
    rain = name in {"rain", "interval rain", "rain interval"}
    direction = name in {"wind direction", "wind dir"}
    bucket_count = max(1, (limit - 2) // (1 if rain or direction else 2))
    width = max(1e-6, (end - start) / bucket_count)
    original, sampled = [], []
    first = last = minimum = maximum = None
    bucket = None
    total = sin_sum = cos_sum = 0.0
    valid_count = 0

    def finish():
        if not valid_count:
            return
        if rain:
            sampled.append((last[0], last[1], total))
        elif direction:
            angle = None
            if math.hypot(sin_sum, cos_sum) > 1e-12 * valid_count:
                angle = math.degrees(math.atan2(sin_sum, cos_sum)) % 360.0
                if math.isclose(angle, 360.0, abs_tol=1e-12, rel_tol=0):
                    angle = 0.0
            sampled.append((last[0], last[1], angle))
        else:
            sampled.extend(sorted({minimum, maximum}, key=lambda row: (row[0], row[2])))

    for row in rows:
        epoch, _, value = row
        index = min(bucket_count - 1, max(0, int((epoch - start) / width)))
        if index != bucket:
            finish()
            bucket, minimum, maximum = index, None, None
            total = sin_sum = cos_sum = 0.0
            valid_count = 0
        if len(original) <= limit:
            original.append(row)
        first = first or row
        last = row
        try:
            numeric = float(value)
        except (ValueError, TypeError):
            continue
        if not math.isfinite(numeric):
            continue
        valid_count += 1
        if rain:
            total += numeric
        elif direction:
            angle = math.radians(numeric)
            sin_sum += math.sin(angle)
            cos_sum += math.cos(angle)
        else:
            if minimum is None or numeric < minimum[2]:
                minimum = (row[0], row[1], numeric)
            if maximum is None or numeric > maximum[2]:
                maximum = (row[0], row[1], numeric)
    if len(original) > limit:
        finish()
        if not (rain or direction):
            if not sampled or sampled[0][:2] != first[:2]:
                sampled.insert(0, first)
            if sampled[-1][:2] != last[:2]:
                sampled.append(last)
        original = sampled
    return [row[1] for row in original], [row[2] for row in original]
