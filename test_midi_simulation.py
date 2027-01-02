"""Checks midi_converter without opening Scrap Mechanic.

It builds the circuit, runs it in LogicSimulator and verifies that every note latch toggles
exactly when it should. It also checks:
- a few hand-made MIDI files whose expected result is known (sustain pedal, re-attack,
  pitch bend, a very long silence);
- compress=True: the circuit plays exactly its plan, and the plan stays within
  compress_max_error ticks of the uncompressed schedule;
- with doglitchweld=False, that no two parts share a cell (except the stacked Totebot heads
  of layered instruments, which are placed together on purpose);
- that nothing falls off when the lift is taken away, whatever kinds of heads the song has.

Run from the repository root:  python test_midi_simulation.py
"""
import contextlib
import glob
import io
import os
import random
import tempfile
from collections import defaultdict
from itertools import product

import glm
from mido import Message, MetaMessage, MidiFile, MidiTrack

from src.sm_blueprint_lib import *
from src.sm_blueprint_lib.bases.parts.basetotebotheadpart import BaseTotebotHeadPart
from src.sm_blueprint_lib.prebuilds import midi_compression
from src.sm_blueprint_lib.simulator import LogicSimulator
from test_sign_character_screen import loose


def played_events(player: MidiPlayer, bp: Blueprint, press_tick: int = 10):
    """Simulate the circuit and return the toggles it produces, as (tick, channel, note)."""
    sim = LogicSimulator(bp)
    sim.press(player.start_button, press_tick)
    latch_keys = {latch.controller.id: key for key, latch in player.latches.items()}
    history = sim.run(watch=latch_keys)
    offset = press_tick + player.start_delay
    return sorted((tick - offset, *latch_keys[pid]) for pid, changes in history.items() for tick, _ in changes)


def max_error(player: MidiPlayer) -> int:
    """Worst distance, in ticks, between what the circuit plays and the uncompressed schedule.
    Toggles of the same note are interchangeable, so they are paired in time order."""
    expected, actual = defaultdict(list), defaultdict(list)
    for t, c, n in player.schedule.events:
        expected[(c, n)].append(t)
    for t, c, n in player.events:
        actual[(c, n)].append(t)
    assert expected.keys() == actual.keys() and all(len(expected[k]) == len(actual[k]) for k in expected)
    return max((abs(a - b) for k in expected for a, b in zip(sorted(actual[k]), expected[k])), default=0)


def check_circuit(player: MidiPlayer, bp: Blueprint, name: str, max_allowed_error: int = 0) -> bool:
    played = played_events(player, bp)
    expected = player.events
    error = max_error(player)
    timers = sum(isinstance(p, Timer) for p in bp.bodies[0].childs)
    if played == expected and error <= max_allowed_error:
        extra = (f", {player.plan.entry_count} entry ORs, {len(player.plan.patterns)} patterns,"
                 f" max error {error} ticks") if player.plan else ""
        print(f"  OK   {name}: {len(expected)} toggles, {timers} timers{extra}")
        return True
    missing = sorted(set(expected) - set(played))
    unexpected = sorted(set(played) - set(expected))
    print(f"  FAIL {name}: {len(missing)} missing, {len(unexpected)} unexpected, max error {error} ticks")
    print(f"       missing (first 5): {missing[:5]}")
    print(f"       unexpected (first 5): {unexpected[:5]}")
    return False


# ---------------------------------------------------------------------------
# Layout: cells occupied by each part, with the placement math of the preview renderer
# (translate(pos) * rotation(xaxis, zaxis) * translate(_box / 2) around a centred mesh)
# ---------------------------------------------------------------------------

