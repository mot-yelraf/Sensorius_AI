"""Stage daily SQLite history and publish recoverable weekly archives.

The archive worker reads a stable SQLite snapshot. Retention independently checks
that each expired row is present in a published week before deleting it.
"""

from __future__ import annotations

import asyncio
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import threading
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .saiUtils import printDM

DAY = timedelta(days=1)
WEEK = 7 * DAY
FORMAT = 1
WEEKLY_NAME = re.compile(r"sensorius-(\d{4})-W(\d{2})\.sqlite3")
DAILY_NAME = re.compile(r"sensorius-(\d{4}-\d{2}-\d{2})\.sqlite3")
HISTORY = {
    "readings": "timestamp, ts_epoch, sensor_id, metric, value",
    "sw_events": "timestamp, ts_epoch, switch_key, state, source, sensor_id",
    "sensor_events": "timestamp, ts_epoch, sensor_id, event_type, state, source",
}
TIME_SQL = "COALESCE(ts_epoch, (julianday(timestamp) - 2440587.5) * 86400.0)"
ARCHIVE_ERRORS = (OSError, ValueError, sqlite3.Error)
ARCHIVE_SCHEMA = """
CREATE TABLE archive_info (
    version INTEGER NOT NULL, hub_id TEXT NOT NULL, timezone TEXT NOT NULL,
    first_day TEXT NOT NULL, days INTEGER NOT NULL, start_epoch REAL NOT NULL,
    end_epoch REAL NOT NULL
);
CREATE TABLE covered_days (day TEXT PRIMARY KEY);
CREATE TABLE archive_counts (table_name TEXT PRIMARY KEY, row_count INTEGER NOT NULL);
CREATE TABLE readings (
    generation TEXT, id INTEGER, timestamp TEXT, ts_epoch REAL,
    sensor_id TEXT, metric TEXT, value REAL, PRIMARY KEY(generation, id)
) WITHOUT ROWID;
CREATE INDEX reading_series ON readings(sensor_id COLLATE NOCASE, metric COLLATE NOCASE, ts_epoch);
CREATE TABLE sw_events (
    generation TEXT, id INTEGER, timestamp TEXT, ts_epoch REAL, switch_key TEXT,
    state INTEGER, source TEXT, sensor_id TEXT, PRIMARY KEY(generation, id)
) WITHOUT ROWID;
CREATE INDEX switch_history ON sw_events(switch_key COLLATE NOCASE, ts_epoch);
CREATE TABLE sensor_events (
    generation TEXT, id INTEGER, timestamp TEXT, ts_epoch REAL, sensor_id TEXT,
    event_type TEXT, state TEXT, source TEXT, PRIMARY KEY(generation, id)
) WITHOUT ROWID;
CREATE TABLE switch_ids (
    switch_key TEXT PRIMARY KEY, switch_id TEXT, label TEXT, location TEXT
);
CREATE INDEX switch_channel ON switch_ids(switch_id COLLATE NOCASE, label COLLATE NOCASE);
"""


@dataclass(frozen=True)
class Period:
    """A day or an ISO week with half-open UTC bounds."""

    first: date
    zone: ZoneInfo
    days: int = 1

    @property
    def start(self) -> float:
        return datetime.combine(self.first, time.min, self.zone).timestamp()

    @property
    def end(self) -> float:
        return datetime.combine(self.first + self.days * DAY, time.min, self.zone).timestamp()

    @property
    def name(self) -> str:
        if self.days == 7:
            year, week, _ = self.first.isocalendar()
            return f"sensorius-{year:04d}-W{week:02d}.sqlite3"
        return f"sensorius-{self.first.isoformat()}.sqlite3"

    def metadata(self, hub_id: str) -> tuple:
        """Return the on-disk archive header."""
        return FORMAT, hub_id, self.zone.key, self.first.isoformat(), self.days, self.start, self.end

    def week(self) -> Period:
        """Return the ISO week containing this date."""
        return Period(self.first - self.first.weekday() * DAY, self.zone, 7)


def read_only(path: Path, *, immutable: bool = False) -> sqlite3.Connection:
    """Open an existing SQLite file without permitting writes."""
    options = "?mode=ro&immutable=1" if immutable else "?mode=ro"
    db = sqlite3.connect(path.resolve().as_uri() + options)
    try:
        db.execute("PRAGMA trusted_schema=OFF")
    except sqlite3.Error:
        db.close()
        raise
    return db


