import math
from dataclasses import dataclass
from pprint import pp

from mido import MidiFile
from mido.midifiles.tracks import _to_abstime

from ..blueprint import Blueprint
from ..parts import LogicGate, Timer, TotebotHead_Bass, TotebotHead_Blip, TotebotHead_SynthVoice, TotebotHead_Percussion, Button
from ..utils import _old_connect
from ..constants import TICKS_PER_SECOND
from ..pos import Pos

# Largest setting a single Timer accepts: 59 seconds + 40 ticks = 2400 ticks.
MAX_TIMER_SETTING = 59 * TICKS_PER_SECOND + 40


@dataclass
class MidiSchedule:
    """What the circuit has to play, in game ticks, independent of how it is built.

    events: sorted (tick, channel, note) triples. Each one means "toggle the XOR latch of
    this note at this tick". The same (channel, note) never appears twice in the same tick.
    """
    notes_per_channel: dict[int, list[int]]
    program_per_channel: dict[int, int]
    events: list[tuple[int, int, int]]
    length_seconds: float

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
    # Ticks from the button press until an event scheduled at tick 0 toggles its latch:
    # button -> AND pulse (1) -> first Timer (1) -> OR buffer (1) -> XOR latch (1)
    start_delay: int = 4


def midi_converter(bp: Blueprint, midi_file: str, *,
                   noblip=False, doglitchweld=False, dosustain=False,
                   transpose=0, color="00FFFF",
                   tryImitateInstruments=True, speed=1.0, rebalance_volumes=True,
                   color_percussion="00FFFF", color_bass="00FFFF", color_synth="00FFFF", color_blip="00FFFF") -> MidiPlayer:
    """Convert a MIDI file into Totebot heads driven by a Timer chain.

    It runs in two stages: schedule_midi() turns the MIDI file into toggle events (game ticks),
    then build_midi_player() turns those events into parts.
    """
    schedule = schedule_midi(midi_file, dosustain=dosustain, speed=speed)
    return build_midi_player(bp, schedule,
                             noblip=noblip, doglitchweld=doglitchweld, transpose=transpose, color=color,
                             tryImitateInstruments=tryImitateInstruments, rebalance_volumes=rebalance_volumes,
                             color_percussion=color_percussion, color_bass=color_bass,
                             color_synth=color_synth, color_blip=color_blip)


# ---------------------------------------------------------------------------
# Stage 1: MIDI file -> toggle events
# ---------------------------------------------------------------------------

def schedule_midi(midi_file: str, *, dosustain=False, speed=1.0) -> MidiSchedule:
    """Read a MIDI file and compute, in game ticks, when each note latch must toggle.

    Handles duplicated note on/off messages, the sustain pedal (if dosustain), pitch bend
    and re-attacks. Nothing here depends on how the circuit is laid out.
    """
    mid = MidiFile(midi_file, clip=True)

    length = mid.length
    all_messages = [msg for msg in _to_abstime(
        mid) if not msg.is_meta and hasattr(msg, "channel") and not (hasattr(msg, "note") and msg.channel == 9 and msg.note > 87)]

    def to_tick(seconds: float) -> int:
        return math.floor(seconds * TICKS_PER_SECOND * 1 / speed)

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
    events: list[tuple[int, int, int]] = []
    last_toggle: dict[tuple[int, int], int] = {}

    def toggle(tick: int, chan: int, note: int):
        # Notes outside the channel's set (e.g. bent past 0..127) have no Totebot
        if note not in note_sets[chan]:
            return
        # A latch can toggle only once per tick. A second toggle of the same note in the
        # same tick (e.g. note off + note on = re-attack) moves to the next free tick.
        # Only that note is delayed; the rest of the song keeps its timing.
        tick = max(tick, last_toggle.get((chan, note), -1) + 1)
        last_toggle[(chan, note)] = tick
        events.append((tick, chan, note))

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
    return MidiSchedule(notes_per_channel, program_per_channel, events, length)


# ---------------------------------------------------------------------------
# Stage 2: toggle events -> parts
# ---------------------------------------------------------------------------

