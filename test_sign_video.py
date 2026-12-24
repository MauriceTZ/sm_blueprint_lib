"""Checks sign_pixels (pictures in small pixels with fills) and sign_video, by placing the texts as the game does and by
simulating the logic.

Run from the repository root: python test_sign_video.py
"""
import builtins
import io
import math
import random
from collections import Counter

from numpy import arange, array, clip, flatnonzero, full, maximum, where, zeros
from numpy.random import default_rng

from src.sm_blueprint_lib import *
from src.sm_blueprint_lib.sign_grid import _BLANK_PX
from src.sm_blueprint_lib.sign_pixels import _EYE, _STEP, _hues, _paint, _shown, _still
from test_sign_animation import check, check_shown, failures, timelines
from test_sign_character_screen import cells_of, mounted

FILL_OF = {marks: fill for fill, (_, marks) in enumerate(PIXEL_FILLS)}
WIDTH, HEIGHT = PIXEL_BLOCKS


def image(values, mode="L"):
    from PIL import Image
    return Image.fromarray(array(values, dtype="uint8"), mode if mode == "L" else None)


def read(text, up=0):
    """What a sign with a text of blanks and marks draws in the game: {(x, y) of a pixel's middle, in blocks from the
    center of the sign as it would be if it weren't moved up: its fill}. Every line starts at the center of the sign, the
    lines are centered on it, and the middle of a pixel is 11.9 px under that of its line."""
    lines, drawn, px = text.split("\n"), {}, PX_BLOCKS["small"]
    for k, line in enumerate(lines):
        pen, marks = 0, ""
        for char in line + "\u2003":
            if char not in _BLANK_PX:
                marks += char
                continue
            if marks:
                drawn[pen * px, up + (((len(lines) - 1) / 2 - k) * LINE_PX - 11.9) * px] = FILL_OF.get(marks)
                marks = ""
            pen += _BLANK_PX[char]
    return drawn


def check_picture(picture, layers, center, label):
    """The signs draw every pixel once, with its fill and its color, in an even grid around `center`, in blocks."""
    rows, cols = picture.fills.shape
    seen, off = zeros((rows, cols), dtype=int), []
    for text, color, (right, up) in layers:
        for (x, y), fill in read(text, up).items():
            col, row = (x + right - center[0]) / WIDTH + (cols - 1) / 2, (rows - 1) / 2 - (y - center[1]) / HEIGHT
            c, r = round(col), round(row)
            off.append(((col - c) * WIDTH, (row - r) * HEIGHT))
            if not (0 <= r < rows and 0 <= c < cols):
                check(False, f"{label}: a pixel at row {row:.2f}, column {col:.2f}")
                return
            seen[r, c] += 1
            owner = 0 if picture.owner is None else picture.owner[r, c]
            check((fill, color) == (picture.fills[r, c], picture.colors[owner]), f"{label}: row {r}, column {c}: {fill} {color}")
    check((seen == (picture.fills > 0)).all(), f"{label}: {int((seen != (picture.fills > 0)).sum())} pixels missing or drawn twice")
    if off:
        (x0, y0), (x1, y1) = map(min, zip(*off)), map(max, zip(*off))
        check(x1 - x0 < 1e-6 and y1 - y0 < 0.002, f"{label}: an uneven grid, {x1 - x0:.4f} x {y1 - y0:.4f} blocks")
        check(max(abs(x0), abs(x1)) < 0.005 and max(abs(y0), abs(y1)) < 0.052, f"{label}: {x0:.3f}, {y0:.3f} blocks off")


def random_picture(rows, cols, colors, blank, rng):
    fills = array([[0 if rng.random() < blank else rng.randrange(1, len(PIXEL_FILLS)) for _ in range(cols)] for _ in range(rows)])
    owner = array([[rng.randrange(len(colors)) for _ in range(cols)] for _ in range(rows)]) if len(colors) > 1 else None
    return PixelPicture(fills, colors, owner)


