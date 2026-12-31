"""Episodes, versions, notes and replies in SQLite, and the one JSON shape the page draws from."""
from __future__ import annotations

import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import date
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS episodes(id INTEGER PRIMARY KEY, project TEXT NOT NULL, code TEXT NOT NULL DEFAULT '',
  title TEXT NOT NULL, due TEXT NOT NULL DEFAULT '', release TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS versions(id INTEGER PRIMARY KEY, episode INTEGER NOT NULL REFERENCES episodes(id),
  n INTEGER NOT NULL, date TEXT NOT NULL, kind TEXT NOT NULL DEFAULT '', name TEXT NOT NULL, sha TEXT NOT NULL DEFAULT '',
  length REAL NOT NULL DEFAULT 0, state TEXT NOT NULL DEFAULT 'preparing', error TEXT NOT NULL DEFAULT '',
  shared TEXT, UNIQUE(episode, n));
CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY, version INTEGER NOT NULL REFERENCES versions(id) ON DELETE CASCADE,
  start REAL NOT NULL, "end" REAL, who TEXT NOT NULL, text TEXT NOT NULL, date TEXT NOT NULL, fixed INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS replies(id INTEGER PRIMARY KEY, note INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
  who TEXT NOT NULL, text TEXT NOT NULL, date TEXT NOT NULL);
"""
NEW = 100_000.0  # seconds of room for the material each version brings along; no file is that long
KINDS = [("rough", "Rough cut"), ("roh", "Rough cut"), ("fine", "Fine cut"), ("fein", "Fine cut"), ("master", "Master"),
         ("music", "Music"), ("musik", "Music"), ("mix", "Mix")]


class Store:
    def __init__(self, folder: Path):
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)
        with self.open() as c:
            c.executescript(SCHEMA)

    @contextmanager
    def open(self):
        c = sqlite3.connect(self.folder / "redline.sqlite", timeout=30)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        try:
            with c:
                yield c
        finally:
            c.close()

    def files(self, version: int) -> Path:
        return self.folder / "versions" / str(version)

    def original(self, version: int, name: str) -> Path:
        return self.files(version) / "original" / name

    def episodes(self) -> list[dict]:
        with self.open() as c:
            return [dict(r) for r in c.execute(
                "SELECT e.*, (SELECT count(*) FROM versions WHERE episode=e.id) AS versions, (SELECT count(*) FROM notes n "
                "JOIN versions v ON v.id=n.version WHERE v.episode=e.id AND n.fixed=0) AS open FROM episodes e ORDER BY project, id DESC")]

    def episode(self, episode: int) -> dict | None:
        with self.open() as c:
            row = c.execute("SELECT * FROM episodes WHERE id=?", (episode,)).fetchone()
            if not row:
                return None
            versions = [dict(r) for r in c.execute("SELECT * FROM versions WHERE episode=? ORDER BY n", (episode,))]
            notes = [dict(r) for r in c.execute(
                "SELECT n.*, v.n AS v FROM notes n JOIN versions v ON v.id=n.version WHERE v.episode=? ORDER BY n.id", (episode,))]
            replies: dict[int, list] = {}
            for r in c.execute("SELECT r.* FROM replies r JOIN notes n ON n.id=r.note JOIN versions v ON v.id=n.version "
                               "WHERE v.episode=? ORDER BY r.id", (episode,)):
                replies.setdefault(r["note"], []).append([r["who"], r["text"]])
        for n in notes:
            n["replies"] = replies.get(n["id"], [])
        place(versions)
        return {"episode": dict(row), "versions": versions, "notes": notes, "today": date.today().isoformat()}


def place(versions: list[dict]) -> None:
    """Gives every version `segs`: the stretches of material it consists of, as [from, to].

    Material keeps its number through all versions. What version 1 holds is numbered by its own seconds, what a later
    version brings along gets numbers of its own. So a note finds its spot again in any version that still has it."""
    before: list[list[float]] = []
    for v in versions:
        shared = json.loads(v.pop("shared") or "null")
        v["compared"] = v["n"] == 1 or bool(shared)
        segs, at, fresh = [], 0.0, v["n"] * NEW if v["n"] > 1 else 0.0
        for start, own, length in [*(shared or []), [None, v["length"], 0]]:
            if own - at > 0.001:
                segs.append([fresh, fresh + own - at])
                fresh += own - at
            at = own + length
            t = 0.0
            for a, b in before if start is not None else []:
                lo, hi = max(start, t), min(start + length, t + b - a)
                if hi - lo > 0.0001:
                    segs.append([a + lo - t, a + hi - t])
                t += b - a
        v["segs"] = before = [[round(a, 3), round(b, 3)] for a, b in _joined(segs)]


def _joined(segs):
    out: list[list[float]] = []
    for a, b in segs:
        if out and abs(out[-1][1] - a) < 0.002:
            out[-1][1] = b
        else:
            out.append([a, b])
    return out


def kind_of(name: str) -> str:
    low = name.lower()
    return next((kind for word, kind in KINDS if word in low), "")


def describe(name: str) -> dict:
    """A first guess at an episode from a file name such as "S02E06_Last_Ferry_v1.wav"."""
    stem = re.sub(r"[_\s.-]+", " ", Path(name).stem).strip()
    code = re.search(r"\b(S\d{1,2} ?E\d{1,3}|E\d{1,4}|(?:ep|folge) ?\d{1,4})\b", stem, re.I)
    title = stem.replace(code[0], " ") if code else stem
    title = re.sub(r"\b(v|version ?)\d+\b|\b(rough ?cut|fine ?cut|rohschnitt|feinschnitt|rough|mix(down)?|master|final|bounce)\b", " ", title, flags=re.I)
    return {"title": re.sub(r"\s+", " ", title).strip() or stem or "Untitled", "code": code[0].upper() if code else ""}
