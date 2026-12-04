"""Run verified database recovery and register historical archives from the command line.

Weekly archives feed Graphum directly. Full snapshots can replace a stopped
hub's active SQLite database while retaining a rollback copy.
"""

import argparse
from contextlib import closing
from datetime import date, datetime, timezone
import hashlib
from pathlib import Path
import shutil
import sqlite3
import sys
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from .saiDataLogger import saiDataLogger
from .saiDatabaseArchive import (
    ARCHIVE_ERRORS, DAY, HISTORY, TIME_SQL, DatabaseArchives, archive_period, check_integrity,
    publish_file, read_only, staged_file, sync_directory,
)
from .saiSettings import saiSettings


def _digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").digest()


def _check_week(path, name, archives):
    with closing(read_only(path, immutable=True)) as db:
        period = archive_period(db, name, archives.hub_id)
        if period.days != 7:
            raise ValueError("Select a completed weekly archive.")
        pinned_zone = archives.settings_values()["archive_timezone"]
        if pinned_zone and pinned_zone != period.zone.key:
            raise ValueError("Archive timezone does not match the hub's pinned archive timezone.")
        check_integrity(db)
        counts = dict(db.execute("SELECT table_name, row_count FROM archive_counts"))
        coverage = {date.fromisoformat(day) for (day,) in db.execute("SELECT day FROM covered_days")}
        if not coverage or any(not period.first <= day < period.first + 7 * DAY for day in coverage):
            raise ValueError("Invalid weekly coverage metadata.")
        for table in HISTORY:
            amount, first, last = db.execute(
                f"SELECT COUNT(*), MIN({TIME_SQL}), MAX({TIME_SQL}) FROM {table}",
            ).fetchone()
            if amount != counts.get(table) or (first is not None and not period.start <= first <= last < period.end):
                raise ValueError(f"Invalid row counts or timestamps in {table}.")
        db.execute("SELECT switch_key, switch_id, label, location FROM switch_ids LIMIT 1").fetchall()


def import_week(path: Path, archives: DatabaseArchives) -> Path:
    """Verify and register a weekly file while the hub is stopped."""
    target = archives.directory / path.name
    with archives.lock, staged_file(archives.directory) as temporary:
        shutil.copyfile(path, temporary)
        _check_week(temporary, path.name, archives)
        with archives.publication_lock:
            if target.is_file():
                if _digest(temporary) != _digest(target):
                    raise ValueError(f"A different archive already exists at {target}.")
                return target
            publish_file(temporary, target)
    return target


def _check_snapshot(db):
    check_integrity(db)
    unsafe = db.execute(
        """SELECT name FROM sqlite_schema WHERE type IN ('trigger', 'view')
           OR (type='table' AND UPPER(sql) LIKE 'CREATE VIRTUAL TABLE%') LIMIT 1"""
    ).fetchone()
    if unsafe:
        raise ValueError(f"Unsupported SQLite object in the snapshot: {unsafe[0]}")
    columns = {row[1] for row in db.execute("PRAGMA table_info(readings)")}
    if not {"id", "timestamp", "sensor_id", "metric", "value"} <= columns:
        raise ValueError("Select a full Sensorius SQLite snapshot.")


def _copy_snapshot(source: Path, target: Path):
    with closing(read_only(source)) as db, closing(sqlite3.connect(target)) as dest:
        _check_snapshot(db)
        db.backup(dest)
        dest.execute("PRAGMA journal_mode=DELETE")
        check_integrity(dest)


def snapshot_database(database: Path, output: Path) -> Path:
    """Create a full, consistent snapshot without changing the source database."""
    if output.resolve() == database.resolve():
        raise ValueError("Snapshot output must be different from the active database.")
    if output.exists():
        raise FileExistsError(f"Snapshot already exists: {output}")
    with staged_file(output.parent) as temporary:
        _copy_snapshot(database, temporary)
        publish_file(temporary, output)
    return output


def _raise_sequences(staged, archives):
    with closing(sqlite3.connect(staged)) as db, db:
        generation = db.execute("SELECT generation FROM archive_generation").fetchone()[0]
        sequences = {}
        for entry in archives.graph.catalog():
            if entry.unreadable:
                raise ValueError(f"Resolve the unreadable local archive {entry.path} before restoring.")
            with closing(read_only(entry.path, immutable=True)) as history:
                for table in HISTORY:
                    highest = history.execute(f"SELECT MAX(id) FROM {table} WHERE generation=?", (generation,)).fetchone()[0]
                    if highest:
                        sequences[table] = max(highest, sequences.get(table, 0))
        for table, highest in sequences.items():
            row = db.execute("SELECT seq FROM sqlite_sequence WHERE name=?", (table,)).fetchone()
            if row is None:
                db.execute("INSERT INTO sqlite_sequence(name, seq) VALUES (?, ?)", (table, highest))
            elif highest > row[0]:
                db.execute("UPDATE sqlite_sequence SET seq=? WHERE name=?", (highest, table))


