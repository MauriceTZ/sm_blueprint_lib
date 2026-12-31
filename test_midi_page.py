"""Checks the page that converts MIDI files (web/) without a browser: the files that build.py puts together, and the
Python half of the page with the songs of demo_MIDIs and with files that can't be converted.

Run from the repository root:  python test_midi_page.py

It needs mido and numpy, like the page. If the whole library can be imported too, it also checks that the page makes the
same blueprints as the library.
"""
import contextlib
import io
import json
import pathlib
import struct
import subprocess
import sys
import tempfile
import zipfile
from inspect import signature

from mido import Message, MetaMessage, MidiFile, MidiTrack

ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "web"))
import build

try:
    from src import sm_blueprint_lib as library
except ImportError as error:
    library = None
    print(f"The whole library can't be imported here ({error}), so its blueprints aren't compared")

SONGS = sorted((ROOT / "demo_MIDIs").glob("*.[mM][iI][dD]"))
# The options that the page has when it opens
OPTIONS = dict(dosustain=True, tryImitateInstruments=True, transpose=0, speed=1, compress=True, compress_max_error=2,
               doglitchweld=True, color="000000", color_bass="1A538C", color_synth="CB0A00", color_blip="49642D",
               color_percussion="A9831C")
results = []


def check(passed, name):
    results.append(bool(passed))
    print(f"  {'OK  ' if passed else 'FAIL'} {name}")


def midi(messages, meta=(), ticks_per_beat=480, type=1):
    """The bytes of a MIDI file. messages: (MIDI tick, message)."""
    file, track = MidiFile(type=type, ticks_per_beat=ticks_per_beat), MidiTrack()
    file.tracks.append(track)
    track.extend(meta)
    now = 0
    for tick, message in sorted(messages, key=lambda m: m[0]):
        track.append(message.copy(time=tick - now))
        now = tick
    data = io.BytesIO()
    file.save(file=data)
    return data.getvalue()


def notes(channel, *numbers, start=0, length=240):
    return [(start + on * length, Message("note_off" if on else "note_on", channel=channel, note=note))
            for note in numbers for on in (0, 1)]


def renumbered(blueprint):
    """The parts of a blueprint with their ids counted from 0: the library doesn't start again with each blueprint."""
    parts = json.loads(blueprint)["bodies"][0]["childs"]
    order = {part["controller"]["id"]: index for index, part in enumerate(parts)}
    for part in parts:
        part["controller"]["id"] = order[part["controller"]["id"]]
        part["controller"]["controllers"] = [{"id": order[c["id"]]} for c in part["controller"]["controllers"] or []]
    return parts


def check_site(site):
    print("The site:")
    build.build(site)
    files = {str(path.relative_to(site)).replace("\\", "/") for path in site.rglob("*") if path.is_file()}
    page = (site / "index.html").read_text(encoding="utf-8")
    style = (site / "style.css").read_text(encoding="utf-8")
    check("{version}" not in page and f"page.js?v={build.version()}" in page, "the page has the version")
    check({"index.html", "page.js", "worker.js", "style.css", "python.zip", "clair-de-lune.mid"} <= files, "it has every file")
    check(all(name in files for name in style.split("url(")[1:] for name in [name.split(")")[0]]), "it has the fonts that the style uses")
    fields = {part.split('"')[0] for part in page.split('name="')[1:]}
    parameters = signature(converter_of(site).midi_converter).parameters
    check(set(OPTIONS) <= fields and set(OPTIONS) <= set(parameters), "each option is a field of the page and a parameter of midi_converter()")
    # In a new interpreter without them: importing it here could use what the library already imported
    absent = ("pygame", "moderngl", "imgui", "OpenGL", "pywavefront", "PIL", "fontTools", "av")
    code = f"import sys; sys.modules.update(dict.fromkeys({absent})); sys.path.insert(0, {str(site / 'python')!r}); import converter"
    check(subprocess.run([sys.executable, "-c", code]).returncode == 0, "it needs nothing but mido and numpy")


def converter_of(site):
    """The module that the page runs, from the .zip that it downloads."""
    if "converter" not in sys.modules:
        zipfile.ZipFile(site / "python.zip").extractall(site / "python")
        sys.path.insert(0, str(site / "python"))
    import converter
    assert converter.__file__.startswith(str(site))
    return converter


