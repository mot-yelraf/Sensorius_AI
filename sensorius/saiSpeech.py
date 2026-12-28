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

from .saiLocalization import CATALOGS, DEFAULT_LOCALE

DEFAULT_VOICE = "female"
VOICE_CHOICES = (DEFAULT_VOICE, "male")
ESPEAK_VARIANTS = {"female": "f2", "male": "m2"}
ESPEAK_WORDS_PER_MINUTE = 150
ESPEAK_LANGUAGES = {
    "en-US": "en-us", "ar": "ar", "de-DE": "de", "es-419": "es-419",
    "fr-CA": "fr-fr", "hi-IN": "hi", "it-IT": "it", "ja-JP": "ja",
    "nl-NL": "nl", "pl-PL": "pl", "pt-BR": "pt-br", "uk-UA": "uk",
    "zh-Hans-CN": "cmn",
}
FOLLOW_DISPLAY = "display"

# Dialect labels and Apple voice preferences are independent of UI translation catalogs.
SPEECH_DIALECTS = {
    "en-US": ("English — United States", "en-US", ("Samantha", "Victoria"), ("Reed", "Alex", "Fred")),
    "en-GB": ("English — United Kingdom", "en-GB", ("Serena", "Kate"), ("Daniel",)),
    "en-GB-scotland": ("English — Scotland", "en-SC", ("Fiona",), ()),
    "en-029": ("English — Caribbean", "en-029", (), ()),
    "en-AU": ("English — Australia", "en-AU", ("Karen",), ("Lee",)),
    "en-IE": ("English — Ireland", "en-IE", ("Moira",), ()),
    "es-ES": ("Español — España", "es-ES", ("Mónica", "Monica"), ("Jorge",)),
    "es-419": ("Español — Latinoamérica", "es-MX", ("Paulina",), ("Juan",)),
    "fr-FR": ("Français — France", "fr-FR", ("Audrey", "Aurélie", "Aurelie"), ("Thomas", "Jacques")),
    "fr-BE": ("Français — Belgique", "fr-BE", (), ()),
    "fr-CH": ("Français — Suisse", "fr-CH", (), ()),
    "fr-CA": ("Français — Canada", "fr-CA", ("Amélie", "Amelie"), ("Nicolas",)),
    "de-DE": ("Deutsch — Deutschland", "de-DE", ("Anna", "Petra"), ("Markus", "Yannick")),
    "uk-UA": ("Українська — Україна", "uk-UA", ("Lesya",), ()),
    "pt-PT": ("Português — Portugal", "pt-PT", ("Joana",), ("Joaquim",)),
    "pt-BR": ("Português — Brasil", "pt-BR", ("Luciana",), ("Felipe",)),
    "ar": ("العربية", "ar-001", (), ("Majed", "Maged")),
    "hi-IN": ("हिन्दी", "hi-IN", ("Lekha",), ()),
    "it-IT": ("Italiano", "it-IT", ("Alice",), ("Luca",)),
    "ja-JP": ("日本語", "ja-JP", ("Kyoko",), ("Otoya",)),
    "nl-NL": ("Nederlands", "nl-NL", ("Claire",), ("Xander",)),
    "pl-PL": ("Polski", "pl-PL", ("Zosia",), ()),
    "zh-Hans-CN": ("普通话", "zh-CN", ("Tingting",), ()),
    "id-ID": ("Bahasa Indonesia", "id-ID", ("Damayanti",), ()),
}
ESPEAK_DIALECTS = {
    **ESPEAK_LANGUAGES,
    "en-GB": "en-gb", "en-GB-scotland": "en-gb-scotland", "en-029": "en-029",
    "en-AU": "en-au", "en-IE": "en-ie", "es-ES": "es",
    "fr-FR": "fr-fr", "fr-BE": "fr-be", "fr-CH": "fr-ch", "fr-CA": "fr-ca",
    "pt-PT": "pt", "id-ID": "id",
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


def _mac_voice_listing():
    try:
        return subprocess.check_output(["/usr/bin/say", "-v", "?"], encoding="utf-8", errors="replace", timeout=3)
    except (OSError, subprocess.SubprocessError):
        return ""


def _mac_voice_names(listing):
    installed = {}
    for line in listing.splitlines():
        fields = line.partition("#")[0].strip().rsplit(maxsplit=1)
        if len(fields) == 2:
            name, tag = fields
            installed[(tag.replace("_", "-"), name.partition(" (")[0])] = name
    return installed


def _espeak_data_args(system, executable):
    directory = Path(executable).parent
    if system == "Windows" and (directory / "espeak-ng-data").is_dir():
        return [f"--path={directory}"]
    return []


def _espeak_voice_languages(executable, data_args):
    if not executable:
        return {}
    try:
        listing = subprocess.check_output([executable, *data_args, "--voices"], encoding="utf-8",
                                          errors="replace", timeout=3,
                                          creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    except (OSError, subprocess.SubprocessError):
        return None
    return {fields[1].lower(): fields[4] for fields in map(str.split, listing.splitlines()[1:])
            if len(fields) >= 5 and not fields[4].startswith(("mb/", "!v/"))}


def _espeak_variant(locale, voice, inventory):
    voice_file = inventory.get(locale, locale) if inventory is not None else locale
    # Some dialect aliases silently drop the variant unless given the native voice file.
    identifier = locale if voice_file.rsplit("/", 1)[-1].lower() == locale else voice_file
    return f"{identifier}+{ESPEAK_VARIANTS[voice]}"


def _voice_candidates(dialect, voice, mac_voices, espeak_languages, *, fallback=False):
    base = dialect.split("-", 1)[0]
    catalog = DEFAULT_LOCALE if base == "en" else CATALOGS.get(base, dialect)
    dialects = (dialect, catalog) if fallback and catalog != dialect else (dialect,)
    for selected in dialects:
        _, apple_locale, female, male = SPEECH_DIALECTS[selected]
        names = female if voice == "female" else male
        if selected != DEFAULT_LOCALE:
            names += ("Flo", "Shelley", "Sandy") if voice == "female" else ("Reed", "Eddy", "Rocko")
        for name in names:
            if installed := mac_voices.get((apple_locale, name)):
                yield "macOS", installed
        espeak_locale = ESPEAK_DIALECTS.get(selected)
        if espeak_locale and espeak_languages is not None and espeak_locale in espeak_languages:
            yield "eSpeak NG", _espeak_variant(espeak_locale, voice, espeak_languages)
    legacy_locale = ESPEAK_LANGUAGES.get(catalog)
    tried_locales = {ESPEAK_DIALECTS.get(selected) for selected in dialects}
    if fallback and legacy_locale and (
        espeak_languages is None or legacy_locale in espeak_languages and legacy_locale not in tried_locales
    ):
        yield "eSpeak NG", _espeak_variant(legacy_locale, voice, espeak_languages)


def _voice_info(dialect, inventory, *, fallback=False):
    info = {}
    for voice in VOICE_CHOICES:
        if candidate := next(_voice_candidates(dialect, voice, *inventory, fallback=fallback), None):
            engine, name = candidate
            info[voice] = f"{name} · {engine}" if engine == "macOS" else f"{voice}2 · {engine} ({name})"
    return info


def _speech_inventory(system, executable, data_args):
    listing = _mac_voice_listing() if system == "Darwin" else ""
    return _mac_voice_names(listing), _espeak_voice_languages(executable, data_args)


def speech_dialect_options(follow_dialect: str) -> dict[str, dict[str, str]]:
    """Report the primary hub voices by dialect and the current Display preference."""
    system, executable = platform.system(), _espeak()
    data_args = _espeak_data_args(system, executable) if executable else []
    inventory = _speech_inventory(system, executable, data_args)
    options = {dialect: info for dialect in SPEECH_DIALECTS if (info := _voice_info(dialect, inventory))}
    options[FOLLOW_DISPLAY] = _voice_info(follow_dialect, inventory, fallback=True)
    return options


async def render_speech(text: str, voice: str, *, language: str = DEFAULT_LOCALE) -> bytes:
    """Return speech rendered locally as WAV audio."""
    if voice not in VOICE_CHOICES or not text.strip():
        raise ValueError("Choose an enabled voice and enter announcement content.")
    if language not in SPEECH_DIALECTS:
        raise ValueError("Choose a supported announcement language.")
    text = text[:MAX_SPEECH_TEXT].replace("[[", "[ [")
    with tempfile.TemporaryDirectory(prefix="sensorius-speech-") as directory:
        output = Path(directory) / "speech.wav"
        system, executable = platform.system(), _espeak()
        data_args = _espeak_data_args(system, executable) if executable else []
        inventory = await asyncio.to_thread(_speech_inventory, system, executable, data_args)
        candidates = list(_voice_candidates(language, voice, *inventory, fallback=True))
        if not candidates:
            raise RuntimeError("Install eSpeak NG or a macOS voice for the selected language on the Sensorius hub.")
        for engine, name in candidates:
            if engine == "macOS":
                source = output.with_suffix(".txt")
                source.write_text(text, encoding="utf-8")
                command = ["/usr/bin/say", "-v", name, "--file-format=WAVE", "--data-format=LEI16",
                           "-f", str(source), "-o", str(output)]
                input_data = None
            else:
                command = [executable, *data_args, "-b", "1", "-v", name,
                           "-s", str(ESPEAK_WORDS_PER_MINUTE), "-w", str(output), "--stdin"]
                input_data = text.encode("utf-8")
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
