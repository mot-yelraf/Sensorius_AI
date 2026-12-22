"""Test foreground shutdown helpers used by terminal-launched Sensorius."""

import asyncio
import os
import sys
from threading import Event
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from sensorius import app as sensorius_app
from sensorius import saiWebServer


def test_linux_shutdown_quits_gtk_application_without_confirmation():
    calls = []
    application = SimpleNamespace(quit=lambda: calls.append("quit"))
    native_window = SimpleNamespace(get_application=lambda: application)
    window = SimpleNamespace(
        native=native_window,
        destroy=lambda: calls.append("destroy"),
    )

    sensorius_app._close_window_for_shutdown(window, is_linux=True)

    assert calls == ["quit"]


def test_shutdown_uses_webview_destroy_without_a_gtk_application():
    calls = []
    window = SimpleNamespace(
        native=None,
        destroy=lambda: calls.append("destroy"),
    )

    sensorius_app._close_window_for_shutdown(window, is_linux=True)

    assert calls == ["destroy"]


def test_shutdown_request_wakes_async_runtime():
    async def exercise():
        shutdown_requested = Event()
        waiter = asyncio.create_task(
            sensorius_app._wait_for_shutdown_request(shutdown_requested)
        )
        await asyncio.sleep(0)
        assert not waiter.done()
        shutdown_requested.set()
        await asyncio.wait_for(waiter, timeout=1.0)

    asyncio.run(exercise())


def test_webview_exit_requests_backend_shutdown():
    shutdown_requested = Event()

    sensorius_app._request_shutdown_after_webview_exit(shutdown_requested)

    assert shutdown_requested.is_set()


@pytest.mark.parametrize("backend_ready", [True, False])
def test_required_desktop_failure_stops_backend_and_releases_lock(monkeypatch, backend_ready):
    calls = []
    shutdown_events = []
    monkeypatch.setattr(sensorius_app, "relaunch_as_named_macos_app", lambda: False)
    monkeypatch.setattr(sensorius_app, "configure_logging", lambda: None)
    monkeypatch.setattr(sensorius_app, "saiSettings", lambda **kwargs: SimpleNamespace(
        get_setting=lambda *args: 8123,
    ))
    lock = SimpleNamespace(acquire=lambda: True, release=lambda: calls.append("release"))
    monkeypatch.setattr(sensorius_app, "SensoriusInstanceLock", lambda port: lock)
    def make_thread(*, target, args, daemon):
        shutdown_events.append(args[0])

        def start():
            calls.append("start")
            if backend_ready:
                args[1].set()

        return SimpleNamespace(start=start, is_alive=lambda: False)
    monkeypatch.setattr(sensorius_app, "Thread", make_thread)
    async def fail_window(*, url):
        assert url == "http://127.0.0.1:8123/"
        calls.append("launch")
        return None
    monkeypatch.setattr(sensorius_app, "launch_webview", fail_window)
    monkeypatch.setenv("SENSORIUS_GUI", "1")
    monkeypatch.delenv("SENSORIUS_GUI_URL", raising=False)
    monkeypatch.delenv("SENSORIUS_HTTP_PORT", raising=False)
    message = "No Sensorius desktop window" if backend_ready else "stopped before its desktop web server was ready"
    with pytest.raises(RuntimeError, match=message):
        sensorius_app.run_application(require_gui=True)
    assert calls == (["start", "launch", "release"] if backend_ready else ["start", "release"])
    assert shutdown_events[0].is_set()


def test_embedded_webview_holds_off_until_the_backend_listener_is_ready(monkeypatch):
    calls = []
    shutdown = Event()

    class ReadyEvent(Event):
        def wait(self, timeout=None):
            assert calls == ["start"]
            calls.append("ready")
            self.set()
            return True

    events = iter((shutdown, ReadyEvent()))
    monkeypatch.setattr(sensorius_app, "Event", lambda: next(events))
    monkeypatch.setattr(sensorius_app, "relaunch_as_named_macos_app", lambda: False)
    monkeypatch.setattr(sensorius_app, "configure_logging", lambda: None)
    monkeypatch.setattr(sensorius_app, "saiSettings", lambda **kwargs: SimpleNamespace(get_setting=lambda *args: 8000))
    monkeypatch.setattr(sensorius_app, "SensoriusInstanceLock", lambda port: SimpleNamespace(
        acquire=lambda: True, release=lambda: None,
    ))
    monkeypatch.setattr(sensorius_app, "Thread", lambda **kwargs: SimpleNamespace(
        start=lambda: calls.append("start"), is_alive=lambda: not shutdown.is_set(), join=lambda: None,
    ))

    async def launch(*, url):
        assert calls == ["start", "ready"]
        calls.append("launch")

    monkeypatch.setattr(sensorius_app, "launch_webview", launch)
    monkeypatch.setenv("SENSORIUS_GUI", "1")
    sensorius_app.run_application()
    assert calls == ["start", "ready", "launch"]


@pytest.mark.asyncio
async def test_web_server_signals_readiness_only_after_uvicorn_starts(monkeypatch):
    starting = asyncio.Event()
    bound = asyncio.Event()
    stop = asyncio.Event()
    desktop_ready = Event()

    class Server:
        started = False

        def __init__(self, config):
            pass

        async def serve(self):
            starting.set()
            await bound.wait()
            self.started = True
            await stop.wait()

    monkeypatch.setattr(saiWebServer.uvicorn, "Server", Server)
    controller = saiWebServer.WebServerController.__new__(saiWebServer.WebServerController)
    controller.app = object()
    controller.host = "127.0.0.1"
    controller.port = 8000
    task = asyncio.create_task(controller.run_async(ready_event=desktop_ready))
    try:
        await asyncio.wait_for(starting.wait(), timeout=1)
        assert not desktop_ready.is_set()
        bound.set()
        assert await asyncio.to_thread(desktop_ready.wait, 1)
    finally:
        stop.set()
        await asyncio.wait_for(task, timeout=1)