def sync_directory(path: Path) -> None:
    """Flush a directory entry on platforms that support directory fsync."""
    if os.name != "nt":
        descriptor = os.open(path, os.O_RDONLY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


@contextmanager
def staged_file(directory: Path):
    """Allocate a private temporary file beside its intended destination."""
    directory.mkdir(parents=True, exist_ok=True)
    descriptor, filename = tempfile.mkstemp(prefix=".sensorius-", suffix=".tmp", dir=directory)
    os.close(descriptor)
    path = Path(filename)
    try:
        yield path
    finally:
        path.unlink(missing_ok=True)


def publish_file(temporary: Path, target: Path) -> None:
    """Flush and atomically publish a standalone file."""
    with temporary.open("rb") as stream:
        os.fsync(stream.fileno())
    temporary.replace(target)
    sync_directory(target.parent)


def check_integrity(db: sqlite3.Connection) -> None:
    """Raise on structural SQLite corruption."""
    if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise ValueError("SQLite integrity check failed")


def archive_period(db: sqlite3.Connection, name: str, hub_id: str) -> Period:
    """Read and validate an archive header against its filename and hub."""
    rows = db.execute("SELECT * FROM archive_info").fetchall()
    if len(rows) != 1:
        raise ValueError("Invalid archive header")
    version, owner, zone, first, length, start, end = rows[0]
    if version != FORMAT or owner != hub_id or length not in (1, 7):
        raise ValueError("Archive format or hub identity does not match")
    try:
        period = Period(date.fromisoformat(first), ZoneInfo(zone), length)
    except (TypeError, KeyError) as exc:
        raise ValueError("Invalid archive calendar metadata") from exc
    if period.metadata(hub_id) != rows[0] or period.name != name or (length == 7 and period.first.weekday()):
        raise ValueError("Archive calendar metadata does not match its filename")
    return period


class DatabaseArchives:
    """Manage per-hub archive publications and coordinate with SQLite retention."""

    def __init__(self, logger, settings):
        self.logger = logger
        self.settings = settings
        self.database = Path(logger.db_path).resolve()
        self.directory = self.database.parent / "database_archives" / "weekly"
        self.daily = self.directory.parent / "daily"
        self.progress = self.directory.parent / "archive_progress.json"
        self.lock = threading.RLock()
        self.publication_lock = threading.Lock()
        self.last_week = max((p.name for p in self.directory.glob("sensorius-????-W??.sqlite3")), default=None)
        self.revision = 0
        self.error = None
        self.retention_blocked = False
        self._checked = None
        self._watermarks = {}
        self._generation = None
        self._failed_publications = set()
        self._load_progress()
        from .saiArchiveGraph import ArchiveGraph
        self.graph = ArchiveGraph(self)

    @property
    def hub_id(self) -> str:
        """Return the pinned archive owner, defaulting to the Sensorius device ID."""
        return str(self.settings.get_setting("DatabaseArchive", "HUB_ID", "") or self.settings.device_id or "sensorius")

    def settings_values(self) -> dict:
        """Read the enabled flags and destination from the device settings."""
        data = self.settings.get_setting
        sftp = str(data("DatabaseArchive", "SFTP_ENABLED", False)).lower() == "true"
        mode = str(data("DatabaseArchive", "DESTINATION", "") or "")
        if mode not in {"local", "folder", "sftp"}:
            mode = "sftp" if sftp else "local"
        return {
            "archive_destination": mode,
            "archive_folder_path": str(data("DatabaseArchive", "FOLDER_PATH", "") or ""),
            "auto_archive": str(data("DatabaseArchive", "ENABLED", False)).lower() == "true",
            "archive_sftp_enabled": mode == "sftp",
            "archive_sftp_url": str(data("DatabaseArchive", "SFTP_URL", "") or ""),
            "archive_timezone": str(data("DatabaseArchive", "TIMEZONE", "") or ""),
        }

    def zone(self) -> ZoneInfo:
        """Return the pinned archive zone, defaulting to the hub's configured zone."""
        pinned = self.settings.get_setting("DatabaseArchive", "TIMEZONE", "")
        if pinned:
            return ZoneInfo(pinned)
        name = self.settings.get_setting("Time", "TZ", "")
        if name:
            try:
                return ZoneInfo(name)
            except ZoneInfoNotFoundError:
                pass
        return self.logger.local_tz

    def enabled(self) -> bool:
        """Return whether active-history retention must verify archived rows."""
        return self.settings_values()["auto_archive"]

    def configure(
        self, enabled: bool, sftp_enabled: bool, url: str, *, mode: str | None = None, folder: str | None = None,
    ) -> None:
        """Persist the weekly copy destination and pin the first archive timezone."""
        from .saiArchiveFolder import resolve_folder
        from .saiArchiveSftp import parse_destination

        legacy = mode is None
        if legacy:
            mode = "sftp" if sftp_enabled else "local"
        if mode == "folder":
            folder = str(resolve_folder(folder or "", self.directory.parent))
        elif mode not in {"local", "sftp"}:
            raise ValueError("Invalid weekly archive destination.")
        if mode == "sftp" or (legacy and url):
            url = parse_destination(url).url

        with self.lock:
            before = self.settings_values()
            zone = before["archive_timezone"]
            if enabled and not zone:
                zone = self.zone().key
            updates = {
                "ENABLED": enabled, "TIMEZONE": zone, "SFTP_ENABLED": mode == "sftp", "DESTINATION": mode,
                "SFTP_URL": url if legacy or mode == "sftp" else before["archive_sftp_url"],
                "FOLDER_PATH": folder if mode == "folder" else before["archive_folder_path"],
                "HUB_ID": self.hub_id,
            }
            previous = {key: self.settings.get_setting("DatabaseArchive", key, "") for key in updates}
            self.settings.set_many_in_memory([("DatabaseArchive", key, value) for key, value in updates.items()])
            try:
                self.settings.save_settings()
            except Exception:
                self.settings.set_many_in_memory(
                    [("DatabaseArchive", key, value) for key, value in previous.items()]
                )
                raise
            if not enabled or not before["auto_archive"]:
                self._checked = None
                self.retention_blocked = False
                self.error = None
                self.progress.unlink(missing_ok=True)

    def _load_progress(self):
        try:
            state = json.loads(self.progress.read_text(encoding="utf-8"))
            if state["hub"] == self.hub_id and state["zone"] == self.zone().key:
                marks = {table: int(state["marks"][table]) for table in HISTORY}
                self._checked = date.fromisoformat(state["day"])
                self._watermarks, self._generation = marks, state["generation"]
        except (OSError, KeyError, TypeError, ValueError):
            pass

    def _save_progress(self, today, zone, marks, generation):
        state = {"hub": self.hub_id, "zone": zone.key, "day": today.isoformat(), "marks": marks, "generation": generation}
        with staged_file(self.progress.parent) as temporary:
            temporary.write_text(json.dumps(state), encoding="utf-8")
            publish_file(temporary, self.progress)

    def _destination(self, db, period, prior):
        if prior.exists():
            with closing(read_only(prior, immutable=True)) as old:
                if archive_period(old, prior.name, self.hub_id) != period:
                    raise ValueError(f"Archive timezone mismatch for {prior.name}")
                old.backup(db)
        else:
            db.executescript(ARCHIVE_SCHEMA)
            db.execute("INSERT INTO archive_info VALUES (?, ?, ?, ?, ?, ?, ?)", period.metadata(self.hub_id))

    def _stage_day(self, source, generation, period):
        target = self.daily / period.name
        with staged_file(self.daily) as temporary:
            with closing(sqlite3.connect(temporary)) as dest, dest:
                self._destination(dest, period, target)
                dest.execute("INSERT OR IGNORE INTO covered_days VALUES (?)", (period.first.isoformat(),))
                for table, columns in HISTORY.items():
                    params = (generation, period.start, period.end, period.start, period.end)
                    rows = source.execute(
                        f"SELECT ?, id, {columns} FROM {table} WHERE "
                        f"(ts_epoch >= ? AND ts_epoch < ?) OR (ts_epoch IS NULL AND {TIME_SQL} >= ? AND {TIME_SQL} < ?)",
                        params,
                    )
                    dest.executemany(
                        f"INSERT OR REPLACE INTO {table} VALUES ({','.join('?' for _ in range(2 + len(columns.split(','))))})",
                        rows,
                    )
                for (key,) in dest.execute("SELECT DISTINCT switch_key FROM sw_events"):
                    dest.executemany("INSERT OR REPLACE INTO switch_ids VALUES (?, ?, ?, ?)", source.execute(
                        "SELECT switch_key, switch_id, label, location FROM switch_ids WHERE switch_key = ?", (key,),
                    ))
                self._update_counts(dest)
            publish_file(temporary, target)

    @staticmethod
    def _update_counts(db):
        db.executemany("INSERT OR REPLACE INTO archive_counts VALUES (?, ?)", (
            (table, db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]) for table in HISTORY
        ))

    def _rollup(self, week, paths):
        target = self.directory / week.name
        with staged_file(self.directory) as temporary:
            with closing(sqlite3.connect(temporary, uri=True)) as dest:
                dest.execute("PRAGMA temp_store=FILE")
                self._destination(dest, week, target)
                inputs = []
                for index, path in enumerate(paths):
                    alias = f"daily_{index}"
                    with closing(read_only(path, immutable=True)) as daily:
                        period = archive_period(daily, path.name, self.hub_id)
                        if period.days != 1 or period.week() != week:
                            raise ValueError(f"Invalid staged day {path.name}")
                    dest.execute(f"ATTACH DATABASE ? AS {alias}", (path.as_uri() + "?mode=ro&immutable=1",))
                    inputs.append((alias, path))
                tables = (*HISTORY, "switch_ids", "covered_days")
                with dest:
                    for alias, _ in inputs:
                        for table in tables:
                            dest.execute(f"INSERT OR REPLACE INTO {table} SELECT * FROM {alias}.{table}")
                    for alias, path in inputs:
                        for table in (*HISTORY, "covered_days"):
                            if dest.execute(f"SELECT * FROM {alias}.{table} EXCEPT SELECT * FROM main.{table} LIMIT 1").fetchone():
                                raise ValueError(f"Weekly archive does not cover {path.name}")
                        if dest.execute(f"""SELECT 1 FROM {alias}.switch_ids AS daily
                            WHERE NOT EXISTS (SELECT 1 FROM main.switch_ids AS weekly WHERE weekly.switch_key=daily.switch_key)
                            LIMIT 1""").fetchone():
                            raise ValueError(f"Missing switch identity from {path.name}")
                    self._update_counts(dest)
                check_integrity(dest)
            with self.publication_lock:
                self._failed_publications.add(target)
                publish_file(temporary, target)
                self._failed_publications.discard(target)
                for path in paths:
                    path.unlink(missing_ok=True)
                sync_directory(self.daily)
        self.last_week = max(self.last_week or target.name, target.name)
        self.revision += 1

    def _record_days(self, source, today, zone, generation, include_today):
        marks = {}
        dates = set()
        initial = (generation != self._generation or self._checked is None or self.retention_blocked or include_today)
        lower = None
        for table in HISTORY:
            marks[table] = source.execute(f"SELECT COALESCE(MAX(id), 0) FROM {table}").fetchone()[0]
            if initial:
                modern = source.execute(f"SELECT MIN(ts_epoch) FROM {table}").fetchone()[0]
                legacy = source.execute(
                    f"SELECT MIN({TIME_SQL}) FROM {table} WHERE ts_epoch IS NULL",
                ).fetchone()[0]
                first = min((epoch for epoch in (modern, legacy) if epoch is not None), default=None)
                if first is not None:
                    boundary = datetime.fromtimestamp(first, zone).date()
                    lower = min(lower, boundary) if lower is not None else boundary
            else:
                upper = Period(self._checked, zone).start
                for (epoch,) in source.execute(
                    f"SELECT {TIME_SQL} FROM {table} WHERE id > ? AND "
                    f"(ts_epoch < ? OR (ts_epoch IS NULL AND {TIME_SQL} < ?))",
                    (self._watermarks[table], upper, upper),
                ):
                    if epoch is not None:
                        dates.add(datetime.fromtimestamp(epoch, zone).date())
        if self._checked is not None:
            lower = min(lower or self._checked, self._checked)
        end = today + DAY if include_today else today
        if lower is not None:
            dates.update(lower + i * DAY for i in range(max(0, (end - lower).days)))
        return sorted(day for day in dates if day < end), marks

    def maintain(self, now: datetime, *, include_today: bool = False, stopping=None) -> None:
        """Stage missed days and reconcile completed weeks, including late arrivals."""
        with self.lock:
            zone = self.zone()
            today = now.astimezone(zone).date()
            with closing(read_only(self.database)) as source:
                source.execute("BEGIN")
                generation = source.execute("SELECT generation FROM archive_generation").fetchone()[0]
                dates, marks = self._record_days(source, today, zone, generation, include_today)
            # Use a fresh snapshot per day so a large catch-up does not hold back
            # WAL checkpoints for the entire run.
            for day in dates:
                if stopping is not None and stopping.is_set():
                    return
                with closing(read_only(self.database)) as source:
                    source.execute("BEGIN")
                    if source.execute("SELECT generation FROM archive_generation").fetchone()[0] != generation:
                        raise ValueError("Active database changed during the archive run")
                    self._stage_day(source, generation, Period(day, zone))
            weeks = {}
            for path in sorted(self.daily.glob("sensorius-????-??-??.sqlite3")):
                match = DAILY_NAME.fullmatch(path.name)
                day = date.fromisoformat(match[1])
                week = Period(day, zone).week()
                if week.end <= now.timestamp():
                    weeks.setdefault(week, []).append(path)
            failed = None
            for week, paths in weeks.items():
                if stopping is not None and stopping.is_set():
                    return
                try:
                    self._rollup(week, paths)
                except (ValueError, sqlite3.DatabaseError) as exc:
                    failed = failed or exc
            if failed:
                raise failed
            self._save_progress(today, zone, marks, generation)
            self._checked, self._watermarks, self._generation = today, marks, generation

    def covered_ids(self, live, table: str, cutoff: float, batch_size: int) -> list[int]:
        """Verify expired rows against their final weekly copy before allowing deletion."""
        generation = live.execute("SELECT generation FROM archive_generation").fetchone()[0]
        columns = HISTORY[table]
        rows = live.execute(
            f"SELECT id, {columns} FROM {table} WHERE ts_epoch < ? LIMIT ?", (cutoff, batch_size),
        ).fetchall()
        allowed = []
        zone = self.zone()
        readers = {}
        try:
            for row in rows:
                row_id, _, epoch, *_ = row
                week = Period(datetime.fromtimestamp(epoch, zone).date(), zone).week()
                if week not in readers:
                    path = self.directory / week.name
                    reader = None
                    if path not in self._failed_publications and path.is_file():
                        try:
                            reader = read_only(path, immutable=True)
                            if archive_period(reader, path.name, self.hub_id) != week:
                                reader.close()
                                reader = None
                        except ARCHIVE_ERRORS:
                            if reader is not None:
                                reader.close()
                            reader = None
                    readers[week] = reader
                archive = readers[week]
                if archive is not None:
                    try:
                        copy = archive.execute(
                            f"SELECT {columns} FROM {table} WHERE generation=? AND id=?", (generation, row_id),
                        ).fetchone()
                    except sqlite3.Error:
                        copy = None
                    if copy == row[1:]:
                        allowed.append(row_id)
            if len(allowed) != len(rows):
                self.retention_blocked = True
            return allowed
        finally:
            for reader in readers.values():
                if reader is not None:
                    reader.close()

    async def run(self, supervisor) -> None:
        """Run startup catch-up, midnight staging, and bounded retries off the event loop."""
        last_attempt = None
        next_retry = 0.0
        while True:
            supervisor.feedthedogs("Database Archives")
            now = datetime.now(timezone.utc)
            enabled = self.enabled()
            today = now.astimezone(self.zone()).date()
            if enabled and (last_attempt != today or (
                (self.error or self.retention_blocked or self._checked is None) and now.timestamp() >= next_retry
            )):
                last_attempt = today
                next_retry = now.timestamp() + 300
                rescan = self.retention_blocked
                stopping = threading.Event()
                job = asyncio.create_task(asyncio.to_thread(self.maintain, now, stopping=stopping))
                try:
                    while not job.done():
                        await asyncio.wait({job}, timeout=10)
                        supervisor.feedthedogs("Database Archives")
                    job.result()
                    if rescan:
                        self.retention_blocked = False
                    self.error = None
                except asyncio.CancelledError:
                    stopping.set()
                    await asyncio.gather(job, return_exceptions=True)
                    raise
                except ARCHIVE_ERRORS as exc:
                    self.error = "Archive update failed. See the Sensorius log for details."
                    printDM(f"Archive update failed: {exc}", location="Database Archives", level="warning")
            if not enabled:
                last_attempt = None
                self._checked = None
            await asyncio.sleep(10)
