"""Text for Digital Signs that lines up exactly: a character grid, pictures as text, and where
the game places a sign's text.

What the game does with a sign's text (measured in game):

- The font is proportional (Noto Sans / Open Sans widths), but the digits, "+", "=" and the
  figure space U+2007 are exactly as wide, 0.572 em, and in those fonts "~^<>¬±×÷$¢£¤¥" share
  that width too. Text made only of GRID_CHARS and blanks is a true grid of cells.
- A line is 1.41 em tall, so a cell is CELL_ASPECT = 2.49 times as tall as it is wide.
- Lines are drawn left-aligned, in a block centered on the sign. The block is centered on the
  widest line measured *without its blank characters*: blanks count as zero width wherever they
  are (leading, trailing or in between). So a picture with blanks lands to the right of its
  sign's center (center_offset_cells), and signs that must line up need the same measured width
  (align_grid). A picture is centered on its sign only if one of its lines is fully drawn
  (with_full_line). No invisible character counts as drawn.
- The font size depends on the full width: the normal font if the text fits the sign (for grid
  text, up to the sign's MAX_TEXT_LENGTH cells: 6, 11 or 18), else the small font, 0.62 of the
  normal one. CELL_BLOCKS and LINE_BLOCKS give their sizes in blocks.
- Every line counts for the height, empty ones included; the block is centered vertically.
- Signs in the same spot draw all their texts. Where glyphs of different signs overlap, which
  one ends on top isn't predictable, so layers of one picture shouldn't overlap.
"""
import math
from bisect import bisect_right

__all__ = ["FIGURE_SPACE", "PUNCTUATION_SPACE", "GRID_CHARS", "GRID_RAMP", "CELL_EM", "LINE_EM",
           "CELL_ASPECT", "CELL_BLOCKS", "LINE_BLOCKS", "is_grid_text", "grid_cells", "full_cells",
           "measured_cells", "center_offset_cells", "grid_font", "align_grid", "with_full_line",
           "brightness_to_grid", "image_to_grid", "image_to_color_layers", "animation_to_grid"]

FIGURE_SPACE = "\u2007"       # a blank exactly one cell wide
PUNCTUATION_SPACE = "\u2008"  # a blank about half a cell wide (0.27 em)
# Characters as wide as a digit: digits, "+" and "=" measured in game, the rest from the font
GRID_CHARS = "0123456789+=~^<>¬±×÷$¢£¤¥"
# From blank to the densest glyph, spread evenly by how much ink each character has. On a sign
# the text is bright on a dark screen, so more ink looks brighter.
GRID_RAMP = FIGURE_SPACE + "~¬÷×¤7398"
CELL_EM = 0.572
LINE_EM = 1.41
CELL_ASPECT = 2.49
# Measured with 1-block blocks next to signs (a block is 0.25 m)
CELL_BLOCKS = {"small": 0.261, "normal": 0.420}  # width of a grid cell
LINE_BLOCKS = {"small": 0.651, "normal": 1.052}  # height of a line

_CELL_WIDTH = {PUNCTUATION_SPACE: 0.476}  # every other grid character is 1 cell


def is_grid_text(text: str) -> bool:
    """True if every character is a grid character, a figure or punctuation space, a space
    or a line break, so the text's widths can be counted in cells."""
    return all(c in GRID_CHARS or c in (FIGURE_SPACE, PUNCTUATION_SPACE, " ", "\n") for c in text)


def grid_cells(line: str) -> float:
    """Width of one line of grid text, in cells. A plain space counts as a figure space here;
    it is narrower in game (0.45 cell), so pictures should use FIGURE_SPACE."""
    return sum(_CELL_WIDTH.get(c, 1.0) for c in line)


def full_cells(text: str) -> float:
    """Full width of a grid text: its widest line, blanks included."""
    return max((grid_cells(line) for line in text.split("\n")), default=0.0)


def measured_cells(text: str) -> int:
    """Width the game centers a grid text on: its widest line counting drawn characters only
    (blanks count as zero width, wherever they are)."""
    return max((sum(1 for c in line if not c.isspace()) for line in text.split("\n")), default=0)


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
    longest = max(len(line) for lines in shifted for line in lines)
    aligned = ["\n".join(line + FIGURE_SPACE * (longest - len(line)) for line in lines) for lines in shifted]
    return aligned, (width - narrowest) / 2


