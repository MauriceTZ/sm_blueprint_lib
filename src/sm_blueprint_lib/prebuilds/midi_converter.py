import math
from collections import Counter
from dataclasses import dataclass, field
from pprint import pp

from mido import MidiFile
from mido.midifiles.tracks import _to_abstime

from ..blueprint import Blueprint
from ..blocks import PlasticBlock
from ..parts import LogicGate, Timer, TotebotHead_Bass, TotebotHead_Blip, TotebotHead_SynthVoice, TotebotHead_Percussion, Button
from ..utils import _old_connect
from ..constants import TICKS_PER_SECOND
from ..pos import Pos
from .midi_compression import CompressionPlan, plan_compression

# Largest setting a single Timer accepts: 59 seconds + 40 ticks = 2400 ticks.
MAX_TIMER_SETTING = 59 * TICKS_PER_SECOND + 40

# TODO: add the rest of the cases
PERCUSSION_TABLE = {
    # midi percussion note to TotebotHead_Percussion equivalent
    # reference: https://soundprogramming.net/file-formats/general-midi-drum-note-numbers/
    # Note: (tote note, retro/dance, volume) - Volumes halved
    27: (1,  0, 25),
    28: (5,  1, 25),
    31: (10, 0, 25),
    35: (2,  1, 25),
    36: (2,  1, 25),
    37: (0,  1, 25),
    38: (7,  1, 25),
    39: (5,  1, 25),
    40: (8,  1, 25),
    41: (0,  1, 25),
    42: (10, 1, 15),
    43: (4,  1, 25),
    44: (14, 1, 25),
    45: (2,  1, 25),
    46: (12, 1, 25),
    47: (2,  0, 25),
    48: (13, 0, 25),
    49: (20, 1, 25),
    50: (3,  0, 25),
    51: (21, 1, 25),
    52: (20, 1, 25),
    53: (12, 1, 25),
    54: (23, 1, 25),
    55: (20, 1, 25),
    56: (13, 0, 25),
    57: (21, 1, 25),
    59: (21, 1, 25),
    60: (17, 0, 25),
    61: (19, 0, 25),
    62: (19, 0, 25),
    63: (19, 0, 25),
    64: (3,  0, 25),
    67: (17, 0, 25),
    66: (21, 1, 25),
    68: (19, 0, 25),
    69: (13, 1, 25),
    70: (14, 1, 25),
    78: (23, 1, 25),
    80: (12, 0, 25),
    82: (14, 1, 25)
}


@dataclass
class MidiSchedule:
    """What the circuit has to play, in game ticks, independent of how it is built.

    events: sorted (tick, channel, note) triples. Each one means "toggle the XOR latch of
    this note at this tick". The same (channel, note) never appears twice in the same tick.
    event_times: for each event, its exact time in game ticks before rounding down to a
    whole tick (and before moving re-attacks). Used to find repeated passages.
    event_beats: for each event, its position in the music, in beats (MIDI ticks / ticks per beat).
    beat_map: (beat, game tick, game ticks per beat) at the start and at every tempo change,
    to convert beats to game ticks.
    skipped_percussion: the percussion notes that skip_unmapped_percussion left out.
    """
    notes_per_channel: dict[int, list[int]]
    program_per_channel: dict[int, int]
    events: list[tuple[int, int, int]]
    length_seconds: float
    event_times: list[float] = field(default_factory=list)
    event_beats: list[float] = field(default_factory=list)
    beat_map: list[tuple[float, float, float]] = field(default_factory=list)
    skipped_percussion: list[int] = field(default_factory=list)

    def beat_to_tick(self, beat: float) -> float:
        """Exact game tick (not rounded) of a position in beats."""
        start, tick, ticks_per_beat = self.beat_map[0]
        for entry in self.beat_map[1:]:
            if entry[0] > beat:
                break
            start, tick, ticks_per_beat = entry
        return tick + (beat - start) * ticks_per_beat

    @property
    def channels(self) -> list[int]:
        return sorted(self.notes_per_channel)

    @property
    def min_note(self) -> int:
        return min(note for notes in self.notes_per_channel.values() for note in notes)

    @property
    def max_note(self) -> int:
        return max(note for notes in self.notes_per_channel.values() for note in notes)


@dataclass
class MidiPlayer:
    """Handles to a generated MIDI circuit (useful for tests and the simulator)."""
    schedule: MidiSchedule
    start_button: Button
    # (channel, note) -> XOR latch that drives the Totebot head(s) of that note
    latches: dict[tuple[int, int], LogicGate]
    timers: list[Timer]
    # (tick, channel, note) toggles the circuit plays. Equal to schedule.events, except with
    # compress=True, where a toggle can be a tick or two away from it.
    events: list[tuple[int, int, int]] | None = None
    # Ticks from the button press until an event at tick 0 toggles its latch:
    # button -> AND pulse (1) -> first Timer (1) -> [OR buffer (1)] -> XOR latch (1),
    # plus the warm-up of the patterns that start the song when compress=True.
    # The OR buffer is left out when every note has at most 254 taps.
    start_delay: int = 4
    plan: CompressionPlan | None = None  # pattern layout used with compress=True

    def __post_init__(self):
        if self.events is None:
            self.events = self.schedule.events