def part_cells(part) -> list[tuple[int, int, int]]:
    x, z = glm.vec3(), glm.vec3()
    x[abs(part.xaxis) - 1] = glm.sign(part.xaxis)
    z[abs(part.zaxis) - 1] = glm.sign(part.zaxis)
    rotation = glm.mat4_cast(glm.quatLookAtLH(z, glm.cross(z, x)))
    box, offset = glm.vec3(part._box), glm.vec3(part._offset)
    corners = [rotation * glm.vec4(glm.vec3(cx * box.x, cy * box.y, cz * box.z) + offset, 1)
               for cx in (0, 1) for cy in (0, 1) for cz in (0, 1)]
    pos = (part.pos.x, part.pos.y, part.pos.z)
    low = [round(min(c[i] for c in corners)) + pos[i] for i in range(3)]
    high = [round(max(c[i] for c in corners)) + pos[i] for i in range(3)]
    return [(i, j, k) for i in range(low[0], high[0]) for j in range(low[1], high[1]) for k in range(low[2], high[2])]


def check_layout(bp: Blueprint, name: str) -> bool:
    owners = defaultdict(list)
    for part in bp.bodies[0].childs:
        for cell in part_cells(part):
            owners[cell].append(part)
    clashes = [parts for parts in owners.values() if len(parts) > 1 and not (
        # Layered instruments stack several Totebot heads in the same spot on purpose
        all(isinstance(p, BaseTotebotHeadPart) for p in parts) and len({(p.pos.x, p.pos.y, p.pos.z) for p in parts}) == 1)]
    cells = list(owners)
    size = [max(c[i] for c in cells) - min(c[i] for c in cells) + 1 for i in range(3)]
    if clashes:
        print(f"  FAIL {name}: {len(clashes)} cells shared, e.g. {[type(p).__name__ for p in clashes[0]]}"
              f" at {clashes[0][0].pos}")
        return False
    if not check_piece(bp, name):
        return False
    print(f"  OK   {name}: no overlapping parts, in one piece, {size[0]}x{size[1]}x{size[2]} cells")
    return True


def check_piece(bp: Blueprint, name: str) -> bool:
    fallen = loose(bp.bodies[0].childs)
    if fallen:
        print(f"  FAIL {name}: {len(fallen)} parts fall off without the lift, e.g. {type(fallen[0]).__name__} at {fallen[0].pos}")
    return not fallen


def convert(path: str, **options):
    bp = Blueprint()
    with contextlib.redirect_stdout(io.StringIO()):  # silence the converter's report
        player = midi_converter(bp, path, **options)
    return player, bp


# ---------------------------------------------------------------------------
# Hand-made MIDI files (120 BPM, 480 ticks per beat -> 1 beat = 0.5 s = 20 game ticks)
# ---------------------------------------------------------------------------

def make_midi(path: str, messages: list[tuple[int, Message]], tempo: int = 500000):
    """messages: (absolute MIDI tick, message)."""
    mid = MidiFile(ticks_per_beat=480)
    track = MidiTrack()
    mid.tracks.append(track)
    track.append(MetaMessage("set_tempo", tempo=tempo, time=0))
    now = 0
    for tick, msg in sorted(messages, key=lambda m: m[0]):
        track.append(msg.copy(time=tick - now))
        now = tick
    mid.save(path)


BEAT = 480
CASES = {
    # name: (messages, converter options, expected (game tick, note) toggles on channel 0)
    "sustain pedal holds the note until it is released": (
        [(0, Message("control_change", control=64, value=127)),
         (0, Message("note_on", note=60, velocity=100)),
         (BEAT, Message("note_off", note=60)),
         (2 * BEAT, Message("control_change", control=64, value=0))],
        dict(dosustain=True),
        [(0, 60), (40, 60)]),
    "without dosustain the pedal is ignored": (
        [(0, Message("control_change", control=64, value=127)),
         (0, Message("note_on", note=60, velocity=100)),
         (BEAT, Message("note_off", note=60)),
         (2 * BEAT, Message("control_change", control=64, value=0))],
        dict(dosustain=False),
        [(0, 60), (20, 60)]),
    "re-attack in the same tick turns the note off for 1 tick": (
        [(0, Message("note_on", note=60, velocity=100)),
         (BEAT, Message("note_off", note=60)),
         (BEAT, Message("note_on", note=60, velocity=100)),
         (2 * BEAT, Message("note_off", note=60)),
         (BEAT, Message("note_on", note=64, velocity=100)),
         (2 * BEAT, Message("note_off", note=64))],
        dict(),
        [(0, 60), (20, 60), (20, 64), (21, 60), (40, 60), (40, 64)]),
    "pitch bend moves the sounding note to its neighbour": (
        [(0, Message("note_on", note=60, velocity=100)),
         (BEAT, Message("pitchwheel", pitch=8191)),
         (2 * BEAT, Message("note_off", note=60))],
        dict(),
        [(0, 60), (20, 60), (20, 62), (40, 62)]),
    "a 70 s silence keeps its exact length": (
        [(0, Message("note_on", note=60, velocity=100)),
         (140 * BEAT, Message("note_off", note=60))],
        dict(),
        [(0, 60), (2800, 60)]),
}


