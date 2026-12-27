"""Web server controller for starting the Sensorius UI/API service.

Responsibilities:
- configure and launch the FastAPI application
- mount static assets and Jinja templates
- register route modules and inject shared app state (settings, MQTT ingest)
- provide a single async entrypoint to run the web server in the supervisor
"""
import asyncio
import os
import plistlib
import shutil
import subprocess
import sys
import uvicorn
from pathlib import Path
from threading import Event
from . import __version__
from .project_paths import PROJECT_ROOT
from fastapi import FastAPI
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.middleware.gzip import GZipMiddleware
from .saiUtils import printDM, debug_enabled
from .saiThemeManager import ThemeManager, DASHBOARD_STARTUP_COLORS, dashboard_startup_color
import inspect

MODULE = "saiWebServer"
DEBUG = debug_enabled(MODULE)
_IMMUTABLE_STATIC_ASSETS = {"01-sensorius-overview-v5.png"}
NATIVE_WINDOW_BACKGROUND = DASHBOARD_STARTUP_COLORS["leaf"]
DESKTOP_ICON_PATH = PROJECT_ROOT / "ui_static" / "sensorius-icon.png"
MACOS_ICON_PATH = PROJECT_ROOT / "ui_static" / "sensorius-macos-icon.png"
MACOS_ICNS_PATH = Path(__file__).resolve().parent / "resources" / "Sensorius.icns"
PYTHON_PACKAGE_ROOT = Path(__file__).resolve().parents[1]
LINUX_APP_ID = "ai.sensorius.Sensorius"
MACOS_APP_NAME = "Sensorius"
MACOS_BUNDLE_ID = "com.peacehillstudios.sensorius"
MACOS_BUNDLE_RELAUNCH_ENV = "SENSORIUS_MACOS_BUNDLE_RELAUNCHED"
MACOS_LSREGISTER = Path(
    "/System/Library/Frameworks/CoreServices.framework/Frameworks/"
    "LaunchServices.framework/Support/lsregister"
)


def normalize_native_background(value: object) -> str:
    """Accept only a six-digit theme color for the initial native canvas."""
    if isinstance(value, str) and len(value) == 7 and value[0] == "#" and all(char in "0123456789abcdefABCDEF" for char in value[1:]):
        return value.lower()
    return NATIVE_WINDOW_BACKGROUND


def _desktop_exec_arg(value: str) -> str:
    """Quote one freedesktop desktop-entry Exec argument."""
    escaped = str(value).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def configure_linux_app_identity(*, python_executable: Path | None = None) -> Path | None:
    """Set the GTK app identity and install a virtualenv-backed menu launcher."""
    if not sys.platform.startswith("linux"):
        return None

    try:
        from gi.repository import GLib

        GLib.set_prgname(LINUX_APP_ID)
        GLib.set_application_name("Sensorius")
    except Exception as exc:
        printDM(f"Unable to set the Linux application ID: {exc}", location=MODULE)

    data_home = os.environ.get("XDG_DATA_HOME")
    data_root = (
        Path(data_home).expanduser()
        if data_home
        else Path.home() / ".local" / "share"
    )
    applications_dir = data_root / "applications"
    icons_dir = data_root / "icons" / "hicolor" / "512x512" / "apps"
    desktop_path = applications_dir / f"{LINUX_APP_ID}.desktop"
    themed_icon_path = icons_dir / f"{LINUX_APP_ID}.png"
    # Resolving the venv symlink selects system Python and loses GUI packages.
    python_path = str(Path(python_executable or sys.executable).absolute())
    exec_args = (
        "/usr/bin/env",
        f"PYTHONPATH={PROJECT_ROOT}",
        f"SENSORIUS_PROJECT_ROOT={PROJECT_ROOT}",
        f"SENSORIUS_RUNTIME_ROOT={PROJECT_ROOT}",
        f"SENSORIUS_ENV_FILE={PROJECT_ROOT / '.env'}",
        "WEBKIT_DISABLE_COMPOSITING_MODE=1",
        "GDK_BACKEND=wayland,x11",
        "SENSORIUS_GUI_Y=48",
        "SENSORIUS_GUI=1",
        python_path,
        "-m",
        "sensorius.saiAppLauncher",
        "--launch",
    )
    desktop_text = "\n".join(
        (
            "[Desktop Entry]",
            "Type=Application",
            "Name=Sensorius",
            "Comment=Open the Sensorius local dashboard",
            f"Exec={' '.join(_desktop_exec_arg(arg) for arg in exec_args)}",
            f"Path={PROJECT_ROOT}",
            f"Icon={DESKTOP_ICON_PATH}",
            "Terminal=false",
            "StartupNotify=true",
            "Categories=Utility;",
            f"StartupWMClass={LINUX_APP_ID}",
            "",
        )
    )

    try:
        applications_dir.mkdir(parents=True, exist_ok=True)
        icons_dir.mkdir(parents=True, exist_ok=True)
        if (
            not themed_icon_path.is_file()
            or themed_icon_path.read_bytes() != DESKTOP_ICON_PATH.read_bytes()
        ):
            temporary_icon_path = themed_icon_path.with_suffix(".png.tmp")
            shutil.copyfile(DESKTOP_ICON_PATH, temporary_icon_path)
            temporary_icon_path.replace(themed_icon_path)
        if (
            not desktop_path.is_file()
            or desktop_path.read_text(encoding="utf-8") != desktop_text
        ):
            temporary_path = desktop_path.with_suffix(".desktop.tmp")
            temporary_path.write_text(desktop_text, encoding="utf-8")
            temporary_path.replace(desktop_path)
    except OSError as exc:
        printDM(f"Unable to install the Linux desktop entry: {exc}", location=MODULE)
        return None
    return desktop_path


