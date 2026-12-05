"""Verify and copy completed Sensorius archives to SFTP or a synced folder.

Local archive publication and retention run independently of destination copies.
Credentials and trusted host keys come from the service account's SSH setup.
"""

from __future__ import annotations

import asyncio
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
import ipaddress
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import time
from urllib.parse import quote, unquote, urlsplit
from uuid import uuid4

from .saiArchiveFolder import FolderCopyConflict, copy_to_folder, file_digest, resolve_folder
from .saiDatabaseArchive import ARCHIVE_ERRORS, WEEKLY_NAME, archive_period, check_integrity, read_only
from .saiUtils import printDM

DESTINATION_ERROR = "Enter an SFTP URL with a username and an absolute folder, such as sftp://backup@server/sensorius."


@dataclass(frozen=True)
class SftpDestination:
    """A normalized OpenSSH endpoint and remote directory."""

    endpoint: str
    folder: str

    @property
    def url(self) -> str:
        """Return the destination URL suitable for storing in settings."""
        return self.endpoint + quote(self.folder, safe="/")


def parse_destination(value: str) -> SftpDestination:
    """Accept only passwordless SFTP directory URLs safe for OpenSSH batch mode."""
    if not value or len(value) > 2048 or any(not ch.isprintable() for ch in value):
        raise ValueError(DESTINATION_ERROR)
    try:
        parsed = urlsplit(value)
        host = parsed.hostname or ""
        user = parsed.username or ""
        port = parsed.port if parsed.port is not None else 22
        folder = unquote(parsed.path, errors="strict")
        if ":" in host:
            host = f"[{ipaddress.IPv6Address(host)}]"
        elif not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]*", host):
            raise ValueError
        if (
            parsed.scheme != "sftp" or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}", user)
            or parsed.password is not None or parsed.query or parsed.fragment or not port
            or not folder.startswith("/") or folder.startswith("//")
            or any(ch in folder for ch in '\\"*?[]{}')
            or any(not ch.isprintable() for ch in folder)
            or any(part in {".", ".."} for part in folder.split("/"))
        ):
            raise ValueError
    except (ValueError, UnicodeError) as exc:
        raise ValueError(DESTINATION_ERROR) from exc
    return SftpDestination(f"sftp://{user}@{host}:{port}", folder.rstrip("/") or "/")


def _batch_path(value: str | Path) -> str:
    path = value.as_posix() if isinstance(value, Path) else value
    if any(not ch.isprintable() for ch in path):
        raise ValueError("Invalid SFTP path")
    return '"' + path.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _run_batch(target: SftpDestination, commands: list[str], stopping: threading.Event, *, timeout=300) -> None:
    executable = shutil.which("sftp")
    if not executable:
        raise OSError("OpenSSH sftp client is unavailable.")
    command = [
        executable, "-b", "-", "-oBatchMode=yes", "-oStrictHostKeyChecking=yes",
        "-oPasswordAuthentication=no", "-oKbdInteractiveAuthentication=no", "-oConnectTimeout=10",
        "-oServerAliveInterval=5", "-oServerAliveCountMax=2", "-oClearAllForwardings=yes",
        "-oForwardAgent=no", "-oPermitLocalCommand=no", target.endpoint,
    ]
    body = (f"cd {_batch_path(target.folder)}\n" + "\n".join(commands) + "\n").encode()
    deadline = time.monotonic() + timeout
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as process:
        try:
            while not stopping.is_set() and time.monotonic() < deadline:
                try:
                    output, _ = process.communicate(body, timeout=1)
                except subprocess.TimeoutExpired:
                    body = None
                    continue
                if process.returncode:
                    lines = output.decode(errors="replace").strip().splitlines()
                    raise OSError(lines[-1][:300] if lines else f"SFTP exited with status {process.returncode}.")
                return
            raise OSError("SFTP transfer stopped or timed out.")
        finally:
            if process.poll() is None:
                process.kill()


def _signature(path: Path) -> str:
    stat = path.stat()
    return f"{stat.st_ino}:{stat.st_size}:{stat.st_mtime_ns}:{stat.st_ctime_ns}"


def _verify_transfer(target, source, returned, pending, stopping, *, timeout=300):
    _run_batch(target, [
        f"put {_batch_path(source)} {pending}", f"get {pending} {_batch_path(returned)}",
    ], stopping, timeout=timeout)
    if file_digest(returned) != file_digest(source):
        raise OSError("SFTP checksum verification failed.")


def test_destination(value: str) -> None:
    """Verify the destination allows uploading, reading back, renaming, and deletion."""
    target = parse_destination(value)
    stopping = threading.Event()
    probe = f".sensorius-test-{uuid4().hex}"
    pending = probe + ".part"
    with tempfile.TemporaryDirectory(prefix="sensorius-sftp-") as directory:
        source = Path(directory) / "test"
        returned = Path(directory) / "returned"
        source.write_bytes(b"Sensorius SFTP connection test\n")
        try:
            _verify_transfer(target, source, returned, pending, stopping, timeout=20)
            _run_batch(target, [f"rename {pending} {probe}", f"rm {probe}"], stopping, timeout=20)
        except (OSError, ValueError):
            try:
                _run_batch(target, [f"-rm {pending}", f"-rm {probe}"], stopping, timeout=10)
            except OSError:
                pass
            raise


