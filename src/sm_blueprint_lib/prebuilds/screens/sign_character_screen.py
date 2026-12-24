"""A character screen made of glitch-welded Digital Signs: the 5x8 characters of lcd_font.ttf
(the font of 1602-style LCDs, see lcd_font.py) drawn as a dot matrix.

Signs. All of them sit in one spot, and each one draws one stroke (a set of pixels, usually a
single one) at one position, with dots placed by blanks and line breaks. A sign shows its text
while its input is on and signs in one spot draw all their texts, so a character is the union
of the strokes that are on. The fewest signs per position is then the fewest strokes whose
unions give every character (see character_strokes):
    all 189 characters 40, ASCII 35, A-Z and 0-9 27, digits 10.
These are minimums: positions are independent, so a sign can't be shared between two of them,
and test_sign_character_screen.py proves the 40 and the 35 (it finds that many lit pixels of
which no two can be in one stroke).

Logic. 2 gates per sign: X, an XOR wired to itself, holds the stroke and drives the sign; W, an
AND, toggles it. The game removes connections that go both ways between two parts (X -> W and
W -> X), so cells go in pairs a, b wired crosswise, a loop of 4 parts:
    Xa -> Wb -> Xb -> Wa -> Xa        Wa = AND(Xb, S, Ca), Wb = AND(Xa, S, Cb)
S is on for the selected position, R (one per position) toggles all its strokes, and C (one per
stroke, shared by the whole screen) picks strokes. A write is:
    1. C on for every stroke: both cells of a pair become Xa ^ Xb.
    2. The same again: both become (Xa ^ Xb) ^ (Xa ^ Xb) = 0, and R turns every stroke on.
    3. C on for the strokes the new character doesn't have: those go off.
Other positions have S and R off, so nothing changes there, and what was written before doesn't
matter. The position being written shows other pixels for 4 ticks meanwhile. With an odd number
of strokes, the last cell has a third gate instead of a pair: X -> W -> OR -> X.
A cell can't be a single gate: AND and OR gates wired to themselves can only change one way, NAND
and NOR ones don't stay still, and an XOR toggles with its lines, so without a gate of its own
that combines position and stroke, lines shared by positions would change other positions too.
Shared by the screen: a decoder with one AND per character, the C gates and a few more.
For 16x2 with every character: 1280 signs and 2888 gates, and 32 and 33 more for the cursor.

Cursor. While its input is on, the position on index_input shows a line of 5 pixels right under
its character, as 1602 LCDs do: one more sign per position, driven by an AND of S and the input.
The line goes on the blank row that follows the 8 of the character. The usual ROM of those LCDs
(A00) leaves the last of the 8 free for it, but in this font (A02) the letters stand on that one
and leave the first one free, for accents: the cursor would be over the foot of most characters.

Look. By default the screen is dressed as an LCD 1602A module (module), with a "blue" backlight
and white letters or a "green" one and black letters: a green board with mounting holes, a black
bezel and a row of pins. The bodies of the signs, which would show at the left end of the text,
are inside the bezel, in the layer of the window: blanks at the start of every line push the text
over it, right on its surface. The pins work: D7-D0 are the gates of the character's code, E is
write, CUR shows the cursor and the A ones are the position's. Each pixel is a solid rectangle:
sign_grid.SOLID_DOT, or GRID_DOT on the signs that draw several.

Pixels. A row of "large" ones is a line of text, 0.6 blocks tall. With a sign per pixel, rows can be
closer than lines, as three things move what a sign draws by less than a line:
    - an empty line before or after it, half a line, since the game centers the whole text;
    - the sign itself, a block up or down. 3 blocks are as tall as 5 lines, so along with half lines
      that makes every sixth of a line, 11.2 px;
    - the character: the font has the same round dot, 7 px wide, at several heights. Those of ".",
      "\u2e33" (U+2E33) and "\u00b7" (U+00B7) are 7 px apart, one right on top of the other.
Rows of "tiny" pixels are a ninth of a line apart, 7.4 px, and take those three characters by turns, so
a character with the blank row under it is just as tall as a line of text. Columns are 7 px apart.
A dot takes 13 px in its text, so signs that draw several pixels don't pay off: there is one for each.

Start. The lift places a blueprint with every gate off, so the screen starts blank. The first time the
game loads it, its gates don't start working all at once: wait a few seconds before writing.

Layout. The logic is glitch-welded too (doglitchweld): every gate in one block out of sight or, if
not, one per block in a box behind the screen. The ones of the inputs stay within reach, one per
block, with a Switch per bit, a Button to write and a Switch for the cursor on their front
(switches). Everything is in one piece.

Writing: set the character code on char_input and the position on index_input (0 is the top
left one, row by row) and turn write on, all at the same tick, and keep them 7 ticks. Its
rising edge writes the character once, however long write stays on, and the new pixels are
there 10 ticks after it (the last stroke 11, if they are odd). It reads the position on ticks 1
to 6 after write turns on, and the code on ticks 4 and 5. So it takes a write every 7 ticks, or
every 6 if the code and the position change 1 tick after write turns on. Codes outside the
charset write a blank. Connect each bit to the OR gate of its pair, the lower one (or to both); a
bit with nothing connected is a 0.
"""
import math
from dataclasses import dataclass
from functools import lru_cache

from numpy import ndarray

