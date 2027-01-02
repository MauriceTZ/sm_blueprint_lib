"""TVs made of Digital Signs that show pictures and videos in small pixels: solid ones in color, or with different fills
for grays (sm.sign_video, see src/sm_blueprint_lib/sign_pixels.py).

Run it from the repository root:
    python demo_sign_video.py              -> blueprints "Sign video test card" and "Sign video test"
    python demo_sign_video.py clip.mp4     -> blueprint "Sign video": your GIF or video
    python demo_sign_video.py --help       its options: size, colors, part of the video...
The blueprints are saved into Scrap Mechanic's blueprint folder (found through Steam); if they exist they are
overwritten. If the folder can't be found, they are written to json files instead. Pictures need Pillow, and videos
PyAV too: pip install pillow av

How large a video can be depends on two limits:
- The game sends a blueprint in one packet to place it, and doesn't place it if that takes more than 512 KB. The lift
  stays empty, and only the console of the game started with -dev says why: "Sending packet is too large".
- All the signs slow the game down, even the ones that are off. On a PC where the game draws 165 frames per second
  without them, 1997 signs leave 98 and 4957 leave 28. So a video gets up to 2000, or what --signs says.
This looks for the least --steady with which yours stays under both: more of it leaves only the signs that make the
picture better the most, so there are fewer colors and what barely moves stays still. It prints how many signs it has
and how much of the packet it takes, the same number as the console.

Each TV has a Switch under its left side: on plays in a loop, off stops at the end of the loop (wait for it to stop
before turning it on again). The first time the game loads a blueprint, its gates don't start working all at once:
wait a few seconds before turning it on.

"Sign video test card", one picture. From the top:
    1. The 13 fills, from the lightest to the fullest one, 8 pixels wide each.
    2. Under each one, solid pixels painted with the gray that should look the same. With the TV as large as most of
       the screen, both rows should look alike; from further away, the lighter fills look a bit darker.
    3. A gradient with white text only (6 signs). Its dark part is made of loose dots.
    4. The same one with a second color of text, dark gray (6 signs more).
    5. A ball drawn like 3, thin lines, and the ball drawn like 4. The lines should be whole: a row or a column of
       pixels out of place would show there.

"Sign video test": a ball that goes from side to side in front of a background with lines, 40 frames of 3 ticks. The
background doesn't change, so its signs are the same for all of the frames, but where the ball goes by.

What to look at in both: the picture should be in the middle of the black screen, right on its surface, and the bodies
of the signs, which are inside the left side of the bezel, shouldn't show. In the video, the background should stay
still, without holes or flickers around the ball. In your own ones, also if the game slows down.

Seen in game, in the test card:
- The game has all the marks of the fills, and none of them takes width: every pixel is in its place, within a tenth of
  a px of the font (a pixel is 12x11.2 px).
- The fills cover what they should, within 5% of the pixel. They look a bit darker than that, as the game smooths edges
  in the values of the screen and not in light: PIXEL_FILLS has the brightness measured there.
- No body of a sign shows, and the picture is right on the surface of the screen.
"""
import argparse
import math
import re
import sys

from numpy import arange, array, clip, hypot, linspace, mgrid, sqrt, tile, zeros

from src.sm_blueprint_lib import *
from src.sm_blueprint_lib.sign_pixels import _EYE, _STEADY, _paint
from builtins import id  # the library has a module with that name


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------

DESCRIPTION = """\
Builds a TV that plays a GIF or a video with Digital Signs, in small pixels with different fills: the
blueprint "Sign video". Without a file, the test blueprints "Sign video test card" and "Sign video
test". They are saved into Scrap Mechanic's blueprint folder, over the last ones."""
EXAMPLES = """\
examples:
  python demo_sign_video.py
  python demo_sign_video.py clip.mp4 --cols 96 --seconds 5
  python demo_sign_video.py clip.mp4 --cols 128 --ticks 4 --steady 0.06
  python demo_sign_video.py cat.gif --colors 4
  python demo_sign_video.py drawing.gif --no-dither"""


