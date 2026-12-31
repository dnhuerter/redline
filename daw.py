"""Notes as markers and passages as regions, in the form the chosen DAW reads. Adapted from takemap's daw.py.

A mark is {"start": seconds, "end": seconds or None, "text": str, "done": bool}.
None of the programs lets the audio file itself be changed here: every export works on a copy.
"""
from __future__ import annotations

import struct
import subprocess
import zipfile
from pathlib import Path
from xml.sax.saxutils import quoteattr

OPEN, DONE = (190, 38, 22), (133, 129, 118)
REAPER = {".mp3": "MP3", ".flac": "FLAC", ".ogg": "VORBIS", ".m4a": "VIDEO", ".aac": "VIDEO", ".mp4": "VIDEO", ".mov": "VIDEO"}


def clock(s: float) -> str:
    return f"{int(s // 3600):02}:{int(s // 60 % 60):02}:{int(s % 60):02}"


def line(text: str) -> str:
    return " ".join(text.split())


def named(m: dict) -> str:
    """For programs whose markers have no length."""
    return line(m["text"]) + (f" (to {clock(m['end'])})" if m.get("end") else "")


def western(text: str) -> bytes:
    """Names inside a WAV: macOS reads them as Latin-1 and shows none at all if they are UTF-8."""
    for curly, plain in {"“": '"', "”": '"', "„": '"', "‘": "'", "’": "'", "‚": "'", "–": "-", "—": "-", "…": "...", "€": "EUR"}.items():
        text = text.replace(curly, plain)
    return text.encode("latin-1", "replace")


def rpp(name: str, audio: str, length: float, marks: list[dict], rate: int) -> str:
    quote = lambda s: '"' + line(s).replace('"', "'") + '"'  # noqa: E731
    out = ['<REAPER_PROJECT 0.1 "7.0" 0', f"  SAMPLERATE {rate} 0 0"]
    for i, m in enumerate(marks, 1):
        r, g, b = DONE if m["done"] else OPEN
        region = 1 if m.get("end") else 0
        out.append(f"  MARKER {i} {m['start']:.3f} {quote(m['text'])} {region} {0x1000000 | r << 16 | g << 8 | b}")
        if region:
            out.append(f'  MARKER {i} {m["end"]:.3f} "" 1')
    out += ["  <TRACK", f"    NAME {quote(name)}", "    <ITEM", "      POSITION 0", f"      LENGTH {length:.6f}",
            f"      NAME {quote(name)}", f"      <SOURCE {REAPER.get(Path(audio).suffix.lower(), 'WAVE')}",
            f"        FILE {quote(audio)}", "      >", "    >", "  >", ">", ""]
    return "\n".join(out)


def dawproject(path: Path, name: str, audio: Path, length: float, marks: list[dict], rate: int) -> None:
    """Cubase 14, Studio One 6.5, Bitwig 5.0.9 and later. The audio travels inside."""
    inside = "audio/" + audio.name
    markers = [f'      <Marker time="{m["start"]:.6f}" name={quoteattr(named(m))} color="#%02x%02x%02x"/>' % (DONE if m["done"] else OPEN)
               for m in marks]
    xml = "\n".join([
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>', '<Project version="1.0">', '  <Application name="redline" version="1.0"/>',
        "  <Structure>", f'    <Track contentType="audio" loaded="true" id="track" name={quoteattr(name)}>'
        '<Channel audioChannels="2" destination="master" role="regular" id="channel"/></Track>',
        '    <Track contentType="audio" loaded="true" id="mastertrack" name="Master"><Channel audioChannels="2" role="master" id="master"/></Track>',
        "  </Structure>", '  <Arrangement id="arrangement">', '    <Lanes timeUnit="seconds" id="lanes">',
        '      <Lanes track="track" id="lane"><Clips id="clips">',
        f'        <Clip time="0" duration="{length:.6f}" playStart="0" contentTimeUnit="seconds" name={quoteattr(name)}>'
        f'<Audio channels="2" duration="{length:.6f}" sampleRate="{rate}" id="audio"><File path={quoteattr(inside)}/></Audio></Clip>',
        "      </Clips></Lanes>", "    </Lanes>", *(['    <Markers id="markers">', *markers, "    </Markers>"] if markers else []),
        "  </Arrangement>", "</Project>", ""])
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("project.xml", xml)
        z.writestr("metadata.xml", f'<?xml version="1.0" encoding="UTF-8"?>\n<MetaData><Title>{quoteattr(name)[1:-1]}</Title></MetaData>\n')
        z.write(audio, inside, zipfile.ZIP_STORED)


