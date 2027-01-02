"""The Python half of the page that turns videos, GIFs and pictures into TVs of Digital Signs (see shared.py)."""
import json
import sys
import traceback

from numpy import array, uint8
from PIL import Image, UnidentifiedImageError

from shared import SITE, Problem, answer, packer, parts_of, tell
from sm_blueprint_lib.blueprint import Blueprint
from sm_blueprint_lib.prebuilds.sign_video import fit_steady, sign_video
from sm_blueprint_lib.sign_grid import _sampled, _timed
from sm_blueprint_lib.sign_pixels import PIXEL_FILLS, _aspect, _shown, animation_to_pixels
from sm_blueprint_lib.utils import MAX_PACKET, dump_string_from_blueprint

_BRIGHT = array([bright for bright, _ in PIXEL_FILLS])


@answer
def open_picture(path):
    """The size of a GIF or another picture, and how long it lasts: 0 if it doesn't move. The browser opens the videos.
    `unknown`, with the problem, is that Pillow doesn't know that kind of file."""
    try:
        picture = Image.open(path)
        turned = picture.getexif().get(0x0112, 1) > 4  # with the camera on its side
        width, height = picture.size[::-1] if turned else picture.size
        lengths = [seconds for _, seconds in _timed(picture)]  # it loads all of them
    except UnidentifiedImageError:
        return {"unknown": True, "problem": "Your browser can't open this file. Convert it to MP4 (H.264), GIF or PNG "
                                            "and try with the new one."}
    except (Image.DecompressionBombError, MemoryError):
        raise Problem("This picture is too large. Make it smaller in another program and try with the new file.")
    except Exception:  # Pillow has many
        traceback.print_exc(file=sys.stdout)
        raise Problem("This picture is damaged or incomplete. Open it in another program, save it again and try with "
                      "the new file.")
    return {"width": width, "height": height, "seconds": round(sum(lengths), 3) if len(lengths) > 1 else 0}


def _frames(path, width, height):
    """The frames of a video, as the browser left them. The equal ones are the same object, as sign_video wants."""
    made, frames = {}, []
    with open(path, "rb") as file:
        while data := file.read(4 * width * height):
            if data not in made:
                made[data] = Image.frombytes("RGBA", (width, height), data)
            frames.append(made[data])
    return frames


def _look(picture):
    """How a PixelPicture looks from where its pixels can't be told apart: [row, column, RGB]."""
    colors = array([_shown(color) for color in picture.colors])
    owner = 0 if picture.owner is None else picture.owner
    return (colors[owner] * _BRIGHT[picture.fills][..., None] * 255).round().astype(uint8)


@answer
def convert(source, options, output, look):
    """Make a TV and leave its blueprint (JSON) in `output`, and in `look` how its different pictures look, in RGB.

    source: a GIF or another picture, or the frames of a video: RGBA, one after another.
    options (JSON): `size`, the width and height of those frames; `limit`, what the blueprint can take at most in the
    packet of the game, in bytes; `signs`, how many Digital Signs it can have; and the ones of sign_video()."""
    options = json.loads(options)
    size, limit, most = options.pop("size", None), options.pop("limit"), options.pop("signs")
    cols, rows, ticks = (options.pop(name) for name in ("cols", "rows", "frame_ticks"))
    part = options.pop("start", 0), options.pop("duration", None)
    tv_options = {name: options.pop(name) for name in ("backdrop", "bezel", "loop", "switch", "feet", "doglitchweld")}
    # The file is read only once, although the TV may be made several times
    small, picks, ticks = _sampled(_frames(source, *size) if size else source, cols, rows, _aspect(options["solid"]), ticks,
                                   *part, None, options["invert"])
    pictures = [small[i] for i in picks]

    def build(steady):
        frames, _ = animation_to_pixels(pictures, cols, rows, frame_ticks=ticks, steady=steady, **options)
        blueprint = Blueprint()
        tv = sign_video(blueprint, frames, pos=None, frame_ticks=ticks, **tv_options)
        return dump_string_from_blueprint(blueprint), (blueprint, tv, frames)

    def report(steady, packet, signs):
        print(f"with steady {steady:.3f} it takes {packet} bytes and {signs} signs: the most are {limit} and {most}")
        tell("Making it fit in the game")

    text, (blueprint, tv, frames), packet, signs, steady = fit_steady(build, limit=limit, signs=most, report=report)
    with open(output, "w") as file:
        file.write(text)
    different = {id(frame): frame for frame in frames}
    with open(look, "wb") as file:
        for frame in different.values():
            file.write(_look(frame).tobytes())
    order = {frame: n for n, frame in enumerate(different)}
    left, right = tv.screen[1], tv.screen[2]  # of the bezel
    print(f"{len(frames)} frames of {ticks} ticks, {len(different)} different, of {cols}x{rows} pixels in "
          f"{len(frames[0].colors)} colors, with steady {steady:.3f}: {packet} bytes of the packet and {signs} signs")
    return {"parts": parts_of(blueprint), "packet": packet, "limit": MAX_PACKET, "signs": signs, "steady": steady,
            "blocks": [right.pos.x + right.bounds.x - left.pos.x, left.bounds.z],
            "order": [order[id(frame)] for frame in frames], "ticks": ticks}


pack = packer("Turn on the Switch to play it. The first time, wait a few seconds before.\n"
              f"Converted from a video with {SITE}/video", "video/")
