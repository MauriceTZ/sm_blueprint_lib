"""Pictures and videos for Digital Signs made of small square pixels, solid or with different fills.

In sign_grid, a cell of a picture is a character, 27x67 px of the font. A pixel here is 12 px wide and a sixth of a
line tall, 11.2 px, so 13.5 of them take the place of a cell. It works because of what signs do with text, seen in
game with the small letters of sign_character_screen:

- Marks. The combining ones take no width, so several of them can go over one blank, and each one draws its part of the
  pixel. The ones that go over a letter cover it all between a few of them (PIXEL_SOLID). The ones that go under it leave
  gaps, and PIXEL_FILLS has the marks of 13 fills, up to 4 each, which grow from a thin line to a nearly solid square.
  The game cuts every character at about half of its alpha instead of blending its soft edges, so a fill gives the
  light of the area that its marks cover together, however much they overlap.
  How bright each one looks was measured on a screenshot of the test card of demo_sign_video.py.
- Columns. The blanks of 12, 24 and 48 px are 1, 2 and 4 pixels wide. A text with only blanks and marks has no width
  for the game when it centers it, so every line starts right at the center of its sign, whatever it draws.
- Rows. A sign draws one of every 6 rows, a line of text each. 6 signs, moved by sixths of a line with empty lines and
  up to a block up or down (sign_grid._raised), draw all of them.

So a picture takes 6 signs for each color of its text, whatever its size, and each frame of a video as many. Only very
long texts are split in more (_LONGEST).

Colors. What is dark can be drawn in two ways, and in both a picture looks as bright as it is on a screen (`gamma` makes
it lighter or darker):
- `solid`: all the pixels are full, in the color closest to their own, so what is dark takes a dark color. It looks
  better, with no gaps at all, and it is what color pictures do by default. But each tone is a color of text, with its
  own signs.
- Fills: a few colors, and what is darker is a thinner pixel of them. From close, the gaps between those can be seen.
  The lightest fill looks 35% as bright as the fullest one, and between it and black there is nothing. Two ways around
  it, which go together by default: a dark gray for the shadows (GRAYS), as the fuller the pixels are, the smoother they
  look, and `dither`: tones in between two fills mix pixels of both (a 4x4 ordered pattern), and the darkest ones, pixels
  of the lightest fill with blank ones. Grays take much fewer signs this way.

Videos. To place a blueprint, the game sends its JSON in one packet, compressed with LZ4, and it doesn't if that takes
more than 512 KB ("Sending packet is too large", in its console). Nearly all of it is the text of the signs, so:
- Parts of the picture, 10x6 pixels, that look alike in 2, 4, 8... frames in a row are drawn once, in signs that stay
  on for all of them (shared_layers). Which ones is a balance: drawing a part again costs text, and leaving it as it is
  makes it differ from the video, more the longer it lasts. `steady` is the price of drawing (_groups).
- In the same way, each part takes the one or two colors that suit it best, and another one only if it makes enough of a
  difference: the signs of a color that few parts use aren't worth it (_colored).
"""
import math
from dataclasses import dataclass
from itertools import accumulate

from numpy import (add, append, arange, array, asarray, clip, concatenate, flatnonzero, float32, full, inf, interp,
                   logical_or, maximum, minimum, moveaxis, ndarray, ones, quantile, repeat, searchsorted, stack, tile,
                   where, zeros)
from numpy.random import default_rng

from .sign_grid import (_BLACK, _LINE_MIDDLE, _SAME_COLOR, LINE_PX, PX_BLOCKS, _blanks, _hex, _raised, _rgb, _sampled,
                        _small)