from ...blocks import PlasticBlock
from ...bases.parts.baseboundablepart import BaseBoundablePart
from ...blueprint import Blueprint
from ...parts import Button, LogicGate, SmallDigitalSign, Switch
from ...pos import *
from ...sign_grid import (CELL_PX, FIGURE_SPACE, GRID_DOT, LINE_BLOCKS, LINE_PX, PUNCTUATION_SPACE, PX_BLOCKS,
                          SOLID_DOT, align_grid, full_cells, grid_cells, is_grid_text, measured_cells)
from ...utils import _old_connect, get_bits_required, num_to_bit_list
from .lcd_font import LCD_GLYPHS, lcd_glyph

__all__ = ["MODULE_COLORS", "SignCharacterScreen", "character_strokes", "dot_matrix_text", "sign_character_screen"]

# Widths of the blanks, in px of the font (48 per em), measured in game
_BLANK_PX = {FIGURE_SPACE: CELL_PX, PUNCTUATION_SPACE: 13, "\u2003": 48, "\u2002": 24, "\u2004": 16,
             "\u2005": 12, " ": 12, "\u2009": 10, "\u2006": 8, "\u200a": 5}

# Looks of an LCD 1602A module: the colors of its backlight and its letters
MODULE_COLORS = {"blue": ("4142F9", "FFFFFF"), "green": ("C0E747", "000000")}
_BOARD_COLOR, _BEZEL_COLOR, _PIN_COLOR = "03973C", "1B262D", "C8C8C8"
# Widths of the pin labels' letters: measured in game, but C, R and U, which are from the font
_LETTER_PX = {"A": 31, "B": 31, "C": 30, "D": 35, "E": 27, "K": 30, "L": 26, "R": 30, "U": 35}


# The 27 strokes that make A-Z and 0-9 (the minimum, from an exact set cover). Bit 5 * y + x of
# a stroke is its pixel (x, y).
_ALNUM_STROKES = (
    0x5108400000, 0xF840000020, 0x004208C5C0, 0x423E953100, 0x7460800180, 0x00000003E0, 0x30080001C0,
    0x046318C400, 0x2108421080, 0x3250842380, 0x2108A8C620, 0x222108C400, 0x8C7F18C5C0, 0x74610787E0,
    0x0000400800, 0x7442108000, 0x806310C400, 0x0842108420, 0x8A4A308420, 0x8C50414620, 0x0080004400,
    0x0004444000, 0x0040022220, 0x0000E08000, 0x002318C620, 0xF8888845C0, 0x10000045C0,
)


# Tiny pixels: px from one column to the next, and the dots that rows take by turns, from the lowest one up, with
# the px from the baseline to their middle. Three rows take 2 sixths of a line
_TINY_PITCH = 7
_TINY_DOTS = ((".", 3.5), ("\u2e33", 10.5), ("\u00b7", 17.5))
# Their cursor is one sign: a solid bar as wide as 5 pixels, that starts 2 px to the right of the middle of the first
# one. It is made of combining marks, which take no width and can be drawn over a blank: a double vertical line and
# the one that fits in it, 12x8 px, 4 times 8 px apart. Each mark goes twice, so their soft edges don't show
_TINY_CURSOR = ("\u2006".join(["\u0348\u0348\u0329\u0329"] * 4), -7)
_LINE_MIDDLE = 6  # px from the baseline of a line up to its middle


@dataclass
class SignCharacterScreen:
    """What sign_character_screen built. signs and cells are [row, column, stroke]."""
    signs: ndarray        # the sign of each stroke
    cells: ndarray        # the XOR gate that holds each stroke and drives its sign
    strokes: list         # the pixels (x, y) each stroke draws
    char_input: ndarray   # [8, 2]: (NOR, OR) for each bit of the code, bit 0 first: connect
                          # the bit to the OR, or to both
    index_input: ndarray  # [bits, 2]: the same for the position
    write: LogicGate      # OR: each rising edge writes the character
    cursor: LogicGate | None  # OR: the cursor shows at the position on index_input while it's on
    char_switches: list   # the Switch of each bit of the code, bit 0 first; empty if none
    index_switches: list  # the same for the position
    write_button: Button | None
    cursor_switch: Switch | None
    logic: list           # every gate but the ones above
    select: list          # one AND per position, on while index_input has it
    glyphs: dict          # code -> its AND gate in the character decoder
    cursor_gates: ndarray | None  # [row, column]: the AND gate that shows the cursor there
    cursor_signs: ndarray | None  # [row, column, n]: the signs it drives, usually one
    backdrop: object      # the block right behind the text, or None
    module: list          # the other parts of the LCD module: bezel, board, pins and their labels
    size: tuple           # (width, height) of the dot matrix, in pixels
    pixel_blocks: tuple   # (width, height) of a pixel in blocks, as calibrated on Small signs


def _glyph_mask(code):
    return sum(1 << (5 * y + x) for y, row in enumerate(lcd_glyph(code)) for x in range(5) if row >> (4 - x) & 1)


