"""Fills an empty folder with the made-up episode "The last ferry": eight versions, spoken by the voices of macOS, really
cut and really compared. For trying things out, for the pictures in the README and for tests. Never touches your own data.

    python3 examples/demo.py /tmp/redline-demo
    REDLINE_DATA=/tmp/redline-demo python3 server.py --port 8799 --open
"""
import random
import subprocess
import sys
import tempfile
import wave
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from audio import samples  # noqa: E402
from server import Worker  # noqa: E402
from store import Store, kind_of  # noqa: E402

RATE = 22050
WHO = ["The captain", "My grandmother", "A man in a yellow coat", "The ticket seller", "Her brother", "An old sailor", "The harbour master",
       "One of the children", "The cook", "A woman from the north shore", "The mechanic", "Nobody on the pier"]
DID = ["remembers", "never forgot", "talks about", "still dreams of", "wrote down", "laughed about", "could not explain", "heard about",
       "kept a photograph of", "asked me about", "walked away from", "waited for"]
WHAT = ["the winter of the broken engine", "the smell of diesel and coffee", "the bell that rang twice", "the fog over the southern bank",
        "the last crossing in December", "the letters in the blue box", "the noise under the deck", "the lights on the other side",
        "the price of a single ticket", "the storm that came too early", "the bridge they promised for years", "the dog that travelled alone"]
THEN = ["and then it went quiet", "long before anyone spoke of a bridge", "as if it had happened yesterday", "which surprised me", "every single evening",
        "while the wind picked up", "and nobody asked why", "until the boat turned around", "without looking at me", "on a grey Tuesday morning",
        "because someone had to", "and that was the whole story"]

# Every version is a list of stretches of the material: [from, to] in seconds. From 2000 on lies what came later.
VERSIONS = [
    (-57, "Rough_cut", [[0, 1560]]),
    (-49, "Rough_cut", [[0, 300], [372, 1560]]),
    (-41, "Fine_cut", [[0, 300], [372, 900], [1010, 1560]]),
    (-33, "Fine_cut", [[0, 120], [2000, 2034], [150, 300], [372, 900], [1010, 1560]]),
    (-26, "Music", [[2100, 2118], [0, 120], [2000, 2034], [150, 300], [372, 900], [1010, 1300], [1352, 1560]]),
    (-19, "Mix", [[2100, 2118], [0, 120], [2000, 2034], [150, 300], [372, 640], [668, 900], [1010, 1300], [1352, 1560]]),
    (-12, "Mix", [[2100, 2118], [0, 120], [2000, 2034], [150, 300], [372, 640], [668, 900], [1010, 1200], [2200, 2226], [1230, 1300], [1352, 1560]]),
    (-2, "Mix", [[2100, 2118], [0, 120], [2000, 2034], [150, 300], [372, 640], [668, 900], [1010, 1200], [2200, 2226], [1230, 1300], [1352, 1540], [2300, 2330]]),
]
# version, days later, second in the material (or a passage), who, text, resolved in version, replies
NOTES = [
    (1, 1, (300, 371.9), "Client", "The harbour history runs long. Can we lose it?", 2, []),
    (1, 1, 20, "Client", "Could it open with music instead of straight into talk?", 5, []),
    (1, 2, 135, "Client", "The date is wrong here, it was March.", 4, []),
    (1, 2, 930, "Producer", "We say this twice. Keep the second one.", 3, []),
    (1, 2, 1420, "Host", "I would love a longer pause after this line.", 0, [("You", "How long? Two seconds?"), ("Host", "Two is perfect.")]),
    (2, 1, 950, "Client", "Still the same point twice.", 3, []), (2, 2, 700, "Producer", "Mic bump.", 3, []),
    (3, 1, 1325, "Client", "This quote has to go, we have no release for it.", 5, []),
    (3, 3, 410, "Producer", "Room tone jumps at the edit.", 4, []), (4, 1, 15, "Client", "Still no music at the top.", 5, []),
    (4, 3, 2015, "Host", "The new line sounds closer than the rest.", 6, []),
    (5, 1, 2109, "Client", "Love the music. A touch quieter under the first words.", 6, []),
    (5, 2, (640, 667.9), "Producer", "This tangent slows it down.", 6, []),
    (5, 2, 1100, "Client", "The ferry is louder than the voice.", 7, []),
    (6, 1, 1215, "Client", "He stumbles over this sentence. Could we record it again?", 7, []),
    (6, 3, 1545, "Producer", "The ending stops too suddenly.", 8, [("You", "New ending is in, with credits.")]),
    (6, 3, 820, "Client", "The breath before “harbour” is very loud.", 0, []),
    (7, 1, 2212, "Client", "New line is good. Fade it in a little softer.", 8, []),
    (7, 1, 1530, "Client", "Please thank the sponsor before the credits.", 8, []),
    (7, 4, 500, "Host", "Her name is mispronounced, it is a soft g.", 0, [("Producer", "I can send you how she says it.")]),
    (8, 1, (214, 262), "Client", "Can the wind come in earlier here?", 0, []),
    (8, 1, 1260, "Client", "Drop “basically”, he says it three times.", 0, []),
    (8, 2, 760, "Producer", "Small click in the left channel.", 0, []),
    (8, 2, (2301, 2328), "Client", "The credits are too fast for me.", 0, []),
]