__all__ = ["PIXEL_PX", "PIXEL_BLOCKS", "PIXEL_FILLS", "PIXEL_SOLID", "GRAYS", "PixelPicture", "shared_layers",
           "image_to_pixels", "animation_to_pixels"]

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
PIXEL_SOLID = "\u030a\u030d\u030e\u0364\u1ddf"  # the marks that cover a whole pixel
GRAYS = ["FFFFFF", "606060"]  # the colors of the text by default: white, and a dark gray for the shadows
_SOLID_GRAYS = 8  # and how many grays are picked if the pixels are solid
_STEP = 0.08  # the shades of a color are at least this far apart: the fewer different pixels there are, the more a text
              # repeats and the smaller a blueprint is, and dither makes up for the ones in between
_PART = 6, 10  # rows and columns of the parts of a picture that frames can share: a piece of a line in each sign
_WORTH = 24    # parts that don't have to be drawn again, at least, for some frames to get signs for what they share
_STEADY = 0.03
# What the rest takes in the packet, as many times as drawing a part (_groups and _colored). Tried on 4 videos: these
# give the least error for their size
_SIGNS = 16    # the signs of a group of frames
_COLOR = 4     # the signs of one more color in a group
_SECOND = 0.3  # one more color in a part
_AREA = 3      # and how much worse an error looks when it covers an area than when it changes from pixel to pixel
_MARKS_MIDDLE = -5.9   # px from the baseline up to the middle of the pixel that the marks of PIXEL_FILLS fill
_SOLID_MIDDLE = 34.1   # and the ones of PIXEL_SOLID
_SMALL_FONT = 240     # a text at least this wide, in px, blanks included, is always in the small font of a Small sign
_LONGEST = 8000       # characters in a sign, and the lines that don't fit go in another one: the longest texts tried in
                      # game, of 6600, work, and past that there could be a limit, like 8192
_EYE = 2.2            # light is what the eye sees to this power, more or less
_LUMA = array([[0.299], [0.587], [0.114]], dtype=float32)  # of a color, as Pillow does it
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
    solid: bool = False  # all the pixels that aren't blank are full, whatever their fill, with no gaps between them

    @property
    def blocks(self) -> tuple[float, float]:
        """Its size in blocks: (width, height)."""
        rows, cols = self.fills.shape
        return cols * PIXEL_BLOCKS[0], rows * PIXEL_BLOCKS[1]

    def layers(self, offset: tuple[float, float] | None = None) -> list[tuple]:
        """The Small signs that draw it: [(text, color, (blocks right, blocks up))], up to 6 per color, or more if their
        texts are very long. The last item is how far each one goes from where the picture is wanted, the center of a
        Small sign: they stand together on its left. offset: how far the center of the picture is from that of the
        signs, (blocks right, blocks up), to put them somewhere else; then they only move up or down."""
        if offset is None:
            left = math.ceil(self.blocks[0] / 2 + 1.7)  # they are 3 blocks wide, and end just before the picture
            return [(text, color, (right - left, up)) for text, color, (right, up) in self.layers((left, 0))]
        (rows, cols), (width, height), px = self.fills.shape, PIXEL_PX, PX_BLOCKS["small"]
        marks = [PIXEL_SOLID if self.solid else marks for _, marks in PIXEL_FILLS]
        middle, lines = _SOLID_MIDDLE if self.solid else _MARKS_MIDDLE, math.ceil(rows / 6)
        # From the center of the signs to the middle of the first column, in px, and how much to raise the text with
        # rows 0, 6, 12... so that they are in place, in sixths of a line (each one of the others goes one lower)
        first = round(offset[0] / px - (cols - 1) / 2 * width)
        if first < 20 + width:  # blanks can't be narrower and exact
            raise ValueError("the picture has to be on the right of its signs: a bigger offset is needed")
        raise_first = round((offset[1] / px + _LINE_MIDDLE - middle) / height + (rows - 1) / 2 - 3 * (lines - 1))
        start = _blanks(first - width)  # every line starts the same, up to a pixel before the first one
        made = []
        for k, color in enumerate(self.colors):
            mine = self.fills if self.owner is None else where(self.owner == k, self.fills, 0)
            for phase in range(min(6, rows)):
                text, ends = [""] * lines, [0] * lines
                for n, row in enumerate(mine[phase::6]):
                    at = -1
                    for x in flatnonzero(row).tolist():
                        text[n] += (start if at < 0 else "") + _columns(x - at) + marks[row[x]]
                        at = x
                    ends[n] = first + at * width if at >= 0 else 0
                while any(text):
                    # The lines that fit in a sign, and the rest in another one
                    sizes = accumulate(map(len, text))
                    cut = next((n for n, size in enumerate(sizes) if size > _LONGEST and any(text[:n])), lines)
                    here, widest = text[:cut] + [""] * (lines - cut), max(ends[:cut])
                    if widest < _SMALL_FONT:
                        here[ends.index(widest)] += _blanks(_SMALL_FONT - widest)
                    up, here = _raised(raise_first - phase, "\n".join(here))
                    made.append((here, color, (0, up)))
                    text[:cut], ends[:cut] = [""] * cut, [0] * cut
        return made