def _preserve_damaged_family(database: Path) -> Path:
    rollback = saiDataLogger._make_recovery_dir(database)
    for member in saiDataLogger._db_family_paths(database):
        if member.exists():
            with staged_file(rollback) as temporary:
                shutil.copyfile(member, temporary)
                publish_file(temporary, rollback / member.name)
    sync_directory(rollback.parent)
    return rollback


def _replace_damaged_database(staged: Path, database: Path, rollback: Path) -> None:
    sidecars = saiDataLogger._db_family_paths(database)[1:]
    try:
        for member in sidecars:
            member.unlink(missing_ok=True)
        publish_file(staged, database)
    except OSError:
        for member in saiDataLogger._db_family_paths(database):
            original = rollback / member.name
            if original.exists():
                with staged_file(database.parent) as temporary:
                    shutil.copyfile(original, temporary)
                    publish_file(temporary, member)
        raise


def restore_database(snapshot: Path, database: Path, archives: DatabaseArchives) -> Path | None:
    """Validate and migrate a snapshot, then replace a stopped hub's database."""
    database = database.resolve()
    if snapshot.resolve() == database:
        raise ValueError("Choose a snapshot outside the active database path.")
    with staged_file(database.parent) as staged:
        try:
            _copy_snapshot(snapshot, staged)
            if not saiDataLogger._initialize_schema_after_recovery(staged):
                raise ValueError("Could not migrate the restored database.")
            _raise_sequences(staged, archives)
            with closing(sqlite3.connect(staged)) as prepared:
                check_integrity(prepared)
                prepared.execute("PRAGMA journal_mode=DELETE")
            if not database.exists():
                if any(p.exists() for p in saiDataLogger._db_family_paths(database)[1:]):
                    rollback = _preserve_damaged_family(database)
                    _replace_damaged_database(staged, database, rollback)
                    return rollback
                publish_file(staged, database)
                return None

            try:
                with closing(read_only(database)) as current:
                    check_integrity(current)
            except (sqlite3.DatabaseError, ValueError) as exc:
                if isinstance(exc, sqlite3.DatabaseError) and not saiDataLogger.is_sqlite_corruption_error(exc):
                    raise
                rollback = _preserve_damaged_family(database)
                _replace_damaged_database(staged, database, rollback)
                return rollback

            stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
            folder = database.parent / "database_recovery"
            rollback = saiDataLogger._unique_path(folder / f"before-restore-{stamp}.sqlite3")
            snapshot_database(database, rollback)
            with closing(read_only(staged, immutable=True)) as prepared, closing(sqlite3.connect(database)) as active:
                prepared.backup(active)
            return rollback
        finally:
            with saiDataLogger._init_lock:
                saiDataLogger._schema_ready_paths.discard(str(staged))
            for sidecar in saiDataLogger._db_family_paths(staged)[1:]:
                sidecar.unlink(missing_ok=True)


def main(argv=None) -> int:
    """Run a snapshot, weekly archive import, or offline database restore."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True, help="absolute path to the active database")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("snapshot", help="create a full SQLite snapshot").add_argument("output", type=Path)
    commands.add_parser("import-week", help="register weekly files while Sensorius is stopped").add_argument("files", type=Path, nargs="+")
    commands.add_parser("restore", help="replace the active database while Sensorius is stopped").add_argument("snapshot", type=Path)
    args = parser.parse_args(argv)
    if not args.database.is_absolute():
        parser.error("--database must be an absolute path")
    try:
        if args.command == "snapshot":
            print(snapshot_database(args.database, args.output.expanduser().resolve()))
            return 0
        settings = saiSettings(apply_live=False)
        zone = ZoneInfo(settings.get_setting("Time", "TZ", "UTC") or "UTC")
        archives = DatabaseArchives(SimpleNamespace(db_path=args.database, local_tz=zone), settings)
        if args.command == "import-week":
            for path in args.files:
                print(import_week(path.expanduser().resolve(), archives))
        else:
            rollback = restore_database(args.snapshot.expanduser().resolve(), args.database, archives)
            print(f"Restored {args.database}")
            if rollback:
                print(f"Rollback copy at {rollback}")
    except ARCHIVE_ERRORS as exc:
        print(f"Recovery failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