def relaunch_as_named_macos_app(
    *,
    bundle_root: Path | None = None,
    executable: Path | None = None,
    argv: list[str] | None = None,
    environ: dict[str, str] | None = None,
    execve=None,
) -> bool:
    """Relaunch a macOS GUI through a registered native application bundle."""
    requested_executable = Path(executable or sys.executable)
    executable_parts = requested_executable.parts
    already_bundled = any(
        part.endswith(".app")
        and executable_parts[index + 1 : index + 3] == ("Contents", "MacOS")
        for index, part in enumerate(executable_parts[:-2])
    )
    if (
        sys.platform != "darwin"
        or bool(getattr(sys, "frozen", False))
        or hasattr(sys, "_MEIPASS")
        or already_bundled
    ):
        return False
    python_executable = requested_executable.resolve()

    launch_env = dict(os.environ if environ is None else environ)
    gui_setting = str(launch_env.get("SENSORIUS_GUI") or "").strip().lower()
    if gui_setting in {"0", "false", "no", "off"}:
        return False
    relaunch_setting = str(launch_env.get(MACOS_BUNDLE_RELAUNCH_ENV) or "").strip().lower()
    if relaunch_setting in {"1", "true", "yes", "on"}:
        return False

    launch_args = list(sys.argv if argv is None else argv)
    app_bundle = bundle_root or (
        Path.home()
        / "Library"
        / "Application Support"
        / MACOS_APP_NAME
        / f"{MACOS_APP_NAME}.app"
    )
    contents_dir = app_bundle / "Contents"
    executable_dir = contents_dir / "MacOS"
    resources_dir = contents_dir / "Resources"
    bundle_executable = executable_dir / MACOS_APP_NAME
    info_path = contents_dir / "Info.plist"
    bundle_icon = resources_dir / MACOS_ICNS_PATH.name
    app_version = __version__.removeprefix("v")
    info = {
        "CFBundleDisplayName": MACOS_APP_NAME,
        "CFBundleExecutable": MACOS_APP_NAME,
        "CFBundleIdentifier": MACOS_BUNDLE_ID,
        "CFBundleIconFile": MACOS_ICNS_PATH.name,
        "CFBundleName": MACOS_APP_NAME,
        "CFBundlePackageType": "APPL",
        "CFBundleShortVersionString": app_version,
        "CFBundleVersion": app_version,
        "LSUIElement": False,
        "NSHighResolutionCapable": True,
        "NSLocalNetworkUsageDescription": (
            "Sensorius connects to MQTT brokers, Nodus sensors and switches, "
            "and other configured services on your local network."
        ),
    }

    try:
        executable_dir.mkdir(parents=True, exist_ok=True)
        resources_dir.mkdir(parents=True, exist_ok=True)
        temporary_info = info_path.with_suffix(f".plist.tmp-{os.getpid()}")
        temporary_info.write_bytes(plistlib.dumps(info, sort_keys=True))
        temporary_info.replace(info_path)

        icon_bytes = MACOS_ICNS_PATH.read_bytes()
        if not bundle_icon.is_file() or bundle_icon.read_bytes() != icon_bytes:
            temporary_icon = resources_dir / f".{MACOS_ICNS_PATH.name}.tmp-{os.getpid()}"
            shutil.copyfile(MACOS_ICNS_PATH, temporary_icon)
            temporary_icon.replace(bundle_icon)

        if not bundle_executable.is_symlink() or bundle_executable.resolve() != python_executable:
            if bundle_executable.exists() and not bundle_executable.is_symlink():
                raise OSError(f"refusing to replace non-symlink launcher: {bundle_executable}")
            temporary_executable = executable_dir / f".{MACOS_APP_NAME}.tmp-{os.getpid()}"
            if temporary_executable.is_symlink():
                temporary_executable.unlink()
            temporary_executable.symlink_to(python_executable)
            temporary_executable.replace(bundle_executable)
        os.utime(app_bundle, None)
    except OSError as exc:
        printDM(f"Unable to prepare the named macOS application launcher: {exc}", location=MODULE)
        return False

    try:
        result = subprocess.run(
            [str(MACOS_LSREGISTER), "-f", str(app_bundle)],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if result.returncode != 0:
            printDM(
                f"Unable to register the macOS application bundle (exit {result.returncode}).",
                location=MODULE,
                level="warning",
            )
    except OSError as exc:
        printDM(
            f"Unable to register the macOS application bundle: {exc}",
            location=MODULE,
            level="warning",
        )

    launch_env[MACOS_BUNDLE_RELAUNCH_ENV] = "1"
    package_root = str(PYTHON_PACKAGE_ROOT)
    existing_pythonpath = launch_env.get("PYTHONPATH")
    existing_parts = existing_pythonpath.split(os.pathsep) if existing_pythonpath else []
    launch_env["PYTHONPATH"] = os.pathsep.join(
        [package_root, *(part for part in existing_parts if part != package_root)]
    )
    launcher = execve or os.execve
    launcher(
        str(bundle_executable),
        [str(bundle_executable), "-m", "sensorius.app", *launch_args[1:]],
        launch_env,
    )
    return True


def set_macos_app_icon() -> None:
    """Set the running Cocoa application's Dock and app-switcher icon."""
    if not MACOS_ICON_PATH.is_file():
        return

    try:
        from AppKit import NSApplication, NSImage
        from PyObjCTools import AppHelper

        def apply_icon() -> None:
            icon = NSImage.alloc().initWithContentsOfFile_(str(MACOS_ICON_PATH))
            if icon is not None:
                NSApplication.sharedApplication().setApplicationIconImage_(icon)

        AppHelper.callAfter(apply_icon)
    except Exception as exc:
        printDM(f"Unable to set the macOS application icon: {exc}", location=MODULE)


class SensoriusStaticFiles(StaticFiles):
    """Serve explicitly versioned large assets without navigation revalidation."""

    async def get_response(self, path: str, scope):
        response = await super().get_response(path, scope)
        if str(path or "").lstrip("/") in _IMMUTABLE_STATIC_ASSETS:
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


class WebServerController:
    """Configure and run the FastAPI server and optional desktop webview."""

    def __init__(self, settings, net_mgr, supervisor, gc_mgr, mqtt_ingest, *, runtime_services=None):
        self.settings = settings
        self.net_mgr = net_mgr
        self.supervisor = supervisor
        self.gc_mgr = gc_mgr
        self.mqtt_ingest = mqtt_ingest
        self.app = FastAPI()
        if runtime_services is not None:
            runtime_services.attach(self.app)
        self.session_active = False
        self.host = str(os.environ.get("SENSORIUS_HTTP_HOST") or self.settings.get_setting("Network", "HTTPHOST", "0.0.0.0"))
        try:
            self.port = int(os.environ.get("SENSORIUS_HTTP_PORT") or self.settings.get_setting("Network", "HTTPPORT", 8000))
        except Exception:
            self.port = 8000

        # ultra-light health route for readiness checks
        self.app.add_api_route("/healthz", self._health_response, methods=["GET"])
        
        # Compression (nice win for templates/js/css)
        self.app.add_middleware(GZipMiddleware, minimum_size=1024)
        # Path defs for web ui components
        base_dir = PROJECT_ROOT
        ui_static_dir = (base_dir / "ui_static").resolve()
        ui_templates_dir = (base_dir / "ui_templates").resolve()

        if not ui_static_dir.exists():
            raise FileNotFoundError(f"[{MODULE}] Required ui_static directory not found at {ui_static_dir}")
        if not ui_templates_dir.exists():
            raise FileNotFoundError(f"[{MODULE}] Required ui_templates directory not found at {ui_templates_dir}")

        # Static + templates
        self.app.mount("/ui_static", SensoriusStaticFiles(directory=str(ui_static_dir)), name="ui_static")
        self.theme_manager = ThemeManager()
        self.app.state.theme_manager = self.theme_manager
        self.app.mount(
            "/theme-assets",
            StaticFiles(directory=str(self.theme_manager.assets_dir)),
            name="theme_assets",
        )
        self.templates = Jinja2Templates(directory=str(ui_templates_dir))
        # Make templates available to route modules without circular imports
        self.app.state.templates = self.templates
        
        # Schedule prewarm without returning the Task; Starlette awaits
        # awaitable startup handler results.
        self.app.add_event_handler("startup", self._schedule_prewarm)

    def _schedule_prewarm(self) -> None:
        asyncio.create_task(self._prewarm())


    async def _prewarm(self):
        """Warm DB pages & compute a first set of values/stats to avoid cold-start latency."""
        try:
            services = self.app.state.runtime_services
            routes_logger = services.data_logger
            routes_statter = services.statter

            available = await asyncio.to_thread(routes_logger.get_available_sensors)
            available = available or []
            sids = self.settings.get_all_sensor_ids() or available

            cap = 8  # keep it light
            for sid in sids[:cap]:
                # touch hot paths
                _ = await asyncio.to_thread(routes_logger.get_latest_values, sid)
                maybe_stats = await asyncio.to_thread(routes_statter.get_24hr_stats, sid)
                if inspect.isawaitable(maybe_stats):
                    await maybe_stats  # handle async statter seamlessly
                await asyncio.sleep(0)

            if DEBUG:
                printDM(f"Prewarm complete for {len(sids[:cap])} sensors", location=f"{MODULE}._prewarm")
        except Exception as e:
            printDM(f"Prewarm skipped: {e}", location=f"{MODULE}._prewarm")

    async def initialize_server(self):
        from .saiWebRoutes import register_routes

        await register_routes(self.app, self.settings, self.net_mgr, self.gc_mgr, self.mqtt_ingest)
        # Route registration also supports legacy callers without a supplied context.
        self.mqtt_ingest = self.app.state.runtime_services.mqtt_ingest
        app = self.app

        @app.api_route("/favicon.ico", methods=["GET", "HEAD"], include_in_schema=False)
        async def favicon_root():
            return FileResponse(
                PROJECT_ROOT / "ui_static" / "favicon.ico",
                media_type="image/vnd.microsoft.icon",
            )
    
        if DEBUG:
            printDM("FastAPI routes registered", location=MODULE)

    def run(self, host=None, port=None):
        host = host or self.host
        port = int(port if port is not None else self.port)
        if DEBUG:
            printDM(f"Starting FastAPI on {host}:{port}", location=MODULE)
        uvicorn.run(self.app, host=host, port=port)
        
    async def run_async(self, host=None, port=None, *, ready_event: Event | None = None):
        """Run Uvicorn and signal the desktop once its listener has started."""
        host = host or self.host
        port = int(port if port is not None else self.port)
        if DEBUG:
            printDM(f"Starting uvicorn on {host}:{port}", location=MODULE)
        self.config = uvicorn.Config(self.app, host=host, port=port, log_level="info", access_log=False)
        self.server = uvicorn.Server(self.config)

        async def announce_ready():
            while not self.is_ready():
                await asyncio.sleep(0.1)
            ready_event.set()

        ready_task = asyncio.create_task(announce_ready()) if ready_event is not None else None
        try:
            await self.server.serve()
        finally:
            if ready_task is not None:
                ready_task.cancel()
                await asyncio.gather(ready_task, return_exceptions=True)

    def _health_response(self):
        """Keep readiness text stable and advertise the selected startup color."""
        color = NATIVE_WINDOW_BACKGROUND
        try:
            selection = self.settings.get_setting("Display", "background_theme", "leaf")
            color = normalize_native_background(dashboard_startup_color(selection, self.theme_manager))
        except (OSError, ValueError, TypeError, KeyError):
            pass
        return PlainTextResponse("ok", headers={"X-Sensorius-Background": color, "Cache-Control": "no-store"})

    def is_ready(self):
        server = getattr(self, "server", None)
        return bool(getattr(server, "started", False))

async def launch_webview(url: str = "http://127.0.0.1:8000", retries: int = 10, delay: float = 1.0):
    """Launch an optional native webview after the local server is reachable."""
    import traceback, httpx
    from .saiGuiEnvironment import configure_gui_environment
    configure_gui_environment()
    if sys.platform.startswith("linux"):
        configure_linux_app_identity()
    try:
        import webview
    except Exception as e:
        from .saiUtils import printDM
        printDM(f"pywebview not available: {e} — continuing headless", location="saiWebServer")
        return None
    from .saiUtils import printDM

    if sys.platform.startswith("linux"):
        if not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
            printDM("DISPLAY/WAYLAND_DISPLAY not set; skipping GUI.", location="saiWebServer")
            return None

    if DEBUG:
        printDM("Launching webview...", location="saiWebServer")

    await asyncio.sleep(2)  # small grace, prewarm also runs

    base_url = url.rstrip("/")
    health_url = f"{base_url}/healthz"

    # --- Wait for server readiness ---
    server_ready = False
    startup_background = NATIVE_WINDOW_BACKGROUND
    for attempt in range(retries):
        try:
            async with httpx.AsyncClient() as client:
                r = await client.get(health_url, timeout=3.0)
                if r.status_code == 200:
                    startup_background = normalize_native_background(getattr(r, "headers", {}).get("X-Sensorius-Background"))
                    if DEBUG:
                        printDM(f"Web server ready after {attempt+1} attempts", location="saiWebServer")
                    server_ready = True
                    break
        except Exception as e:
            printDM(f"[Attempt {attempt+1}/{retries}] Web view not ready: {e}", location="saiWebServer")
        await asyncio.sleep(delay + attempt * 0.25)

    if not server_ready:
        printDM(f"Web view @ {base_url} not ready after {retries} attempts — skipping GUI", location="saiWebServer")
        return None

    # --- Compute initial route (prefer Advanced modal for first available switch) ---
    initial_url = base_url  

    # --- Launch pywebview ---
    try:
        def _int_env(name: str, default: int) -> int:
            raw_value = os.environ.get(name)
            if raw_value is None:
                return default
            try:
                return int(raw_value)
            except ValueError:
                return default

        window = webview.create_window(
            "Sensorius Automatio Instrumentorum",
            initial_url,
            width=_int_env("SENSORIUS_GUI_WIDTH", 1920),
            height=_int_env("SENSORIUS_GUI_HEIGHT", 1000),
            x=_int_env("SENSORIUS_GUI_X", 0),
            y=_int_env("SENSORIUS_GUI_Y", 48),
            resizable=True, frameless=False, confirm_close=True,
            background_color=startup_background,
        )
        from .saiAutomationFileDialogs import attach_automation_file_dialogs
        attach_automation_file_dialogs(window, base_url)
        from .saiNativeScrollProfile import attach_native_scroll_profile
        attach_native_scroll_profile(window)
        if DEBUG:
            printDM(f"Web view created at {initial_url}", location="saiWebServer")
        return window
    except Exception as e:
        printDM(f"Webview failed to start: {e}", location="saiWebServer")
        printDM(traceback.format_exc(), location="saiWebServer")
        return None
