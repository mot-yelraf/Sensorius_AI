"""Synthesize bounded WAV clips and play them through the hub's audio output.

The platform adapters follow Caelus's local speech path. Each subprocess is
time-limited and terminated on shutdown.
"""

import asyncio
import io
import math
import os
from pathlib import Path
import platform
import shutil
import struct
import subprocess
import sys
import tempfile
import wave

from .saiLocalization import DEFAULT_LOCALE

VOICE_CHOICES = ("off", "default", "female", "male")
ESPEAK_WORDS_PER_MINUTE = 150
ESPEAK_LANGUAGES = {
    "en-US": "en-us", "ar": "ar", "de-DE": "de", "es-419": "es-419",
    "fr-CA": "fr-fr", "hi-IN": "hi", "it-IT": "it", "ja-JP": "ja",
    "nl-NL": "nl", "pl-PL": "pl", "pt-BR": "pt-br", "uk-UA": "uk",
    "zh-Hans-CN": "cmn",
}
MAX_SPEECH_TEXT = 1000
MAX_SPEECH_BYTES = 8_000_000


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
    if output.stat().st_size > MAX_SPEECH_BYTES:
        raise ValueError("Speech audio exceeds the size limit.")
    with wave.open(str(output), "rb") as clip:
        return _wav_duration(clip)


def _wav_duration(clip):
    if not clip.getnframes() or not clip.readframes(1):
        raise ValueError("The speech engine produced empty audio.")
    return clip.getnframes() / clip.getframerate()


def _is_raspberry_pi():
    try:
        return b"raspberry pi" in Path("/proc/device-tree/model").read_bytes().lower()
    except OSError:
        return False


def _stage_playback(output, audio, *, warm_up):
    if len(audio) > MAX_SPEECH_BYTES:
        raise ValueError("Speech audio exceeds the size limit.")
    with wave.open(io.BytesIO(audio), "rb") as clip:
        duration = _wav_duration(clip)
        if warm_up and clip.getsampwidth() == 2:
            rate, channels = clip.getframerate(), clip.getnchannels()
            tone_frames = rate * 4 // 5
            fade_frames = max(1, rate // 25)
            phase_step = math.tau * 330 / rate
            lead = bytearray()
            for index in range(tone_frames):
                fade = min(1, index / fade_frames, (tone_frames - index) / fade_frames)
                gain = (1 - math.cos(math.pi * fade)) / 2
                sample = round(1800 * gain * math.sin(phase_step * index))
                lead.extend(struct.pack("<h", sample) * channels)
            lead.extend(bytes((rate - tone_frames) * channels * 2))
            clip.rewind()
            with wave.open(str(output), "wb") as playback:
                playback.setparams(clip.getparams())
                playback.writeframesraw(lead)
                playback.writeframes(clip.readframes(clip.getnframes()))
            return duration + 1
    output.write_bytes(audio)
    return duration


def _mac_language_voices(language, voice):
    try:
        listing = subprocess.check_output(["/usr/bin/say", "-v", "?"], text=True, timeout=3)
    except (OSError, subprocess.SubprocessError):
        return ()
    region = {"es-419": "es-MX", "zh-Hans-CN": "zh-CN"}.get(language, language)
    base = region.split("-", 1)[0]
    preferred = {
        "default": ("Flo", "Reed"), "female": ("Flo", "Shelley", "Sandy"),
        "male": ("Reed", "Eddy", "Rocko"),
    }[voice]
    candidates = {}
    for line in listing.splitlines():
        fields = line.partition("#")[0].strip().rsplit(maxsplit=1)
        if len(fields) != 2:
            continue
        name, tag = fields[0], fields[1].replace("_", "-")
        if tag.split("-", 1)[0] != base:
            continue
        short_name = name.split(" (", 1)[0]
        rank = preferred.index(short_name) if short_name in preferred else len(preferred)
        candidates[name] = (tag != region, rank)
    return tuple(sorted(candidates, key=candidates.__getitem__)[:3])


async def render_speech(text: str, voice: str, *, language: str = DEFAULT_LOCALE) -> bytes:
    """Return speech rendered locally as WAV audio."""
    if voice not in VOICE_CHOICES[1:] or not text.strip():
        raise ValueError("Choose an enabled voice and enter announcement content.")
    if language not in ESPEAK_LANGUAGES:
        raise ValueError("Choose a supported announcement language.")
    text = text[:MAX_SPEECH_TEXT].replace("[[", "[ [")
    with tempfile.TemporaryDirectory(prefix="sensorius-speech-") as directory:
        output = Path(directory) / "speech.wav"
        engines = []
        system = platform.system()
        if system == "Darwin":
            source = output.with_suffix(".txt")
            source.write_text(text, encoding="utf-8")
            if language == DEFAULT_LOCALE and voice != "default":
                voices = {"female": ("Samantha", "Victoria"), "male": ("Reed", "Alex")}[voice]
            else:
                voices = await asyncio.to_thread(_mac_language_voices, language, voice)
            for name in voices:
                engines.append((["/usr/bin/say", "-v", name, "--file-format=WAVE", "--data-format=LEI16",
                                 "-f", str(source), "-o", str(output)], None))
        if executable := _espeak():
            variant = {"default": "", "female": "+f2", "male": "+m2"}[voice]
            install_dir = Path(executable).parent
            # The Windows MSI puts its voice data alongside the executable.
            data_path = [f"--path={install_dir}"] if system == "Windows" and (install_dir / "espeak-ng-data").is_dir() else []
            engines.append((
                [executable, *data_path, "-b", "1", "-v", ESPEAK_LANGUAGES[language] + variant,
                 "-s", str(ESPEAK_WORDS_PER_MINUTE), "-w", str(output), "--stdin"],
                text.encode("utf-8"),
            ))
        if not engines:
            raise RuntimeError("Install eSpeak NG or a macOS voice for the selected language on the Sensorius hub.")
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
        system = platform.system()
        # Some Pi audio outputs need a signal before the speech can be heard.
        warm_up = system == "Linux" and _is_raspberry_pi()
        duration = await asyncio.to_thread(_stage_playback, output, audio, warm_up=warm_up)
        if system == "Darwin":
            players = [["/usr/bin/afplay", str(output)]]
        elif system == "Windows":
            players = [[sys.executable, "-c",
                        "import sys,winsound; winsound.PlaySound(sys.argv[1], winsound.SND_FILENAME)",
                        str(output)]]
        else:
            players = [[program, str(output)] for name in ("paplay", "aplay") if (program := shutil.which(name))]
        for command in players:
            try:
                await _run(command, timeout=duration + 10)
                return
            except (OSError, TimeoutError, RuntimeError):
                continue
        raise RuntimeError("Hub audio playback failed. Check its audio output and player.")
