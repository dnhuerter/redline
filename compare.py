"""Finds which stretches two versions of an episode share, by sound alone.

Each version becomes a row of 32-bit fingerprints (which frequency bands get louder or quieter from one moment
to the next). Level changes and light processing leave them mostly alone. Stretches with the same fingerprints at a
constant shift are the same recording; what is missing was cut, what is left over is new.

shortcut: stretches are expected in the same order. A passage that was moved shows as cut in one place and new in the other.
"""
from __future__ import annotations

import numpy as np

RATE = 8000
HOP = 80            # 10 ms
WINDOW = 2048       # 256 ms, long against the hop, so a cut may fall anywhere between two hops
SECOND = RATE // HOP
SMOOTH = SECOND * 3 // 2
MISMATCH = 0.34     # share of differing bits up to which two moments count as the same; chance is 0.5
SHORTEST = SECOND * 5 // 2  # anything shorter may be the same word said twice
BITS = np.array([bin(i).count("1") for i in range(65536)], dtype=np.uint8)


def fingerprint(samples: np.ndarray) -> np.ndarray:
    """One uint32 per 10 ms of mono audio at 8 kHz."""
    samples = np.pad(np.asarray(samples, dtype=np.float32), WINDOW // 2)
    count = (len(samples) - WINDOW) // HOP + 1
    freqs = np.fft.rfftfreq(WINDOW, 1 / RATE)
    edges = np.searchsorted(freqs, np.geomspace(250, 3400, 34))
    window = np.hanning(WINDOW).astype(np.float32)
    frames = np.lib.stride_tricks.sliding_window_view(samples, WINDOW)[::HOP]
    bands = np.empty((count, 33), dtype=np.float32)
    for i in range(0, count, 2000):  # in blocks, an hour would not fit into memory at once
        power = np.abs(np.fft.rfft(frames[i:i + 2000] * window, axis=1)) ** 2
        power = np.add.reduceat(power, edges[:-1], axis=1)[:, :33]
        # What is far below the loudest band is only noise of the file format and must not decide anything.
        bands[i:i + 2000] = np.log(power + power.max(axis=1, keepdims=True) * 1e-4 + 1)
    slope = bands[:, :-1] - bands[:, 1:]
    rising = np.zeros((count, 32), dtype=bool)
    rising[5:] = slope[5:] > slope[:-5]
    return (rising.astype(np.uint64) @ (1 << np.arange(32, dtype=np.uint64))).astype(np.uint32)


def _wrong(a: np.ndarray, b: np.ndarray, shift: int) -> tuple[int, np.ndarray]:
    """Differing bits per moment where b lies `shift` later than a. Returns the first moment in a and the row."""
    lo, hi = max(0, -shift), min(len(a), len(b) - shift)
    if hi <= lo:
        return lo, np.empty(0, dtype=np.uint8)
    x = a[lo:hi] ^ b[lo + shift:hi + shift]
    return lo, BITS[x & 0xFFFF] + BITS[x >> 16]


def _shifts(a: np.ndarray, b: np.ndarray) -> list[int]:
    """Shifts worth looking at: where identical fingerprints pile up, seen from every stretch of a and of b."""
    order = np.argsort(b, kind="stable")
    ranked = b[order]
    left, right = np.searchsorted(ranked, a, "left"), np.searchsorted(ranked, a, "right")
    usable = (right > left) & (right - left <= 30) & (a != 0) & (a != 0xFFFFFFFF)
    where = np.flatnonzero(usable)
    n = (right - left)[where]
    if not len(where):
        return []
    at = np.repeat(where, n)
    offset = np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n)
    other = order[np.repeat(left[where], n) + offset]
    shift = other - at
    found = set()
    for position in (at, other):
        for phase in (0, SECOND * 2):
            block = (position + phase) // (SECOND * 4)
            key = block.astype(np.int64) << 32 | (shift + 2**30) // 3  # neighbouring shifts count together
            keys, first, votes = np.unique(key, return_index=True, return_counts=True)
            good = votes >= 4
            ordered = np.lexsort((-votes[good], keys[good] >> 32))
            blocks, seen = (keys[good] >> 32)[ordered], {}
            for j, k in enumerate(ordered):
                rank = seen.get(blocks[j], 0)
                if rank < 3:
                    seen[blocks[j]] = rank + 1
                    found.add(int(shift[first[good][k]]))
    return sorted(found)


def _runs(a: np.ndarray, b: np.ndarray, shift: int) -> list[tuple[int, int, int]]:
    lo, wrong = _wrong(a, b, shift)
    if len(wrong) < SMOOTH:
        return []
    total = np.concatenate([[0], np.cumsum(wrong, dtype=np.int64)])
    same = (total[SMOOTH:] - total[:-SMOOTH]) < MISMATCH * 32 * SMOOTH
    edge = np.flatnonzero(np.diff(np.concatenate([[0], same.astype(np.int8), [0]])))
    return [(lo + int(s), lo + int(e) + SMOOTH - 1, shift) for s, e in zip(edge[::2], edge[1::2])]