def run_cases(tmp: str) -> bool:
    ok = True
    for i, (name, (messages, options, expected)) in enumerate(CASES.items()):
        path = os.path.join(tmp, f"case{i}.mid")
        make_midi(path, messages)
        player, bp = convert(path, **options)
        scheduled = [(tick, note) for tick, chan, note in player.schedule.events]
        if scheduled != sorted(expected):
            print(f"  FAIL {name}: scheduled {scheduled}, expected {sorted(expected)}")
            ok = False
            continue
        ok &= check_circuit(player, bp, name)
    return ok


# The kinds of heads from the bottom of the stack to its top, with a channel and a note that play each one
HEADS = ((TotebotHead_Percussion, 9, 36), (TotebotHead_Bass, 2, 40), (TotebotHead_SynthVoice, 5, 60), (TotebotHead_Blip, 14, 80))


def run_head_cases(tmp: str) -> bool:
    """Every mix of kinds of heads: the ones that a song doesn't have leave no gap, and nothing falls off without the lift."""
    ok, path = True, os.path.join(tmp, "heads.mid")
    for used in list(product((False, True), repeat=4))[1:]:
        heads = [head for head, here in zip(HEADS, used) if here]
        make_midi(path, [(beat * BEAT + 240 * off, Message("note_off" if off else "note_on", channel=channel, note=note, velocity=100))
                         for beat in range(6) for _, channel, note in heads for off in (0, 1)])
        for options in (dict(doglitchweld=True), dict(doglitchweld=False), dict(doglitchweld=False, compress=True)):
            name = f"{' + '.join(kind.__name__[12:] for kind, *_ in heads)} {options}"
            player, bp = convert(path, tryImitateInstruments=False, **options)
            # One over another: in that order, or in the one of their channels
            order = heads if options["doglitchweld"] else sorted(heads, key=lambda head: head[1])
            levels = [{part.pos.z for part in bp.bodies[0].childs if isinstance(part, kind)} for kind, *_ in order]
            if levels != [{2 * k} for k in range(len(heads))]:
                print(f"  FAIL {name}: heads at {levels}")
                ok = False
            ok &= check_piece(bp, name) and (options["doglitchweld"] or check_layout(bp, name))
    return ok