def test_fills():
    looks = [bright for bright, _ in PIXEL_FILLS]
    check(looks == sorted(set(looks)) and looks[0] == 0 and looks[-1] == 1, f"fills from blank to the fullest: {looks}")
    check(PIXEL_FILLS[0][1] == "" and all(1 <= len(marks) <= 4 for _, marks in PIXEL_FILLS[1:]), "from 1 to 4 marks")
    import unicodedata
    marks = set("".join(marks for _, marks in PIXEL_FILLS))
    check(all(unicodedata.combining(mark) for mark in marks), "only combining marks, which take no width")
    check(len(FILL_OF) == len(PIXEL_FILLS), "no two fills alike")
    check(abs(WIDTH - 0.1075) < 1e-4 and abs(HEIGHT - 0.1) < 1e-3, f"pixels of {WIDTH:.4f} x {HEIGHT:.4f} blocks")


def test_place():
    rng = random.Random(1)
    for rows, cols in ((1, 1), (1, 70), (5, 3), (6, 16), (7, 20), (37, 50), (84, 104)):
        for colors in (["FFFFFF"], ["FFFFFF", "606060", "FF0000"]):
            for blank in (0.0, 0.5, 0.97):
                picture, label = random_picture(rows, cols, colors, blank, rng), f"{cols}x{rows}, {len(colors)} colors, {blank:.0%} blank"
                layers = picture.layers()
                check(len(layers) <= 6 * len(colors), f"{label}: {len(layers)} signs")
                check_picture(picture, layers, (0, 0), label)
                # They stand together on the left: 3 blocks wide, they end before the picture starts
                check(len({right for *_, (right, _) in layers}) <= 1 and all(up in (-1, 0, 1) for *_, (_, up) in layers), f"{label}: signs in {layers}")
                check(all(-1.15 < right + 1.5 + cols * WIDTH / 2 < 0 for *_, (right, _) in layers), f"{label}: signs {layers[:1]} from the picture")
                for text, *_ in layers:
                    widths = [sum(_BLANK_PX.get(char, 0) for char in line) for line in text.split("\n")]
                    check(max(widths) >= 235, f"{label}: a text {max(widths)} px wide, which could be in the normal font")
                    check(not set(text) - set(_BLANK_PX) - set("\n") - set("".join(FILL_OF)), f"{label}: other characters")
                # And with the signs in other places
                for offset in ((cols * WIDTH / 2 + 2, 0), (cols * WIDTH / 2 + 7.5, 3.5), (cols * WIDTH / 2 + 1.7, -2.25)):
                    check_picture(picture, picture.layers(offset), offset, f"{label}, {offset}")
    blank = PixelPicture(zeros((9, 9), dtype=int), ["FFFFFF"])
    check(blank.layers() == [], "a blank picture takes no signs")
    try:
        blank.layers((0, 0))
        check(False, "a picture over its signs was accepted")
    except ValueError:
        pass


def light(picture):
    """How much light each pixel gives, as a part of the brightest one."""
    given = array([bright for bright, _ in PIXEL_FILLS]) ** _EYE
    shown = array([_shown(color) ** _EYE for color in picture.colors])
    return given[picture.fills] * (shown[0] if picture.owner is None else shown[picture.owner])


def test_light():
    """A flat gray gives, on average, the light it should; without dither, each pixel takes the nearest fill."""
    for colors in (None, ["FFFFFF"], ["606060", "FFFFFF"]):
        for value in range(0, 256, 5):
            wanted = (value / 255) ** _EYE
            picture = image_to_pixels(image(full((16, 16), value)), 16, 16, colors=colors, black=0)
            got = light(picture).mean()
            check(abs(got - wanted) < 0.02, f"{colors}: {value} gives {got:.3f}, not {wanted:.3f}")
            check(len(set(picture.fills.ravel())) <= 2, f"{colors}: {value} mixes {set(picture.fills.ravel())}")
            nearest = image_to_pixels(image(full((16, 16), value)), 16, 16, colors=colors, black=0, dither=False)
            [got] = set(light(nearest).ravel().round(9))
            tones = _hues(colors or GRAYS)[0][1]
            best = min(tones, key=lambda tone: abs(tone - wanted ** (1 / _EYE)))
            check(abs(got ** (1 / _EYE) - best) < 1e-6, f"{colors}: {value} looks {got ** (1 / _EYE):.3f}, and {best:.3f} is nearer")
    # gamma, black and invert
    ramp = image([range(256)] * 8)
    for gamma in (1.0, 1.6):
        got = light(image_to_pixels(ramp, 32, 8, gamma=gamma, black=0, colors=["FFFFFF"])).mean(0)
        check(max(abs(got - (array(range(32)) * 8 + 3.5) ** gamma / 255 ** gamma)) < 0.06, f"gamma {gamma}: {got}")
    picture = image_to_pixels(ramp, 256, 8, black=0.5, dither=False)
    check((picture.fills[:, :127] == 0).all() and (picture.fills[:, 128:] > 0).all(), "black=0.5 leaves the darker half blank")
    check((image_to_pixels(ramp, 256, 8, invert=True).fills == image_to_pixels(image([range(255, -1, -1)] * 8), 256, 8).fills).all(), "invert")
    # Proportions: twice as wide as tall, with pixels that are 0.93 times as tall as wide
    check(image_to_pixels(image(zeros((100, 200))), 60).fills.shape == (round(60 / 2 * 12 / (67 / 6)), 60), "proportions")


