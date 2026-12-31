"""Turns an uploaded file into what redline plays, draws and compares. Uses afconvert, which every Mac has.

The levels and the fingerprint come from the listening copy, not from the original: a format such as MP3 may add a
few milliseconds at the start, and the line has to stand exactly where the sound is.
"""
from __future__ import annotations

import struct
import subprocess
import tempfile
from pathlib import Path

import numpy as np

import compare

RATE = compare.RATE
LEVELS = 100  # values a second
SCRUB = 16000  # what is heard while a line or an edge is dragged


class Unreadable(Exception):
    pass


def _convert(source: Path, target: Path, *options: str) -> bool:
    return subprocess.run(["/usr/bin/afconvert", *options, str(source), str(target)], capture_output=True).returncode == 0


def samples(path: Path, rate: int = RATE) -> np.ndarray:
    """The whole file as one mono channel."""
    with tempfile.TemporaryDirectory() as d:
        wav = Path(d, "mono.wav")
        mono = ("-f", "WAVE", "-d", f"LEI16@{rate}", "-c", "1")
        if not _convert(path, wav, *mono, "--mix") and not _convert(path, wav, *mono):  # mixing one channel is refused
            raise Unreadable("This Mac can't read any audio in this file.")
        with wav.open("rb") as f:  # Python's own wave module refuses the extensible header afconvert likes to write
            f.seek(12)
            while head := f.read(8):
                name, size = struct.unpack("<4sI", head)
                if name == b"data":
                    return np.frombuffer(f.read(size), dtype="<i2")
                f.seek(size + size % 2, 1)
    raise Unreadable("There is no sound in this file.")


def prepare(original: Path, folder: Path) -> float:
    """Writes listen.m4a, levels.bin, print.npy and scrub.pcm next to each other. Returns the length in seconds."""
    listen, aac = folder / "listen.m4a", ("-f", "m4af", "-d", "aac@48000")
    if not any(_convert(original, listen, *aac, *more) for more in (("-b", "160000"), (), ("-c", "2", "--mix"))):
        raise Unreadable("This Mac can't read any audio in this file.")
    sound = samples(listen)
    if len(sound) < RATE / 2:
        raise Unreadable("There is no sound in this file.")
    (folder / "levels.bin").write_bytes(levels(sound).tobytes())
    np.save(folder / "print.npy", compare.fingerprint(sound))
    (folder / "scrub.pcm").write_bytes(samples(listen, SCRUB).tobytes())
    return len(sound) / RATE


def levels(sound: np.ndarray) -> np.ndarray:
    """Loudness as little-endian 16-bit numbers, 100 a second."""
    step = RATE // LEVELS
    whole = np.zeros(-(-len(sound) // step) * step, dtype=np.float32)
    whole[:len(sound)] = sound
    return np.sqrt((whole.reshape(-1, step) ** 2).mean(axis=1)).astype("<u2")


def snippet(folder: Path, start: float, end: float) -> bytes:
    """A few seconds as a WAV of their own."""
    first, last = (max(0, round(t * SCRUB)) * 2 for t in (start, end))
    with (folder / "scrub.pcm").open("rb") as f:
        f.seek(first)
        sound = f.read(max(0, last - first))
    return struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + len(sound), b"WAVE", b"fmt ", 16, 1, 1,
                       SCRUB, SCRUB * 2, 2, 16, b"data", len(sound)) + sound
