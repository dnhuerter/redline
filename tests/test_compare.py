"""Finds known cuts again. The sound is made up: noise that changes its colour like speech does."""
import numpy as np
import pytest

import compare

RATE = compare.RATE


def talk(seconds, seed):
    r = np.random.default_rng(seed)
    n = int(seconds * RATE)
    t = np.arange(n) / RATE
    out = np.zeros(n)
    at = 0
    while at < n:
        size = int(r.uniform(0.06, 0.25) * RATE)
        piece = slice(at, min(n, at + size))
        pitch = r.uniform(90, 220)
        tones = sum(np.sin(2 * np.pi * pitch * k * t[piece] + r.uniform(0, 6)) * r.uniform(0, 1) ** 2 for k in range(2, 20))
        out[piece] = tones * np.hanning(piece.stop - piece.start) * r.uniform(0.1, 1)
        at += size
    return (out / np.abs(out).max() * 9000 + r.normal(size=n) * 20).astype(np.float32)


EPISODE, OTHER = talk(120, 1), talk(60, 2)


def cut(sound, *spans):
    return np.concatenate([sound[int(a * RATE):int(b * RATE)] for a, b in spans])


def common(a, b):
    return compare.common(compare.fingerprint(a), compare.fingerprint(b), len(a) / RATE, len(b) / RATE)


def near(found, wanted, by=0.25):
    assert len(found) == len(wanted), found
    for f, w in zip(found, wanted):
        assert f == pytest.approx(w, abs=by)


def test_the_same_file_is_one_stretch():
    near(common(EPISODE, EPISODE), [[0, 0, 120]], 0.02)


def test_a_cut_and_something_new():
    new = np.concatenate([cut(OTHER, (0, 8)), cut(EPISODE, (0, 40.37)), cut(EPISODE, (55.11, 90)), cut(OTHER, (20, 32)), cut(EPISODE, (90, 120))])
    near(common(EPISODE, new), [[0, 8, 40.37], [55.11, 48.37, 34.89], [90, 95.26, 30]])


def test_a_short_cut():
    near(common(EPISODE, cut(EPISODE, (0, 60), (60.6, 120))), [[0, 0, 60], [60.6, 60, 59.4]])


def test_level_and_music_do_not_count_as_a_change():
    bed = np.resize(OTHER, len(EPISODE)) * 0.15
    near(common(EPISODE, EPISODE * 0.4 + bed), [[0, 0, 120]], 0.5)


def test_another_recording_shares_nothing():
    assert common(EPISODE, OTHER) == []


def test_silence_and_tiny_files_do_not_break_it():
    common(np.zeros(RATE * 5, dtype=np.float32), EPISODE)
    common(EPISODE[:RATE // 2], EPISODE)
