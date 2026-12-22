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
from ...blueprint import Blueprint
from ...parts import LogicGate, SmallDigitalSign
from ...pos import *
from ...sign_grid import (CELL_BLOCKS, CELL_EM, FIGURE_SPACE, GRID_CHARS, LINE_BLOCKS,
                          PUNCTUATION_SPACE, align_grid, measured_cells)
from ...utils import _old_connect, get_bits_required, num_to_bit_list
from .lcd_font import LCD_GLYPHS, lcd_glyph

__all__ = ["SignCharacterScreen", "character_strokes", "dot_matrix_text", "sign_character_screen"]

# Widths of the blanks a pitch can be made of, in em (measured in game: the figure space is a
# grid cell, the punctuation space 0.476 of one; the rest match the font)
_BLANK_EM = {FIGURE_SPACE: CELL_EM, PUNCTUATION_SPACE: 0.272, "\u2003": 1.0, "\u2002": 0.5,
             "\u2004": 0.333, "\u2005": 0.25, "\u2006": 0.167, "\u200a": 0.1, " ": 0.26}
_DOT_EM = 0.65  # about the width of the dot, only to size the backdrop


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
    select: list          # one AND per position, on while index_input has it
    glyphs: dict          # code -> its AND gate in the character decoder
    backdrop: object      # the block behind the text, or None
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


def dot_matrix_text(pixels, width: int, height: int, dot: str = "#", pitch: str = FIGURE_SPACE * 2) -> str:
    """Text for a sign that shows dots at some pixels (x, y) of a width x height dot matrix, the
    top left one being (0, 0). `pitch` is the blank text from one column to the next. Every text
    has `height` lines. Texts with one dot each line up in one spot as they are. With more dots,
    use a dot of GRID_CHARS and a pitch of figure spaces (each dot takes the place of one), and
    pass the texts through align_grid."""
    pixels = set(pixels)
    several = len(pixels) > 1
    lines = []
    for y in range(height):
        row = [x for x in range(width) if (x, y) in pixels]
        if several:
            lines.append("".join((dot if x in row else FIGURE_SPACE) + pitch[1:] for x in range(width)) if row else "")
        else:
            lines.append(pitch * row[0] + dot + pitch * (width - 1 - row[0]) if row else "")
    return "\n".join(lines)