def make_loop_song(path: str, bars: int = 32, jitter: int = 0):
    """A drum beat and a bass riff that repeat, at 113 BPM so an eighth note lasts 10.6 game
    ticks: the copies only repeat exactly before rounding to whole ticks.
    jitter: move every note on/off up to this many MIDI ticks early or late, like a player."""
    eighth = BEAT // 2
    rng = random.Random(1)
    messages = []
    for bar in range(bars):
        start = bar * 4 * BEAT
        for i in range(8):
            t = start + i * eighth
            drums = [42] + ([36] if i in (0, 4) else []) + ([38] if i in (2, 6) else [])
            for note in drums:
                messages += [(t, Message("note_on", channel=9, note=note, velocity=100)),
                             (t + eighth // 2, Message("note_off", channel=9, note=note))]
        riff = [40, 40, 43, 45] if bar % 2 == 0 else [47, 45, 43, 40]
        for i, note in enumerate(riff):
            t = start + i * BEAT
            messages += [(t, Message("note_on", channel=1, note=note, velocity=100)),
                         (t + BEAT - 10, Message("note_off", channel=1, note=note))]
    if jitter:
        messages = [(max(0, t + rng.randint(-jitter, jitter)), msg) for t, msg in messages]
    make_midi(path, messages, tempo=round(60_000_000 / 113))


def run_compression_cases(tmp: str) -> bool:
    ok = True
    path = os.path.join(tmp, "loop.mid")
    make_loop_song(path)
    plain, plain_bp = convert(path)
    for spread in (False, True):
        player, bp = convert(path, compress=True, doglitchweld=spread)
        if player.plan is None:
            print("  FAIL loop song: compress=True found no patterns")
            return False
        ok &= check_circuit(player, bp, f"loop song compress=True doglitchweld={spread} "
                            f"(plain chain: {len(plain.timers)} timers)", max_allowed_error=2)
        if not spread:
            ok &= check_layout(bp, "loop song compress=True layout")

    # A hand-played version: every note up to 20 MIDI ticks (about 0.9 game ticks) off
    played = os.path.join(tmp, "loop_played.mid")
    make_loop_song(played, jitter=20)
    plain, _ = convert(played)
    player, bp = convert(played, compress=True)
    if player.plan is None or len(player.timers) > 0.4 * len(plain.timers):
        print(f"  FAIL hand-played loop song: {len(player.timers)} timers vs {len(plain.timers)} plain")
        return False
    ok &= check_circuit(player, bp, f"hand-played loop song compress=True (plain chain: {len(plain.timers)} timers)",
                        max_allowed_error=2)

    # A channel whose only message is a stray note_off has notes but no toggles
    stray = os.path.join(tmp, "stray.mid")
    messages = [(i * BEAT, Message("note_on" if i % 2 == 0 else "note_off", note=60, velocity=100))
                for i in range(64)]
    messages.append((0, Message("note_off", channel=15, note=64)))
    make_midi(stray, messages)
    player, bp = convert(stray, compress=True)
    ok &= check_circuit(player, bp, "channel without toggles compress=True", max_allowed_error=2)

    # Force patterns with more callers than one OR accepts, so their entry needs two OR levels
    saved = midi_compression.ENTRY_CAPACITY
    try:
        for capacity in (2, 3, 4, 8):
            midi_compression.ENTRY_CAPACITY = capacity
            player, bp = convert(path, compress=True)
            if player.plan and any(p.entry_depth == 2 for p in player.plan.patterns.values()):
                break
        else:
            print("  FAIL two-level entry: no plan has a pattern with that many callers")
            return False
    finally:
        midi_compression.ENTRY_CAPACITY = saved
    ok &= check_circuit(player, bp, f"loop song with two-level entries ({player.plan.entry_count} entry gates)",
                        max_allowed_error=2)
    ok &= check_layout(bp, "loop song with two-level entries layout")
    return ok


if __name__ == "__main__":
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        print("Hand-made cases:")
        results.append(run_cases(tmp))
        print("Heads:")
        results.append(run_head_cases(tmp))
        print("Compression:")
        results.append(run_compression_cases(tmp))

    print("Demo MIDIs:")
    for path in sorted(glob.glob(os.path.join("demo_MIDIs", "*.[mM][iI][dD]"))):
        name = os.path.basename(path)
        for options in (dict(doglitchweld=True), dict(doglitchweld=False, dosustain=True)):
            player, bp = convert(path, **options)
            results.append(check_circuit(player, bp, f"{name} {options}"))
            results.append(check_piece(bp, f"{name} {options}"))
        player, bp = convert(path, compress=True)
        results.append(check_circuit(player, bp, f"{name} compress=True", max_allowed_error=2))
        results.append(check_layout(bp, f"{name} compress=True layout"))

    print("\nALL OK" if all(results) else "\nSOME CHECKS FAILED")
