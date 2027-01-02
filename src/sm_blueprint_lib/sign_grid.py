"""Text for Digital Signs that lines up exactly: a character grid, pictures as text, and where
the game places a sign's text.

What the game does with a sign's text (measured in game):

- The font is Noto Sans Medium 2.000 at 48 px per em, with the width of every character rounded
  to a whole px. It is proportional, but the digits, "+", "=" and the figure space U+2007 are
  exactly as wide, 27 px, and so are "~^<>¬±×÷$¢£¤¥". Text made only of GRID_CHARS and blanks is
  a true grid of cells.
- A line is 67 px tall, so a cell is CELL_ASPECT = 2.48 times as tall as it is wide.
- Combining marks (U+0300-036F) take no width: they are drawn over the character before them.
  The exception is U+0322, which takes 10 px: a character without width whose drawing starts right
  at the pen gets the width of the drawing. SOLID_DOT and GRID_DOT, solid rectangles, use marks.
- Lines are drawn left-aligned, in a block centered on the sign. The block is centered on the
  widest line measured *without its blank characters*: blanks count as zero width wherever they
  are (leading, trailing or in between). So a picture with blanks lands to the right of its
  sign's center (center_offset_cells), and signs that must line up need the same measured width
  (align_grid). A picture is centered on its sign only if one of its lines is fully drawn
  (with_full_line). No invisible character counts as drawn.
- The font size depends on the full width: the normal font if the text fits the sign (for grid
  text, up to the sign's MAX_TEXT_LENGTH cells: 6, 11 or 18), else the small font, 0.62 of the
  normal one. PX_BLOCKS, CELL_BLOCKS and LINE_BLOCKS give their sizes in blocks.
- The text is drawn 0.1 block in front of the sign, so 1.1 blocks in front of a block behind it.
- Every line counts for the height, empty ones included; the block is centered vertically.
- Signs in the same spot draw all their texts. Where glyphs of different signs overlap, which
  one ends on top isn't predictable, so layers of one picture shouldn't overlap.

Pictures: the text is bright on the sign's dark screen, so more ink looks brighter. Each cell
gets the ramp character whose ink is nearest its brightness (GRID_INK), so a picture keeps its
brightness, and black is left blank. Cells darker than `black` (0-1, 0.1 by default) get a blank
too, and in color pictures black never takes one of the colors: they are picked from the cells
that get drawn.
"""
import math
from bisect import bisect_right
from functools import lru_cache

__all__ = ["FIGURE_SPACE", "PUNCTUATION_SPACE", "GRID_CHARS", "GRID_RAMP", "GRID_INK", "SOLID_DOT", "GRID_DOT",
           "EM_PX", "CELL_PX", "LINE_PX", "CELL_EM", "LINE_EM", "CELL_ASPECT", "PX_BLOCKS", "CELL_BLOCKS",
           "LINE_BLOCKS", "is_grid_text", "grid_cells", "full_cells", "measured_cells", "center_offset_cells",
           "grid_font", "align_grid", "with_full_line", "brightness_to_grid", "image_to_grid",
           "image_to_color_layers", "animation_to_grid"]

FIGURE_SPACE = "\u2007"       # a blank exactly one cell wide
PUNCTUATION_SPACE = "\u2008"  # a blank about half a cell wide (13 px)
# Characters as wide as a digit: the digits and + = ~ ¬ ÷ × ¤ $ measured in game, the rest
# (^ < > ± ¢ £ ¥) from the font
GRID_CHARS = "0123456789+=~^<>¬±×÷$¢£¤¥"
# How much ink each grid character has, relative to "8" (the densest), measured from the font
# (Noto Sans Regular; Medium, the one in the game, agrees within 0.04). A blank has none.
GRID_INK = {"~": 0.226, "¬": 0.288, "÷": 0.345, "^": 0.392, "+": 0.394, "=": 0.401, ">": 0.404,
            "<": 0.404, "×": 0.467, "1": 0.471, "¤": 0.576, "¢": 0.597, "±": 0.600, "7": 0.610,
            "2": 0.757, "3": 0.789, "5": 0.796, "4": 0.826, "£": 0.829, "¥": 0.839, "6": 0.886,
            "9": 0.888, "0": 0.901, "$": 0.964, "8": 1.000}