class ArchiveCopy:
    """Retry and track weekly copies independently of local archive maintenance."""

    def __init__(self, archives):
        self.archives = archives
        self.last_success = None
        self.error = None
        self.pending = None
        self.destination = None

    def _configured(self, target, stopping):
        settings = self.archives.settings_values()
        if stopping.is_set():
            return False
        if isinstance(target, Path):
            return settings["archive_destination"] == "folder" and settings["archive_folder_path"] == str(target)
        return settings["archive_sftp_enabled"] and parse_destination(settings["archive_sftp_url"]) == target

    def _sync(self, target: SftpDestination | Path, stopping: threading.Event) -> None:
        directory = self.archives.directory
        files = sorted(path for path in directory.glob("sensorius-????-W??.sqlite3") if WEEKLY_NAME.fullmatch(path.name))
        self.pending = bool(files)
        if not files:
            return
        folder = isinstance(target, Path)
        destination = str(target) if folder else target.url
        ledger_name = "folder_transfers.sqlite3" if folder else "sftp_transfers.sqlite3"
        with closing(sqlite3.connect(directory.parent / ledger_name)) as ledger:
            ledger.execute("""CREATE TABLE IF NOT EXISTS uploaded (
                destination TEXT, filename TEXT, signature TEXT, digest TEXT, verified TEXT,
                PRIMARY KEY(destination, filename)
            )""")
            previous = ledger.execute("SELECT MAX(verified) FROM uploaded WHERE destination=?", (destination,)).fetchone()[0]
            self.last_success = previous
            bad_archive = None
            conflict = None
            for path in files:
                if not self._configured(target, stopping):
                    return
                signature = _signature(path)
                prior = ledger.execute(
                    "SELECT signature, digest, verified FROM uploaded WHERE destination=? AND filename=?",
                    (destination, path.name),
                ).fetchone()
                copy_path = target / path.name if folder else None
                if prior and prior[0] == signature and (
                    copy_path is None or (not copy_path.is_symlink() and copy_path.is_file())
                ):
                    continue
                with tempfile.TemporaryDirectory(prefix="sensorius-archive-copy-") as staging:
                    snapshot = Path(staging) / path.name
                    shutil.copyfile(path, snapshot)
                    if _signature(path) != signature:
                        return
                    try:
                        with closing(read_only(snapshot, immutable=True)) as archive:
                            archive_period(archive, path.name, self.archives.hub_id)
                            check_integrity(archive)
                    except ARCHIVE_ERRORS:
                        bad_archive = path.name
                        continue
                    digest = file_digest(snapshot)
                    verified = prior[2] if prior else None
                    if copy_path is not None:
                        try:
                            copied = copy_to_folder(
                                snapshot, copy_path, digest, prior[1] if prior else None,
                                lambda: self._configured(target, stopping),
                            )
                        except FolderCopyConflict as exc:
                            conflict = exc
                            continue
                        if not self._configured(target, stopping):
                            return
                        if copied or not verified:
                            verified = datetime.now(timezone.utc).isoformat()
                            self.last_success = verified
                    elif not prior or digest != prior[1]:
                        pending = f".{path.name}.part"
                        _verify_transfer(target, snapshot, Path(staging) / "readback", pending, stopping)
                        if not self._configured(target, stopping):
                            return
                        _run_batch(target, [f"rename {pending} {path.name}"], stopping)
                        verified = datetime.now(timezone.utc).isoformat()
                        self.last_success = verified
                    with ledger:
                        ledger.execute("INSERT OR REPLACE INTO uploaded VALUES (?, ?, ?, ?, ?)",
                                       (destination, path.name, signature, digest, verified))
            if bad_archive:
                raise ValueError(f"Could not verify local archive {bad_archive}.")
            if conflict:
                raise conflict
            self.pending = False

    def _copy(self, mode: str, value: str, stopping: threading.Event) -> None:
        if mode == "folder":
            target = resolve_folder(value, self.archives.directory.parent)
            if target != Path(value):
                raise ValueError("The synced folder moved. Save its new path in Database settings.")
        else:
            target = parse_destination(value)
        self._sync(target, stopping)

    async def run(self, supervisor) -> None:
        """Run weekly copies with periodic retry and supervised shutdown."""
        previous = None
        due = 0.0
        while True:
            supervisor.feedthedogs("Archive Copy")
            settings = self.archives.settings_values()
            mode = settings["archive_destination"]
            value = settings["archive_folder_path"] if mode == "folder" else settings["archive_sftp_url"]
            key = (mode, value, self.archives.revision) if mode != "local" else None
            if (key and key[:2]) != (previous and previous[:2]):
                self.last_success = self.error = self.pending = None
            self.destination = mode
            if key and (key != previous or time.monotonic() >= due):
                stopping = threading.Event()
                job = None
                try:
                    job = asyncio.create_task(asyncio.to_thread(self._copy, mode, value, stopping))
                    while not job.done():
                        await asyncio.wait({job}, timeout=10)
                        supervisor.feedthedogs("Archive Copy")
                    job.result()
                    self.error = None
                except asyncio.CancelledError:
                    stopping.set()
                    if job:
                        await asyncio.gather(job, return_exceptions=True)
                    raise
                except ARCHIVE_ERRORS as exc:
                    if mode == "sftp":
                        self.error = "SFTP archive copy failed. See the Sensorius log for details."
                    elif isinstance(exc, FolderCopyConflict):
                        self.error = "A different file in the synced folder has the same name as a weekly archive."
                    else:
                        self.error = "Could not copy weekly archives. Check that the synced folder exists and is writable."
                    printDM(f"Weekly archive copy failed ({mode}): {exc}", location="Archive Copy", level="warning")
                due = time.monotonic() + 300
            previous = key
            await asyncio.sleep(10)


ArchiveSftp = ArchiveCopy
