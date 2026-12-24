"""Pictures and videos for Digital Signs made of small square pixels with different fills: smooth grays.

In sign_grid, a cell of a picture is a character, 27x67 px of the font. A pixel here is 12 px wide and a sixth of a
line tall, 11.2 px, so 13.5 of them take the place of a cell. It works because of what signs do with text, seen in
game with the small letters of sign_character_screen:

- Fills. Combining marks take no width, so several of them can go over one blank, and each one draws its part of the
  pixel. PIXEL_FILLS has the marks of 13 fills, up to 4 each, which grow from a thin line to a nearly solid square.
  The game cuts every character at about half of its alpha instead of blending its soft edges, so a fill gives the
  light of the area that its marks cover together, however much they overlap.
  How bright each one looks was measured on a screenshot of the test card of demo_sign_video.py.
- Columns. The blanks of 12, 24 and 48 px are 1, 2 and 4 pixels wide. A text with only blanks and marks has no width
  for the game when it centers it, so every line starts right at the center of its sign, whatever it draws.
- Rows. A sign draws one of every 6 rows, a line of text each. 6 signs, moved by sixths of a line with empty lines and
  up to a block up or down (sign_grid._raised), draw all of them.

So a picture takes 6 signs for each color of its text, whatever its size, and each frame of a video as many.

Grays. The lightest fill looks 35% as bright as the fullest one, and between it and black there is nothing. Two ways
around it, which go together by default:
- Another text color, darker, for the shadows: with white and a dark gray (GRAYS) there are 13 grays, down to 17% as
  bright.
- `dither`: tones in between two fills mix pixels of both (a 4x4 ordered pattern), and the darkest ones, pixels of the
  lightest fill with blank ones.
Both ways, a picture looks as bright as it is on a screen (`gamma` makes it lighter or darker).

Videos. The game doesn't place a blueprint that takes more than 512 KB to send ("Sending packet is too large", in its
console), and nearly all of that is text, about a byte for each pixel. So frames share what they have in common, in
signs that stay on for all of them (shared_layers), and what barely changes in a few frames is left still (`steady`).
"""
import math
from dataclasses import dataclass

from numpy import (add, arange, array, asarray, flatnonzero, float32, interp, logical_and, logical_or, maximum, minimum,
                   ndarray, ones, repeat, searchsorted, stack, tile, where, zeros)

from .sign_grid import (_BLACK, _LINE_MIDDLE, _SAME_COLOR, GRID_RAMP, LINE_PX, PX_BLOCKS, _blanks, _full_bright,
                        _palette, _raised, _rgb, _sampled, _small)

__all__ = ["PIXEL_PX", "PIXEL_BLOCKS", "PIXEL_FILLS", "GRAYS", "PixelPicture", "shared_layers", "image_to_pixels",
           "animation_to_pixels"]

PIXEL_PX = 12, LINE_PX / 6  # width and height of a pixel in px of the font
PIXEL_BLOCKS = tuple(px * PX_BLOCKS["small"] for px in PIXEL_PX)  # 0.108 x 0.100 blocks, always in the small font
_ASPECT = PIXEL_PX[1] / PIXEL_PX[0]
# (how bright it looks next to the fullest one, 0-1; its marks), from blank to the fullest, which covers 91% of the
# pixel. Found by a search over the font for fills that are as round and as symmetric as they can be, so a gradient
# doesn't change its texture. The brightness is the one of a TV that takes most of the screen, 1.06 px of it for a px of
# the font (measured, but the 9th, which is from the font). The game smooths edges in the values of the screen, not in
# light, so the thinner fills look a bit darker from further away (29% the first one at half that size), and lighter
# from closer (40% at 2.5 times as big)
PIXEL_FILLS = ((0.0, ""), (0.35, "\u1dc2"), (0.46, "\u0329"), (0.52, "\u0329\u034e"), (0.575, "\u0353"),
               (0.64, "\u031e\u0353"), (0.67, "\u0353\u0359"), (0.705, "\u031f\u0353\u0359"),
               (0.75, "\u0318\u0319\u031f"), (0.815, "\u031d\u031e\u031f\u0328"), (0.845, "\u0316\u0325\u0327"),
               (0.905, "\u031d\u0325\u0348"), (0.945, "\u0325\u0327\u0345\u0348"), (1.0, "\u0319\u0327\u0328\u1ab8"))
GRAYS = ["FFFFFF", "606060"]  # the colors of the text by default: white, and a dark gray for the shadows
_STEP = 0.05  # a tone closer than this to the one before is left out: it would hardly look smoother, and the fewer
              # different pixels there are, the more a text repeats and the smaller a blueprint is