def midi_converter(bp: Blueprint, midi_file: str, *,
                   noblip=False, doglitchweld=False, dosustain=False,
                   transpose=0, color="00FFFF",
                   tryImitateInstruments=True, speed=1.0, rebalance_volumes=True,
                   color_percussion="00FFFF", color_bass="00FFFF", color_synth="00FFFF", color_blip="00FFFF",
                   compress=False, compress_max_error=2,
                   channels=None, skip_unmapped_percussion=False) -> MidiPlayer:
    """Convert a MIDI file into Totebot heads driven by a Timer chain.

    It runs in two stages: schedule_midi() turns the MIDI file into toggle events (game ticks),
    then build_midi_player() turns those events into parts.

    compress=True stores every repeated passage once as its own Timer chain (see
    midi_compression.py), which saves Timers. Each toggle then plays at most
    compress_max_error ticks away from where the uncompressed circuit plays it.

    channels chooses which MIDI channels to convert (0 to 15, percussion is 9): all of them by default.

    A percussion note that isn't in PERCUSSION_TABLE raises KeyError. skip_unmapped_percussion=True
    leaves those notes out instead, and lists them in the schedule's skipped_percussion.
    """
    schedule = schedule_midi(midi_file, dosustain=dosustain, speed=speed, channels=channels,
                             skip_unmapped_percussion=skip_unmapped_percussion)
    return build_midi_player(bp, schedule,
                             noblip=noblip, doglitchweld=doglitchweld, transpose=transpose, color=color,
                             tryImitateInstruments=tryImitateInstruments, rebalance_volumes=rebalance_volumes,
                             color_percussion=color_percussion, color_bass=color_bass,
                             color_synth=color_synth, color_blip=color_blip,
                             compress=compress, compress_max_error=compress_max_error)


# ---------------------------------------------------------------------------
# Stage 1: MIDI file -> toggle events
# ---------------------------------------------------------------------------