def with_full_line(text: str, char: str = "~") -> str:
    """Adds a line of `char` as wide as the text under it (and an empty line above it, to keep
    the picture vertically centered). The game then measures the full width and centers the
    picture on its sign. The line is visible; layers that all get it share one line."""
    return "\n" + text + "\n" + char * round(full_cells(text))


def brightness_to_grid(values, ramp: str = GRID_RAMP) -> str:
    """Grid text from rows of brightness values, from 0 (blank) to 1 (the densest character)."""
    top = len(ramp) - 1
    return "\n".join("".join(ramp[max(0, min(top, round(v * top)))] for v in row) for row in values)


def _pil():
    try:
        from PIL import Image
    except ImportError:
        raise ImportError("pictures need Pillow: pip install pillow") from None
    return Image


def _open(image):
    Image = _pil()
    return image if isinstance(image, Image.Image) else Image.open(image)


def _size(img, cols, rows):
    if rows is None:
        rows = max(1, round(cols * img.height / img.width / CELL_ASPECT))
    return cols, rows


def image_to_grid(image, cols: int, rows: int | None = None, *, ramp: str = GRID_RAMP,
                  invert: bool = False, gamma: float = 1.0) -> str:
    """A picture (a path or a PIL image) as grid text, `cols` cells wide. `rows` keeps the
    picture's proportions when left out. Bright pixels get dense characters; use invert=True
    for dark drawings on a light background."""
    Image = _pil()
    img = _open(image).convert("L")
    cols, rows = _size(img, cols, rows)
    return _gray_grid(img.resize((cols, rows), Image.Resampling.BOX), ramp, invert, gamma)


def _gray_grid(small, ramp, invert=False, gamma=1.0):
    """Grid text from a picture already at its grid size."""
    cols, rows = small.size
    values = [(1 - p / 255 if invert else p / 255) ** gamma for p in small.convert("L").getdata()]
    return brightness_to_grid([values[r * cols:(r + 1) * cols] for r in range(rows)], ramp)


def _hex(rgb):
    color = "".join(f"{c:02X}" for c in rgb)
    # The default sign color shows cyan text: use a hair different one
    return "DF7F02" if color == "DF7F01" else color


def _full_bright(rgb):
    top = max(rgb)
    return (255, 255, 255) if top == 0 else tuple(round(c * 255 / top) for c in rgb)


def _palette(images, colors):
    """Hex colors to use: the given list, or `colors` picked from the images."""
    if not isinstance(colors, int):
        return [c.lstrip("#").upper() for c in colors]
    Image = _pil()
    strip = Image.new("RGB", (sum(im.width for im in images), max(im.height for im in images)))
    x = 0
    for im in images:
        strip.paste(im, (x, 0))
        x += im.width
    raw = strip.quantize(colors=colors, method=Image.Quantize.MEDIANCUT).getpalette()[:colors * 3]
    return list(dict.fromkeys(_hex(_full_bright(tuple(raw[i:i + 3]))) for i in range(0, len(raw), 3)))