# From blank to the densest glyph: 13 levels with distinct ink, as even as the characters allow.
# The lightest glyph, "~", already has 23% of the ink of "8": nothing lighter is as wide.
GRID_RAMP = FIGURE_SPACE + "~¬÷+×¤7249$8"
def _dot(*parts):
    """Text of (character, the combining marks over it, as the hex of their codes minus 0x300)."""
    return "".join(char + "".join(chr(0x300 + mark) for mark in bytes.fromhex(marks)) for char, marks in parts)


# Solid rectangles, the closest to a full block the font can draw (it has no "\u2588"): narrow letters
# and fraction slashes, so narrow that they overlap, under 50 combining marks. They were chosen by a
# search over the font, only among characters whose width was checked in game: one mark that takes
# width is enough to make every dot wider. Any other should be checked before it goes in.
# SOLID_DOT is the more solid one, for signs that draw a single dot: it covers 91% of 47x57 px, and as
# text it is 56 px wide, not a whole number of cells. GRID_DOT is exactly two cells wide (54 px), so it
# is grid text and several of them line up; it covers 90% of 46x57 px.
SOLID_DOT = _dot(("l", "3812304C214B343F1B"), ("\u2044", "3B46384C214B123F"), ("\u2044", "38214B12374C30"),
                 ("\u2044", "384B2112374C"), ("\u2044", "3F3B4B38214C1237"),
                 ("\u2044", "383069214B5A4C372F12343F"), ("l", ""))
GRID_DOT = _dot(("l", "383012053B3F4B214C341B"), ("\u2044", "3B384637214B69124C1B"), ("\u2018", "3830124B2134373F"),
                ("\u2044", "38214B3B124C37"), ("\u2044", "3F3B38464C21354B05376934122F"), ("J", ""))
EM_PX, CELL_PX, LINE_PX = 48, 27, 67  # the font's size, the width of a grid cell and the height of a line
CELL_EM, LINE_EM, CELL_ASPECT = CELL_PX / EM_PX, LINE_PX / EM_PX, LINE_PX / CELL_PX
# Size of a px in blocks (a block is 0.25 m), measured on screenshots with a camera fitted to blocks
# next to the signs: an em is 0.43 blocks in the small font and 0.69 in the normal one
PX_BLOCKS = {"small": 0.43 / EM_PX, "normal": 0.69 / EM_PX}
CELL_BLOCKS = {font: CELL_PX * px for font, px in PX_BLOCKS.items()}  # 0.242 and 0.388: width of a grid cell
LINE_BLOCKS = {font: LINE_PX * px for font, px in PX_BLOCKS.items()}  # 0.600 and 0.963: height of a line

_LINE_MIDDLE = 6  # px from the baseline of a line up to its middle
# Widths of the blanks, in px of the font, measured in game
_BLANK_PX = {FIGURE_SPACE: CELL_PX, PUNCTUATION_SPACE: 13, "\u2003": 48, "\u2002": 24, "\u2004": 16,
             "\u2005": 12, " ": 12, "\u2009": 10, "\u2006": 8, "\u200a": 5}
_CELL_WIDTH = {PUNCTUATION_SPACE: 13 / CELL_PX}  # every other grid character is 1 cell
_BLACK = 0.1  # default brightness under which a picture's cell counts as black: left blank
_SAME_COLOR = 64  # colors closer than this (at full brightness, 0-255 RGB) look the same on a sign


@lru_cache(maxsize=None)
def _short_blanks():
    """The shortest blank text of each width under 68 px that blanks can make: every one from 20 px on."""
    texts = {0: ""}
    for width in range(1, 68):
        options = [texts[width - w] + blank for blank, w in _BLANK_PX.items() if width - w in texts]
        if options:
            texts[width] = min(options, key=len)
    return texts