_PART = 6, 10  # rows and columns of the parts of a picture that frames can share: a piece of a line in each sign
_WORTH = 24    # parts that don't have to be drawn again, at least, for some frames to get signs for what they share
_STEADY = 0.05
_MARKS_MIDDLE = -5.9  # px from the baseline up to the middle of the pixel that the marks fill
_SMALL_FONT = 240     # a text at least this wide, in px, blanks included, is always in the small font of a Small sign
_EYE = 2.2            # light is what the eye sees to this power, more or less
_BAYER = (array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]) + 0.5) / 16
# How bright the game shows a paint color on a text, 0-255 per channel: measured on screenshots with 14 grays, from 84
# up, and 6 colors
_PAINT, _SHOWN = (0, 10, 16, 32, 45, 62, 84, 96, 109, 122, 135, 153, 172, 190, 216, 255), \
                 (0, 2, 16, 45, 63, 87, 111, 124, 138, 150, 162, 178, 195, 210, 231, 255)


@dataclass(eq=False)
class PixelPicture:
    """A picture as pixels with fills, from image_to_pixels or animation_to_pixels. sign_animation and sign_video take
    it as a frame. It can also be made or changed by hand."""
    fills: ndarray  # [row, column]: the fill of each pixel, its place in PIXEL_FILLS (0: blank)
    colors: list    # the colors of its texts, hex
    owner: ndarray | None = None  # [row, column]: the color of each pixel, its place in colors (None: all, the first)

    @property
    def blocks(self) -> tuple[float, float]:
        """Its size in blocks: (width, height)."""
        rows, cols = self.fills.shape
        return cols * PIXEL_BLOCKS[0], rows * PIXEL_BLOCKS[1]

    def layers(self, offset: tuple[float, float] | None = None) -> list[tuple]:
        """The Small signs that draw it: [(text, color, (blocks right, blocks up))], up to 6 per color. The last item is
        how far each one goes from where the picture is wanted, the center of a Small sign: they stand together on its
        left. offset: how far the center of the picture is from that of the signs, (blocks right, blocks up), to put
        them somewhere else; then they only move up or down."""
        if offset is None:
            left = math.ceil(self.blocks[0] / 2 + 1.7)  # they are 3 blocks wide, and end just before the picture
            return [(text, color, (right - left, up)) for text, color, (right, up) in self.layers((left, 0))]
        (rows, cols), (width, height), px = self.fills.shape, PIXEL_PX, PX_BLOCKS["small"]
        lines = math.ceil(rows / 6)
        # From the center of the signs to the middle of the first column, in px, and how much to raise the text with
        # rows 0, 6, 12... so that they are in place, in sixths of a line (each one of the others goes one lower)
        first = round(offset[0] / px - (cols - 1) / 2 * width)
        if first < 20:  # blanks can't be narrower and exact
            raise ValueError("the picture has to be on the right of its signs: a bigger offset is needed")
        raise_first = round((offset[1] / px + _LINE_MIDDLE - _MARKS_MIDDLE) / height + (rows - 1) / 2 - 3 * (lines - 1))
        made = []
        for k, color in enumerate(self.colors):
            mine = self.fills if self.owner is None else where(self.owner == k, self.fills, 0)
            for phase in range(min(6, rows)):
                text, pens = [""] * lines, [0] * lines
                for n, row in enumerate(mine[phase::6]):
                    for x in flatnonzero(row).tolist():
                        at = first + x * width
                        text[n] += _blanks(at - pens[n]) + PIXEL_FILLS[row[x]][1]
                        pens[n] = at
                widest = max(pens)
                if widest:
                    if widest < _SMALL_FONT:
                        text[pens.index(widest)] += _blanks(_SMALL_FONT - widest)
                    up, text = _raised(raise_first - phase, "\n".join(text))
                    made.append((text, color, (0, up)))
        return made


def _by_parts(how, values):
    """For each part of the pictures, how.reduce() of what `values`, [picture, row, column], has in it."""
    rows, cols = (arange(0, size, step) for size, step in zip(values.shape[1:], _PART))
    return how.reduceat(how.reduceat(values, rows, 1), cols, 2)


def _whole(parts, shape):
    """A value for each part, [..., part row, part column], as one for each pixel, [..., row, column]."""
    return repeat(repeat(parts, _PART[0], -2)[..., :shape[0], :], _PART[1], -1)[..., :shape[1]]


