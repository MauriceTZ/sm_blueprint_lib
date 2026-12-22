"""A character screen made of glitch-welded Digital Signs: the 5x8 characters of lcd_font.ttf
(the font of 1602-style LCDs, see lcd_font.py) drawn as a dot matrix, one sign per pixel.

How it is built, with the fewest parts that can show any character anywhere:
- One sign per pixel. All the signs sit in one spot, and each one's text is a single dot ("#"
  by default) placed at its pixel with blanks and line breaks. A sign shows its text while its
  input is on, and signs in one spot draw all their texts, so the screen shows the union of
  the lit pixels. It can't take fewer signs: no two pixels of the font are lit by exactly the
  same characters, so each pixel needs a sign of its own (40 per position; a sign per
  character and position would take 189 per position).
- Every text has the same number of lines, the same full width and a single dot. The game
  centers a text on its widest line measured without blanks, so all the texts start at the
  same place and get the same font size: the dots line up (see dot_matrix_text).
- Each pixel keeps its state in an XOR memory cell, as in ram(): the cell drives the sign, an
  XOR compares the cell with the pixel of the character being written, and an AND lets the
  difference through to the cell when that position is selected. 3 gates per pixel.
- Shared by the whole screen: the character decoder of timer_character_screen (one AND gate
  per glyph, 189), 40 OR gates with the pixels of the character being written, a decoder of
  the position and a 1-tick pulse for each write.
For 16x2 characters that is 1280 signs and 3840 gates, plus 287 shared gates.

Writing: set the character code on char_input and the position on index_input (0 is the top
left one, row by row), then turn write on at least 1 tick later, and keep them until 2 ticks
after. Its rising edge writes the character once, however long write stays on, and the pixels
change 5 ticks after it: a write every 4 ticks. A circuit can go faster: the code is read 1
tick before write turns on and the index 1 tick after, and write can turn on every 2 ticks
(every 3 for the same position).
"""
import math
from dataclasses import dataclass

from numpy import ndarray

from ...blocks import ConcreteBlock1
from ...blueprint import Blueprint
from ...parts import LogicGate, SmallDigitalSign
from ...pos import *
from ...sign_grid import CELL_BLOCKS, CELL_EM, FIGURE_SPACE, LINE_BLOCKS, PUNCTUATION_SPACE
from ...utils import _old_connect, get_bits_required, num_to_bit_list
from ..decoder import decoder
from .lcd_font import LCD_GLYPHS, lcd_glyph

__all__ = ["SignCharacterScreen", "dot_matrix_text", "sign_character_screen"]

# Widths of the blanks a pitch can be made of, in em (measured in game: the figure space is a
# grid cell, the punctuation space 0.476 of one; the rest match the font)
_BLANK_EM = {FIGURE_SPACE: CELL_EM, PUNCTUATION_SPACE: 0.272, "\u2003": 1.0, "\u2002": 0.5,
             "\u2004": 0.333, "\u2005": 0.25, "\u2006": 0.167, "\u200a": 0.1, " ": 0.26}
_DOT_EM = 0.65  # about the width of the dot, only to size the backdrop


@dataclass
class SignCharacterScreen:
    """What sign_character_screen built. Arrays of pixels are [row, column, y, x]: the
    character's row and column on the screen, then the pixel's row and column in it."""
    signs: ndarray        # the sign of each pixel
    cells: ndarray        # the XOR memory cell that drives each sign
    char_input: ndarray   # [8, 2]: (NOR, OR) for each bit of the code, bit 0 first: connect
                          # the bit to both
    index_input: ndarray  # [bits, 2]: the same for the position
    write: LogicGate      # OR: each rising edge writes the character
    select: list          # one AND per position, on for 1 tick when the position is written
    glyphs: dict          # code -> its AND gate in the character decoder
    data: ndarray         # [8, 5]: OR gates with the pixels of the character on char_input
    backdrop: object      # the block behind the text, or None
    size: tuple           # (width, height) of the dot matrix, in pixels
    pixel_blocks: tuple   # (width, height) of a pixel in blocks, as calibrated on Small signs


