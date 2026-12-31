"""The whole way through the local server, with real files."""
import http.client
import json
import threading
import time
from urllib.parse import quote

import numpy as np
import pytest

import audio
import server
from store import describe, place
from test_compare import EPISODE, OTHER, cut


def wav(sound):
    import struct
    data = np.asarray(sound).astype("<i2").tobytes()
    return struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + len(data), b"WAVE", b"fmt ", 16, 1, 1, 8000, 16000, 2, 16, b"data", len(data)) + data


@pytest.fixture
def ask(tmp_path, monkeypatch):
    monkeypatch.setenv("REDLINE_QUIET", "1")
    monkeypatch.setattr(server, "EXPORTS", tmp_path / "exports")
    s = server.make_server(0, tmp_path / "data")
    threading.Thread(target=s.serve_forever, daemon=True).start()

    def request(path, body=None, headers=None, raw=False):
        c = http.client.HTTPConnection("127.0.0.1", s.server_port, timeout=30)
        data = body if isinstance(body, bytes) or body is None else json.dumps(body)
        c.request("GET" if body is None else "POST", path, data, {"X-Redline": "1", **(headers or {})})
        r = c.getresponse()
        out = r.read()
        return (r.status, out) if raw else (r.status, json.loads(out))
    request.folder = tmp_path
    yield request
    s.shutdown()


def add(ask, sound, name, episode=None):
    status, out = ask(f"/api/versions?name={quote(name)}" + (f"&episode={episode}" if episode else ""), wav(sound))
    assert status == 200, out
    while any(v["state"] == "preparing" for v in out["versions"]):
        time.sleep(0.1)
        out = ask(f"/api/episodes/{out['episode']['id']}")[1]
    return out


def test_from_first_cut_to_export(ask):
    out = add(ask, EPISODE, "S02E06_Last_Ferry_Rough_v1.wav")
    e = out["episode"]
    assert (e["code"], e["title"]) == ("S02E06", "Last Ferry") and out["versions"][0]["kind"] == "Rough cut"
    v1 = out["versions"][0]["id"]
    status, out = ask(f"/api/versions/{v1}/notes", {"start": 80, "end": 85, "who": "Client", "text": "Lauter"})
    note = out["added"]
    out = add(ask, cut(EPISODE, (0, 30), (50, 120)), "Mix_v2.wav", e["id"])
    v2 = out["versions"][1]
    (a, b), (c, d) = [s for s in v2["segs"] if s[1] - s[0] > 0.25]  # what the page shows, too
    assert (a, b, c, d) == pytest.approx((0, 30, 50, 120), abs=0.3)
    ask(f"/api/notes/{note}/replies", {"who": "You", "text": "Mach ich"})
    out = ask(f"/api/notes/{note}/fixed", {"fixed": True})[1]
    assert out["notes"][0]["fixed"] == 2 and out["notes"][0]["replies"] == [["You", "Mach ich"]]
    status, made = ask(f"/api/versions/{v2['id']}/export", {"daw": "Reaper", "marks": [{"start": 60, "end": 65, "text": "Lauter"}]})
    assert status == 200 and "MARKER 1 60.000" in open(made["file"]).read()
    # the same file again is refused, and only the latest version can go
    assert ask(f"/api/versions?name=x.wav&episode={e['id']}", wav(EPISODE))[0] == 409
    assert ask(f"/api/versions/{v1}/remove", {})[0] == 409
    out = ask(f"/api/versions/{v2['id']}/remove", {})[1]
    assert len(out["versions"]) == 1 and out["notes"][0]["fixed"] == 0
    assert list((ask.folder / "data" / "removed").glob("*/original/Mix_v2.wav"))