def schedule_midi(midi_file: str, *, dosustain=False, speed=1.0, channels=None,
                  skip_unmapped_percussion=False) -> MidiSchedule:
    """Read a MIDI file and compute, in game ticks, when each note latch must toggle.

    Handles duplicated note on/off messages, the sustain pedal (if dosustain), pitch bend
    and re-attacks. Nothing here depends on how the circuit is laid out.
    """
    mid = MidiFile(midi_file, clip=True)
    if mid.ticks_per_beat <= 0:
        raise ValueError("This MIDI file measures time in SMPTE frames instead of beats, which isn't supported")

    length = mid.length

    def to_real_tick(seconds: float) -> float:
        return seconds * TICKS_PER_SECOND * 1 / speed

    # Position in beats of every message, and the tempo map (beat -> game tick)
    timed_messages = list(_to_abstime(mid))
    beat_of = {}
    beat_map = [(0.0, 0.0, 500000 / 1e6 * TICKS_PER_SECOND / speed)]  # MIDI default: 120 BPM
    midi_tick = 0
    for msg, raw in zip(timed_messages, mid.merged_track):
        midi_tick += raw.time
        beat = midi_tick / mid.ticks_per_beat
        beat_of[id(msg)] = beat
        if msg.type == "set_tempo":
            entry = (beat, to_real_tick(msg.time), msg.tempo / 1e6 * TICKS_PER_SECOND / speed)
            if beat_map[-1][0] == beat:
                beat_map[-1] = entry
            else:
                beat_map.append(entry)

    all_messages = [msg for msg in timed_messages if not msg.is_meta and hasattr(msg, "channel") and not (hasattr(msg, "note") and msg.channel == 9 and msg.note > 87)]
    if channels is not None:
        all_messages = [msg for msg in all_messages if msg.channel in channels]

    skipped_percussion = []
    if skip_unmapped_percussion:
        def is_unmapped(msg) -> bool:
            return msg.channel == 9 and hasattr(msg, "note") and msg.note not in PERCUSSION_TABLE
        skipped_percussion = sorted({msg.note for msg in all_messages if is_unmapped(msg)})
        all_messages = [msg for msg in all_messages if not is_unmapped(msg)]
        if skipped_percussion:
            print(f"percussion notes without an equivalent, left out: {skipped_percussion}")

    def to_tick(seconds: float) -> int:
        return math.floor(to_real_tick(seconds))

    # RATE LIMIT PITCHWHEEL EVENTS TO 40HZ (1 PER SM TICK)
    # DAWs often export hundreds of pitch bend micro-adjustments per second.
    # When mapped to Scrap Mechanic's 40Hz resolution, multiple pitch changes
    # get squashed into the exact same tick, sending multiple ON/OFF signals
    # instantly to the XOR gates, causing extreme lag and glitches.
    # This backwards iteration keeps only the final pitchwheel state per tick.
    filtered_messages = []
    last_pw_tick = {}
    for msg in reversed(all_messages):
        if msg.type == 'pitchwheel':
            current_tick = to_tick(msg.time)
            if last_pw_tick.get(msg.channel) == current_tick:
                continue  # Drop this duplicate pitchwheel event for this tick
            last_pw_tick[msg.channel] = current_tick
        filtered_messages.append(msg)
    all_messages = list(reversed(filtered_messages))
    channels = sorted(set(msg.channel for msg in all_messages))

    messages_per_channel = {}
    for msg in all_messages:
        messages_per_channel.setdefault(msg.channel, []).append(msg)
    print("Messages per channel:")
    pp({chan: len(msgs) for chan, msgs in messages_per_channel.items()})

    pitch_bend_ranges = {i: 2 for i in range(16)}  # Default is 2 semitones
    rpn_msb = {i: None for i in range(16)}
    rpn_lsb = {i: None for i in range(16)}
    for msg in all_messages:
        if msg.is_cc(101):
            rpn_msb[msg.channel] = msg.value
        elif msg.is_cc(100):
            rpn_lsb[msg.channel] = msg.value
        elif msg.is_cc(6):
            # Check if the active RPN is Pitch Bend Sensitivity (0, 0)
            if rpn_msb.get(msg.channel) == 0 and rpn_lsb.get(msg.channel) == 0:
                pitch_bend_ranges[msg.channel] = msg.value
                print(f"Channel {msg.channel}: Pitch bend range set to ±{msg.value} semitones")

    # Channels that use pitch bend also need Totebots for the neighbouring notes
    notes_per_channel = {}
    for chan, msgs in messages_per_channel.items():
        base_notes = set(msg.note for msg in msgs if hasattr(msg, "note"))
        has_pitchwheel = any(msg.type == 'pitchwheel' for msg in msgs)

        if has_pitchwheel and chan != 9:  # Never bend the percussion channel
            bent_notes = set()
            for note in base_notes:
                for bend in range(-pitch_bend_ranges[chan], pitch_bend_ranges[chan] + 1):
                    bent_notes.add(max(0, min(127, note + bend)))
            notes_per_channel[chan] = sorted(bent_notes)
        else:
            notes_per_channel[chan] = sorted(base_notes)

    print("Notes per channel:")
    pp(notes_per_channel)
    program_per_channel = {chan: ([msg.program for msg in msgs if msg.type == "program_change"] or [
                                  0])[0] for chan, msgs in messages_per_channel.items()}
    print("Programs used in each channel:")
    pp(program_per_channel)
    print(f"duration of file: {length * 40:.0f} ticks or {length:.2f} seconds")
    print(f"number of midi messages: {len(all_messages)}")
    print(f"channels: {channels}")

    note_sets = {chan: set(notes) for chan, notes in notes_per_channel.items()}
    events: list[tuple[int, int, int, float, float]] = []
    last_toggle: dict[tuple[int, int], int] = {}
    real_tick = 0.0
    beat = 0.0

    def toggle(tick: int, chan: int, note: int):
        # Notes outside the channel's set (e.g. bent past 0..127) have no Totebot
        if note not in note_sets[chan]:
            return
        # A latch can toggle only once per tick. A second toggle of the same note in the
        # same tick (e.g. note off + note on = re-attack) moves to the next free tick.
        # Only that note is delayed; the rest of the song keeps its timing.
        tick = max(tick, last_toggle.get((chan, note), -1) + 1)
        last_toggle[(chan, note)] = tick
        events.append((tick, chan, note, real_tick, beat))

    states = {chan: {
        "sustain": False,
        "sustained_notes": set(),    # released by the player but held by the pedal
        "active_base_notes": set(),  # currently held down, before pitch bend
        "pitch_offset": 0,
    } for chan in channels}

    for msg in all_messages:
        chan = msg.channel
        state = states[chan]
        tick = to_tick(msg.time)
        real_tick = to_real_tick(msg.time)
        beat = beat_of[id(msg)]
        is_note_off = msg.type == "note_off" or (msg.type == "note_on" and msg.velocity == 0)
        is_note_on = msg.type == "note_on" and not is_note_off

        if dosustain:
            if msg.is_cc(64):
                # Sustain pedal: values 64..127 mean pressed, 0..63 released
                state["sustain"] = msg.value >= 64
                if not state["sustain"]:
                    # Pedal released: turn off every note it was holding
                    for base_note in state["sustained_notes"]:
                        toggle(tick, chan, base_note + state["pitch_offset"])
                    state["sustained_notes"].clear()

            elif is_note_off:
                # Ignore duplicated note offs
                if msg.note not in state["active_base_notes"]:
                    continue
                state["active_base_notes"].discard(msg.note)
                if state["sustain"]:
                    state["sustained_notes"].add(msg.note)
                    continue  # The pedal keeps it sounding

            elif is_note_on:
                # Ignore duplicated note ons
                if msg.note in state["active_base_notes"]:
                    continue
                state["active_base_notes"].add(msg.note)
                if msg.note in state["sustained_notes"]:
                    # Re-attack of a note held by the pedal: turn it off before turning it on again
                    toggle(tick, chan, msg.note + state["pitch_offset"])
                    state["sustained_notes"].remove(msg.note)
        else:
            if is_note_off:
                if msg.note not in state["active_base_notes"]:
                    continue
                state["active_base_notes"].discard(msg.note)
            elif is_note_on:
                if msg.note in state["active_base_notes"]:
                    continue
                state["active_base_notes"].add(msg.note)

        if msg.type == 'pitchwheel' and chan != 9:
            new_offset = round(pitch_bend_ranges[chan] * (msg.pitch / 8192))
            if new_offset != state["pitch_offset"]:
                old_offset = state["pitch_offset"]
                state["pitch_offset"] = new_offset
                # Move every sounding note to its new physical Totebot
                for base_note in state["active_base_notes"] | state["sustained_notes"]:
                    toggle(tick, chan, base_note + old_offset)
                    toggle(tick, chan, base_note + new_offset)
            continue

        if not (msg.type == "note_on" or msg.type == "note_off"):
            continue

        toggle(tick, chan, msg.note + state["pitch_offset"])

    events.sort()

    # Only notes that actually toggle need a Totebot (pitch bend adds neighbours that may
    # never be reached, and a channel can have notes without any toggle)
    used = {(chan, note) for _, chan, note, *_ in events}
    if used:
        pruned = {chan: [note for note in notes if (chan, note) in used] for chan, notes in notes_per_channel.items()}
        pruned = {chan: notes for chan, notes in pruned.items() if notes}
        skipped = sum(map(len, notes_per_channel.values())) - sum(map(len, pruned.values()))
        if skipped:
            print(f"{skipped} notes never sound and get no Totebot")
        notes_per_channel = pruned

    return MidiSchedule(notes_per_channel, program_per_channel,
                        [event[:3] for event in events], length,
                        [event[3] for event in events], [event[4] for event in events], beat_map,
                        skipped_percussion)