def dot_matrix_text(x: int, y: int, width: int, height: int, dot: str = "#",
                    pitch: str = FIGURE_SPACE * 2) -> str:
    """Text for a sign that shows one dot at pixel (x, y) of a width x height dot matrix, the
    top left pixel being (0, 0). `pitch` is the blank text between one column and the next.
    Every pixel's text has `height` lines and the same full width, and the dot is its only
    glyph, so signs in one spot with these texts line up, each dot at its place."""
    return "\n" * y + pitch * x + dot + pitch * (width - 1 - x) + "\n" * (height - 1 - y)


def sign_character_screen(bp: Blueprint, ncols: int, nrows: int, pos: Pos | Sequence = (0, 0, 0), *,
                          text: str | Sequence[str] = "", sign=SmallDigitalSign, color: str = "DF7F01",
                          dot: str = "#", pitch: str = FIGURE_SPACE * 2, backdrop: str | None = "222222",
                          logic_pos: Pos | Sequence | None = None) -> SignCharacterScreen:
    """A screen of ncols x nrows characters of 5x8 pixels, with a blank pixel between them.

    pos: the screen is centered on a sign at pos (the signs themselves are moved left by
        whole blocks). It faces the same way as a sign placed there.
    text: what it shows when placed, one string per row (or rows separated by "\\n").
    sign, color: the sign type and color of the pixels ("DF7F01", the signs' default, shows
        the text cyan).
    dot, pitch: the glyph drawn as a pixel, and the blanks from one column to the next. Two
        figure spaces (1.14 em) make pixels a bit taller than wide, like on a real 1602 LCD; a
        line, and so a row of pixels, is 1.42 em tall. Use only the blanks in _BLANK_EM.
    backdrop: color of a block behind the text, which also hides the logic (None: no block).
    logic_pos: lowest corner of the logic. By default it goes behind the screen: the memory
        cells mirror the screen, one block per pixel, so they show the same picture.
    """
    pos = check_pos(pos)
    width, height, count = 6 * ncols - 1, 9 * nrows - 1, ncols * nrows
    unknown = set(pitch) - set(_BLANK_EM)
    if unknown or not pitch:
        raise ValueError(f"pitch must be made of these blanks: {sorted(map(hex, map(ord, _BLANK_EM)))}")
    pitch_em = sum(_BLANK_EM[c] for c in pitch)
    full_em = (width - 1) * pitch_em + _DOT_EM
    font = "normal" if full_em <= sign.MAX_TEXT_LENGTH * CELL_EM else "small"
    em_blocks, line_blocks = CELL_BLOCKS[font] / CELL_EM, LINE_BLOCKS[font]
    # A text starts with its dot on the signs' center: move the signs so the middle column is there
    shift = round((width - 1) * pitch_em / 2 * em_blocks)
    sign_pos = pos + (-shift, 0, 0)
    origin = check_pos(logic_pos) if logic_pos is not None else pos + (1 - width // 2, 3, 1 - height // 2)

    def gate(offset, paint, mode, active=False):
        made = LogicGate(origin + offset, paint, mode)
        made.controller.active = active
        return made

    # Shared logic. y = 0-2: memory cells (below), 3: position selectors, 4: everything else
    bits = get_bits_required(count)
    char_input = ndarray((8, 2), dtype=object)
    for b in range(8):
        char_input[b] = (gate((13 - b, 4, 0), "FF0000", "nor", True), gate((13 - b, 4, 1), "FF0000", "or"))
    index_input = ndarray((bits, 2), dtype=object)
    for b in range(bits):
        index_input[b] = (gate((15 + bits - 1 - b, 4, 0), "FFFF00", "nor", True),
                          gate((15 + bits - 1 - b, 4, 1), "FFFF00", "or"))
    write = gate((16 + bits, 4, 0), "FFFFFF", "or")
    write_off = gate((16 + bits, 4, 1), "888888", "nor", True)
    pulse = gate((16 + bits, 4, 2), "00FF00", "and")
    _old_connect(write, [write_off, pulse])
    _old_connect(write_off, pulse)
    data = ndarray((8, 5), dtype=object)
    for y in range(8):
        for x in range(5):
            data[y, x] = gate((x, 4, 7 - y), "0000FF", "or")
    glyphs, row_length = {}, max(8, width - 6)
    for n, code in enumerate(sorted(LCD_GLYPHS)):
        glyphs[code] = g = gate((6 + n % row_length, 4, 3 + n // row_length), "000000", "and")
        ones = num_to_bit_list(code, 8)
        _old_connect(char_input[~ones, 0], g)
        _old_connect(char_input[ones, 1], g)
        rows = LCD_GLYPHS[code]
        _old_connect(g, [data[y, x] for y in range(8) for x in range(5) if rows[y] >> (4 - x) & 1])
    select = [gate((k % ncols * 6 + 2, 3, height - 1 - (k // ncols * 9 + 4)), "00FF00", "and")
              for k in range(count)]
    decoder(bp, count, precreated_inputs_binary=index_input, precreated_outputs=select,
            precreated_output_enable=pulse)

    # What the screen shows when placed
    lines = text.split("\n") if isinstance(text, str) else list(text)
    shown = [[(lines[r][c] if r < len(lines) and c < len(lines[r]) else " ") for c in range(ncols)]
             for r in range(nrows)]

    signs = ndarray((nrows, ncols, 8, 5), dtype=object)
    cells = ndarray((nrows, ncols, 8, 5), dtype=object)
    for r in range(nrows):
        for c in range(ncols):
            rows = lcd_glyph(shown[r][c])
            for y in range(8):
                for x in range(5):
                    lit = bool(rows[y] >> (4 - x) & 1)
                    px, py = c * 6 + x, r * 9 + y
                    cell = gate((px, 0, height - 1 - py), "0000FF", "xor", lit)  # holds the pixel
                    let_in = gate((px, 1, height - 1 - py), "000000", "and")  # when selected
                    differs = gate((px, 2, height - 1 - py), "FF0000", "xor", lit)  # new != held
                    shows = sign(sign_pos, color, dot_matrix_text(px, py, width, height, dot, pitch))
                    shows.controller.active = lit
                    _old_connect(data[y, x], differs)
                    _old_connect(cell, [cell, differs, shows])
                    _old_connect(differs, let_in)
                    _old_connect(select[r * ncols + c], let_in)
                    _old_connect(let_in, cell)
                    signs[r, c, y, x], cells[r, c, y, x] = shows, cell
                    bp.add([cell, let_in, differs, shows])

    block = None
    if backdrop:
        box = signs[0, 0, 0, 0]._box
        center_x, center_z = sign_pos.x + box.x / 2, sign_pos.z + box.y / 2
        left = center_x - _DOT_EM / 2 * em_blocks - 1
        right = center_x + ((width - 1) * pitch_em + _DOT_EM / 2) * em_blocks + 1
        bottom, top = center_z - height * line_blocks / 2 - 1, center_z + height * line_blocks / 2 + 1
        x0, z0 = math.floor(left), math.floor(bottom)
        block = ConcreteBlock1((x0, sign_pos.y + 2, z0), backdrop,
                               (math.ceil(right) - x0, 1, math.ceil(top) - z0))
        bp.add(block)

    bp.add([char_input, index_input, write, write_off, pulse, data, list(glyphs.values()), select])
    return SignCharacterScreen(signs, cells, char_input, index_input, write, select, glyphs, data, block,
                               (width, height), (pitch_em * em_blocks, line_blocks))
