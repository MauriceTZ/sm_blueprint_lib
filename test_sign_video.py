"""Checks sign_pixels (pictures in small pixels with fills) and sign_video, by placing the texts as the game does and by
simulating the logic.

Run from the repository root: python test_sign_video.py
"""
import builtins
import io
import math
import random
import sys
from collections import Counter

from numpy import arange, array, clip, flatnonzero, full, interp, log, ones, stack, where, zeros
from numpy.random import default_rng

from src.sm_blueprint_lib import *
from src.sm_blueprint_lib import sign_pixels
from src.sm_blueprint_lib.sign_grid import _BLANK_PX
from src.sm_blueprint_lib.sign_pixels import (_EYE, _LONGEST, _PIXEL, _SIGN, _STEP, _TONES, _join, _paint, _plan, _shades, _shown,
                                              _split)
from test_sign_animation import check, check_shown, failures, timelines
from test_sign_character_screen import cells_of, loose, mounted

FILL_OF = {marks: fill for fill, (_, marks) in enumerate(PIXEL_FILLS)}
# The marks at the two stops of the pen in a solid pixel, and how far over the middle of its line the pixels are, in px:
# one over the letters, one under them, or both
SOLID_OF = {PIXEL_SOLID[0]: [22.3], PIXEL_SOLID[1]: [-11.2], tuple(map(str.__add__, *PIXEL_SOLID)): [22.3, -11.2]}


def image(values, mode="L"):
    from PIL import Image
    return Image.fromarray(array(values, dtype="uint8"), mode if mode == "L" else None)


def read(text, up=0):
    """What a sign with a text of blanks and marks draws in the game: {(x, y) of a pixel's middle, in blocks from the
    center of the sign as it would be if it weren't moved up: its fill, or "solid"}. Every line starts at the center of
    the sign, and the lines are centered on it. A pixel with a fill has its marks in its middle, 11.9 px under that of
    its line. In a solid one the pen stops twice, 3 and 8 px from its left edge."""
    lines, drawn, px = text.split("\n"), {}, PX_BLOCKS["small"]
    for k, line in enumerate(lines):
        pen, stops, middle = 0, {}, ((len(lines) - 1) / 2 - k) * LINE_PX
        for char in line:
            if char in _BLANK_PX:
                pen += _BLANK_PX[char]
            else:
                stops[pen] = stops.get(pen, "") + char
        stops = list(stops.items())
        while stops:
            pen, marks = stops.pop(0)
            if marks in FILL_OF:
                drawn[pen * px, up + (middle - 11.9) * px] = FILL_OF[marks]
                continue
            last, others = stops.pop(0) if stops else (0, "")
            for height in SOLID_OF.get((marks, others), [0]):
                drawn[(pen + 2) * px, up + (middle + height) * px] = "solid" if height and last == pen + 5 else None
    return drawn


def check_picture(picture, layers, center, label):
    """The signs draw every pixel once, with its fill and its color, in an even grid around `center`, in blocks."""
    (rows, cols), (width, height) = picture.fills.shape, SOLID_BLOCKS if picture.solid else PIXEL_BLOCKS
    seen, wanted = zeros((rows, cols), dtype=int), picture.fills > 0
    pixels = [((x + right - center[0]) / width + (cols - 1) / 2, (rows - 1) / 2 - (y - center[1]) / height, fill, color)
              for text, color, (right, up) in layers for (x, y), fill in read(text, up).items()]
    if pixels and wanted.any():
        # How far the picture is from its place, by its first row and its first column: a text moves by whole pixels
        aside, below = (min(pixel[axis] for pixel in pixels) - flatnonzero(wanted.any(axis))[0] for axis in (0, 1))
        check(abs(aside) * width < 0.005 and abs(below) * height < 0.052, f"{label}: {aside:.3f}, {below:.3f} pixels off")
        uneven = [max(abs(value - round(value)) for value in values)
                  for values in zip(*((col - aside, row - below) for col, row, *_ in pixels))]
        check(uneven[0] < 1e-5 and uneven[1] < 0.02, f"{label}: an uneven grid, {uneven} pixels")
        for col, row, fill, color in pixels:
            c, r = round(col - aside), round(row - below)
            if not (0 <= r < rows and 0 <= c < cols):
                check(False, f"{label}: a pixel at row {row:.2f}, column {col:.2f}")
                return
            seen[r, c] += 1
            owner = 0 if picture.owner is None else picture.owner[r, c]
            check((fill, color) == ("solid" if picture.solid else picture.fills[r, c], picture.colors[owner]), f"{label}: row {r}, column {c}: {fill} {color}")
    check((seen == wanted).all(), f"{label}: {int((seen != wanted).sum())} pixels missing or drawn twice")


def random_picture(rows, cols, colors, blank, rng, solid=False):
    fills = array([[0 if rng.random() < blank else rng.randrange(1, len(PIXEL_FILLS)) for _ in range(cols)] for _ in range(rows)])
    owner = array([[rng.randrange(len(colors)) for _ in range(cols)] for _ in range(rows)]) if len(colors) > 1 else None
    return PixelPicture(fills, colors, owner, solid)


def test_fills():
    looks = [bright for bright, _ in PIXEL_FILLS]
    check(looks == sorted(set(looks)) and looks[0] == 0 and looks[-1] == 1, f"fills from blank to the fullest: {looks}")
    check(PIXEL_FILLS[0][1] == "" and all(1 <= len(marks) <= 4 for _, marks in PIXEL_FILLS[1:]), "from 1 to 4 marks")
    import unicodedata
    over, under = map("".join, PIXEL_SOLID)
    marks = set("".join(marks for _, marks in PIXEL_FILLS) + over + under)
    check(all(unicodedata.combining(mark) for mark in marks), "only combining marks, which take no width")
    kinds = [{unicodedata.combining(mark) for mark in marks} for marks in (over, under)]
    check(kinds[0] == {230} and kinds[1] <= {202, 220}, f"a solid pixel is made of marks that go over the letter, or under it: {kinds}")
    check(len(FILL_OF) == len(PIXEL_FILLS) and len(SOLID_OF) == 3, "no two fills alike")
    for (width, height), wide in ((PIXEL_BLOCKS, 0.1075), (SOLID_BLOCKS, 0.0896)):
        check(abs(width - wide) < 1e-4 and abs(height - 0.1) < 1e-3, f"pixels of {width:.4f} x {height:.4f} blocks")