def test_colors():
    red, blue, white, dark = (255, 0, 0), (0, 0, 255), (255, 255, 255), (60, 0, 0)
    stripes = image([[red] * 10 + [blue] * 10 + [white] * 10 + [dark] * 10] * 8, "RGB")
    picture = image_to_pixels(stripes, 40, 8, colors=["FF0000", "0000FF", "ffffff", "000000"], dither=False)
    check(picture.colors == ["FF0000", "0000FF", "FFFFFF"], f"black is not a color: {picture.colors}")
    check([picture.colors[k] for k in picture.owner[0, [0, 10, 20, 30]]] == ["FF0000", "0000FF", "FFFFFF", "FF0000"], "each pixel in its hue")
    check(picture.fills[0, 0] == picture.fills[0, 10] == picture.fills[0, 20] == 13 > picture.fills[0, 30] > 0, "and with its brightness")
    gray = image_to_pixels(image([[(60, 60, 60)] * 8] * 8, "RGB"), 8, colors=["FF0000", "0000FF", "FFFFFF"], dither=False)
    check(gray.colors[gray.owner[0, 0]] == "FFFFFF", "a dark gray is white with a light fill, not a dark color")
    # A darker red takes the dark one, with a fuller pixel
    picture = image_to_pixels(stripes, 40, 8, colors=["FF0000", "600000", "0000FF", "FFFFFF"], dither=False)
    check(picture.colors[picture.owner[0, 30]] == "600000" and picture.colors[picture.owner[0, 0]] == "FF0000", "a dark tone of the same hue")
    for hue, tones, colors, fills in _hues(["FFFFFF", "606060", "303030"]):
        check(list(tones) == sorted(set(tones)) and len(tones) == len(colors) == len(fills) and tones[0] == 0, f"tones {tones}")
        check(list(colors)[1:] == sorted(colors[1:], reverse=True), "each color starts where the darker one ends")
    for colors in (["FFFFFF"], ["606060"], GRAYS, ["101010", "FFFFFF"], ["FFFFFF", "FDFDFD"]):
        _, tones, owner, fills = _hues(colors)[0]
        check((tones[-1], owner[-1], fills[-1]) == (_shown("FFFFFF" if "FFFFFF" in colors else colors[0]), colors.index("FFFFFF") if "FFFFFF" in colors else 0, 13),
              f"{colors}: the brightest one is {tones[-1]}")
        check((tones[1:] - tones[:-1])[1:].min(initial=1) >= _STEP - 1e-9, f"{colors}: tones too close, {tones}")
    check(len(_hues(GRAYS)[0][1]) == 14, "13 grays")
    # Picked from the picture, and painted so that the game shows them as they are
    picture = image_to_pixels(stripes, 40, 8, colors=5)
    check(sorted(picture.colors) == ["0000FF", "FF0000", "FFFFFF"], f"colors picked: {picture.colors}")
    orange = image_to_pixels(image([[(200, 100, 0)] * 8] * 8, "RGB"), 8, colors=3).colors
    check(orange == [_paint("FF8000")] and orange[0] < "FF7000", f"orange, painted darker than it should look: {orange}")
    check([_paint(color) for color in ("000000", "FFFFFF", "7C7C7C")] == ["000000", "FFFFFF", "606060"], "the paint of a color")
    check(abs(_shown("606060") - 124 / 255) < 1e-9 and _shown("FF0000") == 1, "how the game shows a paint")
    one = image_to_pixels(stripes, 40, 8, colors=["00FF00"])
    check(one.owner is None and one.fills[0, 0] > 0 and one.fills[0, 0] < one.fills[0, 20], "one color: a gray picture in it")
    check(image_to_pixels(stripes, 40, 8, colors=["FF0000", "ff0000"]).colors == ["FF0000"], "the same color twice")
    check(image_to_pixels(image(zeros((8, 8))), 8, colors=4).layers() == [], "a black picture")