def match(a: np.ndarray, b: np.ndarray) -> list[list[float]]:
    """Shared stretches as [start in a, start in b, length], in seconds and in order."""
    runs = set()
    for shift in _shifts(a, b):
        for lo, hi, _ in _runs(a, b, shift):
            piece = slice(max(0, lo - 5), hi + 5)
            part = a[piece]
            offset = piece.start + shift
            near = [s for s in range(-3, 4) if offset + s >= 0 and offset + s + len(part) <= len(b)] or [0]
            cost = {s: _wrong(part, b[max(0, offset + s):offset + s + len(part)], 0)[1].sum() for s in near}
            better = shift + min(cost, key=cost.get)
            runs.update(r for r in _runs(a, b, better) if r[0] < hi and r[1] > lo)
    runs = sorted(runs)
    if not runs:
        return []
    # The chain of runs that covers the most, in order in both versions.
    score, before = [0.0] * len(runs), [-1] * len(runs)
    for j, (a0, a1, d) in enumerate(runs):
        score[j] = a1 - a0
        for i in range(j):
            p0, p1, q = runs[i]
            if p1 >= a1 or p1 + q >= a1 + d or p0 + q >= a0 + d:
                continue
            overlap = max(0, p1 - a0, p1 + q - a0 - d)
            gain = score[i] + a1 - a0 - overlap - (SECOND // 2 if q != d else 0)
            if gain > score[j] and overlap < a1 - a0:
                score[j], before[j] = gain, i
    j, chain = int(np.argmax(score)), []
    while j >= 0:
        chain.append(list(runs[j]))
        j = before[j]
    chain.reverse()
    return _seconds(_join(a, b, _borders(a, b, chain)))


def _cost(a, b, shift, lo, hi):
    """Differing bits for every moment lo..hi of a, a poor match where there is no counterpart."""
    row = np.full(hi - lo, 16.0)
    s, e = max(lo, -shift, 0), min(hi, len(b) - shift, len(a))
    if e > s:
        x = a[s:e] ^ b[s + shift:e + shift]
        row[s - lo:e - lo] = BITS[x & 0xFFFF] + BITS[x >> 16]
    return row


def _borders(a, b, chain):
    """Moves the borders between neighbouring runs to where one recording stops and the other starts."""
    limit = MISMATCH * 32
    for left, right in zip(chain, chain[1:]):
        # With equal shifts something was replaced in place, or the match was only briefly unsure.
        reach = SMOOTH
        lo, hi = max(left[0], min(left[1], right[0]) - reach), min(right[1], max(left[1], right[0]) + reach)
        if hi <= lo:
            continue
        ends = np.concatenate([[0], np.cumsum(_cost(a, b, left[2], lo, hi) - limit)])
        starts = np.concatenate([[0], np.cumsum(_cost(a, b, right[2], lo, hi) - limit)])
        starts = starts[-1] - starts
        # end of the left run e, start of the right one s: s >= e, and in b s + right shift >= e + left shift
        least = max(0, left[2] - right[2])
        tail = np.minimum.accumulate(starts[::-1])[::-1]
        size = len(ends) - least
        if size <= 0:
            continue
        e = int(np.argmin(ends[:size] + tail[least:]))
        s = e + least + int(np.argmin(starts[e + least:]))
        left[1], right[0] = lo + e, lo + s
    first, last = chain[0], chain[-1]
    first[0] = _grow(a, b, first, -1)
    last[1] = _grow(a, b, last, 1)
    return [c for c in chain if c[1] - c[0] > SHORTEST]


def _grow(a, b, run, way):
    """The outer end of the first or last run, a little further out or in."""
    if way < 0:
        lo, hi = max(0, run[0] - SMOOTH), min(run[1], run[0] + SMOOTH)
    else:
        lo, hi = max(run[0], run[1] - SMOOTH), min(len(a), run[1] + SMOOTH)
    row = (_cost(a, b, run[2], lo, hi) - MISMATCH * 32)[::way]
    keep = int(np.argmin(np.concatenate([[0], np.cumsum(row)])))
    return hi - keep if way < 0 else lo + keep


def _join(a, b, chain):
    """Runs that go on at the same shift become one. Music laid under speech hides the pauses, so a gap that is
    equally long in both versions only counts as a replacement when it is long and sounds nothing alike."""
    out = []
    for a0, a1, d in chain:
        if out and abs(d - out[-1][2]) <= 3:
            gap = a0 - out[-1][1]
            if gap <= SECOND * 5 or _cost(a, b, d, out[-1][1], a0).mean() < 32 * 0.45:
                out[-1][1] = a1
                continue
        out.append([a0, a1, d])
    return out


def _seconds(chain):
    return [[a0 / SECOND, (a0 + d) / SECOND, (a1 - a0) / SECOND] for a0, a1, d in chain]


def common(a: np.ndarray, b: np.ndarray, length_a: float, length_b: float) -> list[list[float]]:
    """`match` with the outer ends set to the real ends of both files where they are within a blink."""
    out = []
    for s, t, n in match(a, b):
        n = min(n, length_a - s, length_b - t)
        if n > 0:
            out.append([round(s, 2), round(t, 2), round(n, 2)])
    if out:
        s, t, n = out[0]
        early = min(s, t)
        if early < 0.3:
            out[0] = [round(s - early, 2), round(t - early, 2), round(n + early, 2)]
        s, t, n = out[-1]
        rest = min(length_a - s - n, length_b - t - n)
        if 0 < rest < 0.3:
            out[-1][2] = round(n + rest, 2)
    return out