def _layers(img, palette, ramp):
    """[(text, color)] for one small RGB image: each cell goes to the layer of the color nearest
    to its own (both at full brightness), and its brightness picks the character."""
    rgb = [tuple(int(p[i:i + 2], 16) for i in (0, 2, 4)) for p in palette]
    cols, rows = img.size
    pixels = list(img.getdata())
    top = len(ramp) - 1
    grids = [[[FIGURE_SPACE] * cols for _ in range(rows)] for _ in palette]
    for n, pixel in enumerate(pixels):
        char = ramp[max(0, min(top, round(max(pixel) / 255 * top)))]
        if char.isspace():
            continue
        bright = _full_bright(pixel)
        k = min(range(len(rgb)), key=lambda i: sum((a - b) ** 2 for a, b in zip(bright, rgb[i])))
        grids[k][n // cols][n % cols] = char
    return [("\n".join("".join(row) for row in grid), color) for grid, color in zip(grids, palette)
            if any(not c.isspace() for row in grid for c in row)]


def image_to_color_layers(image, cols: int, rows: int | None = None, *, colors=6,
                          ramp: str = GRID_RAMP) -> list[tuple[str, str]]:
    """A color picture as layers for signs in one spot: [(grid text, hex color), ...], one per
    color. `colors` is how many colors to pick from the picture, or a list of hex colors to use.
    Each cell goes to the layer of its nearest color; its brightness picks the character. Use
    align_grid (or sign_animation) to make the layers line up."""
    Image = _pil()
    img = _open(image).convert("RGB")
    cols, rows = _size(img, cols, rows)
    small = img.resize((cols, rows), Image.Resampling.BOX)
    return _layers(small, _palette([small], colors), ramp)


def _picture_frames(img, cols, rows):
    """Frames of an animated picture at grid size: ([(start seconds, image)], length seconds)."""
    Image = _pil()
    from PIL import ImageSequence
    frames, t, size = [], 0.0, None
    for frame in ImageSequence.Iterator(img):
        rgb = frame.convert("RGB")
        size = size or _size(rgb, cols, rows)
        frames.append((t, rgb.resize(size, Image.Resampling.BOX)))
        t += (frame.info.get("duration") or 100) / 1000
    return frames, t


def _video_frames(path, cols, rows):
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
            size = size or _size(img, cols, rows)
            frames.append((t, img.resize(size, Image.Resampling.BOX)))
    if not frames:
        raise ValueError(f"no video frames in {path}")
    first = frames[0][0]
    return [(t - first, img) for t, img in frames], frames[-1][0] - first + 1 / rate


def animation_to_grid(source, cols: int, rows: int | None = None, *, frame_ticks: int | None = None,
                      ramp: str = GRID_RAMP, invert: bool = False, colors=None, start: float = 0.0,
                      duration: float | None = None, max_frames: int | None = None) -> tuple[list, int]:
    """Frames for sign_animation from an animated picture (GIF, WebP, APNG; a path or a PIL
    image, needs Pillow) or a video (MP4, WebM, MOV...; a path, needs PyAV: pip install av).
    Many "GIFs" online are really short videos in a loop; both work the same.

    Returns (frames, frame_ticks): the animation sampled every `frame_ticks` ticks (40 per
    second), so it plays at its real speed whatever its own frame rate or frame times. Left
    out, frame_ticks is the source's usual frame time rounded up to whole ticks (a 30 fps video
    gives 2 ticks, 20 frames per second; 1 tick is the fastest a sign can change). Frames held
    longer than that repeat; sign_animation makes repeated frames share their signs.
    Frames are grid texts, or lists of color layers if `colors` is given (one palette for all).
    start, duration: the part to use, in seconds. max_frames: stop after that many frames."""
    _pil()
    from PIL import UnidentifiedImageError
    try:
        timeline, length = _picture_frames(_open(source), cols, rows)
    except UnidentifiedImageError:
        timeline, length = _video_frames(source, cols, rows)
    starts = [t for t, _ in timeline]
    if frame_ticks is None:
        steps = sorted(b - a for a, b in zip(starts, starts[1:] + [length]) if b > a)
        typical = steps[len(steps) // 2] if steps else 0.1
        frame_ticks = max(1, math.ceil(typical * 40 - 1e-6))
    end = length if duration is None else min(length, start + duration)
    picks = []
    while max_frames is None or len(picks) < max_frames:
        t = start + len(picks) * frame_ticks / 40
        if t >= end - 1e-9:
            break
        picks.append(max(0, bisect_right(starts, t + 1e-9) - 1))  # the frame showing at time t
    if not picks:
        raise ValueError(f"nothing to show between {start} s and {end} s")
    used = sorted(set(picks))
    if colors is None:
        texts = {i: _gray_grid(timeline[i][1], ramp, invert) for i in used}
    else:
        palette = _palette([timeline[i][1] for i in used], colors)
        texts = {i: _layers(timeline[i][1], palette, ramp) for i in used}
    return [texts[i] for i in picks], frame_ticks


if __name__ == "__main__":
    # Quick look at a grid in a terminal (figure spaces shown as spaces)
    import sys
    print(image_to_grid(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 40).replace(FIGURE_SPACE, " "))