def command_line():
    parser = argparse.ArgumentParser(description=DESCRIPTION, epilog=EXAMPLES,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("file", nargs="?", help="a GIF, WebP or APNG, or a video (MP4, WebM...)")
    parser.add_argument("--cols", type=int, default=64, metavar="N",
                        help="width of the picture in pixels; 64 are 7 blocks, or 6 if they are solid (default: "
                             "%(default)s)")
    parser.add_argument("--rows", type=int, metavar="N",
                        help="its height (default: the one that keeps its proportions)")
    parser.add_argument("--gray", type=int, choices=[1, 2], default=2,
                        help="colors of the text for gray pictures: 2, white and a dark gray for the shadows, or 1, "
                             "only white, with fewer signs and worse shadows (default: %(default)s)")
    parser.add_argument("--colors", type=text_colors, metavar="N",
                        help="a color picture with up to N colors, 64 at most, picked from it, or with these ones: "
                             "FF0000,00FF00,0000FF. If the pixels are solid, each group of frames that share signs "
                             "has its own N")
    parser.add_argument("--solid", action=argparse.BooleanOptionalAction,
                        help="draw all the pixels full, the dark ones in a dark color, instead of thinner ones of a "
                             "brighter color. It looks better and takes more signs. For a gray picture, with 8 grays, "
                             "or only black and white with --gray 1 (default: only if the colors are picked from the "
                             "picture)")
    parser.add_argument("--start", type=float, default=0, metavar="SECONDS", help="where to start in the video")
    parser.add_argument("--seconds", type=float, metavar="SECONDS", help="how much of it to use (default: all)")
    parser.add_argument("--ticks", type=int, metavar="N",
                        help="ticks per frame, 40 per second (default: the ones of the video, at least 1)")
    parser.add_argument("--gamma", type=float, default=2.2, metavar="G",
                        help="less makes the picture lighter, to see better what is dark, and more makes it darker "
                             "(default: %(default)s, as bright as it is)")
    parser.add_argument("--black", type=float, default=0.1, metavar="V",
                        help="how dark counts as black, which is left blank, from 0 to 1 (default: %(default)s)")
    parser.add_argument("--steady", type=float, metavar="V",
                        help="how much better a sign has to make the picture to be there, from 0 to 1: more makes the "
                             "blueprint smaller, with fewer signs, but there are fewer colors and what barely moves "
                             f"stays still (default: the least that fits, from {_STEADY} on)")
    parser.add_argument("--signs", type=int, default=SMOOTH_SIGNS, metavar="N",
                        help="the most signs that it can have. All of them slow the game down, even the ones that are "
                             "off: where it draws 165 frames per second, 1997 signs left 98 and 4957 left 28. More of "
                             "them make it sharper (default: %(default)s; 0: as many as it takes)")
    parser.add_argument("--no-dither", action="store_false", dest="dither",
                        help="use the nearest fill for each pixel instead of mixing two; better for flat drawings "
                             "(solid pixels never mix)")
    parser.add_argument("--invert", action="store_true", help="for dark drawings on a light background")
    parser.add_argument("--spread", action="store_true",
                        help="put the logic behind the TV, one part per block, instead of all of it in one block")
    parser.add_argument("--no-switch", action="store_false", dest="switch",
                        help="leave out the Switch: connect something else to the gate under the TV")
    parser.add_argument("--no-feet", action="store_false", dest="feet",
                        help="leave out the feet, for a TV that goes on a wall or on something else")
    return parser


def text_colors(value):
    """The number of colors to pick, or the list of them (--colors)."""
    if value.isdecimal() and 0 < int(value) <= 64:
        return int(value)
    colors = [color.strip().lstrip("#") for color in value.split(",")]
    if not all(re.fullmatch("[0-9a-fA-F]{6}", color) for color in colors):
        raise argparse.ArgumentTypeError(f"{value!r} is neither a number of colors nor hex ones split by commas")
    return colors


# ---------------------------------------------------------------------------
# Pictures
# ---------------------------------------------------------------------------

def gray_picture(values):
    """A PIL image from rows of brightness, 0-1."""
    from PIL import Image
    return Image.fromarray((clip(values, 0, 1) * 255).round().astype("uint8"))


def ball(size, angle):
    """A ball lit by a light that turns around it."""
    across = (arange(size) + 0.5) / size * 2 - 1
    x, y = across[None, :], -across[:, None]
    light = array([math.cos(angle), 0.5, math.sin(angle)]) / math.hypot(1, 0.5)
    z = sqrt(clip(1 - x * x - y * y, 0, 1))
    shade = clip(x * light[0] + y * light[1] + z * light[2], 0, 1)
    glow = clip(2 * (x * light[0] + y * light[1] + z * light[2]) * z - light[2], 0, 1) ** 20  # the shine of the light
    return gray_picture(((0.04 + 0.7 * shade + 0.5 * glow) * (hypot(x, y) < 1)) ** (1 / _EYE))


def crossing(at):
    """A picture of "Sign video test" (see above), `at` from 0 to 1 of its loop."""
    rows, cols, size = 330, 480, 200
    y, x = mgrid[:rows, :cols]
    picture = gray_picture(0.15 + 0.35 * y / rows + 0.1 * x / cols + 0.3 * ((y % 55 < 6) | (x % 60 < 6)))
    disc = hypot(*(mgrid[:size, :size] + 0.5 - size / 2)) < size / 2
    left = round((cols - size) * (1 - math.cos(2 * math.pi * at)) / 2)
    picture.paste(ball(size, 2 * math.pi * at), (left, (rows - size) // 2), gray_picture(disc))
    return picture


def test_card():
    """The picture of "Sign video test card" (see above)."""
    count = len(PIXEL_FILLS) - 1
    colors = GRAYS + [_paint([bright] * 3) for bright, _ in PIXEL_FILLS[1:]]
    fills, owner = zeros((84, 8 * count), dtype=int), zeros((84, 8 * count), dtype=int)
    for k in range(count):
        fills[:12, 8 * k:8 * k + 8] = k + 1
        fills[12:24, 8 * k:8 * k + 8], owner[12:24, 8 * k:8 * k + 8] = count, 2 + k

    def paste(picture, row, col):
        rows, cols = picture.fills.shape
        fills[row:row + rows, col:col + cols] = picture.fills
        if picture.owner is not None:
            owner[row:row + rows, col:col + cols] = picture.owner

    gradient = gray_picture(tile(linspace(0, 1, 8 * count), (12, 1)))
    for row, col, tones in ((28, 2, GRAYS[:1]), (40, 8 * count - 32, GRAYS)):
        paste(image_to_pixels(gradient, 8 * count, 12, colors=tones, black=0), row, 0)
        paste(image_to_pixels(ball(240, 0.9), 30, 28, colors=tones), 56, col)
    # Lines 1 pixel wide: a ring, a cross and a square with its diagonals, as wide as tall
    middle = 4 * count
    for y in range(28):
        for x in range(-15, 15):
            ring = abs(hypot(x + 0.5, (y - 13.5) * PIXEL_PX[1] / PIXEL_PX[0]) - 10) < 0.5
            slant = abs(abs(x + 0.5) - abs(y - 13.5)) < 0.1
            edge = max(abs(x + 0.5), abs(y - 13.5)) == 13.5
            if ring or edge or slant and abs(x) < 14:
                fills[56 + y, middle + x] = count
    return PixelPicture(fills, colors, owner)


# ---------------------------------------------------------------------------
# Blueprints
# ---------------------------------------------------------------------------

def describe(name, bp, tv):
    """Prints what a blueprint has."""
    parts = bp.bodies[0].childs
    signs = {id(sign): sign for frame in tv.frames for sign in frame}.values()
    texts = [sign.text for sign in signs]
    print(f"{name}: {len(parts)} parts, {len(signs)} signs in {len({sign.color for sign in signs})} colors, with "
          f"{sum(map(len, texts)):,} characters, up to {max(map(len, texts), default=0):,} in one")


def check_cost(size, tv, args):
    """Prints how much of the packet a blueprint takes, and what to change if that or its signs are too much."""
    signs = len({id(sign) for frame in tv.frames for sign in frame})
    print(f"  it takes {math.ceil(size / 1024)} KB to place it, and the game takes up to {MAX_PACKET // 1024}")
    if size > MAX_PACKET:
        print("  TOO BIG: the lift will stay empty")
    if args.signs and signs > args.signs:
        print(f"  TOO MANY SIGNS: the most was {args.signs}, and the game will go slower")
    if size > MAX_PACKET or args.signs and signs > args.signs:
        # How much each option has to change: tried on 4 videos, it is enough nearly always
        packet_room = min(0.95 * MAX_PACKET / size, 1)
        signs_room = min(0.95 * args.signs / signs, 1) if args.signs else 1
        room, seconds = min(packet_room, signs_room), len(tv.frames) * tv.frame_ticks / 40
        print("  " + ("Try" if args.steady is None else "Leave out --steady, or try"), "one of these:",
              f"--cols {math.floor(args.cols * min(packet_room ** 0.7, signs_room ** 1.1))},",
              f"--seconds {math.floor(10 * seconds * room ** 1.2) / 10} or",
              f"--ticks {math.ceil(40 * seconds / tv.different / room ** 1.6)}")


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------

def check_signs(tv):
    """All of the signs are inside the left side of the bezel, in 3 spots."""
    side = tv.screen[1]
    signs = [sign for frame in tv.frames for sign in frame]
    for sign in signs:
        inside = side.pos.x == sign.pos.x and side.pos.y == sign.pos.y - 2 \
            and side.pos.z <= sign.pos.z <= side.pos.z + side.bounds.z - 2
        assert inside, "a sign out of the bezel"
    spots = {(sign.pos.x, sign.pos.y, sign.pos.z) for sign in signs}
    assert len(spots) <= 3, f"signs in {len(spots)} spots"


def check_loop(bp, tv, label):
    """Plays the TV in LogicSimulator: from when it starts until its switch is off, all the signs of one frame are on at
    each tick, and no others, in order; then it stops."""
    count, ticks = len(tv.frames), tv.frame_ticks
    if count == 1 or tv.switch is None:
        return
    sim, on, off = LogicSimulator(bp, placed=True), 20, 20 + 2 * count * ticks + 7
    sim.set_input(tv.switch, True, on)
    sim.set_input(tv.switch, False, off)
    end = off + (count + 2) * ticks + 10
    drivers = list({id(driver): driver for frame in tv.drivers for driver in frame}.values())
    history = sim.run(until=end, watch=drivers)
    shown = [set() for _ in range(end + 1)]
    for driver in drivers:
        since = None
        for tick, value in [*history[driver.controller.id], (end + 1, False)]:
            if value and since is None:
                since = tick
            elif not value and since is not None:
                for t in range(since, tick):
                    shown[t].add(id(driver))
                since = None
    first = next(t for t, now in enumerate(shown) if now)
    for t in range(first, off):
        wanted = {id(driver) for driver in tv.drivers[(t - first) // ticks % count]}
        assert shown[t] == wanted, f"{label}: not the signs of one frame at tick {t}"
    assert not shown[end], f"{label}: it doesn't stop"
    print(f"  {label}: {count} frames of {ticks} tick(s), {count * ticks / 40:.2f} s; 2 loops simulated, one frame at "
          f"a time")


def save(name, bp):
    """Saves into the game's blueprint folder, or to a json file if it can't be found."""
    try:
        blueprint_folder = get_paths()[0]
    except Exception:  # get_paths() can fail when Steam isn't installed where it looks
        blueprint_folder = None
    if blueprint_folder is None:
        out = name.lower().replace(" ", "_") + "_blueprint.json"
        with open(out, "w", encoding="utf-8") as fp:
            fp.write(dump_string_from_blueprint(bp))
        print(f"  Scrap Mechanic blueprint folder not found, wrote {out}")
    else:
        if find_blueprint(name) is None:
            # Creates the folder, description.json and icon; the content is saved right below
            make_new_blueprint(name, Blueprint())
        save_blueprint(name, bp)
        print(f"  saved {name!r} in {blueprint_folder}")


def main():
    args = command_line().parse_args()
    if args.file:
        def build(steady):
            frames, ticks = animation_to_pixels(
                args.file, args.cols, args.rows, frame_ticks=args.ticks, start=args.start, duration=args.seconds,
                colors=args.colors or (None if args.solid and args.gray == 2 else GRAYS[:args.gray]), gamma=args.gamma,
                black=args.black, dither=args.dither, invert=args.invert, solid=args.solid, steady=steady)
            bp = Blueprint()
            tv = sign_video(bp, frames, pos=None, frame_ticks=ticks, switch=args.switch, feet=args.feet,
                            doglitchweld=not args.spread)
            rows, cols = frames[0].fills.shape
            width, height = frames[0].blocks
            tv.different = len({id(frame) for frame in frames})
            tv.about = (f"{args.file}: {len(frames)} frames, {tv.different} different, of {cols}x{rows} pixels "
                        f"({width:.1f} x {height:.1f} blocks)")
            return bp, tv

        def report(steady, size, signs):
            print(f"  with --steady {steady:.3f} it has {signs} signs and takes {math.ceil(size / 1024)} KB, looking "
                  f"for another one...")

        bp, tv, size, signs, steady = fit_steady(build, args.steady, signs=args.signs or None, report=report)
        print(f"{tv.about}, with --steady {steady:.3f}")
        if args.steady is None and steady > 2 * _STEADY and size / MAX_PACKET < signs / (args.signs or math.inf) <= 1:
            print(f"  it needs that much to have up to {args.signs} signs: with more of them (--signs) it is sharper, "
                  f"and the game goes slower")
        blueprints = [("Sign video", bp, tv, size, args.file)]
    else:
        if len(sys.argv) > 1:
            print("(the options are for a file: this builds the tests as they are)")
            args = command_line().parse_args([])
        card, video = Blueprint(), Blueprint()
        frames, ticks = animation_to_pixels([crossing(k / 40) for k in range(40)], 72, frame_ticks=3)
        tvs = sign_video(card, [test_card()], pos=None), sign_video(video, frames, pos=None, frame_ticks=ticks)
        blueprints = [("Sign video test card", card, tvs[0], packet_size(card), "card"),
                      ("Sign video test", video, tvs[1], packet_size(video), "ball")]
    for name, bp, tv, size, label in blueprints:
        describe(name, bp, tv)
        check_cost(size, tv, args)
        check_signs(tv)
        check_loop(bp, tv, label)
        save(name, bp)


if __name__ == "__main__":
    main()