def _blanks(px):
    """Blank text `px` wide: exactly that from 20 px on, else the nearest it can be."""
    px, texts = round(px), _short_blanks()
    ems = max(0, (px - 20) // 48)
    return "\u2003" * ems + texts[min(texts, key=lambda width: abs(width - (px - 48 * ems)))]


def _raised(sixths, text):
    """(blocks to raise a sign, its text) to draw `text` that many sixths of a line higher than the sign would. An
    empty line after it raises it half a line and one before it lowers it, and a block is 10 sixths."""
    blocks = (sixths + 1) % 3 - 1  # 0, 1 or -1: what is left is a whole number of half lines
    halves = (sixths - 10 * blocks) // 3
    return blocks, "\n" * max(0, -halves) + text + "\n" * max(0, halves)


def _plain(text):
    """The text with each GRID_DOT as two grid characters, which are exactly as wide."""
    return text.replace(GRID_DOT, "88")


def is_grid_text(text: str) -> bool:
    """True if it is made only of grid characters, GRID_DOTs, figure or punctuation spaces, spaces
    and line breaks, so the text's widths can be counted in cells."""
    return all(c in GRID_CHARS or c in (FIGURE_SPACE, PUNCTUATION_SPACE, " ", "\n") for c in _plain(text))


def grid_cells(line: str) -> float:
    """Width of one line of grid text, in cells. A plain space counts as a figure space here;
    it is narrower in game (0.44 cell), so pictures should use FIGURE_SPACE."""
    return sum(_CELL_WIDTH.get(c, 1.0) for c in _plain(line))


def full_cells(text: str) -> float:
    """Full width of a grid text: its widest line, blanks included."""
    return max((grid_cells(line) for line in text.split("\n")), default=0.0)


def measured_cells(text: str) -> int:
    """Width the game centers a grid text on: its widest line counting drawn characters only
    (blanks count as zero width, wherever they are)."""
    return max((sum(1 for c in line if not c.isspace()) for line in _plain(text).split("\n")), default=0)


def center_offset_cells(text: str) -> float:
    """How far, in cells to the right, the center of a grid picture lands from its sign's
    center: (full width - measured width) / 2."""
    return (full_cells(text) - measured_cells(text)) / 2


def grid_font(text: str, sign) -> str:
    """"normal" if a grid text fits `sign` (a Digital Sign class or object) at the normal size,
    else "small". Estimated from what was seen in game: a grid text fits if its full width is at
    most the sign's MAX_TEXT_LENGTH cells."""
    return "normal" if full_cells(text) <= sign.MAX_TEXT_LENGTH else "small"


def align_grid(texts: list[str]) -> tuple[list[str], float]:
    """Makes grid texts line up when signs in the same spot draw them (layers of a picture, or
    frames of an animation). Each text gets leading blanks so that all of them start at the same
    place, and all get the same number of lines and the same full width (so the same font size).
    Returns (texts, offset_cells): the pictures' center lands offset_cells (in cells, to the
    right) from the signs' center. Columns are counted from the start of each line. Plain
    spaces become figure spaces (a plain space is narrower than a cell)."""
    if not texts:
        return [], 0.0
    texts = [t.replace(" ", FIGURE_SPACE) for t in texts]
    for text in texts:
        if not is_grid_text(text):
            raise ValueError(f"not grid text (use only GRID_CHARS and blanks): {text[:40]!r}")
    width = max(full_cells(t) for t in texts)
    measured = [measured_cells(t) for t in texts]
    narrowest = min(measured)
    rows = max(t.count("\n") + 1 for t in texts)
    shifted = []
    for text, m in zip(texts, measured):
        # Each text's left edge is (m - narrowest) / 2 cells further left: push it back right
        whole, half = divmod(m - narrowest, 2)
        prefix = FIGURE_SPACE * whole + (PUNCTUATION_SPACE if half else "")
        lines = text.split("\n")
        shifted.append([prefix + line for line in lines] + [""] * (rows - len(lines)))
    longest = max(len(_plain(line)) for lines in shifted for line in lines)
    aligned = ["\n".join(line + FIGURE_SPACE * (longest - len(_plain(line))) for line in lines) for lines in shifted]
    return aligned, (width - narrowest) / 2


def with_full_line(text: str, char: str = "~") -> str:
    """Adds a line of `char` as wide as the text under it (and an empty line above it, to keep
    the picture vertically centered). The game then measures the full width and centers the
    picture on its sign. The line is visible; layers that all get it share one line."""
    return "\n" + text + "\n" + char * round(full_cells(text))


@lru_cache(maxsize=None)
def _levels(ramp):
    """(thresholds, chars): the ramp's characters from least to most ink, and the brightness
    halfway between each one and the next. Characters stand for their ink (GRID_INK, blanks 0)
    relative to the densest one; a ramp with characters of unknown ink is spread evenly instead,
    in its order."""
    chars = list(dict.fromkeys(ramp))
    known = [0.0 if c.isspace() else GRID_INK.get(c) for c in chars]
    if None in known or max(known) == 0:
        inks = [k / max(1, len(chars) - 1) for k in range(len(chars))]
    else:
        inks = [ink / max(known) for ink in known]
    levels = sorted(zip(inks, chars), key=lambda level: level[0])
    return tuple((a + b) / 2 for (a, _), (b, _) in zip(levels, levels[1:])), tuple(c for _, c in levels)


def _ramp_char(value, ramp, black):
    """The ramp character whose ink is nearest `value` (0-1), or a blank under `black`."""
    if value < black:
        return FIGURE_SPACE
    thresholds, chars = _levels(ramp)
    return chars[bisect_right(thresholds, value)]


def brightness_to_grid(values, ramp: str = GRID_RAMP, black: float = 0.0) -> str:
    """Grid text from rows of brightness values, from 0 (black) to 1 (the densest character).
    Each value gets the ramp character whose ink is nearest (GRID_INK), so the picture keeps
    its brightness: with GRID_RAMP, under 0.113 (halfway to "~") is blank. A ramp with
    characters of unknown ink is spread evenly, in its order. Values under `black` get a
    blank, whatever the ramp."""
    return "\n".join("".join(_ramp_char(v, ramp, black) for v in row) for row in values)


def _pil():
    try:
        from PIL import Image
    except ImportError:
        raise ImportError("pictures need Pillow: pip install pillow") from None
    return Image


def _open(image):
    Image = _pil()
    return image if isinstance(image, Image.Image) else Image.open(image)


def _flat(img, invert=False):
    """A picture in RGB, turned the way its camera says. What is transparent is black, or white
    if it is going to be inverted, so that it is left blank."""
    Image = _pil()
    from PIL import ImageOps
    img = ImageOps.exif_transpose(img)
    if img.has_transparency_data:
        back = Image.new("RGBA", img.size, "white" if invert else "black")
        img = Image.alpha_composite(back, img.convert("RGBA"))
    return img.convert("RGB")


def _size(img, cols, rows, aspect=CELL_ASPECT):
    """(cols, rows) of a picture; None keeps its proportions, with cells `aspect` times as tall as they are wide."""
    if rows is None:
        rows = max(1, round(cols * img.height / img.width / aspect))
    return cols, rows


def image_to_grid(image, cols: int, rows: int | None = None, *, ramp: str = GRID_RAMP,
                  invert: bool = False, gamma: float = 1.0, black: float = _BLACK) -> str:
    """A picture (a path or a PIL image) as grid text, `cols` cells wide. `rows` keeps the
    picture's proportions when left out. Bright pixels get dense characters; use invert=True
    for dark drawings on a light background. Cells darker than `black` (0-1) are left blank,
    and so is what is transparent."""
    Image = _pil()
    img = _flat(_open(image), invert).convert("L")
    cols, rows = _size(img, cols, rows)
    return _gray_grid(img.resize((cols, rows), Image.Resampling.BOX), ramp, invert, gamma, black)


def _gray_grid(small, ramp, invert=False, gamma=1.0, black=0.0):
    """Grid text from a picture already at its grid size."""
    cols, rows = small.size
    values = [(1 - p / 255 if invert else p / 255) ** gamma for p in small.convert("L").getdata()]
    return brightness_to_grid([values[r * cols:(r + 1) * cols] for r in range(rows)], ramp, black)


def _hex(rgb):
    color = "".join(f"{c:02X}" for c in rgb)
    # The default sign color shows cyan text: use a hair different one
    return "DF7F02" if color == "DF7F01" else color


def _rgb(color):
    return tuple(int(color[i:i + 2], 16) for i in (0, 2, 4))


def _full_bright(rgb):
    top = max(rgb)
    return (255, 255, 255) if top == 0 else tuple(round(c * 255 / top) for c in rgb)


def _color_char(pixel, ramp, black):
    """The character of a color cell: picked by its brightest channel, blank under `black`."""
    return _ramp_char(max(pixel) / 255, ramp, black)


def _palette(images, colors, ramp, black):
    """Hex colors to use: the given list, or `colors` picked from the images. Either way black
    isn't one of them: black cells are left blank."""
    if not isinstance(colors, int):
        colors = [c.lstrip("#").upper() for c in colors]
        return [c for c in colors if max(_rgb(c)) / 255 >= black]
    # Picked from the cells that get drawn only, so a black background takes none of them, and
    # at full brightness, as cells are matched: brightness is the character's job, not the color's
    drawn = [_full_bright(p) for im in images for p in im.getdata() if not _color_char(p, ramp, black).isspace()]
    if not drawn:
        return []
    Image = _pil()
    strip = Image.new("RGB", (len(drawn), 1))
    strip.putdata(drawn)
    # Pick more than needed, merge the ones that look the same, keep the most used
    picked = strip.quantize(colors=min(256, colors * 4), method=Image.Quantize.MEDIANCUT).convert("RGB")
    kept = []  # [cells, rgb]
    for cells, rgb in sorted(picked.getcolors(256), reverse=True):
        same = next((k for k in kept if sum((a - b) ** 2 for a, b in zip(rgb, k[1])) < _SAME_COLOR ** 2), None)
        if same:
            same[0] += cells
        else:
            kept.append([cells, rgb])
    kept.sort(key=lambda k: -k[0])
    return list(dict.fromkeys(_hex(_full_bright(rgb)) for _, rgb in kept[:colors]))


def _layers(img, palette, ramp, black):
    """[(text, color)] for one small RGB image: each cell goes to the layer of the color nearest
    to its own (both at full brightness), and its brightness picks the character."""
    rgb = [_rgb(p) for p in palette]
    if not rgb:
        return []
    cols, rows = img.size
    pixels = list(img.getdata())
    grids = [[[FIGURE_SPACE] * cols for _ in range(rows)] for _ in palette]
    for n, pixel in enumerate(pixels):
        char = _color_char(pixel, ramp, black)
        if char.isspace():
            continue
        bright = _full_bright(pixel)
        k = min(range(len(rgb)), key=lambda i: sum((a - b) ** 2 for a, b in zip(bright, rgb[i])))
        grids[k][n // cols][n % cols] = char
    return [("\n".join("".join(row) for row in grid), color) for grid, color in zip(grids, palette)
            if any(not c.isspace() for row in grid for c in row)]


def image_to_color_layers(image, cols: int, rows: int | None = None, *, colors=6,
                          ramp: str = GRID_RAMP, black: float = _BLACK) -> list[tuple[str, str]]:
    """A color picture as layers for signs in one spot: [(grid text, hex color), ...], one per
    color. `colors` is how many colors to pick from the picture, or a list of hex colors to use.
    Each cell goes to the layer of its nearest color; its brightness picks the character. Cells
    darker than `black` (0-1, by their brightest channel) are left blank, and so is what is
    transparent. Black is never one of the colors (it is dropped from a given list). Use
    align_grid (or sign_animation) to make the layers line up."""
    Image = _pil()
    img = _flat(_open(image))
    cols, rows = _size(img, cols, rows)
    small = img.resize((cols, rows), Image.Resampling.BOX)
    return _layers(small, _palette([small], colors, ramp, black), ramp, black)


def _small(img, cols, rows, aspect, invert=False):
    """A picture at grid size, in color."""
    rgb = _flat(_open(img), invert)
    return rgb.resize(_size(rgb, cols, rows, aspect), _pil().Resampling.BOX)


def _timed(img):
    """The frames of a picture and the seconds that each one lasts, as browsers show them."""
    from PIL import ImageSequence
    # The other pictures of an MPO (a photo of some phones) aren't an animation: they are for 3D or HDR
    for frame in [img] if img.format == "MPO" else ImageSequence.Iterator(img):
        frame.load()  # a WebP only knows how long a frame lasts then
        ms = frame.info.get("duration") or 0
        yield frame, ms / 1000 if ms > 10 else 0.1


def _picture_frames(img, cols, rows, aspect, invert=False):
    """Frames of an animated picture at grid size: ([(start seconds, image)], length seconds)."""
    frames, t, size = [], 0.0, None
    for frame, seconds in _timed(img):
        rgb = _flat(frame, invert)
        size = size or _size(rgb, cols, rows, aspect)
        frames.append((t, rgb.resize(size, _pil().Resampling.BOX)))
        t += seconds
    return frames, t


def _video_frames(path, cols, rows, aspect):
    """Frames of a video at grid size: ([(start seconds, image)], length seconds)."""
    try:
        import av
    except ImportError:
        raise ImportError("videos need PyAV: pip install av") from None
    Image = _pil()
    frames, size = [], None
    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        rate = float(stream.average_rate) if stream.average_rate else 30.0
        for frame in container.decode(stream):
            t = frame.time if frame.time is not None else len(frames) / rate
            img = frame.to_image()
            size = size or _size(img, cols, rows, aspect)
            frames.append((t, img.resize(size, Image.Resampling.BOX)))
    if not frames:
        raise ValueError(f"no video frames in {path}")
    first = frames[0][0]
    return [(t - first, img) for t, img in frames], frames[-1][0] - first + 1 / rate


def _sampled(source, cols, rows, aspect, frame_ticks, start, duration, max_frames, invert=False):
    """What an animation shows every `frame_ticks` ticks: (its pictures at grid size, by number; the number of the one
    that each frame shows; frame_ticks). source: as in animation_to_grid, or a list of pictures, one per frame."""
    _pil()
    from PIL import UnidentifiedImageError
    if isinstance(source, (list, tuple)):
        frame_ticks = frame_ticks or 4
        small = {id(img): _small(img, cols, rows, aspect, invert) for img in source}
        timeline = [(k * frame_ticks / 40, small[id(img)]) for k, img in enumerate(source)]
        length = len(timeline) * frame_ticks / 40
    else:
        try:
            timeline, length = _picture_frames(_open(source), cols, rows, aspect, invert)
        except UnidentifiedImageError:
            timeline, length = _video_frames(source, cols, rows, aspect)
    starts = [t for t, _ in timeline]
    if frame_ticks is None:
        steps = sorted(b - a for a, b in zip(starts, starts[1:] + [length]) if b > a)
        typical = steps[len(steps) // 2] if steps else 0.1
        frame_ticks = max(1, math.ceil(typical * 40 - 1e-6))
    if len(timeline) == 1:
        length = frame_ticks / 40  # it doesn't move, so one frame is enough
    end = length if duration is None else min(length, start + duration)
    picks = []
    while max_frames is None or len(picks) < max_frames:
        t = start + len(picks) * frame_ticks / 40
        if t >= end - 1e-9:
            break
        picks.append(max(0, bisect_right(starts, t + 1e-9) - 1))  # the frame showing at time t
    if not picks:
        raise ValueError(f"nothing to show between {start} s and {end} s")
    first = {}  # a picture that is several times in a list is a frame that repeats
    picks = [first.setdefault(id(timeline[i][1]), i) for i in picks]
    return {i: timeline[i][1] for i in sorted(set(picks))}, picks, frame_ticks


def animation_to_grid(source, cols: int, rows: int | None = None, *, frame_ticks: int | None = None,
                      ramp: str = GRID_RAMP, invert: bool = False, colors=None, black: float = _BLACK,
                      start: float = 0.0, duration: float | None = None,
                      max_frames: int | None = None) -> tuple[list, int]:
    """Frames for sign_animation from an animated picture (GIF, WebP, APNG; a path or a PIL
    image, needs Pillow) or a video (MP4, WebM, MOV...; a path, needs PyAV: pip install av).
    Many "GIFs" online are really short videos in a loop; both work the same. It can also be a
    list of pictures, one per frame (every 4 ticks if frame_ticks is left out).

    Returns (frames, frame_ticks): the animation sampled every `frame_ticks` ticks (40 per
    second), so it plays at its real speed whatever its own frame rate or frame times. Left
    out, frame_ticks is the source's usual frame time rounded up to whole ticks (a 30 fps video
    gives 2 ticks, 20 frames per second; 1 tick is the fastest a sign can change). Frames held
    longer than that repeat; sign_animation makes repeated frames share their signs.
    Frames are grid texts, or lists of color layers if `colors` is given (one palette for all).
    Cells darker than `black` (0-1) are left blank, as in image_to_grid and image_to_color_layers.
    start, duration: the part to use, in seconds. max_frames: stop after that many frames."""
    pictures, picks, frame_ticks = _sampled(source, cols, rows, CELL_ASPECT, frame_ticks, start, duration, max_frames,
                                            invert)
    if colors is None:
        texts = {i: _gray_grid(img, ramp, invert, black=black) for i, img in pictures.items()}
    else:
        palette = _palette(list(pictures.values()), colors, ramp, black)
        texts = {i: _layers(img, palette, ramp, black) for i, img in pictures.items()}
    return [texts[i] for i in picks], frame_ticks


if __name__ == "__main__":
    # Quick look at a grid in a terminal (figure spaces shown as spaces)
    import sys
    print(image_to_grid(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 40).replace(FIGURE_SPACE, " "))
