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
For 16x2 with every character: 1280 signs and 2888 gates.

Look. By default the screen is dressed as an LCD 1602A module (module), with a "blue" backlight
and white letters or a "green" one and black letters: a green board with mounting holes, a black
bezel and a row of pins. The bodies of the signs, which would show at the left end of the text,
are inside the bezel: blanks at the start of every line push the text into the window. The pins
work: D7-D0 are the gates of the character's code, E is write and the A ones are the position's.

Layout. The logic is glitch-welded too (doglitchweld): every gate in one block out of sight,
except the ones to write with, which stay within reach, one per block, with a Switch per bit and
a Button (switches). Everything is in one piece.

Writing: set the character code on char_input and the position on index_input (0 is the top
left one, row by row) and turn write on, all at the same tick, and keep them 7 ticks. Its
rising edge writes the character once, however long write stays on, and the new pixels are
there 10 ticks after it (the last stroke 11, if they are odd). It takes a write every 7 ticks.
Codes outside the charset write a blank.
"""
import math
from dataclasses import dataclass

from numpy import ndarray

from ...blocks import ConcreteBlock1
from ...bases.parts.baseboundablepart import BaseBoundablePart
from ...blueprint import Blueprint
from ...parts import Button, LogicGate, SmallDigitalSign, Switch
from ...pos import *
from ...sign_grid import (CELL_BLOCKS, CELL_EM, FIGURE_SPACE, GRID_CHARS, LINE_BLOCKS,
                          PUNCTUATION_SPACE, align_grid, measured_cells)
from ...utils import _old_connect, get_bits_required, num_to_bit_list
from .lcd_font import LCD_GLYPHS, lcd_glyph

__all__ = ["MODULE_COLORS", "SignCharacterScreen", "character_strokes", "dot_matrix_text", "sign_character_screen"]

# Widths of the blanks a pitch can be made of, in em (measured in game: the figure space is a
# grid cell, the punctuation space 0.476 of one; the rest match the font)
_BLANK_EM = {FIGURE_SPACE: CELL_EM, PUNCTUATION_SPACE: 0.272, "\u2003": 1.0, "\u2002": 0.5,
             "\u2004": 0.333, "\u2005": 0.25, "\u2006": 0.167, "\u200a": 0.1, " ": 0.26}

# Looks of an LCD 1602A module: the colors of its backlight and its letters
MODULE_COLORS = {"blue": ("4142F9", "FFFFFF"), "green": ("C0E747", "000000")}
_BOARD_COLOR, _BEZEL_COLOR, _PIN_COLOR = "03973C", "1B262D", "C8C8C8"
_LETTER_EM = {"A": 0.639, "B": 0.65, "D": 0.73, "E": 0.556, "K": 0.619, "L": 0.524}  # of the pin labels


# The 27 strokes that make A-Z and 0-9 (the minimum, from an exact set cover). Bit 5 * y + x of
# a stroke is its pixel (x, y).
_ALNUM_STROKES = (
    0x5108400000, 0xF840000020, 0x004208C5C0, 0x423E953100, 0x7460800180, 0x00000003E0, 0x30080001C0,
    0x046318C400, 0x2108421080, 0x3250842380, 0x2108A8C620, 0x222108C400, 0x8C7F18C5C0, 0x74610787E0,
    0x0000400800, 0x7442108000, 0x806310C400, 0x0842108420, 0x8A4A308420, 0x8C50414620, 0x0080004400,
    0x0004444000, 0x0040022220, 0x0000E08000, 0x002318C620, 0xF8888845C0, 0x10000045C0,
)


@dataclass
class SignCharacterScreen:
    """What sign_character_screen built. signs and cells are [row, column, stroke]."""
    signs: ndarray        # the sign of each stroke
    cells: ndarray        # the XOR gate that holds each stroke and drives its sign
    strokes: list         # the pixels (x, y) each stroke draws
    char_input: ndarray   # [8, 2]: (NOR, OR) for each bit of the code, bit 0 first: connect
                          # the bit to both
    index_input: ndarray  # [bits, 2]: the same for the position
    write: LogicGate      # OR: each rising edge writes the character
    char_switches: list   # the Switch of each bit of the code, bit 0 first; empty if none
    index_switches: list  # the same for the position
    write_button: Button | None
    logic: list           # every gate but the ones above
    select: list          # one AND per position, on while index_input has it
    glyphs: dict          # code -> its AND gate in the character decoder
    backdrop: object      # the block right behind the text, or None
    module: list          # the other parts of the LCD module: bezel, board, pins and their labels
    size: tuple           # (width, height) of the dot matrix, in pixels
    pixel_blocks: tuple   # (width, height) of a pixel in blocks, as calibrated on Small signs


def _glyph_mask(code):
    return sum(1 << (5 * y + x) for y, row in enumerate(lcd_glyph(code)) for x in range(5) if row >> (4 - x) & 1)


def _pixels(stroke):
    return [(n % 5, n // 5) for n in range(40) if stroke >> n & 1]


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


def dot_matrix_text(pixels, width: int, height: int, dot: str = "88", pitch: str = FIGURE_SPACE * 2) -> str:
    """Text for a sign that shows dots at some pixels (x, y) of a width x height dot matrix, the
    top left one being (0, 0). `dot` is what draws a pixel, one or more characters, and `pitch`
    the blank text from one column to the next. Every text has `height` lines. Texts with one dot
    each line up in one spot as they are. With more dots, use a dot of GRID_CHARS and a pitch of
    figure spaces (each character of the dot takes the place of one), and pass the texts through
    align_grid."""
    pixels = set(pixels)
    several = len(pixels) > 1
    lines = []
    for y in range(height):
        row = [x for x in range(width) if (x, y) in pixels]
        if several:
            lines.append("".join(dot + pitch[len(dot):] if x in row else pitch for x in range(width)) if row else "")
        else:
            lines.append(pitch * row[0] + dot + pitch * (width - 1 - row[0]) if row else "")
    return "\n".join(lines)


def _trimmed(text):
    """The text without the blanks at the end of its lines, but for the first of the longest ones:
    its width, which sets the size of the font, stays."""
    lines = text.split("\n")
    longest = max(range(len(lines)), key=lambda k: len(lines[k]))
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


def _inputs(code_spots, index_spots, write_spot, button_spot, switches, paint=None):
    """The parts to reach in game. *_spots: for each bit, bit 0 first, where its NOR gate, its OR
    gate and its Switch go. paint: color of the gates (None: that of their switches).
    Returns (char_input, index_input, write, char_switches, index_switches, write_button)."""
    def bits_of(spots, color):
        gates, made = ndarray((len(spots), 2), dtype=object), []
        for b, (nor_spot, or_spot, switch_spot) in enumerate(spots):
            gates[b] = LogicGate(nor_spot, paint or color, "nor"), LogicGate(or_spot, paint or color, "or")
            gates[b, 0].controller.active = True  # on while the bit is off
            if switches:
                made.append(Switch(switch_spot, color))
                _old_connect(made[b], list(gates[b]))
        return gates, made

    char_input, char_switches = bits_of(code_spots, "FF0000")
    index_input, index_switches = bits_of(index_spots, "FFFF00")
    write, write_button = LogicGate(write_spot, paint or "FFFFFF", "or"), None
    if switches:
        write_button = Button(button_spot, "FFFFFF")
        _old_connect(write_button, write)
    return char_input, index_input, write, char_switches, index_switches, write_button


def _panel_spots(corner, bits):
    """_inputs' spots for a plain panel: a column for each bit of the code, a gap, one for each bit
    of the position, a gap, and one for write; high bits on the left. From the top, NOR, OR and
    Switch, and write's gate and Button."""
    def columns(first, count):
        return [[corner + (first + count - 1 - b, 0, row) for row in (2, 1, 0)] for b in range(count)]
    return columns(0, 8), columns(9, bits), corner + (10 + bits, 0, 2), corner + (10 + bits, 0, 1)


