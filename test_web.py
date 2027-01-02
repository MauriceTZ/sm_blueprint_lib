"""Checks the site of the converters (web/) without a browser: the files that build.py puts together, and the Python half
of its pages, with the songs of demo_MIDIs, pictures and videos made here, and files that can't be converted.

Run from the repository root:  python test_web.py

It checks that the pages make the same blueprints as the library. It needs Pillow, besides what the library does.
"""
import contextlib
import io
import json
import pathlib
import re
import struct
import subprocess
import sys
import tempfile
import zipfile
from inspect import signature

from mido import Message, MetaMessage, MidiFile, MidiTrack
from numpy import asarray, mgrid, stack, uint8
from PIL import Image

from src import sm_blueprint_lib as library

ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "web"))
import build

SONGS = sorted((ROOT / "demo_MIDIs").glob("*.[mM][iI][dD]"))
# The options that the pages have when they open, as they give them to Python
VIDEO_OPTIONS = dict(cols=48, rows=32, colors=32, solid=True, gamma=2.2, black=0.1, dither=True, invert=False, start=0,
                     duration=None, frame_ticks=2, loop=True, limit=512 * 1024, signs=2000, doglitchweld=True, switch=True,
                     feet=True, backdrop="000000", bezel="1B262D")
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
    controllers = [part["controller"] for part in parts if "controller" in part]  # blocks have none
    order = {controller["id"]: index for index, controller in enumerate(controllers)}
    for controller in controllers:
        controller["id"] = order[controller["id"]]
        controller["controllers"] = [{"id": order[other["id"]]} for other in controller["controllers"] or []]
    return parts