def midi(marks: list[dict]) -> bytes:
    """A MIDI file with nothing but markers. At 120 beats a minute and 480 ticks a beat, a second is 960 ticks."""
    def number(n):
        out = [n & 127]
        while n := n >> 7:
            out.append(n & 127 | 128)
        return bytes(reversed(out))
    track, at = b"\x00\xff\x51\x03\x07\xa1\x20", 0
    for m in sorted(marks, key=lambda m: m["start"]):
        tick, text = round(m["start"] * 960), named(m).encode("utf-8")
        track += number(tick - at) + b"\xff\x06" + number(len(text)) + text
        at = tick
    track += b"\x00\xff\x2f\x00"
    return b"MThd" + struct.pack(">IHHH", 6, 0, 1, 480) + b"MTrk" + struct.pack(">I", len(track)) + track


def wav_rate(path: Path) -> int:
    with path.open("rb") as f:
        head = f.read(12)
        while head[:4] == b"RIFF" and (chunk := f.read(8)):
            name, size = struct.unpack("<4sI", chunk)
            if name == b"fmt ":
                return struct.unpack("<HHI", f.read(8))[2]
            f.seek(size + size % 2, 1)
    return 0


def mark_wav(source: Path, target: Path, marks: list[dict]) -> None:
    """Copies a WAV and adds the marks as cue points with names. The sound is copied byte for byte."""
    rate = wav_rate(source)
    cues, labels = [], b""
    for i, m in enumerate(sorted(marks, key=lambda m: m["start"]), 1):
        at = round(m["start"] * rate)
        cues.append(struct.pack("<II4sIII", i, at, b"data", 0, 0, at))
        labels += _chunk(b"labl", struct.pack("<I", i) + western(named(m)) + b"\0")
        if m.get("end"):
            labels += _chunk(b"ltxt", struct.pack("<II4sHHHH", i, round((m["end"] - m["start"]) * rate), b"rgn ", 0, 0, 0, 0))
    extra = _chunk(b"cue ", struct.pack("<I", len(cues)) + b"".join(cues)) + _chunk(b"LIST", b"adtl" + labels) if cues else b""
    with source.open("rb") as f, target.open("wb") as out:
        f.seek(12)
        out.write(b"RIFF\0\0\0\0WAVE")
        while head := f.read(8):
            name, size = struct.unpack("<4sI", head)
            start = f.tell()
            if name != b"cue " and not (name == b"LIST" and f.read(4) == b"adtl"):
                f.seek(start)
                out.write(head)
                left = size + size % 2
                while left and (block := f.read(min(left, 1 << 20))):
                    out.write(block)
                    left -= len(block)
            f.seek(start + size + size % 2)
        out.write(extra)
        size = out.tell() - 8
        if size >= 1 << 32:
            raise ValueError("The WAV would be larger than 4 GB.")
        out.seek(4)
        out.write(struct.pack("<I", size))


def _chunk(name: bytes, data: bytes) -> bytes:
    return name + struct.pack("<I", len(data)) + data + b"\0" * (len(data) % 2)


HOW = {
    "Logic Pro": "Drag the WAV to the start of a track, select it, then Navigate › Other › Import Marker from Audio File.",
    "Pro Tools": "Import the WAV at the start, then File › Import › MIDI. Markers only arrive in a session that has none yet.",
    "Reaper": "Open the .rpp, everything is in place.",
    "Cubase": "Open the .dawproject, Cubase 14 or later.",
    "Studio One": "Open the .dawproject, Studio One 6.5 or later.",
    "Bitwig": "Open the .dawproject, Bitwig 5.0.9 or later.",
}


def write(daw: str, folder: Path, name: str, original: Path, length: float, marks: list[dict]) -> Path:
    """Writes one new folder with all that is needed and returns the file to open."""
    if daw not in HOW:
        raise ValueError("redline does not know this DAW.")
    here, i = folder / f"{name} for {daw}", 1
    while here.exists():
        i += 1
        here = folder / f"{name} for {daw} {i}"
    here.mkdir(parents=True)
    is_wav = wav_rate(original) > 0
    if daw in ("Logic Pro", "Pro Tools"):
        source = original
        if not is_wav:
            source = here / "decoded.wav"
            subprocess.run(["/usr/bin/afconvert", "-f", "WAVE", "-d", "LEI24", str(original), str(source)], check=True, capture_output=True)
        target = here / f"{name}.wav"
        mark_wav(source, target, marks)
        if source != original:
            source.unlink()
        if daw == "Pro Tools":
            (here / f"{name} markers.mid").write_bytes(midi(marks))
        return target
    audio = here / original.name
    subprocess.run(["/bin/cp", "-c", str(original), str(audio)], capture_output=True).returncode == 0 or \
        subprocess.run(["/bin/cp", str(original), str(audio)], check=True)
    rate = wav_rate(original) or 48000
    if daw == "Reaper":
        target = here / f"{name}.rpp"
        target.write_text(rpp(name, audio.name, length, marks, rate), encoding="utf-8")
    else:
        target = here / f"{name}.dawproject"
        dawproject(target, name, audio, length, marks, rate)
        audio.unlink()
    return target
