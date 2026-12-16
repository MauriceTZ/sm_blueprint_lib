"""Checks midi_converter without opening Scrap Mechanic.

It builds the circuit, runs it in LogicSimulator and verifies that every note latch toggles
exactly at the tick the schedule says. It also checks a few hand-made MIDI files whose
expected result is known (sustain pedal, re-attack, pitch bend, a very long silence).

Run from the repository root:  python test_midi_simulation.py
"""
import contextlib
import glob
import io
import os
import tempfile

from mido import Message, MetaMessage, MidiFile, MidiTrack

from src.sm_blueprint_lib import *
from src.sm_blueprint_lib.simulator import LogicSimulator


def played_events(player: MidiPlayer, bp: Blueprint, press_tick: int = 10):
    """Simulate the circuit and return the toggles it produces, as (tick, channel, note)."""
    sim = LogicSimulator(bp)
    sim.press(player.start_button, press_tick)
    latch_keys = {latch.controller.id: key for key, latch in player.latches.items()}
    history = sim.run(watch=latch_keys)
    offset = press_tick + player.start_delay
    return sorted((tick - offset, *latch_keys[pid]) for pid, changes in history.items() for tick, _ in changes)


def check_circuit(player: MidiPlayer, bp: Blueprint, name: str) -> bool:
    played = played_events(player, bp)
    expected = player.schedule.events
    if played == expected:
        print(f"  OK   {name}: {len(expected)} toggles, {len(player.timers)} timers")
        return True
    missing = sorted(set(expected) - set(played))
    extra = sorted(set(played) - set(expected))
    print(f"  FAIL {name}: {len(missing)} missing, {len(extra)} unexpected")
    print(f"       missing (first 5): {missing[:5]}")
    print(f"       unexpected (first 5): {extra[:5]}")
    return False


def convert(path: str, **options):
    bp = Blueprint()
    with contextlib.redirect_stdout(io.StringIO()):  # silence the converter's report
        player = midi_converter(bp, path, **options)
    return player, bp


# ---------------------------------------------------------------------------
# Hand-made MIDI files (120 BPM, 480 ticks per beat -> 1 beat = 0.5 s = 20 game ticks)
# ---------------------------------------------------------------------------

def make_midi(path: str, messages: list[tuple[int, Message]]):
    """messages: (absolute MIDI tick, message)."""
    mid = MidiFile(ticks_per_beat=480)
    track = MidiTrack()
    mid.tracks.append(track)
    track.append(MetaMessage("set_tempo", tempo=500000, time=0))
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


if __name__ == "__main__":
    results = []
    print("Hand-made cases:")
    with tempfile.TemporaryDirectory() as tmp:
        results.append(run_cases(tmp))

    print("Demo MIDIs:")
    for path in sorted(glob.glob(os.path.join("demo_MIDIs", "*.mid"))):
        for options in (dict(doglitchweld=True), dict(doglitchweld=False, dosustain=True)):
            player, bp = convert(path, **options)
            results.append(check_circuit(player, bp, f"{os.path.basename(path)} {options}"))

    print("\nALL OK" if all(results) else "\nSOME CHECKS FAILED")