def check_site(site):
    print("The site:")
    build.build(site)
    files = {path.relative_to(site).as_posix() for path in site.rglob("*") if path.is_file()}
    pages = {name: (site / name / "index.html").read_text(encoding="utf-8") for name in ("", "midi", "video")}
    code = {name: (site / name).read_text(encoding="utf-8") for name in files if name.endswith((".html", ".js", ".css"))}
    left = {name: found for name, text in code.items() if (found := re.findall(r"(?<!\$)\{(?:install|footer|version|thing|play)\}", text))}
    check(not left, f"every {{word}} is replaced {left or ''}")
    # Every address of a page, of its code and of the style is a file of the site
    missing = []
    for name, text in code.items():
        for link in re.findall(r'(?:href|src)="([^"]+)"|from "([^"]+)"|url\(([^)]+)\)|sampleFile\("([^"]+)"', text):
            link = next(filter(None, link)).split("?")[0].split("#")[0]
            if link and not re.match("https?:|data:", link):
                target = (site / name).parent / link
                target = target / "index.html" if target.is_dir() else target
                if not target.is_file():
                    missing.append(f"{link} in {name}")
    check(not missing, f"every link goes to a file of the site {missing or ''}")
    check(all(f"?v={build.version()}" in page for page in pages.values()), "the addresses have the version")
    fields = {name: set(re.findall(r'<(?:input|select)[^>]* name="(\w+)"', page)) for name, page in pages.items()}
    parameters = set(signature(library.midi_converter).parameters)
    check(fields["midi"] == set(OPTIONS) <= parameters, "each field of the MIDI page is a parameter of midi_converter()")
    parameters = set(signature(library.sign_video).parameters)
    own = {"palette", "brightness", "limit", "signs"}  # the ones that the page turns into others
    check(fields["video"] - own <= parameters and own <= fields["video"], "each field of the video page is a parameter of sign_video()")
    most = [int(re.search(rf'name="{name}" value="(\d+)"', pages["video"])[1]) for name in ("limit", "signs")]
    check(most == [library.MAX_PACKET // 1024, library.SMOOTH_SIGNS], f"and its limits are the ones of the library: {most}")
    for name in ("PIXEL_BLOCKS", "SOLID_BLOCKS"):
        sizes = [float(size) for size in re.search(name + r" = \[(.+?), (.+?)\]", code["video/page.js"]).groups()]
        check(all(abs(size - real) < 0.0001 for size, real in zip(sizes, getattr(library, name))), f"the video page knows the size of a pixel, {name}: {sizes}")
    # In new interpreters without anything else: importing them here could use what the library already imported
    zipfile.ZipFile(site / "python.zip").extractall(site / "python")
    for name, needed in (("midi", "mido"), ("video", "PIL")):
        absent = {"pygame", "moderngl", "imgui", "OpenGL", "fontTools", "av", "mido", "PIL"} - {needed}
        code = f"import sys; sys.modules.update(dict.fromkeys({absent})); sys.path.insert(0, {str(site / 'python')!r}); import {name}"
        check(subprocess.run([sys.executable, "-c", code]).returncode == 0, f"{name}.py needs nothing but numpy and {needed}")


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
            blueprint = library.Blueprint()
            with contextlib.redirect_stdout(io.StringIO()):
                library.midi_converter(blueprint, str(path), **options)
            same = renumbered(library.dump_string_from_blueprint(blueprint)) == renumbered(text)
            size = len(json.loads(text)["bodies"][0]["childs"])
            check(same and sum(answer["parts"].values()) == size and answer["packet"] <= answer["limit"],
                  f"{path.name[:40]}: {size} parts, {answer['packet']} bytes" + (f" with {changes}" if changes else ""))


def check_zip(midi, video, folder):
    print("The .zip:")
    blueprint, icon, packed = folder / "blueprint.json", folder / "icon.png", folder / "song.zip"
    blueprint.write_text("the parts")
    icon.write_bytes(b"a picture")

    def folder_of(converter, name):
        json.loads(converter.pack(blueprint, name, icon, packed))
        with zipfile.ZipFile(packed) as file:
            folder = file.namelist()[0].split("/")[0]
            description = json.loads(file.read(f"{folder}/description.json"))
            check(sorted(file.namelist()) == [f"{folder}/{name}" for name in ("blueprint.json", "description.json", "icon.png")]
                  and file.read(f"{folder}/blueprint.json") == b"the parts" and file.read(f"{folder}/icon.png") == b"a picture"
                  and description["localId"] == folder and description["name"] == name, f"it has the folder of {name}")
        return folder

    song = folder_of(midi, "Canción \"1\"")
    check(song == folder_of(midi, "Canción \"1\"") != folder_of(midi, "Canción 2"), "the same name gets the same folder")
    check(folder_of(video, "Canción \"1\"") != song, "but not the same for a song and a video")


def check_files(converter, folder):
    print("Other MIDI files:")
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


def moving(count, width, height):
    """Pictures of a square that crosses a background of colors."""
    y, x = mgrid[:height, :width]
    back = stack([x * 255 // width, y * 255 // height, 255 - x * 255 // width], 2).astype(uint8)
    pictures = []
    for k in range(count):
        picture, left = back.copy(), k * (width - height // 3) // max(1, count - 1)
        picture[height // 3:2 * height // 3, left:left + height // 3] = 250, 240, 40
        pictures.append(Image.fromarray(picture))
    return pictures


def check_videos(converter, folder):
    print("Videos and pictures:")
    source, output, look = folder / "source", folder / "blueprint.json", folder / "look"

    def answer_to(**options):
        return json.loads(converter.convert(source, json.dumps({**VIDEO_OPTIONS, **options}), output, look))

    def same_as_library(pictures, steady=0.03, **options):
        """Whether the last blueprint is the one that the library makes."""
        options = {**VIDEO_OPTIONS, "pos": None, "steady": steady, **options}
        del options["limit"], options["signs"]
        blueprint = library.Blueprint()
        library.sign_video(blueprint, pictures, **options)
        return renumbered(library.dump_string_from_blueprint(blueprint)) == renumbered(output.read_text())

    # The frames of a video, as the browser leaves them: twice as large, and the same one as long as it doesn't change
    pictures = moving(12, 96, 64)
    shown = [picture for picture in pictures for _ in range(2)]
    source.write_bytes(b"".join(picture.convert("RGBA").tobytes() for picture in shown))
    for changes in ({}, dict(solid=False), dict(colors=None, dither=False, loop=False, doglitchweld=False),
                    dict(colors=["FFFFFF"], solid=False, gamma=1.4, black=0.3, invert=True, switch=False, frame_ticks=5,
                         feet=False, backdrop="101010", bezel="FF0000")):
        answer = answer_to(size=[96, 64], **changes)
        parts = json.loads(output.read_text())["bodies"][0]["childs"]
        check(same_as_library(shown, **changes) and sum(answer["parts"].values()) == len(parts) and answer["packet"] <= answer["limit"]
              and answer["signs"] == answer["parts"]["SmallDigitalSign"] <= 2000
              and answer["order"] == [k for k in range(12) for _ in range(2)] and answer["ticks"] == changes.get("frame_ticks", 2),
              f"a video: {len(parts)} parts, {answer['packet']} bytes" + (f" with {changes}" if changes else ""))
    picture = asarray(Image.frombytes("RGB", (48, 32), look.read_bytes()[:48 * 32 * 3]), dtype=float)
    check(len(look.read_bytes()) == 12 * 48 * 32 * 3 and picture.std(2).max() < 1, "and how it looks, in gray")
    answer_to(size=[96, 64])
    off = abs(asarray(Image.frombytes("RGB", (48, 32), look.read_bytes()[:48 * 32 * 3]).resize((6, 4), Image.Resampling.BOX), dtype=float)
              - asarray(pictures[0].resize((6, 4), Image.Resampling.BOX), dtype=float)).mean()
    check(off < 25, f"and in color, {off:.0f} away from the original of 255")
    answer = answer_to(size=[96, 64], limit=16 * 1024)
    check(answer["packet"] <= 16 * 1024 and answer["steady"] > 0.03 and "most" in answer["log"], f"it can take less: {answer['packet']} bytes, with steady {answer['steady']}")
    answer = answer_to(size=[96, 64], limit=2000)
    check(answer["packet"] > 2000 and answer["steady"] == 0.25 and "problem" not in answer, "or as little as possible")
    answer = answer_to(size=[96, 64], signs=250)
    check(answer["signs"] <= 250 and answer["steady"] > 0.03 and "250" in answer["log"], f"and fewer signs: {answer['signs']}, with steady {answer['steady']}")
    answer = answer_to(size=[96, 64], signs=10)
    check(answer["signs"] > 10 and answer["steady"] == 0.25 and "problem" not in answer, f"or as few as possible: {answer['signs']}")

    pictures[0].save(source, format="GIF", save_all=True, append_images=pictures[1:], duration=150)
    size = json.loads(converter.open_picture(source))
    check((size["width"], size["height"], size["seconds"]) == (96, 64, 1.8), f"a GIF of {size['seconds']} s")
    answer = answer_to(start=0.3, duration=0.6)
    check(same_as_library(Image.open(source), start=0.3, duration=0.6) and answer["order"] == [k // 3 for k in range(12)], "a part of it")
    pictures[3].save(source, format="PNG")
    size, answer = json.loads(converter.open_picture(source)), answer_to()
    check(size["seconds"] == 0 and answer["order"] == [0] and same_as_library([pictures[3]]), "a picture that doesn't move")

    pictures[0].save(source, format="GIF", save_all=True, append_images=pictures[1:], duration=150)
    whole = source.read_bytes()
    exif = Image.Exif()
    exif[0x0112] = 6
    pictures[3].save(source, format="JPEG", exif=exif)
    photo, size = source.read_bytes(), json.loads(converter.open_picture(source))
    check((size["width"], size["height"], size["seconds"]) == (64, 96, 0), "a photo with the camera on its side")
    for name, data, expected in (("a text", b"hello" * 99, "can't open"), ("an empty file", b"", "can't open"),
                                 ("a GIF cut in half", whole[:len(whole) // 2], "damaged"),
                                 ("a photo cut in half", photo[:len(photo) // 2], "damaged")):
        source.write_bytes(data)
        answer = json.loads(converter.open_picture(source))
        check(expected in answer.get("problem", "") and not answer.get("bug") and answer.get("unknown", False) == ("open" in expected),
              f"{name}: {answer.get('problem')}")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        folder = pathlib.Path(folder)
        check_site(folder / "site")
        sys.path.insert(0, str(folder / "site" / "python"))
        import midi as midi_page  # what the pages run, from the .zip that they download
        import video as video_page
        assert video_page.__file__.startswith(str(folder))
        check_songs(midi_page, folder)
        check_files(midi_page, folder)
        check_videos(video_page, folder)
        check_zip(midi_page, video_page, folder)
    print("\nALL OK" if all(results) else "\nSOME CHECKS FAILED")
    sys.exit(not all(results))