def test_sources():
    from PIL import Image
    squares = []
    for k in range(3):
        values = zeros((30, 60))
        values[:, k * 20:k * 20 + 20] = 255
        squares.append(image(values))
    file = io.BytesIO()
    squares[0].save(file, format="GIF", save_all=True, append_images=squares[1:], duration=[100, 300, 100], loop=0)
    file.seek(0)
    first = lambda picture: int(flatnonzero(picture.fills[0])[0])
    frames, ticks = animation_to_pixels(Image.open(file), 12)
    check(ticks == 4 and [first(f) for f in frames] == [0, 4, 4, 4, 8], f"a GIF: {ticks} ticks, {[first(f) for f in frames]}")
    check(frames[1] is frames[2] is frames[3], "a frame that repeats is the same picture")
    frames, ticks = animation_to_pixels(Image.open(file), 12, start=0.1, duration=0.2)
    check([first(f) for f in frames] == [4, 4], "a part of it")
    frames, ticks = animation_to_pixels(squares, 12, frame_ticks=7, colors=["00FF00"])
    check(ticks == 7 and [first(f) for f in frames] == [0, 4, 8] and frames[0].colors == ["00FF00"], "a list of pictures")
    texts, ticks = animation_to_grid(squares, 12)
    check(ticks == 4 and len(texts) == 3, "a list of pictures as grid text")


def test_layers():
    """sign_animation with signs that move from their spot, and with pictures as frames."""
    bp = Blueprint()
    picture = random_picture(20, 30, ["FFFFFF"], 0.3, random.Random(2))
    blank = PixelPicture(zeros((20, 30), dtype=int), ["FFFFFF"])
    anim = sign_animation(bp, [picture, blank, picture], (10, 4, 7), frame_ticks=2)
    layers = picture.layers()
    check([(s.text, s.color, s.pos) for s in anim.frames[0]] == [(text, color, Pos(10, 4, 7) + (right, 0, up)) for text, color, (right, up) in layers],
          "a picture as a frame")
    check(anim.frames[0] == anim.frames[2] and anim.frames[1] == [], "a picture that repeats shares its signs, and a blank one has none")
    check(anim.logic[1].pos == Pos(10 + layers[0][2][0], 5, 7), f"the logic behind the signs: {anim.logic[1].pos}")
    check(sign_animation(Blueprint(), [blank, blank]).frames == [[], []], "only blank frames")
    pictures = crossing(60, 50, ["FFFFFF"], 4, random.Random(7))
    anim, alone = (sign_animation(Blueprint(), pictures, dedupe=dedupe) for dedupe in (True, False))
    count = lambda anim: sum(len(text) for text in {builtins.id(s): s.text for frame in anim.frames for s in frame}.values())
    check(count(anim) < 0.6 * count(alone) and [len(frame) for frame in alone.frames] == [6] * 4, "pictures share what they have in common")
    anim = sign_animation(Blueprint(), [[("a", "FF0000", (2, 3)), ("b", "00FF00")], "c"], enable_pos=(9, 9, 9))
    check([s.pos for s in anim.frames[0] + anim.frames[1]] == [Pos(2, 0, 3), Pos(0, 0, 0), Pos(0, 0, 0)], "a moved layer")
    check(anim.enable.pos == Pos(9, 9, 9) and anim.switch.pos == Pos(8, 9, 9), "enable_pos")


