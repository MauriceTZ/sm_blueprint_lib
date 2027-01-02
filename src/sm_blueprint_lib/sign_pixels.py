"""Pictures and videos for Digital Signs made of small square pixels, solid or with different fills.

In sign_grid, a cell of a picture is a character, 27x67 px of the font. A pixel here is a sixth of a line tall, 11.2
px, and 10 px wide if it is solid or 12 if it has a fill, so 16 or 13.5 of them take the place of a cell. It works
because of what signs do with text, seen in game with the small letters of sign_character_screen:

- Marks. The combining ones take no width, so several of them can go over one blank, and each one draws its part of the
  pixel. The game cuts every character at about half of its alpha instead of blending its soft edges, so what they draw
  is the area that they cover together, however much they overlap.
  In a solid pixel (PIXEL_SOLID) they cover it all, with the pen in two places of it, and up to 2 px of its neighbors.
  PIXEL_FILLS has the marks of 13 fills, up to 4 each, which grow from a thin line to a nearly solid square. How bright
  each one looks was measured on a screenshot of the test card of demo_sign_video.py.
- Columns. The blanks between the marks are 5 and 10 px wide in solid pixels, and 12, 24 and 48, which are 1, 2 and 4
  pixels, with fills. A text with only blanks and marks has no width for the game when it centers it, so every line
  starts right at the center of its sign, whatever it draws.
- Rows. A line of text is as tall as 6 pixels. Solid ones can go over the letters, and under them, just 3 rows lower, so
  a sign draws two of every 6 rows, and 3 signs draw all of them, moved by sixths of a line with empty lines and up to a
  block up or down (sign_grid._raised). Fills only go under the letters, so they take 6 signs.

So a picture takes 3 signs for each color of its text, 6 with fills, whatever its size, and each frame of a video as
many. Only very long texts are split in more (_LONGEST).

Colors. What is dark can be drawn in two ways, and in both a picture looks as bright as it is on a screen (`gamma`
makes it lighter or darker):
- `solid`: all the pixels are full, in the color closest to their own, so what is dark takes a dark color. It looks
  better, with no gaps at all, and it is what color pictures do by default. But each tone is a color of text, with its
  own signs.
- Fills: a few colors, and what is darker is a thinner pixel of them. From close, the gaps between those can be seen.
  The lightest fill looks 35% as bright as the fullest one, and between it and black there is nothing. Two ways around
  it, which go together by default: a dark gray for the shadows (GRAYS), as the fuller the pixels are, the smoother
  they look, and `dither`: tones in between two fills mix pixels of both (a 4x4 ordered pattern), and the darkest ones,
  pixels of the lightest fill with blank ones. Grays take half of the signs this way.

Videos. All the signs of a blueprint slow the game down, on or off, and the text of all of them has to fit in the packet
that places it, 512 KB (see prebuilds/sign_video.py). So a video is drawn with as few signs as it can, and not frame by
frame (_plan):
- What barely changes in 2, 4, 8... frames in a row is drawn once, in signs that are on for all of them
  (shared_layers). It looks as it is in the frame in the middle: an average of them would blur what moves.
- Each group of frames has its own signs, for the colors that it needs the most. There is one only if the picture would
  get worse without it than what it costs, and `steady` is that price. What a sign is worth changes with the others, so
  they close little by little, first the ones that help the least.
- Each pixel chooses on its own in which groups it is drawn, so what moves doesn't bring along what is around it.
"""
import math
from dataclasses import dataclass
from itertools import accumulate, product

from numpy import (add, append, arange, array, asarray, bincount, clip, concatenate, cumsum, eye, flatnonzero, float32,
                   full, inf, interp, maximum, minimum, moveaxis, ndarray, nonzero, ones, pad, put_along_axis, quantile,
                   repeat, searchsorted, stack, take_along_axis, tile, unique, where, zeros)
from numpy.linalg import inv
from numpy.random import default_rng

from .sign_grid import (_BLACK, _LINE_MIDDLE, _SAME_COLOR, LINE_PX, PX_BLOCKS, _blanks, _hex, _raised, _rgb, _sampled,
                        _small)