def shared_layers(frames, offset: tuple[float, float] | None = None) -> list[list[tuple]]:
    """For each frame of a video, a PixelPicture, the signs that draw it, as in PixelPicture.layers. What 2, 4, 8...
    pictures in a row have in common goes in signs of their own, the same for all of them, and only the rest is in the
    ones of each picture: a part of 10x6 pixels that stays the same for a while is written once instead of in every frame.
    Pictures that come back later bring their signs with them."""
    pictures = list({id(frame): frame for frame in frames}.values())
    layers = {id(picture): [] for picture in pictures}
    colors = list(dict.fromkeys(color for picture in pictures for color in picture.colors))
    if len({picture.fills.shape for picture in pictures}) == 1:
        shape = pictures[0].fills.shape
        fills = stack([picture.fills for picture in pictures])
        owner = stack([array([colors.index(color) for color in picture.colors])[
            zeros(shape, dtype=int) if picture.owner is None else picture.owner] for picture in pictures])
        same = (fills[1:] == fills[:-1]) & (owner[1:] == owner[:-1])
        same = _by_parts(logical_and, same)  # [n, part]: it is the same in pictures n and n + 1
        left = _by_parts(logical_or, fills > 0)  # what isn't in any sign yet
        span = 2 ** math.ceil(math.log2(len(pictures)))
        while span > 1:
            for first in range(0, len(pictures) - 1, span):
                common = left[first] & same[first:first + span - 1].all(0)
                if common.sum() * (len(pictures[first:first + span]) - 1) >= _WORTH:
                    drawn = where(_whole(common, shape), fills[first], 0)
                    made = PixelPicture(drawn, colors, owner[first]).layers(offset)
                    for picture in pictures[first:first + span]:
                        layers[id(picture)] += made
                    left[first:first + span] &= ~common
            span //= 2
        pictures = [PixelPicture(where(_whole(rest, shape), fills[n], 0), colors, owner[n]) for n, rest in enumerate(left)]
    for made, picture in zip(layers.values(), pictures):
        made += picture.layers(offset)
    return [layers[id(frame)] for frame in frames]


def _shown(color):
    """The brightest channel of a paint color as the game shows it on a text, 0-1."""
    return float(interp(max(_rgb(color)), _PAINT, _SHOWN)) / 255


def _paint(color):
    """The paint for the game to show a color."""
    return "".join(f"{round(float(interp(c, _SHOWN, _PAINT))):02X}" for c in _rgb(color))


def _hues(colors):
    """The colors by hue: [(the hue at full brightness, brightness of what its texts can draw, their colors, their
    fills)]. The last three go together, from blank to the brightest; the brightness is what the eye sees, 0-1. The
    same hue lighter and darker makes one ramp: the lighter color starts where the darker one ends, as the fuller a
    pixel is, the smoother it looks."""
    hues = []
    for k in sorted(range(len(colors)), key=lambda k: _shown(colors[k])):
        full, shown = _full_bright(_rgb(colors[k])), _shown(colors[k])
        same = (hue for hue in hues if sum((a - b) ** 2 for a, b in zip(full, hue[0])) < _SAME_COLOR ** 2)
        hue = next(same, None)
        if hue is None:
            hues.append(hue := [full, [(0.0, 0, 0)], None])
        for fill, (bright, _) in enumerate(PIXEL_FILLS):
            if shown * bright >= hue[1][-1][0] + _STEP:
                hue[1].append((shown * bright, k, fill))
        hue[2] = shown, k, len(PIXEL_FILLS) - 1
    for _, ramp, brightest in hues:  # it is always there, instead of the one before if they are too close
        if ramp[-1] != brightest:
            ramp[max(1, len(ramp) - 1):] = [brightest]
    return [(full, *map(array, zip(*ramp))) for full, ramp, _ in hues]