def build_midi_player(bp: Blueprint, schedule: MidiSchedule, *,
                      noblip=False, doglitchweld=False, transpose=0, color="00FFFF",
                      tryImitateInstruments=True, rebalance_volumes=True,
                      color_percussion="00FFFF", color_bass="00FFFF", color_synth="00FFFF", color_blip="00FFFF") -> MidiPlayer:
    """Build the Totebot heads, their XOR latches and a Timer chain that plays schedule.events."""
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
    # TODO: add the rest of the cases
    percussion_table = {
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
    def _vol(orig_vol: int, is_blip_zero: bool = False) -> int:
        if not rebalance_volumes:
            return orig_vol
        if is_blip_zero:
            return orig_vol
        return math.ceil(orig_vol / 2)

    for chan in channels:
        if chan == 9:
            try:
                totebots[chan] = [TotebotHead_Percussion(((note-min_note) * 2 * (not doglitchweld), 0, chan * 2 * (not doglitchweld)), color_percussion, (percussion_table[note][1], map_range(percussion_table[note][0]+48, 48, 72, 0, 1), percussion_table[note][2]), xaxis=1, zaxis=-2) for note in notes_per_channel[chan]]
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

    for chan in channels:
        for i in range(len(notes_per_channel[chan])):
            _old_connect(xors[chan][i][0], totebots[chan][i])
            _old_connect(xors[chan][i][0], xors[chan][i][0])

    spread = not doglitchweld
    timers = [Timer((0, 2, 0), "000000", (0, 0))]

    def next_timer_pos():
        index = len(timers)
        return (index % (2 * length_creation) * spread, 2, 2 * (index // (2 * length_creation)) * spread)

    def wait(gap: int):
        # Delay the pulse by `gap` ticks. A Timer adds its setting + 1 tick.
        setting = gap - 1
        while setting > MAX_TIMER_SETTING:
            timers.append(Timer(next_timer_pos(), "000000", (59, 40)))
            setting -= MAX_TIMER_SETTING + 1
        seconds, ticks = divmod(setting, TICKS_PER_SECOND)
        if seconds > 59:  # Only when setting == 2400, which is (59 s, 40 ticks)
            seconds, ticks = 59, ticks + TICKS_PER_SECOND
        timers.append(Timer(next_timer_pos(), "000000", (seconds, ticks)))

    def connect_to_latch(timer: Timer, chan: int, note: int):
        buffer = xors[chan][notes_to_index[chan][note]]
        while True:
            try:
                _old_connect(timer, buffer[-1])
            except IndexError:
                # This OR already has 255 inputs: add another one. Every OR feeds the XOR
                # directly, so all of them have the same delay.
                buffer.append(LogicGate(buffer[-1].pos + Pos(0, 1, 0) * spread, "000000", 1, xaxis=-2, zaxis=-1))
                continue
            break

    # One Timer per tick that has events; each one toggles the latches of its notes
    current_tick = 0
    for tick, chan, note in schedule.events:
        if tick != current_tick:
            wait(tick - current_tick)
            current_tick = tick
        connect_to_latch(timers[-1], chan, note)

    b = Button((-1, 2, 1), "000000")
    tick_gen = [LogicGate((0, 2, 0), "FF0000", 0, xaxis=-2, zaxis=-1),
                LogicGate((0, 3, 0), "FF0000", 3, xaxis=-2, zaxis=-1)]
    _old_connect(b, tick_gen)
    tick_gen[1].connect(tick_gen[0])
    _old_connect(tick_gen[0], timers[0])
    _old_connect(timers, timers[1:])
    for chan in channels:
        for i in range(len(notes_per_channel[chan])):
            _old_connect(xors[chan][i][1:], xors[chan][i][0])
    bp.add(totebots.values(), xors.values(), timers, b, tick_gen)

    latches = {(chan, note): xors[chan][notes_to_index[chan][note]][0]
               for chan in channels for note in notes_per_channel[chan]}
    return MidiPlayer(schedule, b, latches, timers)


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