def check_songs(converter, folder):
    print("The songs of demo_MIDIs:")
    output = folder / "blueprint.json"
    for path in SONGS:
        song = json.loads(converter.open_song(path))
        channels = [channel["channel"] for channel in song["channels"]]
        for changes in ({}, dict(channels=channels[:1], speed=2, transpose=3, doglitchweld=False, compress=False)):
            options = {**OPTIONS, "channels": channels, **changes}
            answer = json.loads(converter.convert(path, json.dumps(options), output))
            text = output.read_text()
            same = True
            if library:
                blueprint = library.Blueprint()
                with contextlib.redirect_stdout(io.StringIO()):
                    library.midi_converter(blueprint, str(path), **options)
                same = renumbered(library.dump_string_from_blueprint(blueprint)) == renumbered(text)
            size = len(json.loads(text)["bodies"][0]["childs"])
            check(same and sum(answer["parts"].values()) == size and answer["packet"] <= answer["limit"],
                  f"{path.name[:40]}: {size} parts, {answer['packet']} bytes" + (f" with {changes}" if changes else ""))


def check_zip(converter, folder):
    print("The .zip:")
    blueprint, icon, packed = folder / "blueprint.json", folder / "icon.png", folder / "song.zip"
    blueprint.write_text("the parts")
    icon.write_bytes(b"a picture")

    def folder_of(name):
        json.loads(converter.pack(blueprint, name, icon, packed))
        with zipfile.ZipFile(packed) as file:
            folder = file.namelist()[0].split("/")[0]
            description = json.loads(file.read(f"{folder}/description.json"))
            check(sorted(file.namelist()) == [f"{folder}/{name}" for name in ("blueprint.json", "description.json", "icon.png")]
                  and file.read(f"{folder}/blueprint.json") == b"the parts" and file.read(f"{folder}/icon.png") == b"a picture"
                  and description["localId"] == folder and description["name"] == name, f"it has the folder of {name}")
        return folder

    check(folder_of("Canción \"1\"") == folder_of("Canción \"1\"") != folder_of("Canción 2"), "the same name gets the same folder")


def check_files(converter, folder):
    print("Other files:")
    path, output = folder / "song.mid", folder / "blueprint.json"
    good = midi(notes(0, 60, 64) + notes(9, 38, 75, start=480))

    def answer_to(data, **options):
        path.write_bytes(data)
        answer = json.loads(converter.open_song(path))
        if options and "problem" not in answer:
            answer = {**answer, **json.loads(converter.convert(path, json.dumps({**OPTIONS, **options}), output))}
        return answer

    every_key = [message for channel in range(3) for message in notes(channel, *range(128))]
    for name, data, options, expected in (
        ("a recording", b"ID3\3" + bytes(500), {}, "isn't a MIDI file"),
        ("an empty file", b"", {}, "isn't a MIDI file"),
        ("a file cut in half", good[:len(good) // 2], {}, "damaged"),
        ("a file without notes", midi([], [MetaMessage("set_tempo", tempo=400000)]), {}, "no notes"),
        ("type 2", good[:9] + b"\2" + good[10:], {}, "type 2"),
        ("SMPTE time", good[:12] + struct.pack(">bB", -25, 40) + good[14:], {}, "SMPTE"),
        ("384 notes at once", midi(every_key), dict(compress=False), "same instant"),
        ("384 notes at once, 200 times", midi([(600 * i + tick, message) for i in range(200) for tick, message in every_key]),
         dict(compress=False), "same instant"),
    ):
        answer = answer_to(data, **options)
        check(expected in answer.get("problem", "") and not answer.get("bug"), f"{name}: {answer.get('problem')}")

    answer = answer_to(b"RIFF\0\0\0\0RMIDdata\0\0\0\0" + good, channels=[0])
    check(answer.get("parts", {}).get("Timer") and "problem" not in answer, "an .rmi file is converted")
    # A key signature with 25 flats
    odd = midi(notes(0, 60), [MetaMessage("key_signature", key="C")]).replace(b"\xff\x59\x02\0\0", b"\xff\x59\x02\xe7\0")
    check(b"\xff\x59\x02\xe7" in odd and answer_to(odd, channels=[0]).get("parts"), "a key that doesn't exist is ignored")
    answer = answer_to(good, channels=[9])
    check(answer["skipped"] == [75] and answer["parts"]["TotebotHead_Percussion"] == 1, "drums without an equivalent are left out")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        folder = pathlib.Path(folder)
        check_site(folder / "site")
        converter = converter_of(folder / "site")
        check_songs(converter, folder)
        check_zip(converter, folder)
        check_files(converter, folder)
    print("\nALL OK" if all(results) else "\nSOME CHECKS FAILED")
    sys.exit(not all(results))