def test_place():
    rng = random.Random(1)
    for rows, cols in ((1, 1), (1, 70), (4, 9), (5, 3), (6, 16), (7, 20), (37, 50), (84, 104)):
        for colors, solid in ((["FFFFFF"], False), (["FFFFFF", "606060", "FF0000"], False), (["FFFFFF"], True), (["FFFFFF", "606060", "FF0000"], True)):
            width = (SOLID_BLOCKS if solid else PIXEL_BLOCKS)[0]
            for blank in (0.0, 0.5, 0.97):
                picture = random_picture(rows, cols, colors, blank, rng, solid)
                label = f"{cols}x{rows}, {len(colors)} colors, {blank:.0%} blank{', solid' * solid}"
                layers = picture.layers()
                fit = sum(len(text) for text, *_ in layers) < _LONGEST
                check(len(layers) <= (3 if solid else 6) * len(colors) * (1 if fit else 3), f"{label}: {len(layers)} signs")
                check_picture(picture, layers, (0, 0), label)
                # They stand together on the left: 3 blocks wide, they end before the picture starts
                check(len({right for *_, (right, _) in layers}) <= 1 and all(up in (-1, 0, 1) for *_, (_, up) in layers), f"{label}: signs in {layers}")
                check(all(-1.15 < right + 1.5 + cols * width / 2 < 0 for *_, (right, _) in layers), f"{label}: signs {layers[:1]} from the picture")
                for text, *_ in layers:
                    widths = [sum(_BLANK_PX.get(char, 0) for char in line) for line in text.split("\n")]
                    check(max(widths) >= 235, f"{label}: a text {max(widths)} px wide, which could be in the normal font")
                    check(not set(text) - set(_BLANK_PX) - set("\n") - set("".join(map("".join, SOLID_OF if solid else FILL_OF))), f"{label}: other characters")
                # And with the signs in other places
                for offset in ((cols * width / 2 + 2, 0), (cols * width / 2 + 7.5, 3.5), (cols * width / 2 + 1.7, -2.25)):
                    check_picture(picture, picture.layers(offset), offset, f"{label}, {offset}")
    blank = PixelPicture(zeros((9, 9), dtype=int), ["FFFFFF"])
    check(blank.layers() == [], "a blank picture takes no signs")
    try:
        blank.layers((0, 0))
        check(False, "a picture over its signs was accepted")
    except ValueError:
        pass


def test_long():
    """A text that is too long goes in several signs, cut between two lines, or also between columns if one is enough to
    fill a sign. The game draws nothing of a text with a few more characters than these."""
    rng = random.Random(9)
    for rows, cols, blank, solid, signs in ((120, 300, 0.1, False, 18), (30, 1000, 0.1, False, 18), (12, 4000, 0.1, False, 30), (200, 60, 0.99, False, 6), (4300, 20, 0.1, False, 42),
                                            (90, 160, 0, True, 12), (90, 160, 0.9, True, 3), (7, 1500, 0, True, 12)):
        picture, label = random_picture(rows, cols, ["FFFFFF"], blank, rng, solid), f"{cols}x{rows}{', solid' * solid}"
        layers = picture.layers()
        check(len(layers) == signs, f"{label}: {len(layers)} signs")
        check(max(len(text) for text, *_ in layers) <= 9356, f"{label}: {[len(text) for text, *_ in layers]} characters")
        check_picture(picture, layers, (0, 0), label)
    # In a narrow picture, each one of them still has to be in the small font
    sign_pixels._LONGEST = 60
    try:
        picture = random_picture(90, 2, ["FFFFFF"], 0.3, rng)
        layers = picture.layers()
        check_picture(picture, layers, (0, 0), "2x90")
        for text, *_ in layers:
            width = max(sum(_BLANK_PX.get(char, 0) for char in line) for line in text.split("\n"))
            check(width >= 235 and len(layers) > 12, f"2x90: a text {width} px wide, of {len(layers)}")
    finally:
        sign_pixels._LONGEST = _LONGEST


def look(picture):
    """How each pixel looks, [row, column, channel], 0-1."""
    given = array([bright for bright, _ in PIXEL_FILLS])[picture.fills][..., None]
    shown = array([_shown(color) for color in picture.colors])
    return given * (shown[0] if picture.owner is None else shown[picture.owner])


def light(picture):
    """How much light each pixel gives, as a part of the brightest one, from its brightest channel."""
    return look(picture).max(2) ** _EYE