def sign_character_screen(bp: Blueprint, ncols: int, nrows: int, pos: Pos | Sequence = (0, 0, 0), *,
                          text: str | Sequence[str] = "", charset: str | None = None,
                          sign=SmallDigitalSign, color: str = "DF7F01", dot: str | None = None,
                          pitch: str = FIGURE_SPACE * 2, backdrop: str | None = "222222",
                          logic_pos: Pos | Sequence | None = None) -> SignCharacterScreen:
    """A screen of ncols x nrows characters of 5x8 pixels, with a blank pixel between them.

    pos: the screen is centered on a sign at pos (the signs themselves are moved left by
        whole blocks). It faces the same way as a sign placed there.
    text: what it shows when placed, one string per row (or rows separated by "\\n").
    charset: the characters it can show, e.g. "0123456789"; None for all. A blank always can.
        The fewer characters, the fewer parts: signs per position are 40 with all of them, 35
        with ASCII, 27 with A-Z and 0-9, 10 with digits.
    sign, color: the sign type and color of the pixels ("DF7F01", the signs' default, shows
        the text cyan).
    dot, pitch: the glyph drawn as a pixel ("#", or "8" where signs draw several pixels), and
        the blanks from one column to the next. Two figure spaces (1.14 em) make pixels a bit
        taller than wide, like on a real 1602 LCD; a line, and so a row of pixels, is 1.42 em
        tall. Use only the blanks in _BLANK_EM. Signs draw several pixels only if `dot` is in
        GRID_CHARS and `pitch` is figure spaces, as only then do the dots line up.
    backdrop: color of a block behind the text, which also hides the logic (None: no block).
    logic_pos: lowest corner of the logic. By default it goes behind the screen, each cell
        behind its position; with one pixel per sign, the cells show the same picture.
    """
    pos = check_pos(pos)
    width, height, count = 6 * ncols - 1, 9 * nrows - 1, ncols * nrows
    if count > 254:  # some shared gates connect to every position
        raise ValueError(f"{count} characters: a gate takes 255 connections, so at most 254 fit")
    unknown = set(pitch) - set(_BLANK_EM)
    if unknown or not pitch:
        raise ValueError(f"pitch must be made of these blanks: {sorted(map(hex, map(ord, _BLANK_EM)))}")
    pitch_em = sum(_BLANK_EM[c] for c in pitch)

    codes = sorted(LCD_GLYPHS) if charset is None else sorted({ord(c) for c in charset} & set(LCD_GLYPHS))
    if not codes:
        raise ValueError("charset has no character with something to draw")
    on_grid = (dot is None or dot in GRID_CHARS) and set(pitch) == {FIGURE_SPACE}
    strokes = character_strokes("".join(map(chr, codes)), single_pixels=not on_grid)
    several = any(s & (s - 1) for s in strokes)
    dot = dot or ("8" if several else "#")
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
        texts, _ = align_grid(texts)
        lead = -(min(measured_cells(t) for t in texts) - 1) / 2 * CELL_EM
    full_em = (width - 1) * pitch_em + _DOT_EM
    font = "normal" if full_em <= sign.MAX_TEXT_LENGTH * CELL_EM else "small"
    em_blocks, line_blocks = CELL_BLOCKS[font] / CELL_EM, LINE_BLOCKS[font]
    # Every text has its first column at the signs' center + lead: move the signs so that the
    # middle column is at pos
    shift = round(((width - 1) * pitch_em / 2 + lead) * em_blocks)
    sign_pos = pos + (-shift, 0, 0)
    origin = check_pos(logic_pos) if logic_pos is not None else pos + (1 - width // 2, 3, 1 - height // 2)

    def gate(offset, paint, mode, active=False):
        made = LogicGate(origin + offset, paint, mode)
        made.controller.active = active
        logic.append(made)
        return made

    logic = []

    # y = 0-1: cells, 2: position gates, 3: shared logic. A gate that is on at rest starts on.
    bits = get_bits_required(count)
    char_input = ndarray((8, 2), dtype=object)
    for b in range(8):
        char_input[b] = (gate((13 - b, 3, 0), "FF0000", "nor", True), gate((13 - b, 3, 1), "FF0000", "or"))
    index_input = ndarray((bits, 2), dtype=object)
    for b in range(bits):
        index_input[b] = (gate((14 + bits - b, 3, 0), "FFFF00", "nor", True),
                          gate((14 + bits - b, 3, 1), "FFFF00", "or"))
    # From the tick write is on: pulse at 1, middle at 3 and late ones at 5; hold is off, and so
    # the picks on, 2 ticks after each
    write = gate((16 + bits, 3, 0), "FFFFFF", "or")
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
            shows = sign(sign_pos, color, texts[k * len(strokes) + n])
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
    bp.add([logic, list(signs.flat)])

    block = None
    if backdrop:
        box = signs[0, 0, 0]._box
        center_x, center_z = sign_pos.x + box.x / 2 + lead * em_blocks, sign_pos.z + box.y / 2
        left = center_x - _DOT_EM / 2 * em_blocks - 1
        right = center_x + ((width - 1) * pitch_em + _DOT_EM / 2) * em_blocks + 1
        bottom, top = center_z - height * line_blocks / 2 - 1, center_z + height * line_blocks / 2 + 1
        x0, z0 = math.floor(left), math.floor(bottom)
        block = ConcreteBlock1((x0, sign_pos.y + 2, z0), backdrop,
                               (math.ceil(right) - x0, 1, math.ceil(top) - z0))
        bp.add(block)

    return SignCharacterScreen(signs, cells, [_pixels(s) for s in strokes], char_input, index_input, write,
                               select, glyphs, block, (width, height), (pitch_em * em_blocks, line_blocks))