__all__ = ["PIXEL_PX", "PIXEL_BLOCKS", "PIXEL_FILLS", "SOLID_PX", "SOLID_BLOCKS", "PIXEL_SOLID", "GRAYS",
           "PixelPicture", "shared_layers", "image_to_pixels", "animation_to_pixels"]

PIXEL_PX = 12, LINE_PX / 6  # width and height of a pixel in px of the font
SOLID_PX = 10, LINE_PX / 6  # and the ones of a solid pixel
# The same in blocks, always in the small font: 0.108 x 0.100 and 0.090 x 0.100
PIXEL_BLOCKS, SOLID_BLOCKS = (tuple(px * PX_BLOCKS["small"] for px in size) for size in (PIXEL_PX, SOLID_PX))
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
# The marks that cover a whole pixel, at each one of the two stops of the pen in it: the ones that go over the letters,
# and the ones that go under them, for the row 3 pixels lower. Found by a search over the font, and seen in game: from
# very close there are some dark dots between them, 0.06% of the picture
PIXEL_SOLID = ("\u0312\u0314\u0343", "\u0312\u0314\u0343"), ("\u0319\u0327\u1dca", "\u0321\u0329\u1ab9")
GRAYS = ["FFFFFF", "606060"]  # the colors of the text by default: white, and a dark gray for the shadows
_SOLID_GRAYS = 8  # and how many grays are picked if the pixels are solid
_STEP = 0.08  # the shades of a color are at least this far apart: the fewer different pixels there are, the more a text
              # repeats and the smaller a blueprint is, and dither makes up for the ones in between
_PART = 6, 10  # rows and columns of what pictures made by hand can share
_WORTH = 24    # parts that don't have to be drawn again, at least, for some of them to get signs for what they share
# What costs as much as an error of `steady` in a pixel during a picture, as many times (_plan)
_SIGN = 160    # a sign
_PIXEL = 1     # a pixel in the text of one, so what changes less than that stays as it is
_SHARE = 0.25  # the part of its price that the pixels of a sign share at first
_CLOSING = 0.1, 0.2, 0.3, 0.45, 0.6, 0.8, 1, 1  # and the part that a sign has to be worth to stay, in each turn
_STEADY = 0.03
_STILL = 16    # a picture that doesn't move counts as much as one that is there for these frames
_MARKS_MIDDLE = -5.9   # px from the baseline up to the middle of the pixel that the marks of PIXEL_FILLS fill
_SOLID_MIDDLE = 28.3   # and the ones of PIXEL_SOLID that go over the letters
_SOLID_STOPS = 3, 8    # px from the left edge of a solid pixel to where the pen leaves its marks
_SMALL_FONT = 240     # a text at least this wide, in px, blanks included, is always in the small font of a Small sign
_LONGEST = 9000       # characters in a sign, and what doesn't fit goes in another one: in the game, a text of 9356 is
                      # drawn whole, and nothing at all of one of 18195