def test_light():
    """A flat gray gives, on average, the light it should; without dither, each pixel takes the nearest shade."""
    for colors in (None, ["FFFFFF"], ["606060", "FFFFFF"]):
        for value in range(0, 256, 5):
            wanted = (value / 255) ** _EYE
            picture = image_to_pixels(image(full((16, 16), value)), 16, 16, colors=colors, black=0)
            got = light(picture).mean()
            check(abs(got - wanted) < 0.025, f"{colors}: {value} gives {got:.3f}, not {wanted:.3f}")
            check(len(set(picture.fills.ravel())) <= 2, f"{colors}: {value} mixes {set(picture.fills.ravel())}")
            nearest = image_to_pixels(image(full((16, 16), value)), 16, 16, colors=colors, black=0, dither=False)
            [got] = set(light(nearest).ravel().round(9))
            shades = sorted({float(shade * _shown(color).max()) for color in colors or GRAYS for shade in _shades(_shown(color))[0]})
            best = min(shades, key=lambda shade: abs(shade - wanted ** (1 / _EYE)))
            check(abs(got ** (1 / _EYE) - value / 255) < abs(best - value / 255) + 0.045, f"{colors}: {value} looks {got ** (1 / _EYE):.3f}, and {best:.3f} is nearer")
    # The mix of two fills is the same pattern all over
    fills = image_to_pixels(image(full((30, 50), 70)), 50, 30).fills
    check(len(set(fills.ravel())) == 2 and (fills[4:] == fills[:-4]).all() and (fills[:, 4:] == fills[:, :-4]).all(), "the pattern of a flat gray")
    # In a dark gray only, white is that gray
    check(abs(look(image_to_pixels(image(full((16, 16), 255)), 16, colors=["606060"])).mean() - 124 / 255) < 1e-6, "as bright as the color can")
    got = light(image_to_pixels(image(full((16, 16), 128)), 16, colors=["606060"])).mean() ** (1 / _EYE)
    check(abs(got - 128 / 255 * 124 / 255) < 0.03, f"half as bright as that: {got:.3f}")
    # gamma, black and invert
    ramp = image([range(256)] * 8)
    for gamma in (1.0, 1.6):
        got = light(image_to_pixels(ramp, 32, 8, gamma=gamma, black=0)).mean(0)
        check(max(abs(got - (array(range(32)) * 8 + 3.5) ** gamma / 255 ** gamma)) < 0.08, f"gamma {gamma}: {got}")
    picture = image_to_pixels(ramp, 256, 8, black=0.5, dither=False)
    check((picture.fills[:, :127] == 0).all() and (picture.fills[:, 128:] > 0).all(), "black=0.5 leaves the darker half blank")
    check((image_to_pixels(ramp, 256, 8, invert=True).fills == image_to_pixels(image([range(255, -1, -1)] * 8), 256, 8).fills).all(), "invert")
    # Proportions: twice as wide as tall, with pixels that are 0.93 times as tall as wide
    check(image_to_pixels(image(zeros((100, 200))), 60).fills.shape == (round(60 / 2 * 12 / (67 / 6)), 60), "proportions")
    for color in ("FFFFFF", "606060", "202020", "0A0A0A", "FF0000"):
        shades, fills = _shades(_shown(color))
        check(list(shades) == [PIXEL_FILLS[fill][0] for fill in fills] and list(fills[:2]) == [0, 1] and fills[-1] == len(PIXEL_FILLS) - 1, f"{color}: {fills}")
        check((shades[2:] - shades[1:-1])[1:].min(initial=math.inf) * _shown(color).max() >= _STEP - 1e-9, f"{color}: shades too close, {shades}")


