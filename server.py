"""redline on this Mac: serves the page, keeps the data, prepares the audio. Only reachable from this computer.

    python3 server.py --open
"""
from __future__ import annotations

import argparse
import errno
import hashlib
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import traceback
from datetime import date, datetime
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit
from urllib.request import urlopen

import numpy as np

import audio
import compare
import daw
from store import Store, describe, kind_of

WEB = Path(__file__).resolve().parent / "web"
DATA = Path(os.environ.get("REDLINE_DATA") or "~/Library/Application Support/redline").expanduser()
EXPORTS = Path(os.environ.get("REDLINE_EXPORTS") or "~/Music/redline").expanduser()
PORT = 8791
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".svg": "image/svg+xml", ".ttf": "font/ttf", ".m4a": "audio/mp4", ".bin": "application/octet-stream"}


class Refused(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


class Worker(threading.Thread):
    """Prepares one version after the other, so each finds the one before it ready to compare with."""

    def __init__(self, store: Store):
        super().__init__(daemon=True)
        self.store, self.jobs = store, queue.Queue()
        with store.open() as c:  # what a quit interrupted
            for row in c.execute("SELECT id FROM versions WHERE state='preparing' ORDER BY id"):
                self.jobs.put(row["id"])
        self.start()

    def run(self):
        while True:
            version = self.jobs.get()
            try:
                self.prepare(version)
            except Exception as exc:
                known = isinstance(exc, audio.Unreadable)
                if not known:
                    traceback.print_exc()
                with self.store.open() as c:
                    c.execute("UPDATE versions SET state='failed', error=? WHERE id=?",
                              (str(exc) if known else "Something went wrong while reading this file.", version))
            self.jobs.task_done()

    def prepare(self, version: int):
        with self.store.open() as c:
            v = c.execute("SELECT * FROM versions WHERE id=?", (version,)).fetchone()
            if not v:
                return
            old = c.execute("SELECT * FROM versions WHERE episode=? AND n<? AND state='ready' ORDER BY n DESC LIMIT 1",
                            (v["episode"], v["n"])).fetchone()
        folder = self.store.files(version)
        length = audio.prepare(self.store.original(version, v["name"]), folder)
        shared = None
        if old and old["n"] == v["n"] - 1:
            shared = compare.common(np.load(self.store.files(old["id"]) / "print.npy"), np.load(folder / "print.npy"), old["length"], length)
        with self.store.open() as c:
            c.execute("UPDATE versions SET length=?, shared=?, state='ready' WHERE id=?",
                      (length, None if shared is None else json.dumps(shared), version))


def words(data: dict, key: str, limit: int = 200, needed: bool = True) -> str:
    text = data.get(key, "")
    if not isinstance(text, str) or len(text) > limit or needed and not text.strip():
        raise Refused(f"The field “{key}” is missing or too long.")
    return text.strip()


def day(data: dict, key: str) -> str:
    text = words(data, key, 10, False)
    if text:
        try:
            date.fromisoformat(text)
        except ValueError:
            raise Refused(f"“{text}” is no date.") from None
    return text


def second(value, length: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= length + 1:
        raise Refused("This time lies outside the audio.")
    return min(float(value), length)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    store: Store
    worker: Worker

    def log_message(self, *args):
        pass

    def do_GET(self):
        self.answer(self.get)

    def do_POST(self):
        self.answer(self.post)

    def answer(self, route):
        self.body_read = False
        try:
            # A page from the internet must not reach this server through the browser, not under another name either.
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
            if host not in ("127.0.0.1", "localhost"):
                raise Refused("Only reachable from this Mac.", 403)
            if self.command == "POST" and self.headers.get("X-Redline") != "1":
                raise Refused("This request did not come from redline.", 403)
            url = urlsplit(self.path)
            route(unquote(url.path), {k: v[0] for k, v in parse_qs(url.query).items()})
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except Refused as exc:
            self.close_connection = True  # what was not read of a refused upload would be taken for the next request
            self.json({"error": str(exc)}, exc.status)
        except Exception:
            traceback.print_exc()
            self.close_connection = True
            self.json({"error": "Something went wrong in redline."}, 500)

    def send(self, data: bytes, kind: str, status: int = 200, cache: str = "no-cache"):
        self.send_response(status)
        for name, value in (("Content-Type", kind), ("Content-Length", str(len(data))), ("Cache-Control", cache),
                            ("X-Content-Type-Options", "nosniff")):
            self.send_header(name, value)
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)

    def json(self, data, status: int = 200):
        self.send(json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8", status, "no-store")

    def read(self) -> dict:
        size = int(self.headers.get("Content-Length") or 0)
        if size > 1_000_000:
            raise Refused("Too much text.", 413)
        try:
            data = json.loads(self.rfile.read(size) or b"{}")
        except ValueError:
            raise Refused("Not readable.") from None
        if not isinstance(data, dict):
            raise Refused("Not readable.")
        return data

    # reading

    def get(self, path: str, query: dict):
        if path == "/api/running":
            return self.json({"redline": str(self.store.folder)})
        if path == "/api/episodes":
            return self.json(self.store.episodes())
        if m := re.fullmatch(r"/api/episodes/(\d+)", path):
            return self.state(int(m[1]))
        if m := re.fullmatch(r"/api/versions/(\d+)/(listen\.m4a|levels\.bin)", path):
            return self.file(self.store.files(int(m[1])) / m[2])
        if m := re.fullmatch(r"/api/versions/(\d+)/part\.wav", path):
            try:
                start, end = float(query["from"]), float(query["to"])
            except (KeyError, ValueError):
                raise Refused("Which part?") from None
            if not (0 <= start < end <= start + 60) or not (self.store.files(int(m[1])) / "scrub.pcm").is_file():
                raise Refused("Not found.", 404)
            return self.send(audio.snippet(self.store.files(int(m[1])), start, end), "audio/wav", cache="max-age=3600")
        name = "index.html" if path == "/" else path[1:]
        if re.fullmatch(r"[\w-]+\.(html|css|js|svg|ttf)", name) and (WEB / name).is_file():
            return self.send((WEB / name).read_bytes(), TYPES[Path(name).suffix])
        raise Refused("Not found.", 404)

    def state(self, episode: int):
        data = self.store.episode(episode)
        if not data:
            raise Refused("This episode is gone.", 404)
        self.json(data)

    def file(self, path: Path):
        if not path.is_file():
            raise Refused("Not found.", 404)
        size, start, status = path.stat().st_size, 0, 200
        end = size - 1
        if wanted := self.headers.get("Range"):
            m = re.fullmatch(r"bytes=(\d*)-(\d*)", wanted.strip())
            if not m or not (m[1] or m[2]):
                raise Refused("Unknown range.", 416)
            if m[1]:
                start, end = int(m[1]), min(int(m[2] or end), end)
            else:
                start = max(0, size - int(m[2]))
            if start > end:
                raise Refused("Unknown range.", 416)
            status = 206
        self.send_response(status)
        self.send_header("Content-Type", TYPES[path.suffix])
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "max-age=31536000, immutable")  # a version never changes
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        with path.open("rb") as f:
            f.seek(start)
            left = end - start + 1
            while left and (block := f.read(min(left, 1 << 18))):
                self.wfile.write(block)
                left -= len(block)

    # writing

    def post(self, path: str, query: dict):
        if path == "/api/versions":
            return self.add_version(query)
        data = self.read()
        if m := re.fullmatch(r"/api/episodes/(\d+)", path):
            with self.store.open() as c:
                c.execute("UPDATE episodes SET project=?, code=?, title=?, due=?, release=? WHERE id=?",
                          (words(data, "project"), words(data, "code", 40, False), words(data, "title"), day(data, "due"), day(data, "release"), int(m[1])))
            return self.state(int(m[1]))
        if m := re.fullmatch(r"/api/versions/(\d+)/(\w+)", path):
            v = self.version(int(m[1]))
            if m[2] == "notes":
                if v["state"] != "ready":
                    raise Refused("This version is not ready yet.", 409)
                start = second(data.get("start"), v["length"])
                end = second(data["end"], v["length"]) if data.get("end") is not None else None
                if end is not None and end <= start:
                    raise Refused("The passage ends before it starts.")
                with self.store.open() as c:
                    note = c.execute('INSERT INTO notes(version,start,"end",who,text,date) VALUES(?,?,?,?,?,?)',
                                     (v["id"], start, end, words(data, "who", 60), words(data, "text", 10000), date.today().isoformat())).lastrowid
                return self.json({**self.store.episode(v["episode"]), "added": note})
            if m[2] == "remove":
                return self.remove(v)
            if m[2] == "export":
                return self.export(v, data)
        if m := re.fullmatch(r"/api/notes/(\d+)/(replies|fixed)", path):
            with self.store.open() as c:
                row = c.execute("SELECT v.episode FROM notes n JOIN versions v ON v.id=n.version WHERE n.id=?", (int(m[1]),)).fetchone()
                if not row:
                    raise Refused("This note is gone.", 404)
                if m[2] == "replies":
                    c.execute("INSERT INTO replies(note,who,text,date) VALUES(?,?,?,?)",
                              (int(m[1]), words(data, "who", 60), words(data, "text", 10000), date.today().isoformat()))
                else:
                    last = c.execute("SELECT max(n) FROM versions WHERE episode=? AND state='ready'", (row["episode"],)).fetchone()[0]
                    c.execute("UPDATE notes SET fixed=? WHERE id=?", (last if data.get("fixed") else 0, int(m[1])))
            return self.state(row["episode"])
        raise Refused("Not found.", 404)

    def version(self, version: int) -> dict:
        with self.store.open() as c:
            row = c.execute("SELECT * FROM versions WHERE id=?", (version,)).fetchone()
        if not row:
            raise Refused("This version is gone.", 404)
        return dict(row)

    def add_version(self, query: dict):
        """The body is the file itself. Without an episode, the first version starts a new one."""
        name = re.sub(r'[/\\:\x00-\x1f]', "_", query.get("name", "")).strip(". ")[-180:]
        size = int(self.headers.get("Content-Length") or 0)
        if not name or not size:
            raise Refused("This file is empty.")
        self.store.folder.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(self.store.folder).free < size * 3 + 500_000_000:
            raise Refused("There is not enough free space on this Mac.", 507)
        part = self.store.folder / f"upload-{threading.get_ident()}-{datetime.now().timestamp()}.part"
        sha, left = hashlib.sha256(), size
        try:
            with part.open("wb") as f:
                while left and (block := self.rfile.read(min(left, 1 << 20))):
                    f.write(block)
                    sha.update(block)
                    left -= len(block)
            if left:
                raise Refused("The file did not arrive completely.")
            try:
                made = min(date.fromtimestamp(int(query["modified"]) / 1000), date.today())
            except (KeyError, ValueError, OverflowError, OSError):
                made = date.today()
            with self.store.open() as c:
                c.execute("BEGIN IMMEDIATE")
                if query.get("episode"):
                    episode = int(query["episode"])
                    if not c.execute("SELECT 1 FROM episodes WHERE id=?", (episode,)).fetchone():
                        raise Refused("This episode is gone.", 404)
                    same = c.execute("SELECT n FROM versions WHERE episode=? AND sha=? AND state<>'failed'", (episode, sha.hexdigest())).fetchone()
                    if same:
                        raise Refused(f"This is the same file as version {same['n']}.", 409)
                else:
                    guess = describe(name)
                    episode = c.execute("INSERT INTO episodes(project,code,title) VALUES(?,?,?)",
                                        (query.get("project", "").strip()[:200] or "My project", guess["code"], guess["title"])).lastrowid
                n = c.execute("SELECT coalesce(max(n),0)+1 FROM versions WHERE episode=?", (episode,)).fetchone()[0]
                version = c.execute("INSERT INTO versions(episode,n,date,kind,name,sha) VALUES(?,?,?,?,?,?)",
                                    (episode, n, made.isoformat(), kind_of(name), name, sha.hexdigest())).lastrowid
                target = self.store.original(version, name)
                target.parent.mkdir(parents=True, exist_ok=True)
                part.replace(target)
        finally:
            part.unlink(missing_ok=True)
        self.worker.jobs.put(version)
        self.state(episode)

    def remove(self, v: dict):
        """Only the latest one, so the numbers of the others stay true. The files go to the Trash of redline, not away."""
        with self.store.open() as c:
            if v["n"] != c.execute("SELECT max(n) FROM versions WHERE episode=?", (v["episode"],)).fetchone()[0]:
                raise Refused("Only the latest version can be removed.", 409)
            if v["state"] == "preparing":
                raise Refused("This version is still being prepared.", 409)
            data = [dict(r) for r in c.execute("SELECT * FROM notes WHERE version=?", (v["id"],))]
            answers = [dict(r) for r in c.execute("SELECT r.* FROM replies r JOIN notes n ON n.id=r.note WHERE n.version=?", (v["id"],))]
            kept = self.store.folder / "removed" / f"{datetime.now():%Y-%m-%d %H.%M.%S} version {v['id']}"
            if self.store.files(v["id"]).exists():
                kept.parent.mkdir(exist_ok=True)
                self.store.files(v["id"]).rename(kept)
                (kept / "notes.json").write_text(json.dumps({"version": v, "notes": data, "replies": answers}, ensure_ascii=False, indent=1))
            c.execute("UPDATE notes SET fixed=0 WHERE fixed=? AND version IN (SELECT id FROM versions WHERE episode=?)", (v["n"], v["episode"]))
            c.execute("DELETE FROM versions WHERE id=?", (v["id"],))
            if v["n"] == 1:
                c.execute("DELETE FROM episodes WHERE id=?", (v["episode"],))
        if v["n"] == 1:
            return self.json({"gone": True})
        self.state(v["episode"])

    def export(self, v: dict, data: dict):
        marks = []
        for m in data.get("marks") if isinstance(data.get("marks"), list) else []:
            start = second(m.get("start"), v["length"])
            end = second(m["end"], v["length"]) if m.get("end") is not None else None
            marks.append({"start": start, "end": end if end and end > start else None, "text": words(m, "text", 12000), "done": bool(m.get("done"))})
        with self.store.open() as c:
            e = c.execute("SELECT * FROM episodes WHERE id=?", (v["episode"],)).fetchone()
        name = re.sub(r'[/\\:\x00-\x1f]', "-", " ".join(x for x in (e["code"], e["title"], f"v{v['n']}") if x)).strip(". ")[:120]
        chosen = words(data, "daw")
        try:
            made = daw.write(chosen, EXPORTS, name, self.store.original(v["id"], v["name"]), v["length"], marks)
        except (ValueError, OSError, subprocess.CalledProcessError) as exc:
            print("export failed:", exc, file=sys.stderr)
            raise Refused("The export failed: " + (str(exc) if isinstance(exc, ValueError) else "the files could not be written."), 500) from None
        if not os.environ.get("REDLINE_QUIET"):
            subprocess.run(["/usr/bin/open", "-R", str(made)], capture_output=True)
        self.json({"file": str(made), "how": daw.HOW[chosen]})


def make_server(port: int = PORT, data: Path = DATA) -> ThreadingHTTPServer:
    bound = type("Bound", (Handler,), {})
    server = ThreadingHTTPServer(("127.0.0.1", port), bound)  # first of all: when the port is taken, nothing below may run
    server.daemon_threads = True
    bound.store = Store(data)
    for part in data.glob("upload-*.part"):
        part.unlink()
    bound.worker = Worker(bound.store)
    return server


def running(port: int, data: Path) -> bool:
    """Whether what answers on this port is redline with the same data."""
    try:
        with urlopen(f"http://127.0.0.1:{port}/api/running", timeout=2) as answer:
            return json.loads(answer.read(10_000))["redline"] == str(data)
    except (OSError, ValueError, KeyError, TypeError, HTTPException):
        return False


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--port", type=int, default=PORT)
    args.add_argument("--open", action="store_true", help="show it in the browser")
    args.add_argument("--with-app", action="store_true", help="quit when the Mac app that started this is gone")
    args = args.parse_args()
    server, port = None, args.port
    try:
        server = make_server(port)
    except OSError as exc:
        if exc.errno != errno.EADDRINUSE:
            raise
        if running(port, DATA):
            print(f"redline is already running on port {port}, this one joins it.", file=sys.stderr)
        else:
            print(f"Port {port} is taken by another program, taking a free one.", file=sys.stderr)
            server = make_server(0)
            port = server.server_port
    if args.with_app:  # its end closes the pipe
        threading.Thread(target=lambda: (sys.stdin.read(), os._exit(0)), daemon=True).start()
    address = f"http://127.0.0.1:{port or server.server_port}/"
    print(address, flush=True)
    if args.open:
        subprocess.run(["/usr/bin/open", address])
    try:
        if server:
            server.serve_forever()
        elif args.with_app:
            threading.Event().wait()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