# ---------------------------------------------------------------------------
# Stage 2: toggle events -> parts
# ---------------------------------------------------------------------------

def build_midi_player(bp: Blueprint, schedule: MidiSchedule, *,
                      noblip=False, doglitchweld=False, transpose=0, color="00FFFF",
                      tryImitateInstruments=True, rebalance_volumes=True,
                      color_percussion="00FFFF", color_bass="00FFFF", color_synth="00FFFF", color_blip="00FFFF",
                      compress=False, compress_max_error=2) -> MidiPlayer:
    """Build the Totebot heads, their XOR latches and the Timer chains that play schedule.events."""
    if not schedule.events:
        raise ValueError("There are no notes to play")
    channels = schedule.channels
    notes_per_channel = schedule.notes_per_channel
    program_per_channel = schedule.program_per_channel
    notes_to_index = {chan: {note: index for index, note in enumerate(
        notes)} for chan, notes in notes_per_channel.items()}

    totebots = {}
    xors = {}
    min_note = schedule.min_note
    max_note = schedule.max_note
    length_creation = max_note - min_note + 1
    print(f"min note: {min_note}")
    print(f"max note: {max_note}")

    def _vol(orig_vol: int, is_blip_zero: bool = False) -> int:
        if not rebalance_volumes:
            return orig_vol
        if is_blip_zero:
            return orig_vol
        return math.ceil(orig_vol / 2)

    for chan in channels:
        if chan == 9:
            try:
                totebots[chan] = [TotebotHead_Percussion(((note-min_note) * 2 * (not doglitchweld), 0, chan * 2 * (not doglitchweld)), color_percussion, (PERCUSSION_TABLE[note][1], map_range(PERCUSSION_TABLE[note][0]+48, 48, 72, 0, 1), PERCUSSION_TABLE[note][2]), xaxis=1, zaxis=-2) for note in notes_per_channel[chan]]
            except KeyError as e:
                raise KeyError(f"This MIDI percussion instrument is yet to be mapped to a TotebotHead_Percussion note. -> {e.args[0]}")
        else:
            if not tryImitateInstruments:
                totebots[chan] = [
                    (TotebotHead_Bass(((note-min_note) * 2 * (not doglitchweld), 0, 2 * doglitchweld + chan * 2 * (not doglitchweld)), color_bass, (0, _midi_note_to_totebot_pitch((note+transpose)), _vol(70)), xaxis=1, zaxis=-2)
                    if 48 >= (note+transpose) else
                    TotebotHead_SynthVoice(((note-min_note) * 2 * (not doglitchweld), 0, 4 * doglitchweld + chan * 2 * (not doglitchweld)), color_synth, (0, _midi_note_to_totebot_pitch((note+transpose)), _vol(60)), xaxis=1, zaxis=-2)
                    if 72 >= (note+transpose) else
                    TotebotHead_Blip(((note-min_note) * 2 * (not doglitchweld), 0, 6 * doglitchweld + chan * 2 * (not doglitchweld)), color_blip, (0, _midi_note_to_totebot_pitch((note+transpose)), _vol(100, True)), xaxis=1, zaxis=-2)
                    if not noblip else
                    (TotebotHead_SynthVoice(((note-min_note) * 2 * (not doglitchweld), 0, 4 * doglitchweld + chan * 2 * (not doglitchweld)), color_synth, (0, _midi_note_to_totebot_pitch((note+transpose)), _vol(30)), xaxis=1, zaxis=-2),
                    TotebotHead_SynthVoice(((note-min_note) * 2 * (not doglitchweld), 0, 4 * doglitchweld + chan * 2 * (not doglitchweld)), color_synth, (1, _midi_note_to_totebot_pitch((note+transpose)), _vol(100)), xaxis=1, zaxis=-2)))
                    for note in notes_per_channel[chan]]
            else:
                match program_per_channel[chan]:
                    case 4:
                        totebots[chan] = [TotebotHead_SynthVoice(((note-min_note) * 2 * (not doglitchweld), 0, 4 * doglitchweld + chan * 2 * (not doglitchweld)), color_synth, (1, _midi_note_to_totebot_pitch(note+transpose), _vol(100)), xaxis=1, zaxis=-2) for note in notes_per_channel[chan]]
                    case 6 | 7:
                        totebots[chan] = [TotebotHead_Blip(((note-min_note) * 2 * (not doglitchweld), 0, 6 * doglitchweld + chan * 2 * (not doglitchweld)), color_blip, (1, _midi_note_to_totebot_pitch(note+transpose), _vol(100)), xaxis=1, zaxis=-2) for note in notes_per_channel[chan]]
                    case prog if 7 >= prog >= 0:
                        totebots[chan] = [(TotebotHead_Bass(((note-min_note) * 2 * (not doglitchweld), 0, 2 * doglitchweld + chan * 2 * (not doglitchweld)), color_bass, (0, _midi_note_to_totebot_pitch((note+transpose)), _vol(70)), xaxis=1, zaxis=-2)
                                           if 48 >= note else
                                           TotebotHead_SynthVoice(((note-min_note) * 2 * (not doglitchweld), 0, 4 * doglitchweld + chan * 2 * (not doglitchweld)), color_synth, (0, _midi_note_to_totebot_pitch((note+transpose)), _vol(60)), xaxis=1, zaxis=-2)
                                           if 72 >= note else
                                           TotebotHead_Blip(((note-min_note) * 2 * (not doglitchweld), 0, 6 * doglitchweld + chan * 2 * (not doglitchweld)), color_blip, (0, _midi_note_to_totebot_pitch(note+transpose), _vol(100, True)), xaxis=1, zaxis=-2)) for note in notes_per_channel[chan]]

                    case prog if 15 >= prog >= 8:
                        totebots[chan] = [TotebotHead_SynthVoice(((note-min_note) * 2 * (not doglitchweld), 0, 4 * doglitchweld + chan * 2 * (not doglitchweld)), color_synth, (1, _midi_note_to_totebot_pitch(note+transpose), _vol(100)), xaxis=1, zaxis=-2) for note in notes_per_channel[chan]]

                    case prog if 23 >= prog >= 16:
                        totebots[chan] = [TotebotHead_SynthVoice(((note-min_note) * 2 * (not doglitchweld), 0, 4 * doglitchweld + chan * 2 * (not doglitchweld)), color_synth, (0, _midi_note_to_totebot_pitch(note+transpose), _vol(100)), xaxis=1, zaxis=-2) for note in notes_per_channel[chan]]

                    case 25 | 27 | 29 | 30 | 31:
                        totebots[chan] = [(TotebotHead_Bass(((note-min_note) * 2 * (not doglitchweld), 0, 2 * doglitchweld + chan * 2 * (not doglitchweld)), color_bass, (1, _midi_note_to_totebot_pitch(note+transpose), _vol(20)), xaxis=1, zaxis=-2)
                                           if 36 >= note else
                                           TotebotHead_Blip(((note-min_note) * 2 * (not doglitchweld), 0, 6 * doglitchweld + chan * 2 * (not doglitchweld)), color_blip, (1, _midi_note_to_totebot_pitch(note+transpose+12), _vol(100)), xaxis=1, zaxis=-2)
                                           if 48 >= note else
                                          (TotebotHead_Blip(((note-min_note) * 2 * (not doglitchweld), 0, 6 * doglitchweld + chan * 2 * (not doglitchweld)), color_blip, (1, _midi_note_to_totebot_pitch(note+transpose+12), _vol(100)), xaxis=1, zaxis=-2),
                                           TotebotHead_Blip(((note-min_note) * 2 * (not doglitchweld), 0, 6 * doglitchweld + chan * 2 * (not doglitchweld)), color_blip, (0, _midi_note_to_totebot_pitch((note+transpose)), _vol(40, True)), xaxis=1, zaxis=-2))) for note in notes_per_channel[chan]]
                    case prog if 31 >= prog >= 24:
                        totebots[chan] = [TotebotHead_SynthVoice(((note-min_note) * 2 * (not doglitchweld), 0, 4 * doglitchweld + chan * 2 * (not doglitchweld)), color_synth, (1, _midi_note_to_totebot_pitch(note+transpose), _vol(100)), xaxis=1, zaxis=-2) for note in notes_per_channel[chan]]

                    case prog if 38 >= prog >= 36:
                        totebots[chan] = [(TotebotHead_Bass(((note-min_note) * 2 * (not doglitchweld), 0, 2 * doglitchweld + chan * 2 * (not doglitchweld)), color_bass, (1, _midi_note_to_totebot_pitch(note+transpose), _vol(30)), xaxis=1, zaxis=-2),
                                           TotebotHead_Bass(((note-min_note) * 2 * (not doglitchweld), 0, 2 * doglitchweld + chan * 2 * (not doglitchweld)), color_bass, (0, _midi_note_to_totebot_pitch(note+transpose), _vol(70)), xaxis=1, zaxis=-2)) for note in notes_per_channel[chan]]
                    case prog if 39 >= prog >= 32:
                        totebots[chan] = [TotebotHead_Bass(((note-min_note) * 2 * (not doglitchweld), 0, 2 * doglitchweld + chan * 2 * (not doglitchweld)), color_bass, (0, _midi_note_to_totebot_pitch(note+transpose), _vol(70)), xaxis=1, zaxis=-2) for note in notes_per_channel[chan]]

                    case 65:
                        totebots[chan] = [TotebotHead_SynthVoice(((note-min_note) * 2 * (not doglitchweld), 0, 4 * doglitchweld + chan * 2 * (not doglitchweld)), color_synth, (0, _midi_note_to_totebot_pitch(note+transpose), _vol(100)), xaxis=1, zaxis=-2) for note in notes_per_channel[chan]]
                    case 66:
                        totebots[chan] = [TotebotHead_SynthVoice(((note-min_note) * 2 * (not doglitchweld), 0, 4 * doglitchweld + chan * 2 * (not doglitchweld)), color_synth, (0, _midi_note_to_totebot_pitch(note+transpose), _vol(100)), xaxis=1, zaxis=-2) for note in notes_per_channel[chan]]

                    case 48:
                        totebots[chan] = [(TotebotHead_SynthVoice(((note-min_note) * 2 * (not doglitchweld), 0, 4 * doglitchweld + chan * 2 * (not doglitchweld)), color_synth, (1, _midi_note_to_totebot_pitch(note+transpose), _vol(100)), xaxis=1, zaxis=-2)
                                           if 72 >= note else
                                           TotebotHead_Blip(((note-min_note) * 2 * (not doglitchweld), 0, 6 * doglitchweld + chan * 2 * (not doglitchweld)), color_blip, (0, _midi_note_to_totebot_pitch((note+transpose)), _vol(100, True)), xaxis=1, zaxis=-2)) for note in notes_per_channel[chan]]
                    case 49:
                        totebots[chan] = [(TotebotHead_SynthVoice(((note-min_note) * 2 * (not doglitchweld), 0, 4 * doglitchweld + chan * 2 * (not doglitchweld)), color_synth, (1, _midi_note_to_totebot_pitch(note+transpose), _vol(100)), xaxis=1, zaxis=-2)
                                           if 72 >= note else
                                           TotebotHead_Blip(((note-min_note) * 2 * (not doglitchweld), 0, 6 * doglitchweld + chan * 2 * (not doglitchweld)), color_blip, (0, _midi_note_to_totebot_pitch((note+transpose)), _vol(100, True)), xaxis=1, zaxis=-2)) for note in notes_per_channel[chan]]

                    case 79:
                        totebots[chan] = [TotebotHead_SynthVoice(((note-min_note) * 2 * (not doglitchweld), 0, 4 * doglitchweld + chan * 2 * (not doglitchweld)), color_synth, (1, _midi_note_to_totebot_pitch(note+transpose), _vol(100)), xaxis=1, zaxis=-2) for note in notes_per_channel[chan]]
                    case 80:
                        totebots[chan] = [TotebotHead_SynthVoice(((note-min_note) * 2 * (not doglitchweld), 0, 4 * doglitchweld + chan * 2 * (not doglitchweld)), color_synth, (0, _midi_note_to_totebot_pitch(note+transpose), _vol(100)), xaxis=1, zaxis=-2) for note in notes_per_channel[chan]]


                    case 81:
                        totebots[chan] = [(TotebotHead_Blip(((note-min_note) * 2 * (not doglitchweld), 0, 6 * doglitchweld + chan * 2 * (not doglitchweld)), color_blip, (0, _midi_note_to_totebot_pitch(note+transpose), _vol(40, True)), xaxis=1, zaxis=-2),
                                           TotebotHead_Blip(((note-min_note) * 2 * (not doglitchweld), 0, 6 * doglitchweld + chan * 2 * (not doglitchweld)), color_blip, (1, _midi_note_to_totebot_pitch(note+transpose), _vol(70)), xaxis=1, zaxis=-2)) for note in notes_per_channel[chan]]
                    case 83:
                        totebots[chan] = [(TotebotHead_SynthVoice(((note-min_note) * 2 * (not doglitchweld), 0, 4 * doglitchweld + chan * 2 * (not doglitchweld)), color_synth, (1, _midi_note_to_totebot_pitch(note+transpose), _vol(100)), xaxis=1, zaxis=-2)
                                           if 72 >= note else
                                           TotebotHead_Blip(((note-min_note) * 2 * (not doglitchweld), 0, 6 * doglitchweld + chan * 2 * (not doglitchweld)), color_blip, (0, _midi_note_to_totebot_pitch((note+transpose)), _vol(100, True)), xaxis=1, zaxis=-2)) for note in notes_per_channel[chan]]

                    # case 90:
                    #     totebots[chan] = [(TotebotHead_SynthVoice(((note-min_note) * 2 * (not doglitchweld), 0, 4 * doglitchweld + chan * 2 * (not doglitchweld)), color_synth, (1, _midi_note_to_totebot_pitch(note+transpose), _vol(100)), xaxis=1, zaxis=-2)
                    #                        if 72 >= note else
                    #                        TotebotHead_Blip(((note-min_note) * 2 * (not doglitchweld), 0, 6 * doglitchweld + chan * 2 * (not doglitchweld)), color_blip, (0, _midi_note_to_totebot_pitch((note+transpose)), _vol(100, True)), xaxis=1, zaxis=-2)) for note in notes_per_channel[chan]]

                    case unknown:
                        print(f"unknown program: {unknown}")
                        totebots[chan] = [
                            (TotebotHead_Bass(((note-min_note) * 2 * (not doglitchweld), 0, 2 * doglitchweld + chan * 2 * (not doglitchweld)), color_bass, (0, _midi_note_to_totebot_pitch((note+transpose)), _vol(70)), xaxis=1, zaxis=-2)
                            if 48 >= note else
                            TotebotHead_SynthVoice(((note-min_note) * 2 * (not doglitchweld), 0, 4 * doglitchweld + chan * 2 * (not doglitchweld)), color_synth, (0, _midi_note_to_totebot_pitch((note+transpose)), _vol(60)), xaxis=1, zaxis=-2)
                            if 72 >= note else
                            TotebotHead_Blip(((note-min_note) * 2 * (not doglitchweld), 0, 6 * doglitchweld + chan * 2 * (not doglitchweld)), color_blip, (0, _midi_note_to_totebot_pitch((note+transpose)), _vol(100, True)), xaxis=1, zaxis=-2)
                            if not noblip else
                            (TotebotHead_SynthVoice(((note-min_note) * 2 * (not doglitchweld), 0, 4 * doglitchweld + chan * 2 * (not doglitchweld)), color_synth, (0, _midi_note_to_totebot_pitch((note+transpose)), _vol(30)), xaxis=1, zaxis=-2),
                            TotebotHead_SynthVoice(((note-min_note) * 2 * (not doglitchweld), 0, 4 * doglitchweld + chan * 2 * (not doglitchweld)), color_synth, (1, _midi_note_to_totebot_pitch((note+transpose)), _vol(100)), xaxis=1, zaxis=-2)))
                            for note in notes_per_channel[chan]]
        xors[chan] = [[LogicGate(((note-min_note) * 2 * (not doglitchweld) + 1, 1, chan * 2 * (not doglitchweld)), color, 2, xaxis=-2, zaxis=-1),
                       LogicGate(((note-min_note) * 2 * (not doglitchweld) + 1, 3, chan * 2 * (not doglitchweld)), "000000", 1, xaxis=-2, zaxis=-1)] for note in notes_per_channel[chan]]

    # The heads are in levels: one for each kind, or for each channel if they are spread out. The ones that the song doesn't
    # have leave no gap, as what is over it would hold to nothing, and fall once the lift is taken away
    heads = [head for chan in channels for note in totebots[chan] for head in (note if isinstance(note, tuple) else [note])]
    levels = sorted({head.pos.z for head in heads})
    behind = [] if doglitchweld else [gate for chan in channels for gates in xors[chan] for gate in gates]
    for part in heads + behind:
        part.pos = Pos(part.pos.x, part.pos.y, 2 * levels.index(part.pos.z))

    for chan in channels:
        for i in range(len(notes_per_channel[chan])):
            _old_connect(xors[chan][i][0], totebots[chan][i])
            _old_connect(xors[chan][i][0], xors[chan][i][0])

    spread = not doglitchweld

    plan = plan_compression(schedule, max_deviation=compress_max_error) if compress else None
    if compress:
        if plan is None:
            print("compress: no pattern layout saves Timers, using the plain chain")
        else:
            print(f"compress: {len(plan.patterns)} patterns in {len(plan.mains)} stream(s), "
                  f"{plan.timer_count} timers + {plan.entry_count} entry gates, max error {plan.max_deviation} ticks")

    # An XOR latch takes 255 inputs: itself plus up to 254 taps. If every note fits, the taps
    # drive the latches directly, saving the OR buffer (one part and one tick) of every note.
    # Otherwise every note keeps its OR buffers, so all notes keep the same delay.
    if plan is None:
        taps_per_note = Counter((chan, note) for _, chan, note in schedule.events)
    else:
        taps_per_note = Counter(key for chain in [*plan.mains, *(p.taps for p in plan.patterns.values())]
                                for tap in chain.values() for key in tap.notes)
    direct = max(taps_per_note.values(), default=0) <= 254
    if direct:
        for chan in channels:
            for latch_parts in xors[chan]:
                del latch_parts[1:]

    def connect_to_latch(timer: Timer, chan: int, note: int):
        buffer = xors[chan][notes_to_index[chan][note]]
        if direct:
            _old_connect(timer, buffer[0])
            return
        while True:
            try:
                _old_connect(timer, buffer[-1])
            except IndexError:
                if buffer[-1]._parent_count < 255:
                    raise  # It's the Timer that can't reach more parts: too many notes in the same tick
                # This OR already has 255 inputs: add another one. Every OR feeds the XOR
                # directly, so all of them have the same delay.
                buffer.append(LogicGate(buffer[-1].pos + Pos(0, 1, 0) * spread, "000000", 1, xaxis=-2, zaxis=-1))
                continue
            break

    b = Button((-1, 2, 1), "000000")
    tick_gen = [LogicGate((0, 2, 0), "FF0000", 0, xaxis=-2, zaxis=-1),
                LogicGate((0, 3, 0), "FF0000", 3, xaxis=-2, zaxis=-1)]
    _old_connect(b, tick_gen)
    tick_gen[1].connect(tick_gen[0])

    layout = _TimerLayout(2 * length_creation, spread)
    entries = []
    if plan is None:
        # One Timer per tick that has events; each one toggles the latches of its notes
        timers = [Timer(layout.next_pos(), "000000", (0, 0))]
        current_tick = 0
        for tick, chan, note in schedule.events:
            if tick != current_tick:
                timers += [Timer(layout.next_pos(), "000000", setting) for setting in _delay_settings(tick - current_tick)]
                current_tick = tick
            connect_to_latch(timers[-1], chan, note)
        _old_connect(tick_gen[0], timers[0])
        _old_connect(timers, timers[1:])
        events, start_delay = schedule.events, 4 - direct
    else:
        timers, entries = _build_pattern_chains(plan, tick_gen[0], connect_to_latch, layout)
        events, start_delay = plan.events, 4 - direct + plan.shift

    for chan in channels:
        for i in range(len(notes_per_channel[chan])):
            _old_connect(xors[chan][i][1:], xors[chan][i][0])
    bp.add(totebots.values(), xors.values(), timers, entries, b, tick_gen, layout.fill(2 * len(levels)))

    latches = {(chan, note): xors[chan][notes_to_index[chan][note]][0]
               for chan in channels for note in notes_per_channel[chan]}
    return MidiPlayer(schedule, b, latches, timers, events, start_delay, plan)