def test_colors():
    red, blue, white, dark = (255, 0, 0), (0, 0, 255), (255, 255, 255), (60, 0, 0)
    stripes = image([[red] * 10 + [blue] * 10 + [white] * 10 + [dark] * 10] * 8, "RGB")
    names = lambda picture: [picture.colors[k] for k in picture.owner[0, [0, 10, 20, 30]]]
    picture = image_to_pixels(stripes, 40, 8, colors=["FF0000", "0000FF", "ffffff", "000000"], dither=False)
    check(picture.colors == ["FF0000", "0000FF", "FFFFFF"], f"black is not a color: {picture.colors}")
    check(names(picture) == ["FF0000", "0000FF", "FFFFFF", "FF0000"], "each pixel in its hue")
    check(picture.fills[0, 0] == picture.fills[0, 10] == picture.fills[0, 20] == 13 > picture.fills[0, 30] > 0, "and with its brightness")
    gray = image_to_pixels(image([[(60, 60, 60)] * 8] * 8, "RGB"), 8, colors=["FF0000", "0000FF", "FFFFFF"], dither=False)
    check(gray.colors[gray.owner[0, 0]] == "FFFFFF", "a dark gray is white with a light fill, not a dark color")
    # A darker red takes the dark one, with a fuller pixel
    picture = image_to_pixels(stripes, 40, 8, colors=["FF0000", "600000", "0000FF", "FFFFFF"], dither=False)
    check(names(picture) == ["FF0000", "0000FF", "FFFFFF", "600000"], "a dark tone of the same hue")
    # By how the paint looks in the game, which is lighter: a yellow that is nearer to the first one as a paint
    paints, yellow = ["FFA592", "FFB63B"], (255, 180, 105)
    distance = lambda color, seen: sum((a - b) ** 2 for a, b in zip(yellow, seen(color)))
    paint, shown = (lambda c: [int(c[i:i + 2], 16) for i in (0, 2, 4)]), (lambda c: _shown(c) * 255)
    check(distance(paints[0], paint) < distance(paints[1], paint) and distance(paints[0], shown) > distance(paints[1], shown), "a color to tell them apart")
    picture = image_to_pixels(image([[yellow] * 8] * 8, "RGB"), 8, colors=[*paints, "0000FF"], dither=False)
    check(picture.colors[picture.owner[0, 0]] == "FFB63B", "the nearest color is the one that looks the nearest")
    # Picked from the picture, and painted so that the game shows them as they are
    for count, solid in ((4, False), (9, False), (4, None), (9, True)):
        picture = image_to_pixels(stripes, 40, 8, colors=count, solid=solid)
        off = abs(look(picture)[0, [0, 10, 20, 30]] - array([red, blue, white, dark]) / 255).max()
        check(picture.solid == (solid is not False) and 3 + picture.solid <= len(picture.colors) <= 4 and off < 0.01, f"{count} colors, solid {solid}: {picture.colors}, {off:.3f} off")
    orange = image_to_pixels(image([[(200, 100, 0)] * 8] * 8, "RGB"), 8, colors=3, solid=False)
    check(orange.colors == [_paint(array((200, 100, 0)) / 255)] and orange.fills.min() == 13, f"an orange as it is: {orange.colors}")
    check([_paint(array(color) / 255) for color in ((0, 0, 0), white, (124, 124, 124))] == ["000000", "FFFFFF", "606060"], "the paint of a color")
    check(abs(_shown("606060") - 124 / 255).max() < 1e-9 and list(_shown("FF0000")) == [1, 0, 0], "how the game shows a paint")
    rng = default_rng(8)
    photo = image((clip(rng.random((6, 9, 3)).repeat(6, 0).repeat(9, 1) + rng.normal(0, 0.02, (36, 81, 3)), 0, 1) * 255).round(), "RGB")
    for solid, most in ((False, (0.08, 0.055, 0.03)), (True, (0.12, 0.08, 0.02))):
        off = [abs(look(image_to_pixels(photo, 81, 36, colors=count, dither=False, solid=solid)) - array(photo) / 255).mean() for count in (4, 8, 16, 64)]
        check(off[0] > 1.3 * off[1] > 1.6 * off[2] > 1.6 * off[3] and all(a < b for a, b in zip(off[1:], most)), f"more colors get closer, solid {solid}: {off}")
    # A picture of one hue only, and one color for a picture that has more
    sepia = image([[(k, 0.8 * k, 0.6 * k) for k in range(0, 256, 5)]] * 8, "RGB")
    picture = image_to_pixels(sepia, 52, 8, colors=8, dither=False, solid=False)
    off = abs(look(picture)[0] - array(sepia)[0] / 255).max(1)[20:]
    check(off.max() < 0.07, f"a sepia picture: {picture.colors}, {off.max():.3f} off")
    one = image_to_pixels(stripes, 40, 8, colors=1, dither=False, solid=False)
    check(one.owner is None and one.fills[0, 20] == 13 > one.fills[0, 0] > one.fills[0, 10] >= one.fills[0, 30], f"one color picked: {one.colors}, {one.fills[0, ::10]}")
    one = image_to_pixels(stripes, 40, 8, colors=["00FF00"])
    check(one.owner is None and 0 < one.fills[0, 0] < one.fills[0, 20], "one color: a gray picture in it")
    check(image_to_pixels(stripes, 40, 8, colors=["FF0000", "ff0000"]).colors == ["FF0000"], "the same color twice")
    check(image_to_pixels(image(zeros((8, 8))), 8, colors=4).layers() == [], "a black picture")
    # In a picture of one dark hue, how bright a pixel is doesn't depend on the light of its hue
    ramp = array([range(0, 256, 5)] * 8)[..., None] / 255
    for hue in ((255, 255, 255), (0, 0, 255), (40, 60, 240), (255, 0, 0)):
        for solid in (True, False):
            dark = image_to_pixels(image((ramp * array(hue)).round(), "RGB"), 52, 8, colors=32, solid=solid, dither=False)
            lit, bright = (dark.fills[0] > 0).tolist(), look(dark)[0].max(1) * 255 / max(hue)
            check(lit[:5] == [False] * 5 and all(lit[9:]) and abs(bright[9:] - ramp[0, 9:, 0]).max() < 0.13, f"a gradient to {hue}, solid {solid}: from {lit.index(True)} on, {abs(bright[9:] - ramp[0, 9:, 0]).max():.3f} off")
    # With black=0 only what has no light is blank, and it doesn't count to pick the colors
    dots = zeros((20, 30, 3))
    dots[2:5, 2:5], dots[9:12, 20:23] = [255, 0, 0], [0, 255, 0]
    for solid in (True, False):
        picture = image_to_pixels(image(dots, "RGB"), 30, 20, colors=8, solid=solid, black=0)
        check({*picture.colors} == {"FF0000", "00FF00"} and (picture.fills > 0).sum() == 18, f"two dots with black=0, solid {solid}: {picture.colors}")
    check_solid(stripes, photo)


def check_solid(stripes, photo):
    """Pixels that are always full, in the color that is closest to their own."""
    full, ramp = len(PIXEL_FILLS) - 1, image([range(256)] * 8)
    picture = image_to_pixels(photo, 81, 36, colors=12)
    seen, shown = array(photo) / 255, array([_shown(color) for color in picture.colors])
    away, blank = (((seen[:, :, None] - shown) @ _TONES) ** 2).sum(3), picture.fills == 0
    check(picture.solid and set(picture.fills[~blank]) == {full} and (picture.owner == away.argmin(2))[~blank].all(), "each pixel takes the closest color")
    check(0 < blank.sum() < 200 and (blank == (((seen @ _TONES) ** 2).sum(2) < away.min(2))).all(), "or none if black is closer")
    check(12 >= len(picture.colors) > 9 and min(shown.max(1)) < 0.5 < max(shown.max(1)), f"also the dark ones: {picture.colors}")
    # A few grays, and one color
    picture = image_to_pixels(ramp, 256, 8, solid=True)
    check(len(picture.colors) == 8 and all(color[:2] == color[2:4] == color[4:] for color in picture.colors), f"eight grays: {picture.colors}")
    check(abs(look(picture)[0, 26:, 0] - arange(26, 256) / 255).max() < 0.09, "and each pixel in the closest one")
    check(not image_to_pixels(ramp, 256, 8).solid and not image_to_pixels(stripes, 40, 8, colors=["FF0000"]).solid, "the pixels have fills if the colors aren't picked")
    white = image_to_pixels(ramp, 256, 8, colors=["FFFFFF"], solid=True)
    check((white.fills[:, :127] == 0).all() and (white.fills[:, 129:] == full).all(), "in white only, the lighter half")
    dark = image_to_pixels(ramp, 256, 8, colors=["FFFFFF"], solid=True, gamma=1.1)
    check((dark.fills[0] > 0).sum() > 1.2 * (white.fills[0] > 0).sum(), "and more of it if it is lighter")
    names = image_to_pixels(stripes, 40, 8, colors=["FF0000", "300000", "0000FF", "FFFFFF"], solid=True)
    check([names.colors[k] for k in names.owner[0, [0, 10, 20, 30]]] == ["FF0000", "0000FF", "FFFFFF", "300000"], "the given colors")
    check(image_to_pixels(ramp, 256, 8, colors=6, black=0.5).fills[0].tolist() == [0] * 128 + [full] * 128, "black=0.5 leaves the darker half blank")
    deep = image([[(0, 0, 90)] * 8 + [(200, 200, 255)] * 8 + [(0, 0, 160)] * 8] * 8, "RGB")
    picture = image_to_pixels(deep, 24, 8, colors=["C8C8FF", "0000FF"], solid=True)
    check(picture.fills[0, ::8].tolist() == [0, full, full] and picture.owner[0, 16] == 1, f"what is closer to black than to any color is blank: {picture.fills[0, ::8]}")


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
    frames, ticks = animation_to_pixels([squares[0], squares[1], squares[1].copy(), squares[0]], 12)
    check(frames[0] is frames[3] and frames[1] is not frames[2] and [first(f) for f in frames] == [0, 4, 4, 0], "a picture that is twice in a list")
    file = io.BytesIO()
    squares[1].save(file, format="PNG")
    check(all(len(animation_to_pixels(Image.open(file), 12, frame_ticks=ticks)[0]) == 1 for ticks in (None, 1, 7)), "a picture that doesn't move is one frame")
    check_pictures(squares, first)
    texts, ticks = animation_to_grid(squares, 12)
    check(ticks == 4 and len(texts) == 3, "a list of pictures as grid text")