def _blanks(em):
    """Blank text `em` wide, or up to 0.1 less. Returns (text, its width)."""
    text, left = "", em
    for char, width in sorted(_BLANK_EM.items(), key=lambda blank: -blank[1]):
        count = max(0, int(left / width + 1e-9))
        text += char * count
        left -= count * width
    return text, em - left


def _lcd_module(pos, bits, text_width, text_height, backlight, backlight_color):
    """The parts that make a screen look like an LCD 1602A module, in its proportions (a 16x2 one is
    71x32 blocks, for 80 x 36 mm), around a text of that size in blocks centered on a sign at pos.
    Returns (window, other parts, bezel_bar, spots for _inputs), bezel_bar being the left bar of the
    bezel: 3 blocks deep, and at least 3 wide, to hide a Small sign at pos.y next to the window."""
    pins = ["BLK", "BLA"] + [f"D{b}" for b in reversed(range(8))] + ["E"] + [f"A{b}" for b in reversed(range(bits))]
    # Everything is centered on x = pos.x + 1.5 and z = pos.z + 1: odd widths and even heights
    win_w, win_h = math.ceil(text_width + 7) | 1, math.ceil((text_height + 2.6) / 2) * 2
    bar = max(3, (2 * len(pins) + 1 - win_w + 1) // 2)  # the bezel is wider than the row of pins
    win_x, win_z = pos.x + (3 - win_w) // 2, pos.z + 1 - win_h // 2
    bezel_x, bezel_z, bezel_w = win_x - bar, win_z - 4, win_w + 2 * bar
    board_x, board_z, board_w, board_h = bezel_x - 4, bezel_z - 5, bezel_w + 8, win_h + 18

    # From the front: the bezel fills y - 2 to y, the signs' blocks y - 1, the window and the pins y,
    # and the board y + 1
    y = pos.y
    window = backlight((win_x, y, win_z), backlight_color, (win_w, 1, win_h))
    left_bar = ConcreteBlock1((bezel_x, y - 2, win_z), _BEZEL_COLOR, (bar, 3, win_h))
    parts = [left_bar,
             ConcreteBlock1((win_x + win_w, y - 2, win_z), _BEZEL_COLOR, (bar, 3, win_h)),
             ConcreteBlock1((bezel_x, y - 2, bezel_z), _BEZEL_COLOR, (bezel_w, 3, 4)),
             ConcreteBlock1((bezel_x, y - 2, win_z + win_h), _BEZEL_COLOR, (bezel_w, 3, 4))]
    # The board, with a 2x2 hole 1 block from each corner
    strips = [(0, 0, board_w, 1), (0, 3, board_w, board_h - 6), (0, board_h - 1, board_w, 1)]
    for z in (1, board_h - 3):
        strips += [(0, z, 1, 2), (3, z, board_w - 6, 2), (board_w - 1, z, 1, 2)]
    parts += [ConcreteBlock1((board_x + x, y + 1, board_z + z), _BOARD_COLOR, (w, 1, h)) for x, z, w, h in strips]

    # The pins, 1x2 blocks each and 2 apart, on the lower edge of the board to the right. Those of
    # the inputs are their gates, NOR over OR; E has one, so a block completes it
    pin_x = {pin: board_x + board_w - 7 - 2 * k for k, pin in enumerate(reversed(pins))}
    parts += [ConcreteBlock1((pin_x[pin], y, board_z), _PIN_COLOR, (1, 1, 2)) for pin in ("BLK", "BLA")]
    parts.append(ConcreteBlock1((pin_x["E"], y, board_z + 1), _PIN_COLOR, (1, 1, 1)))
    def spots(pin):
        return [Pos(pin_x[pin], y + 1, board_z + row) for row in (1, 0, -1)]
    _, write_spot, button_spot = spots("E")
    inputs = [spots(f"D{b}") for b in range(8)], [spots(f"A{b}") for b in range(bits)], write_spot, button_spot

    # Their labels, all in one sign inside the bezel's lower bar
    em_blocks, line_blocks = CELL_BLOCKS["small"] / CELL_EM, LINE_BLOCKS["small"]
    widths = [sum(_LETTER_EM.get(char, CELL_EM) for char in pin) for pin in pins]
    edges = [(pin_x[pin] + 0.5) / em_blocks - width / 2 for pin, width in zip(pins, widths)]  # left ones, in em
    text, end = "", edges[0]
    for pin, width, edge in zip(pins, widths, edges):
        gap, gap_width = _blanks(edge - end)
        text += gap + pin
        end += gap_width + width
    center = (edges[0] + sum(widths) / 2) * em_blocks  # where the text is centered on its sign
    sign_x = math.floor(center - 1.5)
    lines_up = round(2 * (bezel_z + 2 - (board_z + 2.6)) / line_blocks)  # empty lines push it down
    text = "\n" * lines_up + _blanks((center - 1.5 - sign_x) / em_blocks)[0] + text
    parts.append(SmallDigitalSign((sign_x, y + 1, bezel_z + 1), "FFFFFF", text))
    return window, parts, left_bar, inputs


def sign_character_screen(bp: Blueprint, ncols: int, nrows: int, pos: Pos | Sequence = (0, 0, 0), *,
                          text: str | Sequence[str] = "", color: str | Sequence | None = None,
                          module: str | None = "blue", backlight: type[BaseBoundablePart] = ConcreteBlock1,
                          charset: str | None = None, doglitchweld: bool = True, switches: bool = True,
                          dot: str | None = None, pitch: str = FIGURE_SPACE * 2, backdrop: str | None = "222222",
                          logic_pos: Pos | Sequence | None = None,
                          panel_pos: Pos | Sequence | None = None) -> SignCharacterScreen:
    """A screen of ncols x nrows characters of 5x8 pixels, with a blank pixel between them.

    pos: the text is centered on a Small sign at pos (the signs themselves are moved left by
        whole blocks). It faces the same way as a sign placed there.
    text: what it shows when placed, one string per row (or rows separated by "\\n").
    color: the color of the letters, "FF0000" or (255, 0, 0): one for all, a list with one per
        row, or a list per row with one per position. It takes no extra parts, but stays with
        the position whatever is written there. It is the paint color of the signs; their
        default, "DF7F01", shows cyan letters (the paint gun's orange is "DF7F00"). None: the
        module's, or cyan without one.
    module: dress it as an LCD 1602A module with a "blue" backlight (white letters) or a "green"
        one (black letters). A 16x2 one is 71x32 blocks, and its pins are the gates to write
        with, D7-D0 for the code, E for write and A4-A0 for the position. None: a plain block
        behind the text.
    backlight: the type of block of the module's window, such as PathLightBlock.
    charset: the characters it can show, e.g. "0123456789"; None for all. A blank always can.
        The fewer characters, the fewer parts: signs per position are 40 with all of them, 35
        with ASCII, 27 with A-Z and 0-9, 10 with digits.
    doglitchweld: put the logic in one block, as in midi_converter. If not, it spreads behind
        the screen, one gate per block. The gates to write with (char_input, index_input and
        write) are apart either way, one per block.
    switches: also make a Switch for each bit of the code and of the position, and a Button for
        write, each under its gates and wired to them. Other parts can be wired to the same
        gates; leave the switches off then.
    dot, pitch: what draws a pixel, and the blanks from one column to the next. Two figure
        spaces (1.14 em) make pixels a bit taller than wide, like on a real 1602 LCD; a line,
        and so a row of pixels, is 1.42 em tall. Characters cover little of that: "#" a tenth,
        "88", as wide as the pixel, a fifth, and "¶¶", the default, over a quarter. Use only the
        blanks in _BLANK_EM. Signs draw several pixels only with a `dot` of GRID_CHARS and a
        `pitch` of figure spaces, as only then do the dots line up; then the default is "88".
    backdrop: without a module, color of the block right behind the text (None: no block, and
        the panel isn't attached to the signs).
    logic_pos: where the glitch-welded logic goes, or its lowest corner if it spreads (default:
        inside the bezel, or right behind the rest).
    panel_pos: without a module, where the gates to write with go: the position of the Switch of
        the code's high bit, the lower left part of their panel (default: right below the
        backdrop, centered).
    """
    pos = check_pos(pos)
    width, height, count = 6 * ncols - 1, 9 * nrows - 1, ncols * nrows
    if count > 254:  # some shared gates connect to every position
        raise ValueError(f"{count} characters: a gate takes 255 connections, so at most 254 fit")
    unknown = set(pitch) - set(_BLANK_EM)
    if unknown or not pitch:
        raise ValueError(f"pitch must be made of these blanks: {sorted(map(hex, map(ord, _BLANK_EM)))}")
    if module is not None and module not in MODULE_COLORS:
        raise ValueError(f"module must be one of {', '.join(MODULE_COLORS)} or None, got {module!r}")
    if module and panel_pos is not None:
        raise ValueError("panel_pos is for screens without a module: the gates to write with are its pins")
    pitch_em = sum(_BLANK_EM[c] for c in pitch)
    colors = _position_colors(color or (MODULE_COLORS[module][1] if module else "DF7F01"), ncols, nrows)

    codes = sorted(LCD_GLYPHS) if charset is None else sorted({ord(c) for c in charset} & set(LCD_GLYPHS))
    if not codes:
        raise ValueError("charset has no character with something to draw")
    on_grid = (dot is None or set(dot) <= set(GRID_CHARS)) and set(pitch) == {FIGURE_SPACE} \
        and len(dot or "88") <= len(pitch)
    strokes = character_strokes("".join(map(chr, codes)), single_pixels=not on_grid)
    several = any(s & (s - 1) for s in strokes)
    dot = dot or ("88" if several else "¶¶")
    lines = text.split("\n") if isinstance(text, str) else list(text)
    shown = [[(lines[r][c] if r < len(lines) and c < len(lines[r]) else " ") for c in range(ncols)]
             for r in range(nrows)]
    missing = {c for row in shown for c in row if ord(c) in LCD_GLYPHS and ord(c) not in codes}
    if missing:
        raise ValueError(f"text has characters outside the charset: {sorted(missing)}")

    texts = [dot_matrix_text([(c * 6 + x, r * 9 + y) for x, y in _pixels(s)], width, height, dot, pitch)
             for r in range(nrows) for c in range(ncols) for s in strokes]
    lead = 0.0  # from the signs' center to the first column's dot, in em
    if several:
        texts = [_trimmed(t) for t in align_grid(texts)[0]]
        lead = -(min(measured_cells(t) for t in texts) - len(dot)) / 2 * CELL_EM
    full_em = (width - 1) * pitch_em + len(dot) * CELL_EM
    font = "small" if module or full_em > SmallDigitalSign.MAX_TEXT_LENGTH * CELL_EM else "normal"
    em_blocks, line_blocks = CELL_BLOCKS[font] / CELL_EM, LINE_BLOCKS[font]

    # A part at y fills the block at y - 1 (its default rotation) and a block at y fills y: the
    # signs are at pos.y - 1, what is behind the text at pos.y and the logic further back
    bits = get_bits_required(count)
    if module:
        block, others, bar, spots = _lcd_module(pos, bits, width * pitch_em * em_blocks, height * line_blocks,
                                                backlight, MODULE_COLORS[module][0])
        # The signs are inside the bezel, next to the window, and blanks at the start of every line
        # push the text into it (they don't count when the game centers it)
        sign_pos = Pos(block.pos.x - 3, pos.y, pos.z)
        first_x = block.pos.x + block.bounds.x / 2 - (width - 1) / 2 * pitch_em * em_blocks
        push = FIGURE_SPACE * round((first_x - sign_pos.x - 1.5 - lead * em_blocks) / CELL_BLOCKS[font])
        texts = ["\n".join(push + line if line else line for line in t.split("\n")) for t in texts]
        weld_pos, spread_y = Pos(block.pos.x - 2, pos.y, pos.z + 3), 3  # in the core of the bezel
    else:
        # Every text has its first column at the signs' center + lead: move the signs so that the
        # middle column is at pos
        sign_pos = pos + (-round(((width - 1) * pitch_em / 2 + lead) * em_blocks), 0, 0)
        # The blocks behind the text and a margin of 1, wide enough for the panel hanging from them
        first_x, center_z = sign_pos.x + 1.5 + lead * em_blocks, pos.z + 1
        last_x, half_height = first_x + (width - 1) * pitch_em * em_blocks, height * line_blocks / 2
        margin = pitch_em / 2 * em_blocks + 1
        x0, x1 = math.floor(first_x - margin), math.ceil(last_x + margin)
        z0, z1 = math.floor(center_z - half_height - 1), math.ceil(center_z + half_height + 1)
        if panel_pos is None:
            panel_width = 11 + bits
            panel_x = round((first_x + last_x - panel_width) / 2)
            x0, x1 = min(x0, panel_x), max(x1, panel_x + panel_width)
            panel_pos = (panel_x, pos.y + 1, z0 - 3)
        block = ConcreteBlock1((x0, pos.y, z0), backdrop, (x1 - x0, 1, z1 - z0)) if backdrop else None
        others, spots = [], _panel_spots(check_pos(panel_pos), bits)
        weld_pos, spread_y = sign_pos + (1, 2 if backdrop else 1, 0), 2  # touching the backdrop or the signs
    char_input, index_input, write, char_switches, index_switches, write_button = _inputs(
        *spots, switches, paint=_PIN_COLOR if module else None)
    if logic_pos is not None:
        origin = check_pos(logic_pos)
    else:
        origin = weld_pos if doglitchweld else pos + (1 - width // 2, spread_y, 1 - height // 2)

    logic = []

    def gate(offset, paint, mode, active=False):
        made = LogicGate(origin + ((0, 0, 0) if doglitchweld else offset), paint, mode)
        made.controller.active = active
        logic.append(made)
        return made

    # Offsets when it spreads: y = 0-1: cells, 2: position gates, 3: shared logic. A gate that is
    # on at rest starts on.
    # From the tick write is on: pulse at 1, middle at 3 and late ones at 5; hold is off, and so
    # the picks on, 2 ticks after each
    write_off = gate((16 + bits, 3, 1), "888888", "nor", True)
    pulse = gate((16 + bits, 3, 2), "00FF00", "and")
    delays = [gate((17 + bits, 3, z), "00FF00", "or") for z in range(3)]  # at 2, 3 and 4
    late_glyphs = gate((18 + bits, 3, 0), "00FF00", "or")
    late_toggles = gate((18 + bits, 3, 1), "00FF00", "or")
    hold = gate((18 + bits, 3, 2), "FF0000", "nor", True)
    _old_connect(write, [write_off, pulse])
    _old_connect(write_off, pulse)
    _old_connect(pulse, [delays[0], hold])
    _old_connect(delays[0], delays[1])
    _old_connect(delays[1], [delays[2], hold])
    _old_connect(delays[2], [late_glyphs, late_toggles])
    _old_connect(late_toggles, hold)
    odd = len(strokes) % 2 == 1
    if odd:  # the last stroke is turned off once, 1 tick later, as its loop is 1 tick longer
        hold_last = gate((19 + bits, 3, 0), "FF0000", "nor", True)
        _old_connect([delays[0], late_toggles], hold_last)

    picks = [gate((k % 5, 3, 7 - k // 5), "0000FF", "nor") for k in range(len(strokes))]
    _old_connect(hold, picks[:-1] if odd else picks)
    if odd:
        _old_connect(hold_last, picks[-1])
    glyphs, row_length = {}, max(8, width - 6)
    for n, code in enumerate(codes):
        glyphs[code] = g = gate((6 + n % row_length, 3, 3 + n // row_length), "000000", "and")
        ones, mask = num_to_bit_list(code, 8), _glyph_mask(code)
        _old_connect(char_input[~ones, 0], g)
        _old_connect(char_input[ones, 1], g)
        _old_connect(late_glyphs, g)
        _old_connect(g, [c for c, s in zip(picks, strokes) if s & mask == s])

    signs = ndarray((nrows, ncols, len(strokes)), dtype=object)
    cells = ndarray((nrows, ncols, len(strokes)), dtype=object)
    select = []
    for k in range(count):
        r, c = divmod(k, ncols)
        corner_x, top_z = c * 6, height - 1 - r * 9
        chosen = gate((corner_x + 2, 2, top_z - 4), "00FF00", "and", k == 0)  # index 0 at rest
        toggle = gate((corner_x + 3, 2, top_z - 4), "FFFF00", "and")
        ones = num_to_bit_list(k, bits)
        _old_connect(index_input[~ones, 0], chosen)
        _old_connect(index_input[ones, 1], chosen)
        _old_connect([chosen, late_toggles], toggle)
        select.append(chosen)
        mask, offs = _glyph_mask(ord(shown[r][c])), []
        for n, stroke in enumerate(strokes):
            lit = stroke & mask == stroke
            x, y = (n % 5, n // 5) if several else _pixels(stroke)[0]
            cell = gate((corner_x + x, 0, top_z - y), "0000FF", "xor", lit)
            turn_off = gate((corner_x + x, 1, top_z - y), "000000", "and")
            shows = SmallDigitalSign(sign_pos, colors[r][c], texts[k * len(strokes) + n])
            shows.controller.active = lit
            _old_connect(cell, [cell, shows])
            _old_connect([chosen, picks[n]], turn_off)
            _old_connect(toggle, cell)
            offs.append(turn_off)
            signs[r, c, n], cells[r, c, n] = shows, cell
        for n, turn_off in enumerate(offs):
            if odd and n == len(offs) - 1:
                back = gate((corner_x + 4, 2, top_z - 4), "000000", "or")
                _old_connect(cells[r, c, n], turn_off)
                _old_connect(turn_off, back)
                _old_connect(back, cells[r, c, n])
            else:
                _old_connect(cells[r, c, n ^ 1], turn_off)  # read the pair's other cell
                _old_connect(turn_off, cells[r, c, n])
    bp.add([list(signs.flat), logic, list(char_input.flat), list(index_input.flat), write,
            char_switches, index_switches, others] + [part for part in (write_button, block) if part])
    return SignCharacterScreen(signs, cells, [_pixels(s) for s in strokes], char_input, index_input, write,
                               char_switches, index_switches, write_button, logic, select, glyphs, block, others,
                               (width, height), (pitch_em * em_blocks, line_blocks))
