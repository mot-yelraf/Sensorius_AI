"""Synthesize bounded WAV clips and play them through the hub's audio output.

The platform adapters follow Caelus's local speech path. Each subprocess is
time-limited and terminated on shutdown.
"""

import asyncio
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import wave

VOICE_CHOICES = ("off", "default", "female", "male")
MAX_SPEECH_TEXT = 1000


async def _run(command, *, input_data=None, timeout=20):
    process = await asyncio.create_subprocess_exec(
        *command,
        stdin=subprocess.PIPE if input_data is not None else subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    try:
        await asyncio.wait_for(process.communicate(input_data), timeout)
        if process.returncode:
            raise RuntimeError(f"{Path(command[0]).name} exited with status {process.returncode}.")
    finally:
        if process.returncode is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass
            await process.wait()


def _espeak():
    executable = shutil.which("espeak-ng")
    if executable:
        return executable
    system = platform.system()
    if system == "Windows":
        directories = [os.environ.get(key) for key in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)")]
        paths = [Path(directory) / "eSpeak NG/espeak-ng.exe" for directory in directories if directory]
    elif system == "Darwin":
        paths = [Path("/opt/homebrew/bin/espeak-ng"), Path("/usr/local/bin/espeak-ng")]
    else:
        return None
    return next((str(path) for path in paths if path.is_file()), None)


def _clip_duration(output):
    if output.stat().st_size > 8_000_000:
        raise ValueError("Speech audio exceeds the size limit.")
    with wave.open(str(output), "rb") as clip:
        if not clip.getnframes() or not clip.readframes(1):
            raise ValueError("The speech engine produced empty audio.")
        return clip.getnframes() / clip.getframerate()


async def render_speech(text: str, voice: str) -> bytes:
    """Return speech rendered locally as WAV audio."""
    if voice not in VOICE_CHOICES[1:] or not text.strip():
        raise ValueError("Choose an enabled voice and enter announcement content.")
    text = text[:MAX_SPEECH_TEXT].replace("[[", "[ [")
    with tempfile.TemporaryDirectory(prefix="sensorius-speech-") as directory:
        output = Path(directory) / "speech.wav"
        engines = []
        system = platform.system()
        if system == "Darwin":
            source = output.with_suffix(".txt")
            source.write_text(text, encoding="utf-8")
            voices = {"default": (None,), "female": ("Samantha", "Victoria"), "male": ("Reed", "Alex")}
            for name in voices[voice]:
                options = ["-v", name] if name else []
                engines.append((["/usr/bin/say", *options, "--file-format=WAVE", "--data-format=LEI16",
                                 "-f", str(source), "-o", str(output)], None))
        if executable := _espeak():
            variant = {"default": "", "female": "+f2", "male": "+m2"}[voice]
            install_dir = Path(executable).parent
            # The Windows MSI puts its voice data alongside the executable.
            data_path = [f"--path={install_dir}"] if system == "Windows" and (install_dir / "espeak-ng-data").is_dir() else []
            engines.append(([executable, *data_path, "-b", "1", "-v", "en-us" + variant, "-w", str(output), "--stdin"],
                            text.encode("utf-8")))
        if not engines:
            raise RuntimeError("Install eSpeak NG on the Sensorius hub to enable speech.")
        for command, input_data in engines:
            try:
                await _run(command, input_data=input_data)
                _clip_duration(output)
                return output.read_bytes()
            except (OSError, TimeoutError, RuntimeError, ValueError, EOFError, wave.Error):
                output.unlink(missing_ok=True)
        raise RuntimeError("Speech synthesis failed. Check the installed voices or eSpeak NG.")


async def play_on_host(audio: bytes) -> None:
    """Play one clip through the hub's default audio output."""
    with tempfile.TemporaryDirectory(prefix="sensorius-audio-") as directory:
        output = Path(directory) / "speech.wav"
        output.write_bytes(audio)
        system = platform.system()
        if system == "Darwin":
            players = [["/usr/bin/afplay", str(output)]]
        elif system == "Windows":
            players = [[sys.executable, "-c",
                        "import sys,winsound; winsound.PlaySound(sys.argv[1], winsound.SND_FILENAME)",
                        str(output)]]
        else:
            players = [[program, str(output)] for name in ("paplay", "aplay") if (program := shutil.which(name))]
        timeout = _clip_duration(output) + 10
        for command in players:
            try:
                await _run(command, timeout=timeout)
                return
            except (OSError, TimeoutError, RuntimeError):
                continue
        raise RuntimeError("Hub audio playback failed. Check its audio output and player.")