def _columns(count):
    """Blank text `count` pixels wide."""
    return "\u2003" * (count // 4) + ("", "\u2005", "\u2002", "\u2002\u2005")[count % 4]


def _split(values):
    """Pictures, [picture, row, column, ...], in parts: [picture, part, pixel, ...]. Past the edges, the last row and
    column repeat."""
    rest = values.shape[3:]
    high, wide = (-(-size // step) for size, step in zip(values.shape[1:], _PART))
    rows, cols = (minimum(arange(count * step), size - 1)
                  for count, step, size in zip((high, wide), _PART, values.shape[1:]))
    values = values[:, rows][:, :, cols].reshape(len(values), high, _PART[0], wide, _PART[1], *rest)
    return moveaxis(values, 2, 3).reshape(len(values), high * wide, _PART[0] * _PART[1], *rest)


def _join(parts, shape):
    """The other way around: [picture, part, pixel] as pictures of `shape`, [picture, row, column]."""
    high, wide = (-(-size // step) for size, step in zip(shape, _PART))
    values = moveaxis(parts.reshape(len(parts), high, wide, *_PART), 3, 2)
    return values.reshape(len(parts), high * _PART[0], wide * _PART[1])[:, :shape[0], :shape[1]]


def shared_layers(frames, offset: tuple[float, float] | None = None) -> list[list[tuple]]:
    """For each frame of a video, a PixelPicture, the signs that draw it, as in PixelPicture.layers. What 2, 4, 8...
    pictures in a row have in common goes in signs of their own, the same for all of them, and only the rest is in the
    ones of each picture: a part of 10x6 pixels that stays the same for a while is written once, not in every frame.
    Pictures that come back later bring their signs with them."""
    pictures = list({id(frame): frame for frame in frames}.values())
    layers = {id(picture): [] for picture in pictures}
    colors = list(dict.fromkeys(color for picture in pictures for color in picture.colors))
    if len({(picture.fills.shape, picture.solid) for picture in pictures}) == 1:
        shape = pictures[0].fills.shape
        fills = _split(stack([picture.fills for picture in pictures]))
        owner = _split(stack([array([colors.index(color) for color in picture.colors])[
            zeros(shape, dtype=int) if picture.owner is None else picture.owner] for picture in pictures]))

        def drawn(n, parts):
            """Only some parts of picture n."""
            some, colored = _join(stack([where(parts[:, None], fills[n], 0), owner[n]]), shape)
            return PixelPicture(some, colors, colored, pictures[0].solid)

        # [n, part]: whether it is the same in pictures n and n + 1, and whether it isn't in any sign yet
        same = ((fills[1:] == fills[:-1]) & (owner[1:] == owner[:-1])).all(2)
        left = (fills > 0).any(2)
        span = 2 ** math.ceil(math.log2(len(pictures)))
        while span > 1:
            for first in range(0, len(pictures) - 1, span):
                common = left[first] & same[first:first + span - 1].all(0)
                if common.sum() * (len(pictures[first:first + span]) - 1) >= _WORTH:
                    made = drawn(first, common).layers(offset)
                    for picture in pictures[first:first + span]:
                        layers[id(picture)] += made
                    left[first:first + span] &= ~common
            span //= 2
        pictures = [drawn(n, rest) for n, rest in enumerate(left)]
    for made, picture in zip(layers.values(), pictures):
        made += picture.layers(offset)
    return [layers[id(frame)] for frame in frames]


def _shown(color):
    """How the game shows a paint color on a text: its channels, 0-1."""
    return interp(_rgb(color), _PAINT, _SHOWN) / 255


def _paint(channels):
    """The paint, hex, for the game to show a color, given as in _shown."""
    return _hex([round(float(c)) for c in interp(asarray(channels) * 255, _SHOWN, _PAINT)])


def _misfit(values, color, solid=False):
    """How bad some values, [..., channel], look when they are drawn with a color, and the shade of it that suits each
    one best, 0-1. What no shade can reach counts, and a bit the grain of the lighter ones: more under the lightest
    fill, where they are loose pixels of it. Solid pixels have no shades but the color itself."""
    if solid:
        return _AREA * ((values - color) ** 2).mean(-1), ones(values.shape[:-1])
    shade = clip(values @ color / (color @ color), 0, 1)
    off = ((values - shade[..., None] * color) ** 2).mean(-1)
    grain = shade * (0.01 * (1 - shade) + 0.12 * maximum(1 - shade / PIXEL_FILLS[1][0], 0))
    return _AREA * off + grain * (color ** 2).mean(), shade


def _best_colors(values, count, black, solid=False):
    """Up to `count` paints to draw some pictures with, [..., channel]. They are found as k-means does: each pixel goes
    to the color that suits it best, or to none if a blank suits it better, and each color moves to the middle of its
    pixels. With fills, as bright as the brightest ones."""
    rng = default_rng(0)
    pixels = values.reshape(-1, values.shape[-1])
    pixels = pixels[pixels.max(1) >= black]
    if not len(pixels):
        return []
    pixels = pixels[rng.choice(len(pixels), min(len(pixels), 20000), replace=False)].astype(float)
    colors = pixels[[pixels.sum(1).argmax()]]
    blank = _misfit(pixels, 0, True)[0] if solid else inf
    off = minimum(blank, _misfit(pixels, colors[0], solid)[0])
    while len(colors) < count and off.sum() > 1e-6 * len(pixels):
        colors = append(colors, pixels[[rng.choice(len(pixels), p=off / off.sum())]], 0)
        off = minimum(off, _misfit(pixels, colors[-1], solid)[0])
    for _ in range(15):
        off, shades = map(array, zip(*(_misfit(pixels, color, solid) for color in colors)))
        nearest = where(off.min(0) < blank, off.argmin(0), -1)
        for k in range(len(colors)):
            mine = pixels[nearest == k]
            if len(mine) and solid:
                colors[k] = mine.mean(0)
            elif len(mine):
                middle = shades[k, nearest == k] @ mine
                middle /= (middle @ middle) ** 0.5
                colors[k] = clip(middle * quantile(mine @ middle, 0.97), 0, 1)
    return [_paint(color) for color in colors]


def _shades(color):
    """The shades that a color (as in _shown) gives, 0-1, from blank to the color itself, and their fills. The lightest
    one is always there, as under it there are only loose pixels."""
    shades = [(1.0, len(PIXEL_FILLS) - 1)]
    for fill in reversed(range(1, len(PIXEL_FILLS))):
        if fill == 1 or (shades[-1][0] - PIXEL_FILLS[fill][0]) * color.max() >= _STEP:
            shades.append((PIXEL_FILLS[fill][0], fill))
    return [array(values) for values in zip((0.0, 0), *reversed(shades))]


def _nearest(wanted, shades, limit):
    """The place in `shades` (rising, from 0) of each pixel that should look as bright as `wanted`. With the `limit` of
    each one to dither, 0-1, a mix of the two around each brightness gives its light; with None, the nearest one."""
    above = searchsorted(shades, wanted, side="right").clip(1, len(shades) - 1)
    low, high = shades[above - 1], shades[above]
    if limit is None:
        return where(wanted > (low + high) / 2, above, above - 1)
    return where(wanted ** _EYE - low ** _EYE > limit * (high ** _EYE - low ** _EYE), above, above - 1)


def _groups(values, price, black):
    """The pictures of a video that share the drawing of some parts: [(the first one, the one after the last, those
    parts)], for 2, 4, 8... pictures in a row and for each one. Every part that isn't blank is once in each picture.

    A part drawn once for several pictures is their average, so the error is what each of them differs from it. For each
    part, every group either draws it or leaves it to its halves, whichever adds up to less error and price. The signs
    of a group cost too, and the parts it draws share that: it is worth joining the groups that draw many."""
    levels = math.ceil(math.log2(len(values)))  # the groups of a level have 2 ** level pictures
    errors, inks = ([[] for _ in range(levels + 1)] for _ in range(2))

    def join(level, last, sums, squares, count, ink):
        """From the groups of a level to the ones of another."""
        for level in range(level + 1, last + 1):
            halves = arange(0, len(count), 2)
            sums, squares, count = (add.reduceat(value, halves) for value in (sums, squares, count))
            ink = logical_or.reduceat(ink, halves)
            errors[level].append(squares - (sums ** 2).sum(2, dtype=float) / count[:, None])
            inks[level].append(ink)
        return sums, squares, count, ink

    rows, cols = (concatenate([[0], arange(size), [size - 1]]) for size in values.shape[1:3])
    # Some pictures at a time, as this takes 12 times their memory
    joined, some = [], min(levels, 6)
    for first in range(0, len(values), 2 ** some):
        these = values[first:first + 2 ** some]
        ink = _split(these).max((2, 3)) >= black
        soft = seen = maximum(these, black)  # what is darker is blank anyway
        for axis, places in ((1, rows), (2, cols)):
            soft = soft.take(places[:-2], axis) + 2 * soft.take(places[1:-1], axis) + soft.take(places[2:], axis)
        # A change from pixel to pixel, like noise, counts the same in both, and one that covers an area, 3 times as
        # much
        sums = _split(concatenate([seen * 0.7 ** 0.5, soft / 16 * (0.3 * 64 / 9) ** 0.5], 3) / values.shape[3] ** 0.5)
        sums = sums.reshape(*sums.shape[:2], -1)
        squares = (sums ** 2).sum(2, dtype=float)
        errors[0].append(zeros(squares.shape))
        inks[0].append(ink)
        joined.append(join(0, some, sums, squares, ones(len(sums)), ink))
    join(some, levels, *map(concatenate, zip(*joined)))
    errors, inks = ([concatenate(level) for level in every] for every in (errors, inks))
    prices = [price] * len(errors)
    for _ in range(4):
        # From one picture up, the least that each part can cost in each group, and if that is drawing it there
        least = prices[0] * inks[0]
        here = [full(least.shape, True)]
        for error, ink, one in zip(errors[1:], inks[1:], prices[1:]):
            apart, together = add.reduceat(least, arange(0, len(least), 2)), error + one * ink
            here.append(together <= apart)
            least = minimum(apart, together)
        # From all of them down, where that leaves each part
        left = full((1, least.shape[1]), True)
        for level in reversed(range(len(here))):
            here[level], left = here[level] & left, left & ~here[level]
            left = repeat(left, 2, 0)[:len(here[level - 1])]
        here = [parts & ink for parts, ink in zip(here, inks)]
        prices = [price * (1 + _SIGNS / (1 + parts.sum(1, keepdims=True))) for parts in here]
    return [(n << level, min((n + 1) << level, len(values)), flatnonzero(here[level][n]))
            for level in reversed(range(len(here))) for n in flatnonzero(here[level].any(1))]


def _colored(values, colors, price, solid=False):
    """Which color draws each pixel of the parts of a group of pictures, [part, pixel, channel], or -1 for the ones that
    are better blank: solid ones don't get darker than their color. A part takes the one that suits it best, and others
    if they make up for their price. The signs of each color cost too, and the parts that take it share that, so the
    ones that few would take are left out."""
    kinds, parts = arange(len(colors)), arange(len(values))
    blank = _misfit(values, 0, True)[0] if solid else inf
    off = minimum(blank, stack([_misfit(values, color, solid)[0] for color in colors]))
    signs = full((len(kinds), 1), price)
    for _ in range(4):
        taken = zeros((len(kinds), len(parts)), dtype=bool)
        taken[(off.sum(2) + signs).argmin(0), parts] = True
        while True:
            best = where(taken[..., None], off, inf).min(0)
            gain = where(taken, -inf, maximum(best - off, 0).sum(2) - signs - _SECOND * price)
            better = gain.max(0) > 1e-6
            if not better.any():
                break
            taken[gain.argmax(0)[better], parts[better]] = True
        used = taken.any(1)
        kinds, off, taken = kinds[used], off[used], taken[used]
        signs = _COLOR * price / (1 + taken.sum(1, keepdims=True))
    off = where(taken[..., None], off, inf)
    return where(off.min(0) < blank, kinds[off.argmin(0)], -1)


def _pixel_pictures(images, colors, gamma, black, dither, invert, solid=None, steady=0.0):
    """A PixelPicture for each picture, already at its size in pixels, in the order they show. All of them share their
    colors."""
    def read(mode):
        values = stack([asarray(image.convert(mode), dtype=float32) for image in images])
        values /= 255
        if invert:
            values = 1 - values
        values **= gamma / _EYE
        return values.reshape(*values.shape[:3], -1)

    if solid is None:
        solid = isinstance(colors, int)
    if solid and colors is None:
        images, colors = [image.convert("L").convert("RGB") for image in images], _SOLID_GRAYS
    black, top, values = black ** (gamma / _EYE), 1, None
    if picked := isinstance(colors, int):
        colors = _best_colors(values := read("RGB"), colors, black, solid)
    else:
        colors = [color.lstrip("#").upper() for color in (GRAYS if colors is None else colors)]
        top = max((float(_shown(color).max()) for color in colors), default=0) or 1  # as bright as they can be
    colors = [color for color in dict.fromkeys(colors) if max(_rgb(color))] or GRAYS[:1]  # black is left blank
    shown = array([_shown(color) for color in colors], dtype=float32)
    hues = shown / shown.max(1, keepdims=True)
    if ((hues - hues[0]) ** 2).sum(1).max() < (_SAME_COLOR / 255) ** 2:  # a gray picture, in one color
        # What is white takes all of a given color, and a picked one draws what is as bright as it is
        values, shown = (values @ _LUMA, shown @ _LUMA) if picked else (read("L"), shown.max(1, keepdims=True))
    elif values is None:
        values = read("RGB")
    values, black, shape = values * top, black * top, values.shape[1:3]
    limit = _split(tile(_BAYER, [size // 4 + 1 for size in shape])[None, :shape[0], :shape[1]])[0] if dither else None
    parts, shades = _split(values), [_shades(color) for color in shown]
    fills, owner = zeros((2, *parts.shape[:3]), dtype=int)
    price = 2 * parts.shape[2] * steady ** 2  # of drawing a part: two pictures, both this far from their average
    for first, end, here in _groups(values, price, black):
        average = parts[first:end, here].mean(0)
        blank = average.max(2) < black
        average[blank] = 0
        chosen = _colored(average, shown, price / (end - first), solid)
        if solid:
            fills[first:end, here] = where(chosen < 0, 0, len(PIXEL_FILLS) - 1)
            owner[first:end, here] = maximum(chosen, 0)
            continue
        for k in set(chosen[~blank].tolist()):
            mine = (chosen == k) & ~blank
            places = _nearest(_misfit(average, shown[k])[1], shades[k][0], None if limit is None else limit[here])
            drawn = where(mine, shades[k][1][places], fills[first, here])
            fills[first:end, here] = drawn
            owner[first:end, here] = where(mine & (drawn > 0), k, owner[first, here])
    return [PixelPicture(picture, colors, colored if len(colors) > 1 else None, solid)
            for picture, colored in zip(_join(fills, shape), _join(owner, shape))]


def image_to_pixels(image, cols: int, rows: int | None = None, *, colors=None, gamma: float = _EYE,
                    black: float = _BLACK, dither: bool = True, invert: bool = False,
                    solid: bool | None = None) -> PixelPicture:
    """A picture (a path or a PIL image; needs Pillow) as pixels, `cols` of them wide. `rows` keeps its proportions when
    left out (pixels are nearly square: 0.108 x 0.100 blocks).

    colors: the paint of the texts, hex, 6 signs each. None: white and a dark gray, GRAYS. ["FFFFFF"], only white, takes
        half the signs. A number picks up to that many from the picture. A pixel takes the one that gets closest to it,
        with some fill if they aren't solid: the darkest one that can if they are of the same hue. In one hue only, a
        picture is gray.
    solid: all the pixels are full, and what is dark takes a dark color, or none if black is closer. It looks better,
        and it needs more colors: with None it picks 8 grays. If not, what is dark is a thinner pixel of a brighter
        color. By default, only if the colors are picked from the picture.
    gamma: how a value from 0 to 1 of the picture becomes light: value ** gamma. 2.2 is the light it has on a screen,
        and a lower one makes it lighter, to see better what is dark.
    black: values under it (0-1) are left blank, and so is what is transparent.
    dither: mix two fills for the tones in between. Without it, pixels take the nearest one: flat areas are even, but
        gradients have steps, and what is too dark for the lightest fill is black. Solid pixels never mix.
    invert: for dark drawings on a light background."""
    return _pixel_pictures([_small(image, cols, rows, _ASPECT, invert)], colors, gamma, black, dither, invert, solid)[0]


def animation_to_pixels(source, cols: int, rows: int | None = None, *, frame_ticks: int | None = None,
                        start: float = 0.0, duration: float | None = None, max_frames: int | None = None, colors=None,
                        gamma: float = _EYE, black: float = _BLACK, dither: bool = True, invert: bool = False,
                        solid: bool | None = None, steady: float = _STEADY) -> tuple[list[PixelPicture], int]:
    """Frames for sign_animation or sign_video from a GIF or a video, or from a list of pictures, one per frame:
    (frames, frame_ticks). source, frame_ticks and the part to use are as in sign_grid.animation_to_grid (a list plays a
    picture every 4 ticks if frame_ticks is left out); the rest, as in image_to_pixels. Frames that repeat are the same
    object.

    steady: how much error is worth not drawing a part of the picture (10x6 pixels) again, 0-1. Two pictures in a row
        share a part, as it is on average, if both are less than this away from it, more or less, and the longer it
        lasts, the closer they have to be. More of it makes a smaller blueprint: what barely moves stays still, and each
        part has fewer colors. With 0, only what doesn't change at all is shared."""
    small, picks, frame_ticks = _sampled(source, cols, rows, _ASPECT, frame_ticks, start, duration, max_frames, invert)
    made = dict(zip(small, _pixel_pictures(list(small.values()), colors, gamma, black, dither, invert, solid, steady)))
    return [made[i] for i in picks], frame_ticks