def check_pictures(squares, first):
    """Pictures that need more than reading their pixels."""
    from PIL import Image

    def saved(picture, format, **options):
        file = io.BytesIO()
        picture.save(file, format=format, **options)
        file.seek(0)
        return Image.open(file)

    # A white square on the left, a transparent one, that is white too, and black
    clear = squares[0].convert("RGB")
    clear.paste("white", (20, 0, 40, 30))
    clear.putalpha(image(where(arange(60)[None].repeat(30, 0) // 20 == 1, 0, 255)))
    for source in (clear, saved(clear, "PNG"), saved(clear, "GIF", save_all=True, append_images=[clear.copy()])):
        fills = [animation_to_pixels(source if source is not clear else [clear], 12, invert=invert)[0][0].fills[0] > 0 for invert in (False, True)]
        check(fills[0].tolist() == [True] * 4 + [False] * 8 and fills[1].tolist() == [False] * 8 + [True] * 4, f"what is transparent is blank: {source.format}")
    check(image_to_grid(clear, 6).split("\n")[0].isspace() is False and set(image_to_grid(clear, 6).split("\n")[0][2:]) == {FIGURE_SPACE}, "and in grid text")
    # A photo that was taken with the phone on its side, with the picture for HDR that some phones add
    turned, exif = squares[0].convert("RGB"), Image.Exif()
    exif[0x0112] = 6
    for photo in (saved(turned, "JPEG", exif=exif), saved(turned, "MPO", exif=exif, save_all=True, append_images=[squares[2].convert("RGB")])):
        frames, _ = animation_to_pixels(photo, 6, frame_ticks=2)
        lit = (frames[0].fills > 0).any(1)
        check(len(frames) == 1 and frames[0].fills.shape == (13, 6) and lit[:4].all() and not lit[6:].any(), f"a photo is turned: {photo.format}, {frames[0].fills.shape}")
    for format in "GIF", "PNG", "WEBP":
        frames, ticks = animation_to_pixels(saved(squares[0].convert("RGB"), format, save_all=True, append_images=squares[1:], duration=[50, 200, 100]), 12, frame_ticks=2)
        check([first(f) for f in frames] == [0] + [4] * 4 + [8] * 2, f"each frame lasts what it says: {format}, {[first(f) for f in frames]}")
    frames, ticks = animation_to_pixels(saved(squares[0], "GIF", save_all=True, append_images=squares[1:], duration=[10, 20, 0]), 12, frame_ticks=1)
    check([first(f) for f in frames] == [0] * 4 + [4] + [8] * 4, f"a frame of 10 ms or less lasts 0.1 s, as in browsers: {[first(f) for f in frames]}")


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


def test_parts():
    for shape in ((3, 12, 20), (2, 7, 13, 3), (1, 1, 1), (4, 6, 10, 2)):
        values = default_rng(1).random(shape)
        parts = _split(values)
        high, wide = math.ceil(shape[1] / 6), math.ceil(shape[2] / 10)
        check(parts.shape == (shape[0], high * wide, 60, *shape[3:]), f"{shape} in parts: {parts.shape}")
        channel = parts.reshape(*parts.shape[:3], -1)[..., 0]
        check((_join(channel, shape[1:3]) == values.reshape(*shape[:3], -1)[..., 0]).all(), f"{shape} put together again")
        check(all((parts[0, k].reshape(6, 10, -1)[0, 0] == values[0, k // wide * 6, k % wide * 10]).all() for k in range(high * wide)), f"{shape}: the corners of the parts")


def cost_of(values, colors, kinds, steady, sizes, shows, owner):
    """What _plan makes small: the error, and what its signs and its pixels take."""
    count, pixels = values.shape[:2]
    seen = where(owner[..., None] < 0, 0, colors[owner])
    groups = (arange(count)[:, None] >> sizes) + 1000 * sizes
    lit = owner >= 0
    signs = {(*key,) for key in stack([groups, owner, kinds[None].repeat(count, 0)], 2)[lit].tolist()}
    drawn = {(*key,) for key in stack([groups, arange(pixels)[None].repeat(count, 0)], 2)[lit].tolist()}
    return ((values - seen) ** 2).mean(2).sum() + steady ** 2 * (_SIGN * len(signs) + _PIXEL * len(drawn))


def test_plan():
    """Every pixel is drawn once for each picture, the same in all the pictures of its group, and it is worth it."""
    rng = default_rng(6)
    for count, rows, cols, channels in ((13, 24, 40, 1), (8, 18, 30, 3), (2, 7, 11, 3), (64, 12, 20, 1), (150, 9, 20, 3)):
        kinds, colors = (arange(rows) % 3).repeat(cols), rng.random((12, channels)).astype("float32")
        back, square = rng.integers(0, 12, rows * cols), zeros((count, rows, cols), dtype=int)
        for k in range(count):
            square[k, 2:6, k % cols:k % cols + 4] = 1 + k % 11
        owner = where(square.reshape(count, -1) > 0, square.reshape(count, -1), back)
        values = (colors[owner] + rng.normal(0, 0.01, (count, rows * cols, channels))).astype("float32")
        values[:, :5] = 0  # some blank pixels
        for steady in (0.004, 0.03, 0.1, 0.25):
            label = f"{count} of {cols}x{rows}, {channels} channels, steady {steady}"
            sizes, shows, owner, paints = _plan(values, ones(count, dtype="float32"), colors, steady, kinds, True, False)
            check((owner[:, :5] == -1).all(), f"{label}: something in a blank pixel")
            check([paint.shape for paint in paints] == [(math.ceil(count / 2 ** k), 12, channels) for k in range(len(paints))], f"{label}: {[paint.shape for paint in paints]}")
            first, place = arange(count)[:, None] >> sizes << sizes, arange(rows * cols)
            for what, name in ((sizes, "size"), (shows, "picture"), (owner, "color")):
                check((what == what[first, place]).all(), f"{label}: the {name} changes in a group")
            check(((shows >= first) & (shows < first + 2 ** sizes)).all(), f"{label}: it shows a picture of another group")
            got = cost_of(values, colors, kinds, steady, sizes, shows, owner)
            near = ((values[:, :, None] - colors) ** 2).mean(3).argmin(2)
            near[:, :5] = -1
            top, still = len(paints) - 1, near[count // 2][None].repeat(count, 0)
            for other, name in (((0 * sizes, shows, near), "each picture on its own"), ((0 * sizes + top, shows, still), "all of them together")):
                check(got <= 1.02 * cost_of(values, colors, kinds, steady, *other), f"{label}: {name} is better")
    # A color that is free is the average of what it draws, in each group
    values = zeros((8, 600, 3), dtype="float32") + 0.5
    values[:4, :300], values[4:, 300:] = 0.3, 0.8
    given = array([[0.2] * 3, [0.6] * 3, [0.7] * 3], dtype="float32")
    sizes, _, owner, paints = _plan(values, ones(8, dtype="float32"), given, 0.03, zeros(600, dtype=int), True, True)
    check((sizes == 2).all() and sorted(paints[2][0, k, 0].round(3) for k in set(owner[0])) == [0.3, 0.5] and sorted(paints[2][1, k, 0].round(3) for k in set(owner[4])) == [0.5, 0.8],
          f"the colors of two groups: {paints[2].round(3).tolist()}")


def test_steady():
    """A noisy video of a square over a background: the background stays still, and the square keeps its place."""
    rng, pictures = default_rng(6), []
    for k in range(10):
        values = 100 + rng.uniform(-4, 4, (36, 60))
        values[8:20, 5 * k:5 * k + 12] = 255
        pictures.append(image(values.round()))
    still, _ = animation_to_pixels(pictures, 60, 36, dither=False)
    moving, _ = animation_to_pixels(pictures, 60, 36, dither=False, steady=0)
    square = [flatnonzero(light(picture)[12] > 0.9).tolist() for picture in still]
    check(square == [list(range(5 * k, 5 * k + 12)) for k in range(10)], f"the square is at {square}")
    check(len({picture.fills[24:].tobytes() for picture in still}) == 1, "the background is still")
    size = lambda frames: sum(len(text) for text, *_ in {layer for layers in shared_layers(frames) for layer in layers})
    check(size(still) < 0.75 * size(moving), f"{size(still)} characters, and {size(moving)} with steady=0")
    # A few pixels of another color are worth its signs if they last, and not in two pictures
    dots = zeros((60, 60, 3)) + array([200, 0, 0])
    dots[::30, ::20] = [0, 200, 0]
    clips = [image(clip(dots + rng.integers(-1, 2, dots.shape), 0, 255), "RGB") for _ in range(16)]
    for count in (2, 16):
        frames, _ = animation_to_pixels(clips[:count], 60, 60, colors=["FF0000", "00FF00"], steady=0.25)
        used = {color for layers in shared_layers(frames) for _, color, _ in layers}
        check(len({picture.fills.tobytes() for picture in frames}) == 1 and len(used) == 1 + (count > 2), f"{count} pictures of red with green dots: {used}")
    # The same with colors, and more of it takes fewer of them
    clips = [image(array(picture)[..., None] * array([1, 0.6 + 0.03 * k, 0.3]), "RGB") for k, picture in enumerate(pictures)]
    made = [animation_to_pixels(clips, 60, 36, colors=12, steady=steady)[0] for steady in (0.01, 0.05, 0.2)]
    signs = [len({layer for layers in shared_layers(frames) for layer in layers}) for frames in made]
    check(signs[0] > signs[1] > 2 * signs[2] and size(made[0]) > size(made[1]) > size(made[2]), f"signs with more and more steady: {signs}")
    off = [abs(array([look(picture) for picture in frames]) - array([array(clip_) for clip_ in clips]) / 255).mean() for frames in made]
    check(off[0] < off[1] < off[2] < 0.06, f"and how far it looks from the video: {off}")
    # Each picture is drawn whole, also if it is changed by hand later, or if only some of them are used
    frames = made[1]
    changed = PixelPicture(frames[4].fills.copy(), frames[4].colors, frames[4].owner, True, frames[4].group)
    changed.fills[:20, :30] = 0
    for some in (frames, frames[3:6], [*frames[:4], changed, *frames[5:]], [frames[0], PixelPicture(frames[1].fills, frames[1].colors, frames[1].owner, True)]):
        for picture, layers in zip(some, shared_layers(some)):
            check_picture(picture, layers, (0, 0), f"{len(some)} pictures in groups")
    check(all(len(picture.colors) == len(set(picture.colors)) and set(picture.owner[picture.fills > 0]) == set(range(len(picture.colors))) for picture in frames), "only the colors that it uses")
    # A picture that stays for longer is worth more signs, and one that doesn't move keeps its colors
    photo = image(clip(rng.random((6, 10, 3)).repeat(6, 0).repeat(6, 1) * 200 + rng.integers(0, 50, (36, 60, 3)), 0, 255), "RGB")
    once, longer = (len(animation_to_pixels([photo] * count + [clips[0]], 60, 36, colors=32, steady=0.05)[0][0].colors) for count in (1, 20))
    alone = len(animation_to_pixels(photo, 60, 36, colors=32)[0][0].colors)
    check(once < 0.8 * longer and alone > 28, f"{once} colors in a frame, {longer} in 20 and {alone} if it is alone")


def test_tv():
    rng = random.Random(3)
    for rows, cols, solid in ((36, 64, False), (5, 3, False), (5, 3, True), (30, 17, True), (70, 104, False), (41, 90, True)):
        (width, height), classes = (SOLID_BLOCKS, 3) if solid else (PIXEL_BLOCKS, 6)
        frames = [random_picture(rows, cols, ["FFFFFF", "606060"], 0.4, rng, solid) for _ in range(3)]
        for options in ({}, {"doglitchweld": False}, {"switch": False, "feet": False}):
            label, bp, pos = f"{cols}x{rows} {options}", Blueprint(), Pos(3, 5, 20)
            tv = sign_video(bp, [frames[0], frames[1], frames[0], frames[2]], pos=pos, frame_ticks=3, **options)
            parts, weld = bp.bodies[0].childs, options.get("doglitchweld", True)
            (screen, side, *others, back), feet = tv.screen[:6], tv.screen[6:]
            check(all(abs(p.xaxis) != abs(p.zaxis) for p in parts), f"{label}: valid rotations")
            # The picture is over the screen, with a margin and nothing in front, right on its surface
            signs = list({builtins.id(s): s for frame in tv.frames for s in frame}.values())
            spot = signs[0].pos
            check(len(signs) == 3 * 2 * classes or rows < 6 and len(signs) <= 3 * 2 * rows, f"{label}: {len(signs)} signs")
            check({s.pos.y for s in signs} == {screen.pos.y + 1}, f"{label}: the text isn't on the surface of the screen")
            middle = screen.pos.x + screen.bounds.x / 2, screen.pos.z + screen.bounds.z / 2
            check(abs(middle[0] - pos.x - 1.5) <= 0.5 and abs(middle[1] - pos.z - 1) <= 0.5, f"{label}: the screen is off its place, at {middle}")
            for frame, made in zip((frames[0], frames[1], frames[0], frames[2]), tv.frames):
                layers = [(s.text, s.color, (s.pos.x + 1.5, s.pos.z + 1)) for s in made]
                check_picture(frame, layers, middle, label)
            margin = screen.bounds.x - cols * width, screen.bounds.z - rows * height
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
            # Its back is flat, and with it nothing falls off without the lift
            check(cells_of(back) == {(x, pos.y, z) for block in [screen, side, *others] for x, _, z in cells_of(block)}, f"{label}: the back is {back}")
            check(not loose(parts), f"{label}: {len(loose(parts))} parts fall off without the lift")
            # It stands on its feet, which are as high as enable, at both ends, and stick out the same at the front and the back
            check(len(feet) == (2 if options.get("feet", True) else 0), f"{label}: {len(feet)} feet")
            for foot, end in zip(feet, (side.pos.x, back.pos.x + back.bounds.x - 1)):
                check({(a, c) for a, _, c in cells_of(foot)} == {(end, z)} and foot.pos.y + foot.bounds.y / 2 == pos.y - 0.5
                      and foot.bounds.y >= max(3, back.bounds.z / 5), f"{label}: a foot at {foot.pos} of {foot.bounds}")
        # On the ground, for pos=None, and the same otherwise
        there, here = Blueprint(), Blueprint()
        sign_video(there, frames, pos=pos), sign_video(here, frames, pos=None)
        there, here = ([(type(p), p.pos.x, p.pos.y, p.pos.z) for p in bp.bodies[0].childs] for bp in (there, here))
        moved = {(a[1] - b[1], a[2] - b[2], a[3] - b[3]) for a, b in zip(there, here)}
        check(len(moved) == 1 and min(p[1] for p in here) == 0 and min(p[3] for p in here if p[0] is not Switch) == 0,
              f"{cols}x{rows} on the ground: {moved}")
    # From a source: the same frames, and the colors of the blocks
    bp, picture = Blueprint(), image([range(0, 256, 4)] * 36)
    tv = sign_video(bp, [picture, picture.rotate(180)], 32, frame_ticks=5, colors=["FFFFFF", "606060"], steady=0.01, backdrop="101010", bezel="808080")
    check(tv.frame_ticks == 5 and len(tv.frames) == 2 and {s.color for s in tv.frames[0]} == {"FFFFFF", "606060"}, "from pictures")
    check([block.color for block in tv.screen] == ["101010"] + ["808080"] * 7, "colors of the TV")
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


def test_fitted():
    """fit_steady finds the least `steady` with which a video fits in the packet of the game and in a number of signs."""
    module = sys.modules[fit_steady.__module__]
    real, module.packet_size = module.packet_size, lambda text: int(text.split()[0])

    def fitted(size, count=lambda steady: 0, *args, **options):
        """What fit_steady does for TVs of a size and a count of signs, both given as functions of steady: (size, signs,
        steady) of the one that it gives, and the ones that it tries."""
        tries, said = [], []

        def build(steady):
            tries.append(steady)
            return f"{round(size(steady))} " + SHAPEID.Small_Digital_Sign * round(count(steady)), steady
        _, rest, *got = fit_steady(build, *args, report=lambda *what: said.append(what), **options)
        check(said == [(one, round(size(one)), round(count(one))) for one in tries[:-1]], f"it reports {said} after {tries}")
        check(rest == tries[-1] == got[2] and len(tries) <= 8 and max(tries) <= 0.25, f"{got} after {tries}")
        check(round(got[2], 3) == got[2], f"{got[2]} isn't what it prints")
        return *got, tries

    fall = lambda start, slope: lambda steady: start * (0.03 / steady) ** slope * (1 + 0.02 * math.sin(900 * steady))
    nothing = lambda steady: 1000
    for start, slope in ((0.4, 0.5), (1.1, 0.5), (2, 0.3), (2, 1.2), (5, 1.0), (1.02, 0.1), (9, 0.6), (30, 1.8)):
        # The same for both limits: the packet, and the signs
        for most, label in ((MAX_PACKET, "times the packet"), (SMOOTH_SIGNS, "times the signs")):
            taken = fall(start * most, slope)
            of_packet = most == MAX_PACKET
            got = fitted(taken) if of_packet else fitted(nothing, taken, signs=most)
            value, steady, label = got[0 if of_packet else 1], got[2], f"{start} {label}, {slope}"
            if start < 1:
                check(steady == 0.03 and len(got[3]) == 1, f"{label}: as good as it can be")
            elif taken(0.25) < most:
                check(0.85 * most < value <= most, f"{label}: {value / most:.3f} of it after {got[3]}")
            else:
                check(steady == 0.25, f"{label}: it stops at {steady}")
    # Nothing counts the signs without a limit for them, and a given steady is left as it is
    check(fitted(nothing, lambda steady: 9000)[2] == 0.03, "signs without a limit")
    for given in (0.07, 0):
        check(fitted(lambda steady: 9 * MAX_PACKET, lambda steady: 9000, given, signs=SMOOTH_SIGNS)[:3] == (9 * MAX_PACKET, 9000, given), f"{given}, a given one, is left as it is")
    # Numbers that hardly fall until they do: it gets there in a few tries too, or to the end
    for over, edge in ((1.001, 0.06), (1.02, 0.11), (1.01, 0.2), (1.1, 0.247), (1.001, 1)):
        got = fitted(nothing, lambda steady: 2000 * (over if steady < edge else 0.9), signs=SMOOTH_SIGNS)
        check(edge <= got[2] < 1.8 * edge if edge < 1 else got[2] == 0.25, f"{over} times the signs up to {edge}: {got}")
    half = fitted(fall(MAX_PACKET, 0.7), limit=MAX_PACKET // 2)[0]
    check(0.4 * MAX_PACKET < half <= MAX_PACKET // 2, f"with half the limit it takes {half / MAX_PACKET:.2f} of the packet")
    # With both, the one that asks for more rules: here the packet, here the signs, and here first one and then the other
    for size, signs, rules in ((fall(3 * MAX_PACKET, 0.8), fall(2500, 0.8), 0), (fall(1.2 * MAX_PACKET, 0.8), fall(6000, 0.8), 1),
                               (fall(2 * MAX_PACKET, 2), fall(3000, 0.4), 1)):
        *got, tries = fitted(size, signs, signs=SMOOTH_SIGNS)
        taken = got[0] / MAX_PACKET, got[1] / SMOOTH_SIGNS
        check(max(taken) <= 1 and taken[rules] > 0.85 and max(taken) == taken[rules], f"both limits: {taken} of them after {tries}")
    # Signs that fall faster and faster, as those of a ball that is no longer worth drawing (measured on a video), and
    # sizes that go down in a step, so nothing is close to the limit
    measured = {0.03: 4957, 0.048: 4274, 0.069: 3360, 0.091: 2787, 0.109: 2111, 0.131: 1021, 0.144: 494, 0.158: 107, 0.25: 84}
    ball = lambda steady: math.exp(interp(math.log(steady), log(list(measured)), log(list(measured.values()))))
    for most in (500, 1000, 1500, 2000, 2500, 3000, 4000):
        got = fitted(nothing, ball, signs=most)
        check(0.8 * most < got[1] <= most, f"a ball: {got[1]} signs of {most} after {got[3]}")
    for edge in (0.0405, 0.0555, 0.0705, 0.0905, 0.1205, 0.1805, 0.2305):
        got = fitted(lambda steady: MAX_PACKET * (2 if steady < edge else 0.5))
        check(got[0] == 0.5 * MAX_PACKET and edge < got[2] == min(value for value in got[3] if value > edge), f"a step at {edge}: {got}")
    module.packet_size = real

    # A real one, as a Blueprint and as its JSON: the signs are all the ones that it has
    rng = random.Random(2)
    pictures = [image([[rng.randrange(256) if x // 20 == k else 90 + x for x in range(120)] for _ in range(72)]) for k in range(6)]
    count = lambda bp: sum(isinstance(part, SmallDigitalSign) for part in bp.all_parts())
    for dump in (lambda bp: bp, dump_string_from_blueprint):
        def build(steady):
            bp = Blueprint()
            sign_video(bp, pictures, 60, steady=steady, colors=8)
            return dump(bp), bp
        free, most = fit_steady(build), 60
        got = fit_steady(build, signs=most)
        check(free[3] == count(free[1]) > most >= got[3] == count(got[1]) and got[4] > free[4] == 0.03 and got[2] == packet_size(got[1]),
              f"a real one: from {free[2:]} to {got[2:]}")


if __name__ == "__main__":
    for test in (test_fills, test_place, test_long, test_light, test_colors, test_sources, test_layers, test_shared, test_parts,
                 test_plan, test_steady, test_tv, test_play, test_fitted):
        before = len(failures)
        test()
        print(f"{test.__name__}: {'OK' if len(failures) == before else 'FAILED'}")
    print("ALL OK" if not failures else "\n".join(["FAILURES:"] + failures[:40]))
