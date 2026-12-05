"""Open the host's native archive folder picker.

Local browsers can choose or create a directory using the desktop dialog.
Headless services and remote browsers use a manually entered host path.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

from starlette.requests import Request

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}

MACOS_DIALOG = '''
use framework "AppKit"
use scripting additions

set pickerApp to current application's NSApplication's sharedApplication()
pickerApp's setActivationPolicy_(current application's NSApplicationActivationPolicyAccessory)
pickerApp's activateIgnoringOtherApps_(true)
set panel to current application's NSOpenPanel's openPanel()
panel's setMessage_("Choose a synced folder for Sensorius archives")
panel's setCanChooseFiles_(false)
panel's setCanChooseDirectories_(true)
panel's setCanCreateDirectories_(true)
if (panel's runModal()) is (current application's NSModalResponseOK) then
    return (panel's URL()'s |path|()) as text
end if
return ""
'''

WINDOWS_DIALOG = '''
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Windows.Forms
$dialog = New-Object System.Windows.Forms.FolderBrowserDialog
$dialog.Description = 'Choose a synced folder for Sensorius archives'
$dialog.ShowNewFolderButton = $true
try {
    if ($dialog.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) {
        [Console]::WriteLine($dialog.SelectedPath)
    }
} finally {
    $dialog.Dispose()
}
'''


def _picker_command() -> list[str]:
    if sys.platform == "darwin":
        return ["/usr/bin/osascript", "-e", MACOS_DIALOG]
    if sys.platform == "win32":
        powershell = shutil.which("powershell.exe")
        if powershell:
            return [powershell, "-STA", "-NoProfile", "-NonInteractive", "-Command", WINDOWS_DIALOG]
    if sys.platform.startswith("linux") and (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        zenity = shutil.which("zenity")
        if zenity:
            return [zenity, "--file-selection", "--directory", "--title=Choose a synced folder for Sensorius archives"]
    return []


def local_dashboard(request: Request) -> bool:
    """Require a loopback connection and a loopback dashboard hostname."""
    return bool(
        request.client and request.client.host in LOCAL_HOSTS
        and request.url.hostname in LOCAL_HOSTS
    )


def folder_picker_available() -> bool:
    """Return whether the host can launch a picker for a local browser."""
    return bool(_picker_command())


def choose_host_folder() -> str | None:
    """Return the selected directory, or None when the user cancels."""
    command = _picker_command()
    if not command:
        raise OSError("Native folder picker is unavailable")
    options = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    result = subprocess.run(command, capture_output=True, encoding="utf-8", timeout=300, **options)
    if sys.platform.startswith("linux") and result.returncode == 1 and not result.stderr:
        return None  # Zenity reports cancellation using exit status 1.
    result.check_returncode()
    selected = result.stdout.rstrip("\r\n")
    if not selected:
        return None
    path = Path(selected)
    if not path.is_absolute() or not path.is_dir():
        raise ValueError("Folder picker returned an invalid directory")
    return str(path)