def _picked(wanted, tones, dither):
    """The place in `tones` (rising, from 0) of each pixel that should look as bright as `wanted`. With dither, a mix of
    the two tones around each brightness gives its light; without it, the nearest one."""
    above = searchsorted(tones, wanted, side="right").clip(1, len(tones) - 1)
    low, high = tones[above - 1], tones[above]
    if dither:
        rows, cols = wanted.shape
        limit = tile(_BAYER, (rows // 4 + 1, cols // 4 + 1))[:rows, :cols]
        return where(wanted ** _EYE - low ** _EYE > limit * (high ** _EYE - low ** _EYE), above, above - 1)
    return where(wanted > (low + high) / 2, above, above - 1)


def _still(values, most, black):
    """The values, 0-1, of the pictures of a video, [picture, row, column] or with their channels last, with every part
    left still for as long as it barely changes: 2, 4, 8... pictures in a row (as in shared_layers) take their average
    if none of them is further than `most` from it: that is for a whole part, and 2.5 times as much for one pixel."""
    still, shape = values.copy(), values.shape[1:3]
    low = high = maximum(values, black)  # what is darker is blank anyway
    total, count, span = values, ones(len(values), dtype=float32), 1
    pixels = _by_parts(add, ones((1, *shape), dtype=float32))
    while len(low) > 1:
        groups, span = arange(0, len(low), 2), span * 2
        low, high = minimum.reduceat(low, groups), maximum.reduceat(high, groups)
        total, count = add.reduceat(total, groups), add.reduceat(count, groups)
        for n, first in enumerate(range(0, len(values), span)):
            average = total[n] / count[n]
            off = maximum(high[n] - maximum(average, black), maximum(average, black) - low[n])[None]
            off = off if values.ndim == 3 else off.max(3)
            calm = (_by_parts(add, off ** 2) / pixels <= most ** 2) & (_by_parts(maximum, off) <= 2.5 * most)
            here = _whole(calm[0], shape)
            still[first:first + span, here] = average[here]
    return still


def _pixel_pictures(images, colors, gamma, black, dither, invert, steady=0):
    """A PixelPicture for each picture, already at its size in pixels, in the order they show. All of them share their
    colors."""
    if isinstance(colors, int):
        colors = [_paint(color) for color in _palette(images, colors, GRID_RAMP, black)]
    colors = [color.lstrip("#").upper() for color in (GRAYS if colors is None else colors)]
    colors = [color for color in dict.fromkeys(colors) if max(_rgb(color))] or GRAYS[:1]  # black is left blank
    hues = _hues(colors)
    gray = len(hues) == 1
    pictures = stack([asarray(image.convert("L" if gray else "RGB"), dtype=float32) for image in images]) / 255
    pictures = 1 - pictures if invert else pictures
    made = []
    for values in _still(pictures, steady, black) if steady else pictures:
        bright = values if gray else values.max(2)
        fills, owner = zeros(bright.shape, dtype=int), zeros(bright.shape, dtype=int)
        if len(hues) > 1:  # each pixel takes the color whose hue is nearest to its own
            full = values / where(bright > 0, bright, 1)[..., None]
            nearest = stack([((full - array(hue) / 255) ** 2).sum(2) for hue, *_ in hues]).argmin(0)
        for n, (_, tones, tone_colors, tone_fills) in enumerate(hues):
            picked = _picked(bright ** (gamma / _EYE) * tones[-1], tones, dither)
            here = (bright >= black) & (picked > 0) & (len(hues) == 1 or nearest == n)
            fills[here], owner[here] = tone_fills[picked[here]], tone_colors[picked[here]]
        made.append(PixelPicture(fills, colors, owner if len(colors) > 1 else None))
    return made


def image_to_pixels(image, cols: int, rows: int | None = None, *, colors=None, gamma: float = _EYE,
                    black: float = _BLACK, dither: bool = True, invert: bool = False) -> PixelPicture:
    """A picture (a path or a PIL image; needs Pillow) as pixels, `cols` of them wide. `rows` keeps its proportions when
    left out (pixels are nearly square: 0.108 x 0.100 blocks).

    colors: the text colors, hex, 6 signs each. None: white and a dark gray, GRAYS. ["FFFFFF"], only white, takes half
        the signs. A number picks that many from the picture. A pixel takes the color with the nearest hue, and its
        brightness picks the fill, and also the color if the same hue is there lighter and darker.
    gamma: how a value from 0 to 1 of the picture becomes light: value ** gamma. 2.2 is the light it has on a screen,
        and a lower one makes it lighter, to see better what is dark.
    black: values under it (0-1) are left blank.
    dither: mix two fills for the tones in between. Without it, pixels take the nearest one: flat areas are even, but
        gradients have steps, and what is too dark for the lightest fill is black.
    invert: for dark drawings on a light background."""
    return _pixel_pictures([_small(image, cols, rows, _ASPECT)], colors, gamma, black, dither, invert)[0]


def animation_to_pixels(source, cols: int, rows: int | None = None, *, frame_ticks: int | None = None,
                        start: float = 0.0, duration: float | None = None, max_frames: int | None = None, colors=None,
                        gamma: float = _EYE, black: float = _BLACK, dither: bool = True, invert: bool = False,
                        steady: float = _STEADY) -> tuple[list[PixelPicture], int]:
    """Frames for sign_animation or sign_video from a GIF or a video, or from a list of pictures, one per frame:
    (frames, frame_ticks). source, frame_ticks and the part to use are as in sign_grid.animation_to_grid (a list plays a
    picture every 4 ticks if frame_ticks is left out); the rest, as in image_to_pixels. Frames that repeat are the same
    object.

    steady: how much a part of the picture, 10x6 pixels, can change without being drawn again, 0-1. For as long as it
        changes less, it stays as it is on average, so that frames share it (shared_layers) and the blueprint is
        smaller. With 0, only what doesn't change at all is shared."""
    small, picks, frame_ticks = _sampled(source, cols, rows, _ASPECT, frame_ticks, start, duration, max_frames)
    made = dict(zip(small, _pixel_pictures(list(small.values()), colors, gamma, black, dither, invert, steady)))
    return [made[i] for i in picks], frame_ticks
