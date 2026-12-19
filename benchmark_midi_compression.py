"""Benchmark for midi_converter's compression.

For every MIDI file in demo_MIDIs it prints:
- zip: how much zip shrinks the .mid file. Only a reference: zip also gains from entropy
  coding (frequent symbols take fewer bits) and from MIDI's own redundancy (velocities,
  headers, running status), none of which turns into fewer parts in Scrap Mechanic.
- parts: total parts of the circuit, plain and with compress=True.
- chains / LZ77: the Timers and entry ORs of the compressed circuit, against the number of
  LZ77 phrases (the core of zip) on the same frames, matched the same way. No pattern
  grammar can have fewer symbols than LZ77 has phrases, so LZ77 is a floor: the closer the
  ratio is to 1, the less a better pattern finder can still save.

Run from the repository root:  python benchmark_midi_compression.py
"""
import contextlib
import glob
import io
import os
import zlib
from collections import defaultdict

from src.sm_blueprint_lib import *
from src.sm_blueprint_lib.prebuilds.midi_compression import _frames


def lz77_phrases(seq: list) -> int:
    """Greedy LZ77 parse without self-overlapping copies: literals + copies (length >= 2)."""
    where = defaultdict(list)
    i = phrases = 0
    while i < len(seq):
        best = 1
        for j in reversed(where[seq[i]][-400:]):
            k, limit = 0, min(len(seq) - i, i - j)
            while k < limit and seq[j + k] == seq[i + k]:
                k += 1
            best = max(best, k)
        for p in range(i, i + best):
            where[seq[p]].append(p)
        i += best
        phrases += 1
    return phrases


def build(path: str, compress: bool):
    bp = Blueprint()
    with contextlib.redirect_stdout(io.StringIO()):  # silence the converter's report
        player = midi_converter(bp, path, doglitchweld=True, dosustain=True, compress=compress)
    return player, len(bp.bodies[0].childs)


if __name__ == "__main__":
    print(f"{'MIDI':32s} {'zip':>5s} | {'parts plain':>11s} {'compressed':>10s} | {'chains':>6s} {'LZ77':>5s} {'ratio':>5s}")
    for path in sorted(glob.glob(os.path.join("demo_MIDIs", "*.[mM][iI][dD]"))):
        raw = open(path, "rb").read()
        zip_gain = 1 - len(zlib.compress(raw, 9)) / len(raw)
        _, plain_parts = build(path, False)
        player, parts = build(path, True)
        row = f"{os.path.basename(path)[:32]:32s} {zip_gain:5.0%} | {plain_parts:11d} {parts:10d} |"
        if player.plan is None:
            print(row + "   (no patterns)")
            continue
        chains = player.plan.timer_count + player.plan.entry_count
        phrases = 0
        for stream, (_, match) in zip(player.plan.streams, player.plan.settings):
            _, frames, _, _ = _frames(player.schedule, set(stream), match)
            ids = {}
            phrases += lz77_phrases([ids.setdefault(frame, len(ids)) for frame in frames])
        print(row + f" {chains:6d} {phrases:5d} {chains / phrases:5.2f}")