_EYE = 2.2            # light is what the eye sees to this power, more or less
_LUMA = array([[0.299], [0.587], [0.114]], dtype=float32)  # of a color, as Pillow does it
# From red, green and blue to how light a color is, how red and how blue: what counts to tell two of them apart. Gray
# ones are as far as before, and the ones of another hue, further
_TONES = array([[0.299, 0.701, -0.299], [0.587, -0.587, -0.587], [0.114, -0.114, 0.886]], dtype=float32) * 3 ** 0.5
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
    # [row, column]: the pixels with the same number have signs of their own, so that other pictures with those same
    # pixels share them. None: shared_layers finds what several pictures have in common
    group: ndarray | None = None

    @property
    def blocks(self) -> tuple[float, float]:
        """Its size in blocks: (width, height)."""
        (rows, cols), (width, height) = self.fills.shape, SOLID_BLOCKS if self.solid else PIXEL_BLOCKS
        return cols * width, rows * height

    def layers(self, offset: tuple[float, float] | None = None) -> list[tuple]:
        """The Small signs that draw it: [(text, color, (blocks right, blocks up))], up to 3 per color, or 6 if its
        pixels have fills, and more if their texts are very long. The last item is how far each one goes from where the
        picture is wanted, the center of a Small sign: they stand together on its left. offset: how far the center of
        the picture is from that of the signs, (blocks right, blocks up), to put them somewhere else; then they only
        move up or down."""
        if offset is None:
            left = math.ceil(self.blocks[0] / 2 + 1.7)  # they are 3 blocks wide, and end just before the picture
            return [(text, color, (right - left, up)) for text, color, (right, up) in self.layers((left, 0))]
        (rows, cols), (width, height) = self.fills.shape, SOLID_PX if self.solid else PIXEL_PX
        px, lines = PX_BLOCKS["small"], math.ceil(rows / 6)
        middle, signs = (_SOLID_MIDDLE, 3) if self.solid else (_MARKS_MIDDLE, 6)
        stop, last = _SOLID_STOPS if self.solid else (width / 2, width / 2)
        # From the center of the signs to the first stop of the pen in the first column, in px, and how much to raise
        # the text with rows 0, 6, 12... so that they are in place, in sixths of a line (each one of the others goes one
        # lower)
        first = round(offset[0] / px - cols / 2 * width + stop)
        if first < 20 + width:  # blanks can't be narrower and exact
            raise ValueError("the picture has to be on the right of its signs: a bigger offset is needed")
        raise_first = round((offset[1] / px + _LINE_MIDDLE - middle) / height + (rows - 1) / 2 - 3 * (lines - 1))
        start = _blanks(first - width + last - stop)  # every line starts the same, up to a pixel before the first one
        if self.solid:
            marks = [_columns(1, True).join(over * upper + under * lower for over, under in zip(*PIXEL_SOLID))
                     for lower in (0, 1) for upper in (0, 1)]
        else:
            marks = [marks for _, marks in PIXEL_FILLS]
        longest = _LONGEST - lines  # the line breaks count too
        # A whole line can be too long for a sign in a very wide picture: then each one draws some of its columns
        wide = max(1, (longest - cols) // (1 + max(map(len, marks))))
        made = []
        for k, left in product(range(len(self.colors)), range(0, cols, wide)):
            color, mine = self.colors[k], self.fills if self.owner is None else where(self.owner == k, self.fills, 0)
            if wide < cols:
                mine = where((arange(cols) >= left) & (arange(cols) < left + wide), mine, 0)
            if self.solid:  # a line of text draws a row and the one 3 lower: 1, 2 or 3 if it is one, the other or both
                mine = (mine > 0) + 2 * (pad(mine, ((0, 3), (0, 0)))[3:] > 0)
            for phase in range(min(signs, rows)):
                text, ends = [""] * lines, [0] * lines
                for n, row in enumerate(mine[phase::6]):
                    at = -1
                    for x in flatnonzero(row).tolist():
                        text[n] += (start if at < 0 else "") + _columns(x - at, self.solid) + marks[row[x]]
                        at = x
                    ends[n] = first + at * width + last - stop if at >= 0 else 0
                while any(text):
                    # The lines that fit in a sign, and the rest in another one
                    sizes = accumulate(map(len, text))
                    cut = next((n for n, size in enumerate(sizes) if size > longest and any(text[:n])), lines)
                    here, widest = text[:cut] + [""] * (lines - cut), max(ends[:cut])
                    if widest < _SMALL_FONT:
                        here[ends.index(widest)] += _blanks(_SMALL_FONT - widest)
                    up, here = _raised(raise_first - phase, "\n".join(here))
                    made.append((here, color, (0, up)))
                    text[:cut], ends[:cut] = [""] * cut, [0] * cut
        return made


def _columns(count, solid):
    """Blank text from a pixel to the one that is `count` columns to its right. If they are solid, from the last stop of
    the pen in it to the first one in the other."""
    if solid:
        return "\u2009" * (count - 1) + "\u200a"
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
    """For each frame of a video, a PixelPicture, the signs that draw it, as in PixelPicture.layers. What several
    pictures have in common goes in signs of their own, the same for all of them: what animation_to_pixels decided, or
    what 2, 4, 8... pictures in a row share if they were made by hand. Pictures that come back later bring their signs
    with them."""
    pictures = list({id(frame): frame for frame in frames}.values())
    colors = list(dict.fromkeys(color for picture in pictures for color in picture.colors))
    places = {color: n for n, color in enumerate(colors)}
    owners = [array([places[color] for color in picture.colors])[
        zeros(picture.fills.shape, dtype=int) if picture.owner is None else picture.owner] for picture in pictures]
    groups = [picture.group for picture in pictures]
    if any(group is None for group in groups):
        groups = _alike(pictures, owners)
    made, layers = {}, {}
    for picture, owner, group in zip(pictures, owners, groups):
        layers[id(picture)] = drawn = []
        for which in unique(group[picture.fills > 0]):
            fills = where(group == which, picture.fills, 0)
            key = fills.shape, picture.solid, fills.tobytes(), where(fills > 0, owner, -1).tobytes()
            if key not in made:
                made[key] = _used(fills, owner, None, colors, picture.solid).layers(offset)
            drawn += made[key]
    return [layers[id(frame)] for frame in frames]


def _alike(pictures, owners):
    """The groups (see PixelPicture) of some pictures with the colors `owners`: the parts of 10x6 pixels that are the
    same in 2, 4, 8... in a row, if there are enough for their signs to be worth it."""
    shape, fills = pictures[0].fills.shape, [picture.fills for picture in pictures]
    groups = [zeros(some.shape, dtype=int) for some in fills]
    if len({(picture.fills.shape, picture.solid) for picture in pictures}) > 1:
        return groups
    fills, owners, groups = _split(stack(fills)), _split(stack(owners)), _split(stack(groups))
    # [n, part]: whether it is the same in pictures n and n + 1, and whether it isn't in any group yet
    same = ((fills[1:] == fills[:-1]) & (owners[1:] == owners[:-1])).all(2)
    left = (fills > 0).any(2)
    span = 2 ** math.ceil(math.log2(len(fills)))
    while span > 1:
        for first in range(0, len(fills) - 1, span):
            common = left[first] & same[first:first + span - 1].all(0)
            if common.sum() * (len(fills[first:first + span]) - 1) >= _WORTH:
                groups[first:first + span, common] = span
                left[first:first + span] &= ~common
        span //= 2
    return _join(groups, shape)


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
        return ((values - color) ** 2).mean(-1), ones(values.shape[:-1])
    shade = clip(values @ color / (color @ color), 0, 1)
    off = ((values - shade[..., None] * color) ** 2).mean(-1)
    grain = shade * (0.0033 * (1 - shade) + 0.04 * maximum(1 - shade / PIXEL_FILLS[1][0], 0))
    return off + grain * (color ** 2).mean(), shade


def _best_colors(pixels, count, solid=False):
    """Up to `count` colors to draw some pixels with, [pixel, channel]. They are found as k-means does: each pixel goes
    to the color that suits it best, or to none if a blank suits it better, and each color moves to the middle of its
    pixels. With fills, as bright as the brightest ones."""
    rng = default_rng(0)
    if not len(pixels):
        return pixels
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
    return colors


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


def _apart(values, lasts):
    """For groups of 1, 2, 4... pictures in a row of a video, [picture, pixel, channel]: how long each one `lasts`, the
    picture in its middle, which is what it shows, and how far each pixel of the others is from it, all added, [group,
    pixel]."""
    count, groups = len(values), []
    size, average, apart = lasts, values, zeros(values.shape[:2], dtype=float32)
    for level in range(math.ceil(math.log2(count)) + 1):
        if level:
            halves, before = arange(0, len(size), 2), size
            size = add.reduceat(size, halves)
            whole = add.reduceat(average * (before / repeat(size, 2)[:len(before)])[:, None, None], halves)
            away = ((average - repeat(whole, 2, 0)[:len(before)]) ** 2).mean(2)
            apart, average = add.reduceat(apart + before[:, None] * away, halves), whole
        middle = minimum((arange(len(size)) << level) + 2 ** level // 2, count - 1)
        groups.append((size, middle, apart + size[:, None] * ((values[middle] - average) ** 2).mean(2)))
    return groups


def _cheapest(costs):
    """Where to draw each pixel, given what it costs in each group of 1, 2, 4... pictures, [group, pixel]: in a group or
    in its halves, whichever adds up to less. Returns where it is drawn, and the least that it costs there and under."""
    least, here = [costs[0]], [ones(costs[0].shape, dtype=bool)]
    for cost in costs[1:]:
        halves = add.reduceat(least[-1], arange(0, len(least[-1]), 2))
        here.append(cost <= halves)
        least.append(minimum(cost, halves))
    left = ones(here[-1].shape, dtype=bool)
    for level in reversed(range(len(here))):
        here[level], left = here[level] & left, left & ~here[level]
        left = repeat(left, 2, 0)[:len(here[level - 1])]
    return here, least


def _plan(values, lasts, colors, steady, kinds, solid, free):
    """How to draw a video, [picture, pixel, channel], with few signs. Each pixel is drawn once for a group of 1, 2,
    4... pictures in a row, as it is in the one in the middle, and each group has a sign for each of its colors and for
    each of the `kinds` of rows ([pixel]: its own). lasts: how many frames each picture is there.
    Returns, [picture, pixel], the size of its group (0, 1, 2...), the picture that it shows and its color (-1: blank);
    and the colors, [group, color, channel] for each size. If they are `free`, each one is the average of what it draws,
    and not one of the given ones.

    It looks for the least that the error and the price of the signs add up to. At first, the pixels share the price of
    the signs that they take, so the ones of a sign with few of them go to other signs. Then, turn by turn, it closes
    the signs that aren't worth their price: what the error would grow if each of their pixels took the next best for
    it, which is another color in its group, its halves or a larger group."""
    (count, pixels, channels), black, rows = values.shape, len(colors), kinds.max() + 1
    sign, pixel = _SIGN * steady ** 2, _PIXEL * steady ** 2
    # Some pixels at a time, as it takes 4 times their memory
    groups = [_apart(values[:, some:some + 4096], lasts) for some in range(0, pixels, 4096)]
    groups = [(*same[0][:2], concatenate([apart for *_, apart in same], 1)) for same in zip(*groups)]
    # What suits each color is looked up by cells of a grid and not pixel by pixel. The blank pixels have their own one
    steps = 16 if channels > 1 else 256
    low, high = values.min((0, 1)), values.max((0, 1))
    cell = (((values - low) / (high - low + 1e-6) * steps).astype(int) * steps ** arange(channels)).sum(2)
    cell[~values.any(2)] = steps ** channels
    many = bincount(cell.ravel())
    cells = stack([bincount(cell.ravel(), values[..., n].ravel()) for n in range(channels)], 1)[many > 0]
    cells, cell = (cells / many[many > 0, None]).astype(float32), (cumsum(many > 0) - 1).astype("int16")[cell]
    misfits = stack([*(_misfit(cells, color, solid)[0] for color in colors),
                     _misfit(cells, 0, True)[0] if solid else where(cells.any(1), 9, 0)], 1)  # [cell, color], and blank
    paints = [tile(append(colors, zeros((1, channels)), 0).astype(float32), (len(size), 1, 1)) for size, *_ in groups]
    prices = [full((len(size), black + 1), _SHARE * sign * rows / 20, dtype=float32) for size, *_ in groups]
    for price in prices:
        price[:, black] = 0

    def best(level):
        """The color that suits each pixel best in each group of a size, and what it costs; and the same of the next."""
        (size, middle, apart), found = groups[level], []
        for some in range(0, len(size), 64):
            some = slice(some, some + 64)
            off = misfits
            if free:
                paint = paints[level][some]
                off = (cells ** 2).sum(1)[:, None] - 2 * cells @ paint.transpose(0, 2, 1) + (paint ** 2).sum(2)[:, None]
                off = maximum(off, 0) / channels
            cost = size[some, None, None] * off + prices[level][some, None]  # [group, cell, color]
            at, two = (arange(len(cost))[:, None], cell[middle[some]]), []
            for _ in range(2):
                color = cost.argmin(2)[..., None]
                least = take_along_axis(cost, color, 2)[..., 0][at] + apart[some]
                put_along_axis(cost, color, inf, 2)
                color = color[..., 0].astype("int16")[at]
                two += color, least + pixel * (color < black)
            found.append(two)
        return [concatenate(parts) for parts in zip(*found)]

    def average(level, group, place, mine):
        """Each color moves to the middle of its pixels."""
        if free:
            shown, taken = values[groups[level][1][group], place], bincount(mine, minlength=prices[level].size)
            middle = stack([bincount(mine, shown[:, n], len(taken)) for n in range(channels)], 1)
            taken[black::black + 1] = 0
            paints[level].reshape(-1, channels)[taken > 0] = middle[taken > 0] / taken[taken > 0, None]

    def turn(worth):
        """Draws each pixel where it is best, and then gives each sign its price for the next turn: a share for each of
        its pixels, or nothing if it is worth that much of its price, or else it closes."""
        found = [best(level) for level in range(len(groups))]
        here, least = _cheapest([cost for _, cost, *_ in found])
        larger = full((1, pixels), inf, dtype=float32)
        for level in reversed(range(len(groups))):
            larger = repeat(larger, 2, 0)[:len(groups[level][0])]
            color, cost, other, more = found[level]
            group, place = nonzero(here[level])
            mine, its = (group * (black + 1) + which[group, place] for which in (color, other))
            average(level, group, place, mine)
            signs = bincount(mine * rows + kinds[place], minlength=prices[level].size * rows).reshape(-1, rows)
            users, signs, price = signs.sum(1), (signs > 0).sum(1), prices[level].reshape(-1)
            users[black::black + 1] = 0
            if worth is None:
                price[:] = _SHARE * sign * rows / (1 + users)
            else:
                if level:
                    more = minimum(more, add.reduceat(least[level - 1], arange(0, len(least[level - 1]), 2)))
                loss = bincount(mine, minimum(more - cost, larger)[group, place], len(price)).astype(float)
                loss[(loss >= worth * sign * signs) | (users == 0)] = inf
                # Two that count on each other can't close at once: the one that is worth less goes first
                loss += 1e-9 * arange(len(price))
                first = full(len(price), inf)
                minimum.at(first, mine, loss[its])
                minimum.at(first, its, loss[mine])
                price[:] = where((users > 0) & (loss >= first), 0, inf)
                larger = minimum(larger, cost - least[level])
                larger[group, place] = inf
            price[black::black + 1] = 0

    for worth in (None, None, 0, *_CLOSING):
        turn(worth)
    here, _ = _cheapest([best(level)[1] for level in range(len(groups))])
    sizes, shows, owner = zeros((3, count, pixels), dtype="int32")
    for level, (size, middle, _) in enumerate(groups):
        # With the signs that are left, the color that suits each pixel best, now one by one
        group, place = nonzero(here[level])
        color = zeros((len(size), pixels), dtype="int16")
        choices = ((paints[level][group, k] if free else colors[k], prices[level][group, k] < inf)
                   for k in range(black))
        color[group, place] = _closest(values[middle[group], place], choices, solid)
        average(level, group, place, group * (black + 1) + color[group, place] % (black + 1))
        picture, place = nonzero(here[level][arange(count) >> level])
        group = picture >> level
        sizes[picture, place], shows[picture, place], owner[picture, place] = level, middle[group], color[group, place]
    return sizes, shows, owner, [paint[:, :black] for paint in paints]


def _closest(values, choices, solid):
    """Which color suits each value best, [value, channel], by its place in `choices`: (a color, or one for each value;
    which values can take it). -1: none, as it is better blank; solid ones don't get darker than their color."""
    least = _misfit(values, 0, True)[0] if solid else where(values.any(1), inf, 0)
    owner = full(len(values), -1, dtype="int16")
    for k, (color, taken) in enumerate(choices):
        off = where(taken, _misfit(values, color, solid)[0], inf)
        owner, least = where(off < least, k, owner), minimum(off, least)
    return owner


def _pixel_pictures(images, colors, gamma, black, dither, invert, solid, steady=0.0, lasts=None):
    """A PixelPicture for each picture, already at its size in pixels, in the order they show. lasts: how many frames
    each one is there, 1 by default."""
    def read(mode):
        values = stack([asarray(image.convert(mode), dtype=float32) for image in images])
        values /= 255
        if invert:
            values = 1 - values
        values **= gamma / _EYE
        return values.reshape(len(values), rows * cols, -1)

    (cols, rows), count = images[0].size, len(images)
    # Only solid pixels compare the colors by their tones: the light of a fill is measured in red, green and blue
    tones = _TONES if solid else eye(3, dtype=float32)
    back = inv(tones)
    if solid and colors is None:
        images, colors = [image.convert("L").convert("RGB") for image in images], _SOLID_GRAYS
    black, top, values = max(black ** (gamma / _EYE), 1e-9), 1, None  # what has no light at all is always blank
    if picked := isinstance(colors, int):
        values = read("RGB")
        colors = [_paint(color) for color in _best_colors(values[values.max(2) >= black] @ tones, colors, solid) @ back]
    else:
        colors = [color.lstrip("#").upper() for color in (GRAYS if colors is None else colors)]
        top = max((float(_shown(color).max()) for color in colors), default=0) or 1  # as bright as they can be
    colors = [color for color in dict.fromkeys(colors) if max(_rgb(color))] or GRAYS[:1]  # black is left blank
    shown = array([_shown(color) for color in colors], dtype=float32)
    shades, hues = [_shades(color) for color in shown], shown / shown.max(1, keepdims=True)
    if ((hues - hues[0]) ** 2).sum(1).max() < (_SAME_COLOR / 255) ** 2:  # a gray picture, in one color
        # What is white takes all of a given color, and a picked one draws what is as bright as it is, both next to the
        # brightest that its hue can be: a full blue has much less light than a full white
        light = hues[:1] @ _LUMA
        values = minimum(values @ _LUMA / light, 1) if picked else read("L")
        shown = shown @ _LUMA / light if picked else shown.max(1, keepdims=True)
        tones, back = eye(1, dtype=float32), hues[:1]
    elif values is None:
        values = read("RGB")
    values *= top
    values[values.max(2) < black * top] = 0
    values, shown = values @ tones, shown @ tones
    sizes, free = None, picked and solid and steady > 0
    if steady > 0:
        kinds = repeat(arange(rows) % (3 if solid else 6), cols)
        lasts = ones(count, dtype=float32) if lasts is None else array(lasts, dtype=float32)
        sizes, shows, owner, paints = _plan(values, lasts, shown, steady, kinds, solid, free)
        values = take_along_axis(values, shows[..., None], 0)
    else:
        owner = _closest(values.reshape(count * rows * cols, -1), ((color, True) for color in shown), solid)
        owner = owner.reshape(count, -1)
    fills, owner = where(owner < 0, 0, len(PIXEL_FILLS) - 1), maximum(owner, 0)
    if not solid:
        limit = tile(_BAYER, (rows // 4 + 1, cols // 4 + 1))[:rows, :cols].ravel() if dither else None
        for k, (bright, fill) in enumerate(shades):
            picture, place = nonzero((owner == k) & (fills > 0))
            wanted = _misfit(values[picture, place], shown[k])[1]
            fills[picture, place] = fill[_nearest(wanted, bright, limit if limit is None else limit[place])]
    if free:
        # The colors of all the groups, as the game shows them, and the one of each pixel among them
        every = concatenate(paints).reshape(-1, paints[0].shape[2]) @ back
        place = cumsum([0, *map(len, paints)])[sizes] + (arange(count)[:, None] >> sizes)
        place = place * len(shown) + owner
        used = unique(place[fills > 0])
        colors, same = unique([_paint(color) for color in every[used]] or GRAYS[:1], return_inverse=True)
        colors, owner = colors.tolist(), same[minimum(searchsorted(used, place), len(same) - 1)]
    fills, owner = fills.reshape(count, rows, cols), owner.reshape(count, rows, cols)
    groups = [None] * count if sizes is None else sizes.reshape(count, rows, cols)
    if free:
        return [_used(*parts, colors, solid) for parts in zip(fills, owner, groups)]
    return [PixelPicture(picture, colors, colored if len(colors) > 1 else None, solid, group)
            for picture, colored, group in zip(fills, owner, groups)]


def _used(fills, owner, group, colors, solid):
    """A PixelPicture with only the colors that it uses."""
    used = unique(owner[fills > 0])
    if len(used) < 2:
        return PixelPicture(fills, [colors[k] for k in used] or GRAYS[:1], None, solid, group)
    owner = searchsorted(used, where(fills > 0, owner, used[0]))
    return PixelPicture(fills, [colors[k] for k in used], owner, solid, group)


def _aspect(solid):
    """How tall a pixel is next to its width."""
    width, height = SOLID_PX if solid else PIXEL_PX
    return height / width


def image_to_pixels(image, cols: int, rows: int | None = None, *, colors=None, gamma: float = _EYE,
                    black: float = _BLACK, dither: bool = True, invert: bool = False,
                    solid: bool | None = None) -> PixelPicture:
    """A picture (a path or a PIL image; needs Pillow) as pixels, `cols` of them wide. `rows` keeps its proportions when
    left out (pixels are nearly square).

    colors: the paint of the texts, hex, 3 signs each, or 6 if the pixels have fills. None: white and a dark gray,
        GRAYS. ["FFFFFF"], only white, takes half the signs. A number picks up to that many from the picture. A pixel
        takes the one that gets closest to it, with some fill if they aren't solid: the darkest one that can if they are
        of the same hue. In one hue only, a picture is gray.
    solid: all the pixels are full, and what is dark takes a dark color, or none if black is closer. It looks better,
        and it needs more colors: with None it picks 8 grays. If not, what is dark is a thinner pixel of a brighter
        color. By default, only if the colors are picked from the picture.
    gamma: how a value from 0 to 1 of the picture becomes light: value ** gamma. 2.2 is the light it has on a screen,
        and a lower one makes it lighter, to see better what is dark.
    black: values under it (0-1) are left blank, and so is what is transparent.
    dither: mix two fills for the tones in between. Without it, pixels take the nearest one: flat areas are even, but
        gradients have steps, and what is too dark for the lightest fill is black. Solid pixels never mix.
    invert: for dark drawings on a light background."""
    solid = isinstance(colors, int) if solid is None else solid
    small = _small(image, cols, rows, _aspect(solid), invert)
    return _pixel_pictures([small], colors, gamma, black, dither, invert, solid)[0]


def animation_to_pixels(source, cols: int, rows: int | None = None, *, frame_ticks: int | None = None,
                        start: float = 0.0, duration: float | None = None, max_frames: int | None = None, colors=None,
                        gamma: float = _EYE, black: float = _BLACK, dither: bool = True, invert: bool = False,
                        solid: bool | None = None, steady: float = _STEADY) -> tuple[list[PixelPicture], int]:
    """Frames for sign_animation or sign_video from a GIF or a video, or from a list of pictures, one per frame:
    (frames, frame_ticks). source, frame_ticks and the part to use are as in sign_grid.animation_to_grid (a list plays a
    picture every 4 ticks if frame_ticks is left out); the rest, as in image_to_pixels. Frames that repeat are the same
    object.

    colors: if it is a number and the pixels are solid, it is the most that each group of pictures with signs in common
        can have, and each group has its own.
    steady: the price of a sign, as an error, 0-1: it has to make 160 pixels this much better in a frame, or fewer of
        them for longer. And what changes less than this stays as it is. More of it makes a video with fewer signs and
        less text, and a rougher one: from 0.1 on it shows. With 0, each pixel takes the closest of the same colors
        for the whole video, and only what doesn't change at all is shared."""
    solid = isinstance(colors, int) if solid is None else solid
    small, picks, frame_ticks = _sampled(source, cols, rows, _aspect(solid), frame_ticks, start, duration, max_frames,
                                         invert)
    lasts = [picks.count(i) for i in small] if len(small) > 1 else [_STILL]
    made = _pixel_pictures(list(small.values()), colors, gamma, black, dither, invert, solid, steady, lasts)
    made = dict(zip(small, made))
    return [made[i] for i in picks], frame_ticks