def _delay_settings(gap: int) -> list[tuple[int, int]]:
    """Timer settings (seconds, ticks) that delay a pulse by `gap` ticks in total.
    A Timer adds its setting + 1 tick."""
    settings = []
    setting = gap - 1
    while setting > MAX_TIMER_SETTING:
        settings.append((59, 40))
        setting -= MAX_TIMER_SETTING + 1
    seconds, ticks = divmod(setting, TICKS_PER_SECOND)
    if seconds > 59:  # Only when setting == 2400, which is (59 s, 40 ticks)
        seconds, ticks = 59, ticks + TICKS_PER_SECOND
    settings.append((seconds, ticks))
    return settings


class _TimerLayout:
    """Places Timers (and entry gates) in rows of `width` slots on the timer plane (pos y = 2).

    A Timer at pos (x, 2, z) fills cells (x, 1, z) and (x, 1, z + 1), so rows are 2 apart in z.
    With glitch welding (spread = False) everything goes to the origin, as before.

    The plane is right behind the latches, which hold the heads. So blocks fill the places that
    it has left: without them, the player would fall apart once the lift is taken away.
    """

    def __init__(self, width: int, spread: bool):
        self.width = max(width, 1)
        self.spread = spread
        self.slot = 0
        self.blocks = []

    def start_chain(self, size: int):
        """Start a new chain: on a new row if it would not fit in what is left of this one. Two in
        a row touch, and their colors tell them apart."""
        if self.slot % self.width + size > self.width:
            self.start_row()

    def start_row(self):
        if used := self.slot % self.width:
            self._wall(used, 2 * (self.slot // self.width), 2)
            self.slot += self.width - used

    def fill(self, height: int):
        """The blocks for the places without Timers, up to a height."""
        self.start_row()
        rows = self.slot // self.width
        self._wall(0, 2 * rows, height - 2 * rows)
        return self.blocks

    def _wall(self, x: int, z: int, height: int):
        """Blocks from x to the end of the plane, in pieces that aren't too long."""
        if self.spread and height > 0:
            self.blocks += [PlasticBlock((left, 1, z), "222222", (min(32, self.width - left), 1, height))
                            for left in range(x, self.width, 32)]

    def next_pos(self):
        x, row = self.slot % self.width, self.slot // self.width
        self.slot += 1
        return (x * self.spread, 2, 2 * row * self.spread)

    def next_gate_pos(self):
        # A LogicGate with xaxis=-2, zaxis=-1 fills the cell at pos + (-1, -1, 0)
        x, y, z = self.next_pos()
        return (x + self.spread, y, z)


def _build_pattern_chains(plan: CompressionPlan, start_gate: LogicGate, connect_to_latch, layout: _TimerLayout):
    """Turn a CompressionPlan into Timer chains. Returns (timers, entry gates)."""
    timers, entries = [], []

    def build_chain(taps: dict, input_time: int, color: str, head=None):
        """Timers so that a pulse entering at input_time fires each tap at its time.
        If `head` (a gate) is given, it is the first tap, 1 tick after input_time.
        Returns (first part, {tap time: part})."""
        first, last, fired_at, previous = None, None, {}, input_time
        times = sorted(taps)
        if head is not None:
            assert times[0] == input_time + 1
            first = last = fired_at[times[0]] = head
            previous = times.pop(0)
        for t in times:
            for setting in _delay_settings(t - previous):
                timer = Timer(layout.next_pos(), color, setting)
                if last is None:
                    first = timer
                else:
                    last.connect(timer)
                timers.append(timer)
                last = timer
            fired_at[t] = last
            previous = t
        return first, fired_at

    def chain_size(taps: dict, input_time: int) -> int:
        """Timers build_chain() creates without a head gate."""
        size, previous = 0, input_time
        for t in sorted(taps):
            size += len(_delay_settings(t - previous))
            previous = t
        return size

    chains = []
    # Main chains (one per stream, black), each on its own row, all started by the start pulse
    for taps in plan.mains:
        layout.start_row()
        first, fired_at = build_chain(taps, -1 - plan.shift, "000000")
        start_gate.connect(first)
        chains.append((taps, fired_at))

    # Patterns: [entry ORs (red)] then the chain. A Timer accepts a single input, so callers
    # go through an OR (or, beyond ENTRY_CAPACITY callers, several ORs merged by one more).
    # That last OR is the head: it fires the first tap itself, 1 tick after a caller, and then
    # feeds the Timers. With a single caller the head is a Timer set to 0.
    # Neighbouring patterns alternate two greys.
    layout.start_row()
    capacity = plan.entry_capacity
    entry_of = {}
    for index, (rule, pattern) in enumerate(plan.patterns.items()):
        taps = {t + pattern.warmup: tap for t, tap in pattern.taps.items()}
        n_gates = pattern.entry_gates(capacity)
        layout.start_chain(n_gates + chain_size(taps, -1) - (n_gates > 0))
        gates = [LogicGate(layout.next_gate_pos(), "FF0000", 1, xaxis=-2, zaxis=-1) for _ in range(n_gates)]
        color = ("333333", "666666")[index % 2]
        if pattern.entry_depth == 0:
            head, fired_at = build_chain(taps, -1, color)
            inputs = [head]  # a single caller drives the head Timer directly
        elif pattern.entry_depth == 1:
            head, fired_at = build_chain(taps, -1, color, head=gates[0])
            inputs = gates
        else:
            *inputs, merge = gates
            for gate in inputs:
                gate.connect(merge)
            head, fired_at = build_chain(taps, -1, color, head=merge)
        entries += gates
        entry_of[rule] = (inputs, [0])
        chains.append((taps, fired_at))

    # Wire every tap to its latches and to the patterns it starts
    for taps, fired_at in chains:
        for t, tap in taps.items():
            timer = fired_at[t]
            for chan, note in tap.notes:
                connect_to_latch(timer, chan, note)
            for rule in tap.calls:
                inputs, used = entry_of[rule]
                timer.connect(inputs[used[0] // capacity])
                used[0] += 1
    return timers, entries


def _midi_note_to_totebot_pitch(midi_note: int):
    while midi_note >= 72:
        midi_note -= 24
    while midi_note <= 48:
        midi_note += 24
    return map_range(midi_note, 48, 72, 0, 1)

# Source - https://stackoverflow.com/a/70659904
# Posted by CrazyChucky, modified by community. See post 'Timeline' for change history
# Retrieved 2026-02-18, License - CC BY-SA 4.0


def map_range(x, in_min, in_max, out_min, out_max):
    return (x - in_min) * (out_max - out_min) / (in_max - in_min) + out_min