def speech(seconds: float, seed: int, voice: str) -> np.ndarray:
    r = random.Random(seed)
    text = []
    for _ in range(int(seconds / 3)):
        text.append(f"{r.choice(WHO)} {r.choice(DID)} {r.choice(WHAT)}, {r.choice(THEN)}. [[slnc {r.randint(150, 1400)}]]")
    with tempfile.TemporaryDirectory() as d:
        Path(d, "t.txt").write_text(" ".join(text))
        subprocess.run(["/usr/bin/say", "-v", voice, "-f", f"{d}/t.txt", "-o", f"{d}/t.aiff"], check=True)
        sound = samples(Path(d, "t.aiff"), RATE).astype(np.float32) / 32768
    if len(sound) < seconds * RATE:
        raise RuntimeError("The voice spoke too little.")
    return sound[:int(seconds * RATE)]


def music(seconds: float) -> np.ndarray:
    t = np.arange(int(seconds * RATE)) / RATE
    out = np.zeros_like(t)
    for bar, chord in enumerate([(220, 277, 330), (196, 247, 294), (175, 220, 262), (165, 208, 247)] * 3):
        on = np.clip((t - bar * 1.6) * 8, 0, 1) * np.exp(-np.clip(t - bar * 1.6, 0, None) * 0.9)
        out += sum(np.sin(2 * np.pi * f * k * t) / k for f in chord for k in range(1, 13)) * on
    out += np.random.default_rng(1).normal(size=len(t)) * np.exp(-(t % 0.4) * 30) * 1.5  # a shaker
    return (out / np.abs(out).max() * 0.3 * np.clip((seconds - t) / 3, 0, 1)).astype(np.float32)


def build(folder: Path) -> int:
    store = Store(folder)
    if store.episodes():
        raise SystemExit("This folder already holds episodes. Choose an empty one.")
    today, end = date.today(), 2340
    material = np.zeros(end * RATE, dtype=np.float32)
    spans = [(i, a, min(a + 120, 1560)) for i, a in enumerate(range(0, 1560, 120))] + [(50, 2000, 2034), (51, 2200, 2226), (52, 2300, 2330)]
    with ThreadPoolExecutor(4) as pool:
        for (_, a, b), sound in zip(spans, pool.map(lambda s: speech(s[2] - s[1], s[0], "Daniel" if s[0] % 3 else "Samantha"), spans)):
            material[a * RATE:b * RATE] = sound
    material[2100 * RATE:2118 * RATE] = music(18)
    ids, starts = {}, {}
    with store.open() as c:
        episode = c.execute("INSERT INTO episodes(project,code,title,due,release) VALUES(?,?,?,?,?)",
                            ("North & South", "S2E6", "The last ferry", (today + timedelta(5)).isoformat(), (today + timedelta(8)).isoformat())).lastrowid
        for n, (days, stage, segs) in enumerate(VERSIONS, 1):
            name = f"S02E06_Last_Ferry_{stage}_v{n}.wav"
            made = today + timedelta(days)
            ids[n] = c.execute("INSERT INTO versions(episode,n,date,kind,name) VALUES(?,?,?,?,?)", (episode, n, made.isoformat(), kind_of(name), name)).lastrowid
            path = store.original(ids[n], name)
            path.parent.mkdir(parents=True)
            with wave.open(str(path), "wb") as w:
                w.setparams((1, 2, RATE, 0, "NONE", ""))
                w.writeframes((np.concatenate([material[a * RATE:b * RATE] for a, b in segs]) * (0.7 + n / 40) * 32767).clip(-32767, 32767).astype("<i2").tobytes())
        for v, days, at, who, text, fixed, replies in NOTES:
            t, spot = 0, []
            for a, b in VERSIONS[v - 1][2]:
                spot += [t + x - a for x in (at if isinstance(at, tuple) else (at,)) if a <= x < b]
                t += b - a
            day = (today + timedelta(min(0, VERSIONS[v - 1][0] + days))).isoformat()
            note = c.execute('INSERT INTO notes(version,start,"end",who,text,date,fixed) VALUES(?,?,?,?,?,?,?)',
                             (ids[v], spot[0], spot[1] if len(spot) > 1 else None, who, text, day, fixed)).lastrowid
            for by, words in replies:
                c.execute("INSERT INTO replies(note,who,text,date) VALUES(?,?,?,?)", (note, by, words, day))
    Worker(store).jobs.join()
    return episode


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    build(Path(sys.argv[1]).expanduser())
    print("Done. Start it with the second line from the top of this file.")
