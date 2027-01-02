"""The Python half of the page that turns MIDI files into songs of Totebot heads (see shared.py)."""
import json
import sys
import traceback
from collections import defaultdict

from mido.midifiles import meta

from shared import SITE, Problem, answer, packer, parts_of
from sm_blueprint_lib.blueprint import Blueprint
from sm_blueprint_lib.prebuilds.midi_converter import midi_converter, schedule_midi
from sm_blueprint_lib.utils import MAX_PACKET, dump_string_from_blueprint, packet_size


class MetaSpec_key_signature(meta.MetaSpec_key_signature):
    """Some files have a key signature that doesn't exist, and mido refuses to read them. Nothing here uses the key."""

    def decode(self, message, data):
        pass


meta.add_meta_spec(MetaSpec_key_signature)


@answer
def open_song(path):
    """What a MIDI file has: its length and, for each channel, its instrument and its notes.

    It also cuts whatever comes before the MIDI data, so .rmi files and old Macintosh ones can be read."""
    with open(path, "rb") as file:
        data = file.read()
    start = data.find(b"MThd")
    if start < 0:
        raise Problem("This isn't a MIDI file. Recordings such as MP3 or WAV can't be converted: "
                      "a MIDI file has the notes, not the sound.")
    if start > 0:
        with open(path, "wb") as file:
            file.write(data[start:])
    if data[start + 9:start + 10] == b"\2":
        raise Problem("This MIDI file is of type 2, which holds separate patterns instead of a song. "
                      "Export it as type 0 or 1.")
    if data[start + 12:start + 13] >= b"\x80":
        raise Problem("This MIDI file measures time in video frames (SMPTE) instead of beats, which isn't supported. "
                      "Export it with a time division in beats.")

    try:
        schedule = schedule_midi(path, dosustain=True, skip_unmapped_percussion=True)
    except Exception:
        traceback.print_exc(file=sys.stdout)
        raise Problem("This MIDI file is damaged or incomplete. "
                      "Open it in a music program, export it as MIDI again and try with the new file.")
    if not schedule.events:
        raise Problem("This MIDI file has no notes that a Totebot head can play.")

    # Each latch toggles when its note starts and when it ends
    toggles = defaultdict(list)
    for tick, channel, note in schedule.events:
        toggles[channel, note].append(tick)
    end = max(tick for tick, _, _ in schedule.events)
    notes = defaultdict(list)
    for (channel, note), ticks in toggles.items():
        for on, off in zip(ticks[::2], ticks[1::2] + [end] * (len(ticks) % 2)):
            notes[channel].append((on, off, note))
    return {"seconds": schedule.length_seconds, "ticks": end, "skipped": schedule.skipped_percussion,
            "channels": [{"channel": channel, "program": schedule.program_per_channel[channel],
                          "notes": sorted(notes[channel])} for channel in schedule.channels]}


@answer
def convert(path, options, output):
    """Convert the MIDI file and leave the blueprint (JSON) in `output`. options: the ones of midi_converter(), as JSON."""
    options = json.loads(options)
    blueprint = Blueprint()
    try:
        player = midi_converter(blueprint, path, skip_unmapped_percussion=True, **options)
    except IndexError as error:
        if "connections" not in str(error):
            raise
        raise Problem("Too many notes start or end at the same instant: a Timer reaches 255 parts at most. "
                      "Leave out some instruments and convert it again.")
    text = dump_string_from_blueprint(blueprint)
    with open(output, "w") as file:
        file.write(text)
    return {"parts": parts_of(blueprint), "packet": packet_size(text), "limit": MAX_PACKET,
            "seconds": player.schedule.length_seconds / options.get("speed", 1)}


pack = packer(f"Press the button to play the song.\nConverted from a MIDI file with {SITE}/midi")
