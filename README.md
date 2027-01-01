# redline

**Feedback on every version of your audio, and no note gets lost.**

redline is a small, local app for podcast and radio makers. Add each version of an episode, collect notes on the
waveform, see what changed since the last version, and take the open notes into your DAW as markers. It sits beside
[takemap](https://github.com/dnhuerter/takemap) and [Papercut](https://github.com/dnhuerter/papercut) and works like them, but
needs neither.

![The project view in dark: version history on the left, waveform with notes and the field for new ones in the middle, feedback on the right, blue calendar at the bottom left](docs/project-dark.png)

The pictures show the app with a made-up episode, "The last ferry". You can [build it yourself](#try-it-with-the-example).

## What it can do today

**Versions**
- Add a version as a WAV, AIFF, MP3, M4A, FLAC or CAF file. Your file is copied, never changed.
- **What changed** compares two versions by their sound and shows what was cut and what is new. It only reports what can be
  measured, never a reason.
- Every second of both versions has its place in the two tracks: new audio is tinted, what only the older version has is
  hatched over its waveform, and a gap means that version has nothing there.
- Click a track to hear its version from there.
- Open notes move along to the next version and land where the same sound is now.

**Feedback**
- Click the waveform to write a note at that moment, or drag over a passage to comment on all of it.
- Reply to a note, mark it as resolved, open it again.
- The calendar shows when versions were sent, which days still have open notes, and what is coming up.

**Listening**
- Pinch or press `+` and `-` to zoom, `0` to see everything. Swipe to move along the timeline.
- Drag along the timeline to scrub with sound. Space plays and stops.
- A dark and a light look (the half-filled circle at the top right).

![The same project in light](docs/project-light.png)

**Export to DAW**

![The export menu with six programs and the notes that go along](docs/export.png)

| Program | What you get |
|---|---|
| Logic Pro | A WAV with the markers inside |
| Pro Tools | A WAV and a MIDI file with the markers, for a session that has no markers yet |
| Reaper | A project with markers and regions |
| Cubase, Studio One, Bitwig | A DAWproject file |

Exports go to `~/Music/redline`.

**Client view**

A reduced view with the audio, the version history and the client's own comments. Notes from the team stay internal.

![The client view: version history, waveform and the client's own comments](docs/client.png)

## What is missing

- **There is no shareable client link yet.** The client view is a preview on your own Mac. A real link needs a place on the internet.
- The comparison was tested on a real episode with cuts and insertions made for the test, not yet on two real mixes. Cuts with music
  underneath can be off by up to two seconds. A passage that moved shows up as cut in one place and new in another.
- The exports are checked for their format, but have not been opened in each of the programs yet.

## Start

You need a Mac with Python 3.11 or later.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python server.py --open
```

This opens redline in your browser, normally at `http://127.0.0.1:8791`, or on a free port if another program has that one. Only your own Mac can reach it.

To build the Mac app, you also need the Xcode Command Line Tools:

```bash
macos/build.sh
open macos/redline.app
```

The app uses the Python on your Mac, so it is meant for the Mac it was built on.

Your projects are in `~/Library/Application Support/redline`. A version you remove is moved to a `removed` folder there, not deleted.

## Try it with the example

This builds the episode with the voices of macOS, in a folder of its own:

```bash
.venv/bin/python examples/demo.py /tmp/redline-demo
REDLINE_DATA=/tmp/redline-demo .venv/bin/python server.py --port 8799 --open
```

## For developers

No framework and no build step: Python's standard library, SQLite and numpy on one side, plain JavaScript on the other.

| File | What it does |
|---|---|
| `server.py` | Local server and the work on new versions |
| `store.py` | Database, and where a note lands in each version |
| `audio.py` | Prepares a file for listening, drawing, scrubbing and comparing |
| `compare.py` | Finds what two versions have in common |
| `daw.py` | The exports |
| `web/` | The page: `zoom.js` for the timeline, `sound.js` for scrubbing, `app.js` for the rest |
| `macos/` | The Mac app around it |

```bash
.venv/bin/python -m pip install pytest
.venv/bin/python -m pytest tests
```

The typeface is Schibsted Grotesk, under the [SIL Open Font License](web/schibstedgrotesk.txt).