def test_original_is_kept_as_it_came_and_audio_can_be_read_in_parts(ask):
    out = add(ask, OTHER, "a.wav")
    v = out["versions"][0]["id"]
    assert (ask.folder / f"data/versions/{v}/original/a.wav").read_bytes() == wav(OTHER)
    status, part = ask(f"/api/versions/{v}/listen.m4a", headers={"Range": "bytes=10-19"}, raw=True)
    assert status == 206 and len(part) == 10
    assert len(ask(f"/api/versions/{v}/levels.bin", raw=True)[1]) == 60 * 100 * 2
    assert len(ask(f"/api/versions/{v}/part.wav?from=1&to=2", raw=True)[1]) == 44 + 2 * audio.SCRUB


def test_what_is_no_audio_says_so(ask):
    status, out = ask("/api/versions?name=text.wav", b"not a sound" * 100)
    while out["versions"][0]["state"] == "preparing":
        time.sleep(0.05)
        out = ask(f"/api/episodes/{out['episode']['id']}")[1]
    assert out["versions"][0]["state"] == "failed" and "can't read" in out["versions"][0]["error"]


def test_other_pages_stay_out(ask):
    assert ask("/api/episodes", headers={"Host": "evil.example"})[0] == 403
    assert ask("/api/notes/1/fixed", {}, headers={"X-Redline": "0"})[0] == 403
    assert ask("/../server.py", raw=True)[0] == 404
    assert ask("/%2e%2e/server.py", raw=True)[0] == 404


@pytest.mark.parametrize("body", [{"start": -1}, {"start": "x"}, {"start": 1e9}, {"start": 5, "end": 4}, {"start": 1, "text": " "}, {"start": True}])
def test_impossible_notes_are_refused(ask, body):
    v = add(ask, OTHER, "a.wav")["versions"][0]["id"]
    assert ask(f"/api/versions/{v}/notes", {"who": "You", "text": "x", **body})[0] == 400


def test_material_keeps_its_number_over_several_versions():
    versions = [{"n": 1, "length": 100, "shared": None}, {"n": 2, "length": 90, "shared": "[[0,0,40],[60,50,40]]"},
                {"n": 3, "length": 80, "shared": "[[10,0,80]]"}]
    place(versions)
    assert versions[1]["segs"] == [[0, 40], [200000, 200010], [60, 100]]
    assert versions[2]["segs"] == [[10, 40], [200000, 200010], [60, 100]]


@pytest.mark.parametrize("name,code,title", [("S02E06_Last_Ferry_v1.wav", "S02E06", "Last Ferry"), ("Folge 12 - Der Hafen Mix V3.mp3", "FOLGE 12", "Der Hafen"),
                                             ("mix.wav", "", "mix")])
def test_names(name, code, title):
    assert describe(name) == {"code": code, "title": title}


def start(data, port):
    import os, subprocess, sys
    p = subprocess.Popen([sys.executable, server.__file__, "--with-app", "--port", str(port)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, text=True, env={**os.environ, "REDLINE_DATA": str(data), "REDLINE_QUIET": "1"})
    return p, p.stdout.readline().strip()


def test_starts_when_another_program_has_the_port(tmp_path):
    import socket
    from urllib.request import urlopen
    with socket.create_server(("127.0.0.1", 0)) as other:  # says nothing, like many programs
        port = other.getsockname()[1]
        p, address = start(tmp_path / "data", port)
        try:
            assert address.startswith("http://") and str(port) not in address
            assert urlopen(address + "api/episodes").read() == b"[]"
        finally:
            p.stdin.close()
            assert p.wait(5) == 0


def test_a_second_start_joins_the_first(tmp_path):
    first, address = start(tmp_path / "data", 0)
    port = int(address.split(":")[2].strip("/"))
    (tmp_path / "data" / "upload-1.part").touch()
    second, same = start(tmp_path / "data", port)
    other, elsewhere = start(tmp_path / "other", port)
    try:
        assert same == address != elsewhere
        assert (tmp_path / "data" / "upload-1.part").exists()  # the first one may be in the middle of it
    finally:
        for p in (first, second, other):
            p.stdin.close()
            assert p.wait(5) == 0
