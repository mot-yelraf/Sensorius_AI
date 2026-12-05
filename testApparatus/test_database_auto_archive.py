"""Exercise archive publication, retention, Graphum history, and recovery together."""

from contextlib import closing
from datetime import date, datetime, timezone
from pathlib import Path
import sqlite3
from threading import Event
from zoneinfo import ZoneInfo

import pytest

from sensorius.saiArchiveFolder import FOLDER_ERROR, FolderCopyConflict
from sensorius.saiArchiveSftp import ArchiveCopy, parse_destination
from sensorius.saiDataLogger import saiDataLogger
from sensorius.saiDatabaseArchive import DatabaseArchives, Period, read_only
from sensorius.saiDatabaseRecovery import import_week, restore_database, snapshot_database

UTC = ZoneInfo("UTC")


class Settings:
    device_id = "archive-hub"

    def __init__(self):
        self.values = {"TIMEZONE": "UTC", "ENABLED": True}

    def get_setting(self, section, key, default=None):
        return self.values.get(key, default)

    def set_many_in_memory(self, updates):
        self.values.update((key, value) for _, key, value in updates)

    def save_settings(self):
        pass


@pytest.fixture
def archive_hub(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SENSORIUS_DB_RETENTION_DAYS", "30")
    with saiDataLogger(tmp_path / "hub.sqlite3") as logger:
        archives = logger.archives = DatabaseArchives(logger, Settings())
        yield logger, archives


def instant(value):
    return datetime.fromisoformat(value).replace(tzinfo=timezone.utc)


def test_archive_rollover_catchup_retries_and_guarded_prune(archive_hub, monkeypatch):
    logger, archives = archive_hub
    stamp = "2027-01-01T00:00:00+00:00"
    logger.log_readings(stamp, "station", {"Temperature": 25.0})
    logger.log_switch_event("switch-a::channel-1", 1, timestamp=stamp)
    logger.log_sensor_event("station", "liveness", state="offline", timestamp=stamp)
    jan_3 = instant("2027-01-03T00:00:00")
    jan_4 = instant("2027-01-04T00:00:00")
    monkeypatch.setattr("sensorius.saiDataLogger.time.time", lambda: instant("2027-02-05").timestamp())
    archives.maintain(jan_3)
    staged = archives.daily / "sensorius-2027-01-01.sqlite3"
    week = archives.directory / "sensorius-2026-W53.sqlite3"
    assert staged.is_file()
    assert not week.exists()
    assert logger.prune_old_rows_batch() == 0
    assert archives.retention_blocked

    with monkeypatch.context() as failed:
        def reject(*_):
            raise OSError("simulated publication failure")

        failed.setattr(archives, "_rollup", reject)
        with pytest.raises(OSError):
            archives.maintain(jan_4)
        assert staged.exists()
        assert logger.prune_old_rows_batch() == 0

    archives.maintain(jan_4)
    assert week.is_file()
    assert list(archives.daily.glob("*.sqlite3")) == []
    assert logger.prune_old_rows_batch() == 3

    logger.log_readings(stamp, "station", {"Temperature": 28.0})
    assert logger.prune_old_rows_batch() == 0
    archives.maintain(instant("2027-01-05"))
    assert logger.prune_old_rows_batch() == 1
    with closing(read_only(week, immutable=True)) as db:
        assert db.execute("SELECT value FROM readings ORDER BY id").fetchall() == [(25.0,), (28.0,)]
        assert db.execute("SELECT row_count FROM archive_counts WHERE table_name='readings'").fetchone() == (2,)
        assert db.execute("SELECT state FROM sensor_events").fetchone() == ("offline",)


def test_period_uses_local_midnights_and_iso_week_year():
    zone = ZoneInfo("America/Denver")
    assert Period(date(2026, 3, 8), zone).end - Period(date(2026, 3, 8), zone).start == 23 * 3600
    assert Period(date(2026, 11, 1), zone).end - Period(date(2026, 11, 1), zone).start == 25 * 3600
    assert Period(date(2027, 1, 1), zone).week().name == "sensorius-2026-W53.sqlite3"
    assert Period(date(2025, 12, 29), zone).week().name == "sensorius-2026-W01.sqlite3"


def test_renew_restore_and_archive_only_graphing(archive_hub, tmp_path):
    logger, archives = archive_hub
    stamp = instant("2025-02-02T12:00:00")
    later = instant("2025-02-03T12:00:00")
    logger.log_readings(stamp.isoformat(), "old-station", {"Temperature": 25.0})
    logger.log_readings(stamp.isoformat(), "old-station", {"Temperature": 29.0})
    logger.log_readings(later.isoformat(), "old-station", {"Temperature": 31.0})
    archives.maintain(instant("2025-02-04"))
    archive = archives.directory / "sensorius-2025-W05.sqlite3"
    start, end = instant("2025-01-01").timestamp(), instant("2027-12-01").timestamp()
    with closing(read_only(Path(logger.db_path))) as live:
        query = archives.graph.request(live, start, end)
        assert query.series("OLD-STATION", "Temperature", 900)[1] == [25, 29, 31]
        assert query.warnings

    # Renew snapshots the current database and keeps its associated historical files.
    archives.settings.values["ENABLED"] = False
    snapshot = logger.archive_and_create_new_database()
    assert archives.graph.options()["sensors"] == {"old-station": ["Temperature"]}
    dest = tmp_path / "replacement" / "hub.sqlite3"
    dest.parent.mkdir()
    with saiDataLogger(dest) as replacement:
        replacement.log_readings(later.isoformat(), "rollback", {"Temperature": 42})
    recovered = DatabaseArchives(replacement, Settings())
    assert import_week(archive, recovered).is_file()
    assert import_week(archive, recovered).is_file()
    rollback = restore_database(snapshot, dest, recovered)
    assert rollback and rollback.is_file()
    with closing(sqlite3.connect(rollback)) as db:
        assert db.execute("SELECT sensor_id FROM readings").fetchone()[0] == "rollback"
    with saiDataLogger(dest) as reopened:
        assert reopened.log_readings(later.isoformat(), "old-station", {"Temperature": 33.0})
    with closing(read_only(dest)) as live:
        query = recovered.graph.request(live, start, end)
        assert query.series("old-station", "Temperature", 900)[1] == [25, 29, 31, 33]

    output = snapshot_database(dest, tmp_path / "full-copy.sqlite3")
    assert output.is_file()


def test_sftp_weekly_delivery_verifies_revisions_and_survives_retry(archive_hub, monkeypatch):
    logger, archives = archive_hub
    logger.log_readings("2027-01-01T00:00:00+00:00", "station", {"Temperature": 25.0})
    archives.maintain(instant("2027-01-04"))
    url = "sftp://backup@host.example/weekly%20archives"
    archives.configure(True, True, url)
    target = parse_destination(url)
    worker = ArchiveCopy(archives)
    stop = Event()
    remote = {}
    recorded = []

    def batch(destination, commands, _stopping, **kwargs):
        import shlex
        assert destination.folder == "/weekly archives"
        for command in commands:
            verb, first, second = shlex.split(command)
            recorded.append(verb)
            if verb == "put":
                remote[second] = Path(first).read_bytes()
            elif verb == "get":
                Path(second).write_bytes(remote[first])
            elif verb == "rename":
                remote[second] = remote.pop(first)

    from sensorius import saiArchiveSftp
    monkeypatch.setattr(saiArchiveSftp, "_run_batch", batch)
    worker._sync(target, stop)
    final = "sensorius-2026-W53.sqlite3"
    first = remote[final]
    assert recorded == ["put", "get", "rename"]
    worker._sync(target, stop)
    assert len(recorded) == 3
    logger.log_readings("2027-01-01T00:01:00+00:00", "station", {"Temperature": 27.0})
    archives.maintain(instant("2027-01-05"))

    with monkeypatch.context() as failed:
        def bad_copy(*args, **kwargs):
            raise OSError("network offline")

        failed.setattr(saiArchiveSftp, "_run_batch", bad_copy)
        with pytest.raises(OSError):
            worker._sync(target, stop)
    assert remote[final] == first
    worker._sync(target, stop)
    assert remote[final] != first
    assert recorded == ["put", "get", "rename"] * 2


def test_synced_folder_delivers_weekly_revisions_and_preserves_conflicts(archive_hub, tmp_path):
    logger, archives = archive_hub
    folder = tmp_path / "Cloud Storage"
    folder.mkdir()
    archives.configure(True, True, "sftp://backup@host.example/weekly")
    archives.settings.values.pop("DESTINATION")
    assert archives.settings_values()["archive_destination"] == "sftp"
    archives.configure(True, False, "unfinished SFTP edit", mode="folder", folder=str(folder))
    worker = ArchiveCopy(archives)
    stop = Event()

    logger.log_readings("2027-01-01T00:00:00+00:00", "station", {"Temperature": 25.0})
    archives.maintain(instant("2027-01-03"))
    worker._copy("folder", str(folder), stop)
    assert list(folder.iterdir()) == []

    archives.maintain(instant("2027-01-04"))
    source = archives.directory / "sensorius-2026-W53.sqlite3"
    destination = folder / source.name
    destination.write_bytes(b"existing file from another hub")
    with pytest.raises(FolderCopyConflict):
        worker._copy("folder", str(folder), stop)
    assert destination.read_bytes() == b"existing file from another hub"

    destination.unlink()
    worker._copy("folder", str(folder), stop)
    first = destination.read_bytes()
    assert first == source.read_bytes()
    assert worker.last_success
    logger.log_readings("2027-01-01T00:01:00+00:00", "station", {"Temperature": 27.0})
    archives.maintain(instant("2027-01-05"))
    worker._copy("folder", str(folder), stop)
    assert destination.read_bytes() == source.read_bytes() != first
    assert list(folder.iterdir()) == [destination]

    destination.unlink()
    worker._copy("folder", str(folder), stop)
    assert destination.read_bytes() == source.read_bytes()
    settings = archives.settings_values()
    assert settings["archive_destination"] == "folder"
    assert not settings["archive_sftp_enabled"]
    assert settings["archive_sftp_url"] == "sftp://backup@host.example:22/weekly"
    archives.configure(True, False, "", mode="local", folder="")
    assert archives.settings_values()["archive_folder_path"] == str(folder.resolve())


def test_synced_folder_rejects_relative_missing_and_managed_archive_paths(archive_hub, tmp_path):
    _, archives = archive_hub
    archives.directory.mkdir(parents=True)
    for path in ("Cloud Storage", str(tmp_path / "missing"), str(archives.directory)):
        with pytest.raises(ValueError, match=FOLDER_ERROR):
            archives.configure(True, False, "", mode="folder", folder=path)
    assert archives.settings_values()["archive_destination"] == "local"


@pytest.mark.parametrize("target", [
    "sftp://user:pw@host/archive", "sftp://user@host/path%0Aput", "sftp://user@host/a/../b",
])
def test_sftp_rejects_passwords_and_unsafe_batch_paths(target):
    with pytest.raises(ValueError):
        parse_destination(target)


def test_archive_progress_is_reused_after_restart_and_recovers_late_rows(archive_hub):
    logger, archives = archive_hub
    logger.log_readings("2026-01-02T00:00:00+00:00", "station", {"Temperature": 25})
    archives.maintain(instant("2026-01-05"))
    published = archives.directory / "sensorius-2026-W01.sqlite3"
    first_stat = published.stat().st_mtime_ns

    restarted = DatabaseArchives(logger, archives.settings)
    restarted.maintain(instant("2026-01-05"))
    assert published.stat().st_mtime_ns == first_stat
    logger.log_readings("2026-01-02T01:00:00+00:00", "station", {"Temperature": 27})
    restarted.maintain(instant("2026-01-06"))
    with closing(read_only(published, immutable=True)) as db:
        assert db.execute("SELECT value FROM readings ORDER BY id").fetchall() == [(25,), (27,)]


def test_restore_corrupt_live_database_preserves_the_damaged_file(archive_hub, tmp_path):
    logger, archives = archive_hub
    logger.log_readings("2026-01-02T00:00:00+00:00", "station", {"Temperature": 25})
    snapshot = logger.create_database_archive()
    dest = tmp_path / "corrupt.sqlite3"
    dest.write_bytes(b"corrupt database")
    rollback = restore_database(snapshot, dest, archives)
    assert (rollback / dest.name).read_bytes() == b"corrupt database"
    with closing(read_only(dest)) as db:
        assert db.execute("SELECT sensor_id, value FROM readings").fetchall() == [("station", 25)]


def test_graphum_switch_history_includes_state_before_the_window(archive_hub):
    logger, archives = archive_hub
    logger.upsert_switch_identity(switch_key="switch-a::channel-1", switch_id="switch-a", label="Fan")
    logger.log_switch_event("switch-a::channel-1", 1, timestamp="2026-01-02T00:00:00+00:00")
    logger.log_switch_event("switch-a::channel-1", 0, timestamp="2026-01-03T12:00:00+00:00")
    archives.maintain(instant("2026-01-05"))
    logger.prune_old_rows_batch()
    with closing(read_only(Path(logger.db_path))) as live:
        query = archives.graph.request(live, instant("2026-01-03").timestamp(), instant("2026-01-04").timestamp())
        assert [(datetime.fromisoformat(stamp), state) for stamp, state in query.switches("switch-a", "Fan", 900)] == [
            (instant("2026-01-03T00:00:00"), 1), (instant("2026-01-03T12:00:00"), 0),
        ]


def test_graph_data_route_serves_archives_beyond_live_retention(archive_hub, monkeypatch):
    from fastapi import APIRouter, FastAPI
    from fastapi.testclient import TestClient
    from sensorius.saiRuntimeServices import RuntimeServices
    from sensorius.saiWebGraphs import register_graph_routes

    monkeypatch.setattr("sensorius.saiDataLogger.time.time", lambda: instant("2027-02-05").timestamp())
    logger, archives = archive_hub
    logger.log_readings("2026-01-01T00:00:00+00:00", "retired", {"Temperature_F": 32})
    archives.maintain(instant("2026-01-05"))
    assert logger.prune_old_rows_batch() == 1
    archives.settings.values["ENABLED"] = False
    router = APIRouter()
    register_graph_routes(
        router, services=RuntimeServices(logger), settings=archives.settings,
        sqlite_connect=lambda path, **kwargs: sqlite3.connect(path), settings_factory=Settings,
    )
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        assert client.get("/graph-archive-options").json()["sensors"] == {"retired": ["Temperature_F"]}
        result = client.get("/graph-data", params={
            "range": "custom", "start": "2025-12-01T00:00:00+00:00", "end": "2027-02-01T00:00:00+00:00",
            "sensor_id1": "retired", "metric1": "Temperature_F",
        })
    assert result.status_code == 200
    body = result.json()
    assert body["series"]["retired::Temperature_F"]["vals"] == [32]
    assert "no local archive" in body["archive_warning"]



def test_long_history_sampling_preserves_weather_semantics():
    from sensorius.saiArchiveGraph import _sample_history

    rain = [(index, str(index), 0.5) for index in range(100)]
    _, rain_totals = _sample_history(iter(rain), "Rain", 0, 100, 10)
    assert sum(rain_totals) == 50
    wind = [(index, str(index), 359 if index % 2 else 1) for index in range(100)]
    _, headings = _sample_history(iter(wind), "Wind Direction", 0, 100, 3)
    assert headings == pytest.approx([0])
    spike = [(index, str(index), 99 if index == 31 else 1) for index in range(100)]
    timestamps, extrema = _sample_history(iter(spike), "Temperature", 0, 100, 10)
    assert len(extrema) <= 10
    assert "31" in timestamps and 99 in extrema


def test_failed_recovery_publication_restores_the_damaged_database(archive_hub, tmp_path, monkeypatch):
    from sensorius import saiDatabaseRecovery as recovery

    logger, archives = archive_hub
    snapshot = logger.create_database_archive()
    target = tmp_path / "damaged.sqlite3"
    target.write_bytes(b"old damaged contents")
    original_publish = recovery.publish_file
    failed = False

    def interrupted(staged, destination):
        nonlocal failed
        original_publish(staged, destination)
        if destination == target and not failed:
            failed = True
            raise OSError("simulated failure after replacing the active file")

    monkeypatch.setattr(recovery, "publish_file", interrupted)
    with pytest.raises(OSError, match="simulated failure"):
        recovery.restore_database(snapshot, target, archives)
    assert target.read_bytes() == b"old damaged contents"