def _pixels(stroke):
    return [(n % 5, n // 5) for n in range(45) if stroke >> n & 1]  # row 8, under the character, is the cursor's


def character_strokes(charset: str | None = None, single_pixels: bool = False) -> list[int]:
    """Strokes whose unions give every character of `charset` (None: all of LCD_GLYPHS), as few as
    it knows: the pixels some character uses, one stroke per character, or, for letters A-Z and
    digits, a precomputed set. A character lights the strokes that fit inside it. Bit 5 * y + x
    of a stroke is pixel (x, y). single_pixels: only consider strokes of one pixel."""
    masks = {_glyph_mask(c) for c in (LCD_GLYPHS if charset is None else charset)} - {0}
    options = [[1 << n for n in range(40) if any(m >> n & 1 for m in masks)]]
    if not single_pixels:
        options.append(sorted(masks))
        options.append([s for s in _ALNUM_STROKES if any(s & m == s for m in masks)])
    def draws_all(strokes):
        for m in masks:
            drawn = 0
            for s in strokes:
                if s & m == s:
                    drawn |= s
            if drawn != m:
                return False
        return True
    return min((o for o in options if draws_all(o)), key=len)


def dot_matrix_text(pixels, width: int, height: int, dot: str = GRID_DOT, pitch: str = FIGURE_SPACE * 2) -> str:
    """Text for a sign that shows dots at some pixels (x, y) of a width x height dot matrix, the
    top left one being (0, 0). `dot` is what draws a pixel, one or more characters, and `pitch`
    the blank text from one column to the next. Every text has `height` lines. Texts with one dot
    each line up in one spot as they are. With more dots, use a dot of grid text (GRID_DOT or
    GRID_CHARS) and a pitch of figure spaces, at least as many as the cells of the dot, which takes
    their place, and pass the texts through align_grid."""
    pixels = set(pixels)
    several = len(pixels) > 1
    lines = []
    for y in range(height):
        row = [x for x in range(width) if (x, y) in pixels]
        if several:
            lit = dot + pitch[int(grid_cells(dot)):]
            lines.append("".join(lit if x in row else pitch for x in range(width)) if row else "")
        else:
            lines.append(pitch * row[0] + dot + pitch * (width - 1 - row[0]) if row else "")
    return "\n".join(lines)


def _trimmed(text):
    """The grid text without the blanks at the end of its lines, but for the first of the longest
    ones that draw something: its width, which sets the size of the font, stays."""
    lines = text.split("\n")
    longest = max(range(len(lines)), key=lambda k: (grid_cells(lines[k]), not lines[k].isspace()))
    return "\n".join(line if k == longest else line.rstrip() for k, line in enumerate(lines))


def _position_colors(color, ncols, nrows):
    """[row][column] colors, from one color for all, one per row or one per position."""
    def single(value):  # a hex string or (r, g, b)
        return isinstance(value, str) or (len(value) == 3 and all(isinstance(v, int) for v in value))
    rows = [color] * nrows if single(color) else list(color)
    rows = [[row] * ncols if single(row) else list(row) for row in rows]
    if len(rows) != nrows or any(len(row) != ncols for row in rows):
        raise ValueError(f"color must be one color, a list of {nrows} (one per row), or {nrows} lists of "
                         f"{ncols} (one per position)")
    return rows


def _inputs(code_spots, index_spots, write_spot, cursor_spot, switches, paint=None):
    """The parts to reach in game. *_spots: where their gates go: for each bit, bit 0 first, a NOR and an
    OR, and one for write and another for the cursor (None: without it). switches: also make a Switch for
    each bit and for the cursor and a Button for write, mounted on the front of their gates, on the OR one
    of a bit. paint: color of the gates (None: that of their switches). Returns (char_input, index_input,
    write, cursor, char_switches, index_switches, write_button, cursor_switch)."""
    def mounted(part, gate, color):
        """A Switch or a Button that stands on the front of a gate, instead of on top of something."""
        return part(gate.pos + (0, -2, 0), color).rotate("south", "up")

    def bits_of(spots, color):
        gates, made = ndarray((len(spots), 2), dtype=object), []
        for b, (nor_spot, or_spot) in enumerate(spots):
            gates[b] = LogicGate(nor_spot, paint or color, "nor"), LogicGate(or_spot, paint or color, "or")
            gates[b, 0].controller.active = True  # on while the bit is off
            _old_connect(gates[b, 1], gates[b, 0])  # a gate with no inputs is off: a pin left alone is a 0
            if switches:
                made.append(mounted(Switch, gates[b, 1], color))
                _old_connect(made[b], list(gates[b]))
        return gates, made

    def single(spot, driver, color):
        gate, made = LogicGate(spot, paint or color, "or"), None
        if switches:
            made = mounted(driver, gate, color)
            _old_connect(made, gate)
        return gate, made

    char_input, char_switches = bits_of(code_spots, "FF0000")
    index_input, index_switches = bits_of(index_spots, "FFFF00")
    write, write_button = single(write_spot, Button, "FFFFFF")
    cursor, cursor_switch = single(cursor_spot, Switch, "00FFFF") if cursor_spot else (None, None)
    return char_input, index_input, write, cursor, char_switches, index_switches, write_button, cursor_switch


def _panel_spots(corner, bits, cursor):
    """_inputs' spots for a plain panel that hangs from what is over it: a column for each bit of the code,
    NOR over OR, one for each bit of the position, and a gate to write and another for the cursor, with
    gaps between them; high bits on the left."""
    def column(x):
        return [corner + (x, 0, row) for row in (1, 0)]
    return ([column(7 - b) for b in range(8)], [column(8 + bits - b) for b in range(bits)],
            column(10 + bits)[0], column(13 + bits)[0] if cursor else None)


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
    """(blocks to raise a sign, its text) to draw `text` that many sixths of a line over the middle of the sign.
    An empty line after it raises it half a line and one before it lowers it, and a block is 10 sixths."""
    blocks = (sixths + 1) % 3 - 1  # 0, 1 or -1: what is left is a whole number of half lines
    halves = (sixths - 10 * blocks) // 3
    return blocks, "\n" * max(0, -halves) + text + "\n" * max(0, halves)


def _lcd_module(pos, bits, cursor, text_width, text_height, backlight, backlight_color):
    """The parts that make a screen look like an LCD 1602A module, in its proportions (a 16x2 one is
    67x32 blocks, for 80 x 36 mm), around a text of that size in blocks centered on a sign at pos.
    Returns (window, other parts, spots for _inputs, lowest corner, width and height of the space for
    logic behind the board, clear of its holes). The left bar of the bezel, which ends at the window,
    is at least 3 blocks wide and 2 deep, to hide a Small sign in the window's layer."""
    alone = ["E", "CUR"] if cursor else ["E"]  # the pins with one gate
    pins = ["BLK", "BLA"] + [f"D{b}" for b in reversed(range(8))] + alone + [f"A{b}" for b in reversed(range(bits))]
    # Everything is centered on x = pos.x + 1.5 and z = pos.z + 1: odd widths and even heights
    win_w, win_h = math.ceil(text_width + 7) | 1, math.ceil((text_height + 2.6) / 2) * 2
    bar = max(3, (2 * len(pins) + 1 - win_w + 1) // 2)  # the bezel is wider than the row of pins
    win_x, win_z = pos.x + (3 - win_w) // 2, pos.z + 1 - win_h // 2
    bezel_x, bezel_z, bezel_w = win_x - bar, win_z - 4, win_w + 2 * bar
    board_x, board_z, board_w, board_h = bezel_x - 4, bezel_z - 5, bezel_w + 8, win_h + 18

    # From the front: the bezel fills y - 2 and y - 1, the window, the signs and the pins y - 1, and
    # the board y. The text of the signs shows right in front of the window
    y = pos.y
    window = backlight((win_x, y - 1, win_z), backlight_color, (win_w, 1, win_h))
    parts = [PlasticBlock((bezel_x, y - 2, win_z), _BEZEL_COLOR, (bar, 2, win_h)),
             PlasticBlock((win_x + win_w, y - 2, win_z), _BEZEL_COLOR, (bar, 2, win_h)),
             PlasticBlock((bezel_x, y - 2, bezel_z), _BEZEL_COLOR, (bezel_w, 2, 4)),
             PlasticBlock((bezel_x, y - 2, win_z + win_h), _BEZEL_COLOR, (bezel_w, 2, 4))]
    # The board, with a 2x2 hole 1 block from each corner
    strips = [(0, 0, board_w, 1), (0, 3, board_w, board_h - 6), (0, board_h - 1, board_w, 1)]
    for z in (1, board_h - 3):
        strips += [(0, z, 1, 2), (3, z, board_w - 6, 2), (board_w - 1, z, 1, 2)]
    parts += [PlasticBlock((board_x + x, y, board_z + z), _BOARD_COLOR, (w, 1, h)) for x, z, w, h in strips]

    # The pins, 1x2 blocks each and 2 apart, on the lower edge of the board to the right. Those of
    # the inputs are their gates, NOR over OR; a block completes the ones with one gate
    pin_x = {pin: board_x + board_w - 7 - 2 * k for k, pin in enumerate(reversed(pins))}
    parts += [PlasticBlock((pin_x[pin], y - 1, board_z), _PIN_COLOR, (1, 1, 2)) for pin in ("BLK", "BLA")]
    parts += [PlasticBlock((pin_x[pin], y - 1, board_z + 1), _PIN_COLOR, (1, 1, 1)) for pin in alone]
    def spots(pin):
        return [Pos(pin_x[pin], y, board_z + row) for row in (1, 0)]
    inputs = ([spots(f"D{b}") for b in range(8)], [spots(f"A{b}") for b in range(bits)], spots("E")[1],
              spots("CUR")[1] if cursor else None)

    # Their labels, all in one sign inside the bezel's lower bar. In px, from x = 0:
    px, line = PX_BLOCKS["small"], LINE_BLOCKS["small"]
    widths = [sum(_LETTER_PX.get(char, CELL_PX) for char in pin) for pin in pins]
    edges = [round((pin_x[pin] + 0.5) / px - width / 2) for pin, width in zip(pins, widths)]  # left ones
    names = "".join(_blanks(edge - end) + pin for pin, edge, end in
                    zip(pins, edges, [edges[0]] + [edge + width for edge, width in zip(edges, widths)]))
    center = (edges[0] + sum(widths) / 2) * px  # in blocks: where the game centers the text on its sign
    sign_x = math.floor(center - 1.5 - 20 * px)
    lines_up = round(2 * (bezel_z + 2 - (board_z + 2.8)) / line)  # empty lines push it down
    parts.append(SmallDigitalSign((sign_x, y, bezel_z + 1), "FFFFFF",
                                  "\n" * lines_up + _blanks((center - 1.5 - sign_x) / px) + names))
    return window, parts, inputs, (Pos(board_x + 3, y + 2, board_z), board_w - 6, board_h)


def _tiny_lcd_module(pos, bits, cursor, text_width, text_height, backlight, backlight_color):
    """The same as _lcd_module, but as small as its pins allow: they are side by side, and the board has no holes. The
    text is centered on a sign at pos, or half a block over it if the window is an odd number of blocks tall. The left
    side of the bezel, 3 blocks wide, hides Small signs up to a block over or under pos."""
    pins = [f"D{b}" for b in reversed(range(8))] + ["E"] + ["CUR"] * cursor + [f"A{b}" for b in reversed(range(bits))]
    # Everything is centered on the block at pos.x + 1: odd widths
    middle = pos.x + 1
    win_w, win_h = math.ceil(text_width + 1) | 1, math.ceil(text_height + 0.6)
    win_x, win_z = middle - win_w // 2, pos.z + 1 - win_h // 2
    half = max(win_w // 2 + 3, len(pins) // 2) + 1  # of the board
    board_x, board_z, board_w, board_h = middle - half, win_z - 5, 2 * half + 1, win_h + 7

    # From the front: the bezel fills y - 2 and y - 1, the window, the signs and the pins y - 1, and the board y. The
    # text of the signs shows right in front of the window. The bezel can't be level with it: seen in game, the
    # screen of a sign shows through a block that is no deeper than it
    y = pos.y
    window = backlight((win_x, y - 1, win_z), backlight_color, (win_w, 1, win_h))
    parts = [PlasticBlock((x, y - 2, win_z), _BEZEL_COLOR, (3, 2, win_h)) for x in (win_x - 3, win_x + win_w)]
    parts += [PlasticBlock((win_x - 3, y - 2, z), _BEZEL_COLOR, (win_w + 6, 2, 1)) for z in (win_z - 1, win_z + win_h)]
    parts.append(PlasticBlock((board_x, y, board_z), _BOARD_COLOR, (board_w, 1, board_h)))

    # The pins are the gates of the inputs, NOR over OR, on the lower edge of the board
    pin_x = {pin: middle - (len(pins) - 1) // 2 + k for k, pin in enumerate(pins)}
    def spots(pin):
        return [Pos(pin_x[pin], y, board_z + row) for row in (1, 0)]
    inputs = ([spots(f"D{b}") for b in range(8)], [spots(f"A{b}") for b in range(bits)], spots("E")[1],
              spots("CUR")[1] if cursor else None)

    # Their labels, right over them and a block under the bezel, which would hide them from above: all in one sign,
    # inside its left side. In px, from its center, the text starts half the width of its letters to the left
    px, line = PX_BLOCKS["small"], LINE_BLOCKS["small"]
    widths = [sum(_LETTER_PX.get(char, CELL_PX) for char in pin) for pin in pins]
    at, names = -sum(widths) / 2, ""
    for pin, width in zip(pins, widths):
        edge = round((pin_x[pin] + 0.5 - (win_x - 1.5)) / px - width / 2)
        names += _blanks(edge - at) + pin
        at = edge + width
    lines_up = round(2 * (win_z + 1.1 - (board_z + 2.5)) / line)  # empty lines push it down; capitals are 0.1 higher
    parts.append(SmallDigitalSign((win_x - 3, y, win_z), "FFFFFF", "\n" * lines_up + names))
    return window, parts, inputs, (Pos(board_x, y + 2, board_z), board_w, board_h)


@dataclass
class _Layout:
    """Where the parts of a screen go. A part at y fills the block at y - 1 (its default rotation) and a block at
    y fills y: the signs are at pos.y - 1 and what is behind them at pos.y."""
    draws: list    # [position]: (Pos, text) of the signs of its strokes and then of its cursor
    window: BaseBoundablePart | None  # what is right behind the text
    others: list   # the other parts of the module
    spots: tuple   # for _inputs
    weld_pos: Pos  # where the logic goes if it is glitch-welded
    behind: tuple  # and if it spreads: lowest corner, width and height of the space for it
    pixel: tuple   # (width, height) of a pixel in blocks


def _size(ncols, nrows, cursor):
    """(width, height) of the dot matrix, in pixels: characters of 5x8 and a blank one between them. The cursor of the
    last row goes under it."""
    return 6 * ncols - 1, 9 * nrows - (0 if cursor else 1)


def _large_layout(pos, ncols, nrows, bits, strokes, cursor, module, backlight, backdrop, panel_pos, dot, pitch,
                  on_grid):
    """The _Layout of a screen with a line of text per row of pixels: all the signs are in one spot."""
    side_by_side, pitch_px = dot or GRID_DOT, sum(_BLANK_PX[c] for c in pitch)
    width, height = _size(ncols, nrows, cursor)
    # What the signs of a position draw: its strokes and its cursor, in one sign if its dots line up
    underline = [1 << n for n in range(40, 45)] if cursor else []
    drawn = strokes + ([sum(underline)] if cursor and on_grid else underline)
    texts = [dot_matrix_text([(c * 6 + x, r * 9 + y) for x, y in _pixels(s)], width, height, side_by_side, pitch)
             for r in range(nrows) for c in range(ncols) for s in drawn]
    lead_px = 0  # from the signs' center to the middle of the first column's dot
    text_px = width * pitch_px
    if on_grid:
        texts = [_trimmed(t) for t in align_grid(texts)[0]]
        lead_px = (measured_cells(side_by_side) - min(measured_cells(t) for t in texts)) / 2 * CELL_PX
        text_px = max(full_cells(t) for t in texts) * CELL_PX
    if dot is None and not any(s & (s - 1) for s in strokes):
        # The signs with a single dot take the more solid one, which the game centers at the same place
        texts = [t.replace(GRID_DOT, SOLID_DOT) if t.count(GRID_DOT) == 1 else t for t in texts]
    font = "small" if module or text_px > SmallDigitalSign.MAX_TEXT_LENGTH * CELL_PX else "normal"
    column, row_height = pitch_px * PX_BLOCKS[font], LINE_BLOCKS[font]  # size of a pixel in blocks

    if module:
        block, others, spots, behind = _lcd_module(pos, bits, cursor, width * column, height * row_height,
                                                   backlight, MODULE_COLORS[module][0])
        # The signs are inside the bezel, next to the window, and blanks at the start of every line
        # push the text over it (they don't count when the game centers it). It is so far that the
        # font is always the small one, whatever the width of the text
        sign_pos = Pos(block.pos.x - 3, pos.y, pos.z)
        first_x = block.pos.x + block.bounds.x / 2 - (width - 1) / 2 * column
        push = _blanks((first_x - sign_pos.x - 1.5) / PX_BLOCKS[font] - lead_px)
        texts = ["\n".join((push + line).rstrip() for line in t.split("\n")) for t in texts]
        weld_pos = Pos(block.pos.x - 2, pos.y, pos.z + 3)  # in the core of the bezel
    else:
        # Every text has its first column at the signs' center + lead: move the signs so that the
        # middle column is at pos
        lead = lead_px * PX_BLOCKS[font]
        sign_pos = pos + (-round((width - 1) / 2 * column + lead), 0, 0)
        # The blocks behind the text and a margin of 1, wide enough for the panel hanging from them
        first_x, center_z = sign_pos.x + 1.5 + lead, pos.z + 1
        last_x, half_height = first_x + (width - 1) * column, height * row_height / 2
        margin = column / 2 + 1
        x0, x1 = math.floor(first_x - margin), math.ceil(last_x + margin)
        z0, z1 = math.floor(center_z - half_height - 1), math.ceil(center_z + half_height + 1)
        if panel_pos is None:
            panel_width = (14 if cursor else 11) + bits
            panel_x = round((first_x + last_x - panel_width) / 2)
            x0, x1 = min(x0, panel_x), max(x1, panel_x + panel_width)
            panel_pos = (panel_x, pos.y + 1, z0 - 2)
        block = PlasticBlock((x0, pos.y, z0), backdrop, (x1 - x0, 1, z1 - z0)) if backdrop else None
        others, spots = [], _panel_spots(check_pos(panel_pos), bits, cursor)
        weld_pos = sign_pos + (1, 2 if backdrop else 1, 0)  # touching the backdrop or the signs
        bottom = z0 if backdrop else pos.z
        behind = Pos(x0, weld_pos.y, bottom), x1 - x0, z1 - bottom
    draws = [[(sign_pos, text) for text in texts[n:n + len(drawn)]] for n in range(0, len(texts), len(drawn))]
    return _Layout(draws, block, others, spots, weld_pos, behind, (column, row_height))


def _tiny_layout(pos, ncols, nrows, bits, strokes, cursor, module, backlight):
    """The _Layout of a screen with tiny pixels, with a sign for each one. The signs are inside the bezel, next to
    the window, in 3 spots, one over another."""
    width, height = _size(ncols, nrows, cursor)
    px, sixth = PX_BLOCKS["small"], LINE_PX / 6
    pixel = _TINY_PITCH * px, 2 / 3 * sixth * px
    window, others, spots, behind = _tiny_lcd_module(pos, bits, cursor, width * pixel[0], height * pixel[1],
                                                     backlight, MODULE_COLORS[module][0])
    sign_pos = Pos(window.pos.x - 3, pos.y, pos.z)
    # The game centers a text on what it draws, so blanks before it move its middle exactly their width. There
    # are always enough of them for the text to be in the small font
    first = round((pos.x - sign_pos.x) / px - (width - 1) / 2 * _TINY_PITCH)  # to the middle of the first column
    # Rows count from the lowest one, that of the last cursors, up. `lowest` is its height over the middle of the
    # signs, in sixths of a line: the one that leaves the text closest to the middle of the window
    middle = (window.pos.z + window.bounds.z / 2 - pos.z - 1) / px
    lowest = middle - (9 * nrows - 1 - (height - 1) / 2) * 2 / 3 * sixth - (_TINY_DOTS[0][1] - _LINE_MIDDLE)
    lowest = 2 * round(lowest / (2 * sixth))

    def sign(sixths, right, text):
        """(position, text) of a sign that draws a text that many sixths of a line over the lowest row, `right` px
        from the middle of the first column."""
        blocks, text = _raised(lowest + sixths, _blanks(first + right) + text)
        return sign_pos + (0, 0, blocks), text

    draws, (bar, bar_height) = [], _TINY_CURSOR
    for k in range(ncols * nrows):
        r, c = divmod(k, ncols)
        under, left = 9 * (nrows - 1 - r), 6 * c * _TINY_PITCH  # the row of its cursor, and its first column
        draws.append([sign((under + 8 - y) // 3 * 2, left + x * _TINY_PITCH, _TINY_DOTS[(8 - y) % 3][0])
                      for stroke in strokes for x, y in _pixels(stroke)])
        if cursor:
            draws[k].append(sign(under // 3 * 2 + round((_TINY_DOTS[0][1] - bar_height) / sixth), left + 2, bar))
    weld_pos = Pos(window.pos.x - 2, pos.y, pos.z)  # in the core of the bezel
    return _Layout(draws, window, others, spots, weld_pos, behind, pixel)


def sign_character_screen(bp: Blueprint, ncols: int, nrows: int, pos: Pos | Sequence = (0, 0, 0), *,
                          color: str | Sequence | None = None, pixels: str = "large", module: str | None = "blue",
                          backlight: type[BaseBoundablePart] = PlasticBlock,
                          charset: str | None = None, cursor: bool = True, doglitchweld: bool = True,
                          switches: bool = True, dot: str | None = None, pitch: str = FIGURE_SPACE * 2,
                          backdrop: str | None = "222222", logic_pos: Pos | Sequence | None = None,
                          panel_pos: Pos | Sequence | None = None) -> SignCharacterScreen:
    """A screen of ncols x nrows characters of 5x8 pixels, with a blank pixel between them. It starts blank.

    pos: the text is centered on a Small sign at pos (the signs themselves are moved left by
        whole blocks). It faces the same way as a sign placed there.
    color: the color of the letters, "FF0000" or (255, 0, 0): one for all, a list with one per
        row, or a list per row with one per position. It takes no extra parts, but stays with
        the position whatever is written there. It is the paint color of the signs; their
        default, "DF7F01", shows cyan letters (the paint gun's orange is "DF7F00"). None: the
        module's, or cyan without one.
    pixels: their size: "large", 0.48 x 0.6 blocks, or "tiny", 0.063 x 0.067 and round. A 16x2
        module is 67x32 or 17x9 blocks. Tiny ones need a module, whose window can be half a block
        higher than a sign at pos, and take a sign for each pixel that some character of the
        charset uses.
    module: dress it as an LCD 1602A module with a "blue" backlight (white letters) or a "green"
        one (black letters). Its pins are the gates to write with, D7-D0 for the code, E for
        write, CUR for the cursor and A4-A0 for the position. None: a plain block behind the text.
    backlight: the type of block of the module's window. Plastic is the smoothest one; seen in
        game, none of the others lights the window up at night.
    charset: the characters it can show, e.g. "0123456789"; None for all. A blank always can.
        The fewer characters, the fewer parts: signs per position are 40 with all of them, 35
        with ASCII, 27 with A-Z and 0-9, 10 with digits (35 in both with tiny pixels).
    cursor: have one more input that shows a cursor while it's on, a line right under the
        character at the position on index_input. It takes a sign and a gate per position. To
        make it blink, turn the input on and off.
    doglitchweld: put the logic in one block, as in midi_converter. If not, it goes in a box
        behind the screen, one gate per block. The gates of the inputs (char_input, index_input,
        write and cursor) are apart either way, one per block.
    switches: also make a Switch for each bit of the code and of the position and for the cursor,
        and a Button for write, each on the front of its gate (the lower one, of two) and wired.
        Leave them off to wire your own circuit to the gates.
    dot, pitch: what draws a large pixel, and the blanks from one column to the next. By default, a
        solid rectangle (sign_grid.SOLID_DOT or GRID_DOT) every two figure spaces (54 px of the
        font), which make pixels a bit taller than wide, like on a real 1602 LCD; a row of pixels
        is a line of text, 67 px. Use only the blanks in _BLANK_PX. Signs draw several pixels only
        with grid text for the `dot` (GRID_DOT or GRID_CHARS) and a `pitch` of figure spaces, as
        only then do the dots line up; with others, a cursor takes 5 signs instead of 1.
    backdrop: without a module, color of the block right behind the text (None: no block, and
        the panel isn't attached to the signs).
    logic_pos: where the glitch-welded logic goes, or its lowest corner if it spreads (default:
        inside the bezel, or right behind the rest).
    panel_pos: without a module, where the gates to write with go: the position of the lower gate
        of the code's high bit, at the lower left of their panel (default: right below the
        backdrop, centered).
    """
    pos = check_pos(pos)
    count = ncols * nrows
    if count > 253:  # a shared gate connects to every position and to 2 more
        raise ValueError(f"{count} characters: a gate takes 255 connections, so at most 253 fit")
    if not pitch or set(pitch) - set(_BLANK_PX):
        raise ValueError(f"pitch must be made of these blanks: {sorted(map(hex, map(ord, _BLANK_PX)))}")
    if module is not None and module not in MODULE_COLORS:
        raise ValueError(f"module must be one of {', '.join(MODULE_COLORS)} or None, got {module!r}")
    if module and panel_pos is not None:
        raise ValueError("panel_pos is for screens without a module: the gates to write with are its pins")
    if pixels not in ("large", "tiny"):
        raise ValueError(f"pixels must be large or tiny, got {pixels!r}")
    if pixels == "tiny" and (module is None or dot is not None or pitch != FIGURE_SPACE * 2):
        raise ValueError("tiny pixels need a module, and dot and pitch are for the large ones")
    colors = _position_colors(color or (MODULE_COLORS[module][1] if module else "DF7F01"), ncols, nrows)

    codes = sorted(LCD_GLYPHS) if charset is None else sorted({ord(c) for c in charset} & set(LCD_GLYPHS))
    if not codes:
        raise ValueError("charset has no character with something to draw")
    side_by_side = dot or GRID_DOT  # what draws the pixels if some signs draw several
    on_grid = pixels == "large" and is_grid_text(side_by_side) and not any(c.isspace() for c in side_by_side) \
        and set(pitch) == {FIGURE_SPACE} and grid_cells(side_by_side) <= len(pitch)
    strokes = character_strokes("".join(map(chr, codes)), single_pixels=not on_grid)

    bits = get_bits_required(count)
    if pixels == "large":
        layout = _large_layout(pos, ncols, nrows, bits, strokes, cursor, module, backlight, backdrop, panel_pos, dot,
                               pitch, on_grid)
    else:
        layout = _tiny_layout(pos, ncols, nrows, bits, strokes, cursor, module, backlight)
    char_input, index_input, write, cursor_pin, char_switches, index_switches, write_button, cursor_switch = \
        _inputs(*layout.spots, switches, paint=_PIN_COLOR if module else None)
    origin, box_width, box_height = layout.behind
    if logic_pos is not None:
        origin = check_pos(logic_pos)
    elif doglitchweld:
        origin = layout.weld_pos

    logic = []

    def gate(paint, mode, active=False):
        """A gate of the logic, in the same block as the rest or in the next one of the box, which is
        filled by rows from its lowest corner. One that is on at rest has to start on (active)."""
        n = 0 if doglitchweld else len(logic)
        layer, n = divmod(n, box_width * box_height)
        made = LogicGate(origin + (n % box_width, layer, n // box_width), paint, mode)
        made.controller.active = active
        logic.append(made)
        return made

    # From the tick write is on: pulse at 1, middle at 3 and late ones at 5; hold is off, and so
    # the picks on, 2 ticks after each
    write_off = gate("888888", "nor", True)
    pulse = gate("00FF00", "and")
    delays = [gate("00FF00", "or") for _ in range(3)]  # at 2, 3 and 4
    late_glyphs = gate("00FF00", "or")
    late_toggles = gate("00FF00", "or")
    hold = gate("FF0000", "nor", True)
    _old_connect(write, [write_off, pulse])
    _old_connect(write_off, pulse)
    _old_connect(pulse, [delays[0], hold])
    _old_connect(delays[0], delays[1])
    _old_connect(delays[1], [delays[2], hold])
    _old_connect(delays[2], [late_glyphs, late_toggles])
    _old_connect(late_toggles, hold)
    odd = len(strokes) % 2 == 1
    if odd:  # the last stroke is turned off once, 1 tick later, as its loop is 1 tick longer
        hold_last = gate("FF0000", "nor", True)
        _old_connect([delays[0], late_toggles], hold_last)

    picks = [gate("0000FF", "nor") for _ in strokes]
    _old_connect(hold, picks[:-1] if odd else picks)
    if odd:
        _old_connect(hold_last, picks[-1])
    glyphs = {}
    for code in codes:
        glyphs[code] = g = gate("000000", "and")
        ones, mask = num_to_bit_list(code, 8), _glyph_mask(code)
        _old_connect(char_input[~ones, 0], g)
        _old_connect(char_input[ones, 1], g)
        _old_connect(late_glyphs, g)
        _old_connect(g, [c for c, s in zip(picks, strokes) if s & mask == s])

    signs = ndarray((nrows, ncols, len(strokes)), dtype=object)
    cells = ndarray((nrows, ncols, len(strokes)), dtype=object)
    cursor_gates = ndarray((nrows, ncols), dtype=object) if cursor else None
    cursor_signs = ndarray((nrows, ncols, len(layout.draws[0]) - len(strokes)), dtype=object) if cursor else None
    select = []
    for k in range(count):
        r, c = divmod(k, ncols)
        chosen = gate("00FF00", "and", k == 0)  # index 0 at rest
        toggle = gate("FFFF00", "and")
        ones = num_to_bit_list(k, bits)
        _old_connect(index_input[~ones, 0], chosen)
        _old_connect(index_input[ones, 1], chosen)
        _old_connect([chosen, late_toggles], toggle)
        select.append(chosen)
        made, offs = [SmallDigitalSign(spot, colors[r][c], text) for spot, text in layout.draws[k]], []
        for sign in made:
            sign.controller.active = False  # nothing shows until its gate turns on
        for n in range(len(strokes)):
            cell = gate("0000FF", "xor")
            turn_off = gate("000000", "and")
            _old_connect(cell, [cell, made[n]])
            _old_connect([chosen, picks[n]], turn_off)
            _old_connect(toggle, cell)
            offs.append(turn_off)
            signs[r, c, n], cells[r, c, n] = made[n], cell
        for n, turn_off in enumerate(offs):
            if odd and n == len(offs) - 1:
                back = gate("000000", "or")
                _old_connect(cells[r, c, n], turn_off)
                _old_connect(turn_off, back)
                _old_connect(back, cells[r, c, n])
            else:
                _old_connect(cells[r, c, n ^ 1], turn_off)  # read the pair's other cell
                _old_connect(turn_off, cells[r, c, n])
        if cursor:
            cursor_gates[r, c] = gate("00FFFF", "and")
            cursor_signs[r, c] = made[len(strokes):]
            _old_connect([chosen, cursor_pin], cursor_gates[r, c])
            _old_connect(cursor_gates[r, c], list(cursor_signs[r, c]))
    bp.add([list(signs.flat), list(cursor_signs.flat) if cursor else [], logic, list(char_input.flat),
            list(index_input.flat), write, char_switches, index_switches, layout.others]
           + [part for part in (cursor_pin, write_button, cursor_switch, layout.window) if part])
    return SignCharacterScreen(signs, cells, [_pixels(s) for s in strokes], char_input, index_input, write,
                               cursor_pin, char_switches, index_switches, write_button, cursor_switch, logic,
                               select, glyphs, cursor_gates, cursor_signs, layout.window, layout.others,
                               _size(ncols, nrows, cursor), layout.pixel)
