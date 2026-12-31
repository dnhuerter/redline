import struct
import subprocess
import wave
import xml.etree.ElementTree as ET
import zipfile

import pytest

import daw

MARKS = [{"start": 1.0, "end": None, "text": "Client: Größer, bitte „leiser“", "done": False},
         {"start": 2.0, "end": 3.5, "text": "Producer: click\n\"here\"", "done": True}]


@pytest.fixture
def sound(tmp_path):
    path = tmp_path / "in.wav"
    with wave.open(str(path), "wb") as w:
        w.setparams((2, 2, 44100, 0, "NONE", ""))
        w.writeframes(bytes(range(256)) * (44100 * 4 * 5 // 256))
    return path


def test_wav_keeps_the_sound_and_macos_reads_the_names(sound, tmp_path):
    out = daw.write("Logic Pro", tmp_path / "out", "S1 v2", sound, 5, MARKS)
    with wave.open(str(sound)) as a, wave.open(str(out)) as b:
        assert a.getparams() == b.getparams() and a.readframes(10**9) == b.readframes(10**9)
    info = subprocess.run(["afinfo", str(out)], capture_output=True).stdout.decode()
    assert "2 markers" in info and 'Größer, bitte "leiser"' in info and "(to 00:00:03)" in info and "44100 " in info
    again = tmp_path / "again.wav"  # marks that were in the file before are replaced, not doubled
    daw.mark_wav(out, again, MARKS[:1])
    assert "1 markers" in subprocess.run(["afinfo", str(again)], capture_output=True).stdout.decode()
    assert struct.unpack("<I", again.read_bytes()[4:8])[0] == again.stat().st_size - 8


def test_reaper_has_marker_and_region(sound, tmp_path):
    out = daw.write("Reaper", tmp_path / "out", "S1 v2", sound, 5, MARKS)
    text = out.read_text()
    assert "MARKER 1 1.000 \"Client: Größer, bitte „leiser“\" 0" in text
    assert "MARKER 2 2.000 \"Producer: click 'here'\" 1" in text and 'MARKER 2 3.500 "" 1' in text
    assert 'FILE "in.wav"' in text and (out.parent / "in.wav").read_bytes() == sound.read_bytes()
    assert text.count("<") == text.count(">")


def test_dawproject(sound, tmp_path):
    out = daw.write("Cubase", tmp_path / "out", "A & B", sound, 5, MARKS)
    with zipfile.ZipFile(out) as z:
        root = ET.fromstring(z.read("project.xml"))
        assert z.read(root.find(".//File").get("path")) == sound.read_bytes()
    assert [float(m.get("time")) for m in root.iter("Marker")] == [1, 2]


def test_midi_markers(sound, tmp_path):
    folder = daw.write("Pro Tools", tmp_path / "out", "S1", sound, 5, MARKS).parent
    data = next(folder.glob("*.mid")).read_bytes()
    assert data[:4] == b"MThd" and struct.unpack(">I", data[18:22])[0] == len(data) - 22
    assert data[29:33] == b"\x87\x40\xff\x06"  # 960 ticks, one second at 120 beats a minute


def test_nothing_is_overwritten(sound, tmp_path):
    first, second = (daw.write("Reaper", tmp_path / "out", "S1", sound, 5, []) for _ in range(2))
    assert first != second and first.exists()