def crossing(rows, cols, colors, count, rng):
    """Pictures of a square of noise that goes along a still background, which is also noise."""
    back, pictures = random_picture(rows, cols, colors, 0.3, rng), []
    for k in range(count):
        noise, here = random_picture(rows, cols, colors, 0.3, rng), zeros((rows, cols), dtype=bool)
        here[rows // 4:rows // 4 + 9, 3 * k:3 * k + 9] = True
        pictures.append(PixelPicture(where(here, noise.fills, back.fills), colors, None if back.owner is None else where(here, noise.owner, back.owner)))
    return pictures


def test_shared():
    """Each frame draws its whole picture, every pixel once, and what doesn't change is in signs that several share."""
    rng = random.Random(5)
    characters = lambda layered: sum(len(text) for text, *_ in {layer for layers in layered for layer in layers})
    for rows, cols in ((30, 50), (37, 43), (6, 120)):
        for colors in (["FFFFFF"], ["606060", "FFFFFF"]):
            for count in (1, 2, 3, 8, 13):
                label = f"{cols}x{rows}, {len(colors)} colors, {count} pictures"
                pictures = crossing(rows, cols, colors, count, rng)
                frames = pictures + pictures[:count // 2]  # some come back
                layered = shared_layers(frames)
                for picture, layers in zip(frames, layered):
                    check_picture(picture, layers, (0, 0), label)
                check(layered[count:] == layered[:count // 2], f"{label}: other signs when it comes back")
                part = characters(layered) / characters([picture.layers() for picture in pictures])
                check(part < 0.7 if count > 3 else part <= 1, f"{label}: {part:.0%} of the text")
    one, other = shared_layers(crossing(30, 50, GRAYS, 2, rng))
    check(not set(one) & set(other), "signs for what only two small pictures share")
    # A picture that is the same with its colors in another order, one with other colors, and pictures of other sizes
    one, other = crossing(60, 50, GRAYS, 2, rng)
    other = PixelPicture(other.fills, GRAYS[::-1], 1 - other.owner)
    painted = PixelPicture(one.fills, GRAYS, where(one.fills % 5 == 0, 1 - one.owner, one.owner))
    layered = shared_layers([one, other, painted], (20, 0))
    check(len(set(layered[0]) & set(layered[1])) == 12, "colors in another order")
    for picture, layers in zip((one, other, painted), layered):
        check_picture(picture, layers, (20, 0), "other colors")
    small = random_picture(12, 20, ["FF0000"], 0.3, rng)
    check(shared_layers([one, small, one]) == [one.layers(), small.layers(), one.layers()], "pictures of other sizes")


def test_steady():
    """What barely changes stays still, never too far from what it was, and the rest is left as it is."""
    rng = default_rng(6)
    for shape in ((13, 20, 34), (8, 12, 20, 3)):
        steps = rng.normal(0, rng.choice([0, 0.004, 0.02], (1, *shape[1:3], *[1] * (len(shape) - 3))), shape)
        values = clip(rng.random((1, *shape[1:])) + steps.cumsum(0), 0, 1).astype("float32")
        for values, most in ((values, 0.01), (values, 0.05), (rng.uniform(0.4, 0.6, shape).astype("float32"), 0.05)):
            still = _still(values, most, 0.1)
            off = abs(maximum(still, 0.1) - maximum(values, 0.1)).reshape(*shape[:3], -1).max(3)
            check(off.max() <= 2.5 * most + 1e-5, f"{shape}: a pixel {off.max():.3f} off with {most}")
            # Of all the pictures with the same average: the furthest one for each pixel, and that on average for a part
            for r in range(0, shape[1], 6):
                for c in range(0, shape[2], 10):
                    part, away = still[:, r:r + 6, c:c + 10], off[:, r:r + 6, c:c + 10]
                    same = [k for k in range(shape[0]) if (part[k] == part[0]).all()]
                    worst = (away[same].max(0) ** 2).mean() ** 0.5
                    check(worst <= most + 1e-5, f"{shape}: a part {worst:.3f} off with {most}")
    noise = 0.5 + rng.uniform(-0.03, 0.03, (8, 12, 20)).astype("float32")
    still = _still(noise, 0.05, 0.1)
    check((still == still[0]).all() and abs(still[0] - noise.mean(0)).max() < 1e-5, "a still picture with noise is its average")
    noise[5, 3, 4] = 1
    still = _still(noise, 0.05, 0.1)
    check((still[:, :6, 10:] == still[0, :6, 10:]).all() and still[5, 3, 4] == 1, "a pixel that shines for a frame")
    check((still[:4, :6, :10] == still[0, :6, :10]).all() and (still[6:, :6, :10] == still[6, :6, :10]).all(), "the frames around it")
    dark = where(arange(20) % 3 == 0, 0.5, rng.uniform(0, 0.09, (8, 12, 20))).astype("float32")
    still = _still(dark, 0.01, 0.1)
    check((still == still[0]).all() and ((still < 0.1) == (dark < 0.1)).all(), "changes in what is too dark to be drawn")
    # The whole way: a noisy video of a square over a background, which keeps its place and its brightness
    pictures = []
    for k in range(10):
        values = 100 + rng.uniform(-6, 6, (36, 60))
        values[8:20, 5 * k:5 * k + 12] = 255
        pictures.append(image(values.round()))
    still, _ = animation_to_pixels(pictures, 60, 36, dither=False)
    moving, _ = animation_to_pixels(pictures, 60, 36, dither=False, steady=0)
    square = [flatnonzero(light(picture)[12] > 0.9).tolist() for picture in still]
    check(square == [list(range(5 * k, 5 * k + 12)) for k in range(10)], f"the square is at {square}")
    check(all(light(picture)[24:].std() < 1e-6 for picture in still), "the background is still")
    size = lambda frames: sum(len(text) for text, *_ in {layer for layers in shared_layers(frames) for layer in layers})
    check(size(still) < 0.6 * size(moving), f"{size(still)} characters, and {size(moving)} without steady")


def test_tv():
    rng = random.Random(3)
    for rows, cols in ((36, 64), (5, 3), (30, 17), (70, 104)):
        frames = [random_picture(rows, cols, ["FFFFFF", "606060"], 0.4, rng) for _ in range(3)]
        for options in ({}, {"doglitchweld": False}, {"switch": False}):
            label, bp, pos = f"{cols}x{rows} {options}", Blueprint(), Pos(3, 5, 20)
            tv = sign_video(bp, [frames[0], frames[1], frames[0], frames[2]], pos=pos, frame_ticks=3, **options)
            parts, weld = bp.bodies[0].childs, options.get("doglitchweld", True)
            screen, side, *others = tv.screen
            check(all(abs(p.xaxis) != abs(p.zaxis) for p in parts), f"{label}: valid rotations")
            # The picture is over the screen, with a margin and nothing in front, right on its surface
            signs = list({builtins.id(s): s for frame in tv.frames for s in frame}.values())
            spot = signs[0].pos
            check(len(signs) == 3 * 12 or rows < 6 and len(signs) <= 3 * 2 * rows, f"{label}: {len(signs)} signs")
            check({s.pos.y for s in signs} == {screen.pos.y + 1}, f"{label}: the text isn't on the surface of the screen")
            middle = screen.pos.x + screen.bounds.x / 2, screen.pos.z + screen.bounds.z / 2
            check(abs(middle[0] - pos.x - 1.5) <= 0.5 and abs(middle[1] - pos.z - 1) <= 0.5, f"{label}: the screen is off its place, at {middle}")
            for frame, made in zip((frames[0], frames[1], frames[0], frames[2]), tv.frames):
                layers = [(s.text, s.color, (s.pos.x + 1.5, s.pos.z + 1)) for s in made]
                check_picture(frame, layers, middle, label)
            margin = screen.bounds.x - cols * WIDTH, screen.bounds.z - rows * HEIGHT
            check(0.3 <= margin[0] < 1.31 and (0.3 <= margin[1] < 1.31 or screen.bounds.z == 2), f"{label}: margins {margin}")
            # The signs and the logic are inside the left side of the bezel, with a block of it in front
            hidden = signs + ([part for part in tv.logic if part is not tv.enable] if weld else [])
            check(all({(x, y + d, z) for x, y, z in cells_of(p) for d in (-1, 0)} <= cells_of(side) for p in hidden), f"{label}: something out of the bezel")
            pile = {builtins.id(p) for p in hidden}
            filled = Counter(cell for p in parts if builtins.id(p) not in pile for cell in cells_of(p))
            check(max(filled.values()) == 1, f"{label}: parts overlap")
            check(not [cell for cell in cells_of(screen) if any((cell[0], y, cell[2]) in filled for y in range(cell[1] - 9, cell[1]))],
                  f"{label}: something in front of the screen")
            # enable is within reach, with its Switch on the front
            check((tv.switch is not None) == options.get("switch", True) and (tv.switch is None or mounted(tv.switch, tv.enable)), f"{label}: the Switch")
            [(x, y, z)] = cells_of(tv.enable)
            check(z < side.pos.z and not any((x, k, z) in filled for k in range(y - 9, y - 1)), f"{label}: enable out of reach")
            seen, todo = set(), [next(iter(filled))]  # all in one piece
            while todo:
                x, y, z = cell = todo.pop()
                if cell in filled and cell not in seen:
                    seen.add(cell)
                    todo += [(x + 1, y, z), (x - 1, y, z), (x, y + 1, z), (x, y - 1, z), (x, y, z + 1), (x, y, z - 1)]
            check(len(seen) == len(filled), f"{label}: {len(filled) - len(seen)} blocks not attached to the rest")
    # From a source: the same frames, and the colors of the blocks
    bp, picture = Blueprint(), image([range(0, 256, 4)] * 36)
    tv = sign_video(bp, [picture, picture.rotate(180)], 32, frame_ticks=5, colors=["FFFFFF", "606060"], backdrop="101010", bezel="808080")
    check(tv.frame_ticks == 5 and len(tv.frames) == 2 and {s.color for s in tv.frames[0]} == {"FFFFFF", "606060"}, "from pictures")
    check([block.color for block in tv.screen] == ["101010"] + ["808080"] * 4, "colors of the TV")
    noisy = [image([[rng.randrange(195, 205) for _ in range(120)] for _ in range(72)]) for _ in range(4)]
    still, moving = (sign_video(Blueprint(), noisy, 60, **options) for options in ({}, {"steady": 0}))
    count = [len({builtins.id(s) for frame in tv.frames for s in frame}) for tv in (still, moving)]
    check(count == [6, 24], f"steady: {count} signs")


def test_play():
    """It plays the frames in order, each one with all of its signs on and no others, and stops at the end of a loop."""
    rng = random.Random(4)
    pictures = [random_picture(12, 20, ["FFFFFF"], 0.2, rng) for _ in range(4)]
    for order, ticks in (([0, 1], 1), ([0, 1, 2, 3], 1), ([0, 1, 0, 2, 2, 3], 2), ([0, 1, 2], 5)):
        bp = Blueprint()
        tv = sign_video(bp, [pictures[k] for k in order], frame_ticks=ticks)
        inputs = {}
        for part in bp.bodies[0].childs:
            for target in getattr(getattr(part, "controller", None), "controllers", None) or []:
                inputs.setdefault(target.id, []).append(part)
        signs = {k: tv.frames[order.index(k)] for k in set(order)}
        check(all(len(inputs[s.controller.id]) == 1 for made in signs.values() for s in made), f"{order}: a sign with more than an input")
        drivers = {k: {builtins.id(inputs[s.controller.id][0]): inputs[s.controller.id][0] for s in made} for k, made in signs.items()}
        check(all(len(d) == 1 and len(signs[k]) == 6 for k, d in drivers.items()), f"{order}: the signs of a frame go together")
        off = 10 + 3 * len(order) * ticks
        on = dict(zip(drivers, timelines(bp, tv.switch, [next(iter(d.values())) for d in drivers.values()], 10, off, off + 3 * len(order) * ticks + 20)))
        start = next(t for t in range(off) if any(state[t] for state in on.values()))
        wrong = [t for t in range(start, off) if [k for k in on if on[k][t]] != [order[(t - start) // ticks % len(order)]]]
        check(not wrong, f"{order}, {ticks} ticks: the wrong frame at {wrong[:5]}")
        check(not any(state[-1] for state in on.values()), f"{order}: it doesn't stop")
    # With signs that several frames share
    for colors, count, ticks in ((["FFFFFF"], 9, 1), (GRAYS, 6, 3)):
        bp, pictures = Blueprint(), crossing(24, 60, colors, count, rng)
        tv = sign_video(bp, pictures, frame_ticks=ticks)
        check(len({len(drivers) for drivers in tv.drivers} - {1}) > 0, f"{count} frames: nothing shared")
        check_shown(bp, tv, 3, f"{count} frames that share signs")
    bp = Blueprint()
    tv = sign_video(bp, [pictures[0]])
    on = timelines(bp, tv.switch, [tv.enable], 10, 30, 60)[0]
    check(on[20] and not on[50] and {t.id for t in tv.enable.controller.controllers} == {s.controller.id for s in tv.frames[0]}, "one picture: on with the switch")


if __name__ == "__main__":
    for test in (test_fills, test_place, test_light, test_colors, test_sources, test_layers, test_shared, test_steady, test_tv, test_play):
        before = len(failures)
        test()
        print(f"{test.__name__}: {'OK' if len(failures) == before else 'FAILED'}")
    print("ALL OK" if not failures else "\n".join(["FAILURES:"] + failures[:40]))
