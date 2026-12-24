"""A character screen as small as it gets: every character is about the size of one of a Digital Sign's
text (0.23 x 0.43 blocks) and takes 31 parts, or 25 with simpler letters, instead of the 84 of
sign_character_screen's dot matrix, all of them with A-Z and 0-9.

Signs. A character is drawn with strokes, like on a 7-segment display with a few more: a small x, a
diagonal and a center bar (SEGMENT_SHAPES). Each stroke is a sign that shows one character of the
font, such as a macron, a low line or a small l, put in its place by blanks. All the signs sit in one
spot, and each one shows its text while its input is on, so a character is the union of the strokes
that are on. That takes fewer signs than 5x8 dots (27 per position for the same characters) or whole
letters (one per character of the charset, so they are used if there are fewer of those than strokes).
Searches over sets of strokes made of the pieces the font has found nothing with fewer parts that reads
as well, also with gates that turn strokes on from others:
    strokes  parts  letters
       8      25    those of 7-segment displays; Z is the 2, 0 is the O and V a small u
       9      28    with a diagonal, for V, Z and a slashed 0
      10      31    with a center bar, for I, M, T and W (the default)
      11      34    with a leg, for capital Q and R
      12      37    with the other diagonal, for capital N
S is the 5 in all of them. Digits take 7 strokes, 22 parts.

Logic. 2 gates per stroke: X, an XOR wired to itself, holds the stroke and drives its sign, and W, an
AND, changes it. And one per position, S: an AND that is on while index_input has the position and
the strobe, a line shared by the screen, is on. The game removes connections that go both ways between
two parts (X -> W and W -> X), so strokes go in pairs a, b, wired crosswise:
    Xa = XOR(Xa, S, Wa)        Wa = AND(S, Ca, Xb)
    Xb = XOR(Xb, S, Wb)        Wb = AND(S, Cb, Xa)
There is a line C per stroke, shared too. A pulse of S makes Xa = Xa ^ 1 ^ (Ca & Xb), and three of them
write a character, whatever was there before:
    1. With every C on, both strokes of a pair become the same, 1 ^ Xa ^ Xb.
    2. The same again: both become 1 ^ X ^ X, so every stroke turns on.
    3. With C on only for the strokes of the new character, X becomes 1 ^ 1 ^ C: the others go off.
With an odd number of strokes, the last three make a ring where each W reads the other two X, and it
takes one more pulse with every C on. Other positions have S off, so nothing changes there. The
position being written shows other strokes for 5 ticks meanwhile (7 if they are odd).
A stroke can't be held by a single gate, for the reasons in sign_character_screen, so with its sign it
takes 3 parts. Shared by the screen: 2 gates per input bit and 1 for write, a decoder with one AND per
character, one C gate per stroke and 6 parts more (7 if the strokes are odd).

Look. A small version of the LCD 1602A module of sign_character_screen, with the bezel level with the
window, so the text shows from any side. The bodies of the signs are inside the left bar of the bezel,
as deep as they are, and blanks push the text over the window, right on its surface. The logic is
inside the board. The pins are the gates to write with: D6-D0 for the character's code (ASCII takes 7
bits), E for write, CUR for the cursor and the A ones for the position.

Writing. As in sign_character_screen: set the code on char_input and the position on index_input (0 is
the top left one, row by row) and turn write on, all at the same tick, and keep them 7 ticks. Its
rising edge writes the character once, however long write stays on, and the character is there 10
ticks after it. It reads the position on ticks 1 to 6 after write turns on, and the code on ticks 4 and
5, so it takes a write every 7 ticks, or every 6 if the code and the position change 1 tick after write
turns on. With an odd number of strokes everything takes 2 ticks more: it reads the position on ticks 1
to 8 and the code on 6 and 7. Codes outside the charset write a blank. Connect each bit to the OR gate
of its pair, the lower one; a bit with nothing connected is a 0.
"""
import math
from dataclasses import dataclass
from itertools import count, repeat

from numpy import ndarray

from ...blocks import PlasticBlock
from ...bases.parts.baseboundablepart import BaseBoundablePart
from ...blueprint import Blueprint
from ...parts import Button, LogicGate, SmallDigitalSign, Switch, Timer
from ...pos import *
from ...sign_grid import CELL_PX, LINE_BLOCKS, PX_BLOCKS
from ...utils import _old_connect, get_bits_required, num_to_bit_list
from .sign_character_screen import (MODULE_COLORS, _BEZEL_COLOR, _BOARD_COLOR, _LETTER_PX, _PIN_COLOR, _blanks,
                                    _inputs, _position_colors, _turn_on_when_placed)

__all__ = ["SEGMENT_SHAPES", "SignSegmentScreen", "segment_strokes", "sign_segment_screen"]

_ALNUM = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
# The strokes letters can take, from the first ones on
_STROKES = "abcdefgx/|L\\"
# What draws each stroke: a character of the font and where its middle goes, in px (48 per em) from the
# middle of the position. a to g are those of a 7-segment display: top, right upper and lower, bottom,
# left lower and upper, and middle. "|" is a center bar, "L" the leg of an R, and "." and ":" the lower
# and the upper dot of a colon. \u02e1 and \u2097, 9 px wide, have their bar just left of their middle.
_GLYPHS = {"a": ("\u00af", 0), "b": ("\u02e1", 11), "c": ("\u2097", 11), "d": ("_", 0), "e": ("\u2097", -10),
           "f": ("\u02e1", -10), "g": ("\u2013", 0), "x": ("\u00d7", 0), "/": ("/", 0), "|": ("l", 0),
           "L": ("\u2e1c", 2), "\\": ("\\", 0), ".": (".", 0), ":": ("\u00b7", 0), "<": ("<", 0), ">": (">", 0),
           "!": ("!", 0)}
_CURSOR = "\u2017"  # two lines, over and under stroke d, so it also shows with it on
_PITCH_PX, _WIDTH_PX = 36, 26  # from one position to the next, and width of a character
_LETTER_PITCH_PX = 48          # the same when the strokes are whole letters: a W is 45 px wide

# The strokes of each character. The first shape with strokes the screen has is the one that is drawn.
# Lowercase letters are drawn as the capitals
SEGMENT_SHAPES = {
    "A": "abcefg", "B": "cdefg", "C": "adef", "D": "bcdeg", "E": "adefg", "F": "aefg", "G": "acdef", "H": "bcefg",
    "I": "ad| ef", "J": "bcde", "K": "efx", "L": "def", "M": "abcef| abcef", "N": "bcef\\ ceg", "O": "abcdef",
    "P": "abefg", "Q": "abcdefL abcfg", "R": "abefgL eg", "S": "acdfg", "T": "a| defg", "U": "bcdef", "V": "ef/ cde",
    "W": "bcdef| bcefx", "X": "x", "Y": "bcdfg", "Z": "ad/ abdeg",
    "0": "abcdef/ abcdef", "1": "bc", "2": "abdeg", "3": "abcdg", "4": "bcfg", "5": "acdfg", "6": "acdefg",
    "7": "abc", "8": "abcdefg", "9": "abcdfg",
    "\"": "bf", "#": "bcdg| bcdefg", "$": "acdfg| acdfg", "%": "cf/ cfg", "&": "adefgx", "'": "f", "(": "adef",
    ")": "abcd", "*": "g|x gx", "+": "g|", ",": "e", "-": "g", "/": "/", "=": "dg", "?": "abeg", "@": "abcdeg",
    "[": "adef", "\\": "\\", "]": "abcd", "^": "abf", "_": "d", "`": "f", "{": "adef", "|": "| ef", "}": "abcd",
    "~": "g", ".": ".", ":": ".:", ";": ":e", "<": "<", ">": ">", "!": "!",
}


@dataclass
class SignSegmentScreen:
    """What sign_segment_screen built. signs and cells are [row, column, stroke]."""
    signs: ndarray        # the sign of each stroke
    cells: ndarray        # the XOR gate that holds each stroke and drives its sign
    strokes: dict         # stroke -> what draws it (segment_strokes), in the order of signs and cells
    shapes: dict          # code of each character it can show -> its strokes
    char_input: ndarray   # [7, 2]: (NOR, OR) for each bit of the code, bit 0 first: connect the bit to the OR
    index_input: ndarray  # [bits, 2]: the same for the position
    write: LogicGate      # OR: each rising edge writes the character
    cursor: LogicGate | None  # OR: the cursor shows at the position on index_input while it's on
    char_switches: list   # the Switch of each bit of the code, bit 0 first; empty if none
    index_switches: list  # the same for the position
    write_button: Button | None
    cursor_switch: Switch | None
    logic: list           # every gate and timer but the ones above
    select: list          # one AND per position, S
    glyphs: dict          # code -> its AND gate in the character decoder
    cursor_gates: ndarray | None  # [row, column]: the AND gate that shows the cursor there
    cursor_signs: ndarray | None  # [row, column]: the sign it drives
    backdrop: BaseBoundablePart  # the window, the block right behind the text
    module: list          # the other parts of the module: bezel, board and the labels of the pins
    size: tuple           # (width, height) of the text, in blocks


def segment_strokes(charset: str | None = None, strokes: int = 10) -> tuple[dict, dict]:
    """The strokes of a screen that can show the characters of `charset` (None: A-Z and 0-9), and which ones
    each character takes: ({stroke: (character that draws it, px from the middle of the position to its own)},
    {code: strokes}). Letters take the first `strokes` ones at most, and any other character the ones it
    needs. If they are no fewer than the characters, each character is a stroke, as the font draws it."""
    if not 8 <= strokes <= len(_STROKES):
        raise ValueError(f"strokes goes from 8 to {len(_STROKES)}, got {strokes!r}")
    chars = dict.fromkeys(_ALNUM if charset is None else charset.replace(" ", ""))
    wrong = "".join(c for c in chars if c.upper() not in SEGMENT_SHAPES)
    if wrong or not chars:
        raise ValueError(f"no strokes for {wrong!r}, only for printable ASCII characters" if wrong else
                         "charset has no character with something to draw")
    has = set(_STROKES[:strokes])
    for char in chars:  # the strokes that a character can't do without
        shapes = [set(shape) for shape in SEGMENT_SHAPES[char.upper()].split()]
        if not any(shape <= has for shape in shapes):
            has |= shapes[0]
    drawn = {}
    for char in chars:
        shapes = SEGMENT_SHAPES[char.upper()].split()
        if char == "0" and not {"O", "o"} & set(chars):  # no need to tell them apart
            shapes = shapes[1:]
        shape = next(set(shape) for shape in shapes if set(shape) <= has)
        drawn |= {ord(char.upper()): shape, ord(char.lower()): shape}
    used = set().union(*drawn.values())
    if 1 < len(chars) <= len(used):
        return {char: (char, 0) for char in chars}, {ord(char): {char} for char in chars}
    return {stroke: glyph for stroke, glyph in _GLYPHS.items() if stroke in used}, drawn


def _small_module(pos, bits, cursor, width, height, backlight, backlight_color):
    """The parts that make a screen look like a small LCD 1602A module, around a text of that size in blocks
    centered on a sign at pos. Returns (window, other parts, spots for _inputs, lowest corner, width and height
    of the space for logic behind the board). A Small sign fits in the left bar of the bezel, 3 blocks wide, and
    glitch-welded logic in the front half of the board."""
    pins = [f"D{b}" for b in reversed(range(7))] + ["E"] + ["CUR"] * cursor + [f"A{b}" for b in reversed(range(bits))]
    # Everything is centered on the block at pos.x + 1 and on z = pos.z + 1: odd widths and even heights
    middle = pos.x + 1
    win_w, win_h = math.ceil(width + 1.4) | 1, math.ceil((height + 0.3) / 2) * 2
    win_x, win_z = middle - win_w // 2, pos.z + 1 - win_h // 2
    half = max(win_w // 2 + 3, len(pins) // 2) + 1  # of the board
    board_x, board_z, board_w, board_h = middle - half, win_z - 4, 2 * half + 1, win_h + 6

    # From the front: the bezel, the window, the signs and the pins fill y - 1, and the board y and y + 1. The
    # text of the signs shows right in front of the window
    y = pos.y
    window = backlight((win_x, y - 1, win_z), backlight_color, (win_w, 1, win_h))
    parts = [PlasticBlock((x, y - 1, win_z), _BEZEL_COLOR, (3, 1, win_h)) for x in (win_x - 3, win_x + win_w)]
    parts += [PlasticBlock((win_x - 3, y - 1, z), _BEZEL_COLOR, (win_w + 6, 1, 1)) for z in (win_z - 1, win_z + win_h)]
    parts.append(PlasticBlock((board_x, y, board_z), _BOARD_COLOR, (board_w, 2, board_h)))

    # The pins are the gates of the inputs, NOR over OR, one block apart, on the lower edge of the board
    pin_x = {pin: middle - (len(pins) - 1) // 2 + k for k, pin in enumerate(pins)}
    def spots(pin):
        return [Pos(pin_x[pin], y, board_z + row) for row in (1, 0, -1)]
    inputs = ([spots(f"D{b}") for b in range(7)], [spots(f"A{b}") for b in range(bits)], spots("E")[1:],
              spots("CUR")[1:] if cursor else None)

    # Their labels, in the row between them and the bezel: all in one sign, inside the left bar. In px, from
    # its center, the text starts half the width of its letters to the left
    px, line = PX_BLOCKS["small"], LINE_BLOCKS["small"]
    widths = [sum(_LETTER_PX.get(char, CELL_PX) for char in pin) for pin in pins]
    at, names = -sum(widths) / 2, ""
    for pin, width in zip(pins, widths):
        edge = round((pin_x[pin] + 0.5 - (win_x - 1.5)) / px - width / 2)
        names += _blanks(edge - at) + pin
        at = edge + width
    lines_up = round(2 * (win_z + 1.1 - (board_z + 2.5)) / line)  # empty lines push it down; capitals are 0.1 higher
    parts.append(SmallDigitalSign((win_x - 3, y, win_z), "FFFFFF", "\n" * lines_up + names))
    return window, parts, inputs, (Pos(board_x, y + 3, board_z), board_w, board_h)


def sign_segment_screen(bp: Blueprint, ncols: int, nrows: int, pos: Pos | Sequence = (0, 0, 0), *,
                        text: str | Sequence[str] = "", color: str | Sequence | None = None, module: str = "blue",
                        backlight: type[BaseBoundablePart] = PlasticBlock, charset: str | None = None,
                        strokes: int = 10, cursor: bool = False, doglitchweld: bool = True,
                        switches: bool = True) -> SignSegmentScreen:
    """A screen of ncols x nrows characters about the size of the ones of a sign's text, drawn with strokes.

    pos: the text is centered on a Small sign at pos (the signs themselves are to the left, inside the
        bezel). It faces the same way as a sign placed there.
    text: what it shows when placed, one string per row (or rows separated by "\\n"). The lift places
        blueprints with every gate off, so it takes some gates to turn it on: 1, and 1 per 255 strokes.
    color: the color of the letters, as in sign_character_screen: one for all, a list with one per row, or a
        list per row with one per position. It takes no extra parts. None: the module's.
    module: the look, a "blue" window with white letters or a "green" one with black letters.
    backlight: the type of block of the window.
    charset: the characters it can show, e.g. "0123456789:"; None for A-Z and 0-9. A blank always can, and
        letters show as capitals, whatever the case. Every printable ASCII character has a shape
        (SEGMENT_SHAPES). Most symbols take the strokes of the letters, so just a gate more each, but
        . : ; ! < > and \\ need others.
    strokes: how many strokes letters can take, from 8, the fewest parts, to 12, the best letters (see above).
        3 parts each per position. An even number writes faster.
    cursor: have one more input that shows a cursor while it's on, two lines under the character at the
        position on index_input. It takes a sign and a gate per position.
    doglitchweld: put the logic in one block, as in midi_converter. If not, it goes in a box behind the
        screen, one gate per block. The gates of the inputs (char_input, index_input, write and cursor) are
        apart either way, one per block.
    switches: also make a Switch for each bit of the code and of the position and for the cursor, and a Button
        for write, each under its gates and wired to them. Leave them off to wire your own circuit.
    """
    pos = check_pos(pos)
    positions, most = ncols * nrows, 128 if cursor else 255
    if positions > most:  # each line of the position goes to half of them, twice with a cursor
        raise ValueError(f"{positions} characters: a gate takes 255 connections, so at most {most} fit "
                         f"{'with' if cursor else 'without'} a cursor")
    if module not in MODULE_COLORS:
        raise ValueError(f"module must be one of {', '.join(MODULE_COLORS)}, got {module!r}")
    colors = _position_colors(color or MODULE_COLORS[module][1], ncols, nrows)
    glyphs, shapes = segment_strokes(charset, strokes)
    if len(glyphs) < 2:
        raise ValueError("a screen needs at least 2 strokes: add another character to charset")
    lines = text.split("\n") if isinstance(text, str) else list(text)
    shown = [[(lines[r][c] if r < len(lines) and c < len(lines[r]) else " ") for c in range(ncols)]
             for r in range(nrows)]
    missing = {c for row in shown for c in row if c != " " and ord(c) not in shapes}
    if missing:
        raise ValueError(f"text has characters outside the charset: {sorted(missing)}")

    # The game centers a text on the character it draws, so blanks before it move it exactly their width.
    # There are always enough of them for the text to be in the small font
    whole = not glyphs.items() <= _GLYPHS.items()  # the strokes are whole letters
    pitch, char_px = (_LETTER_PITCH_PX, _LETTER_PITCH_PX) if whole else (_PITCH_PX, _WIDTH_PX)
    px, line = PX_BLOCKS["small"], LINE_BLOCKS["small"]
    size = ((ncols - 1) * pitch + char_px) * px, nrows * line
    bits = get_bits_required(positions)
    window, others, spots, behind = _small_module(pos, bits, cursor, *size, backlight, MODULE_COLORS[module][0])
    sign_pos = Pos(window.pos.x - 3, pos.y, pos.z)
    first = round((pos.x - sign_pos.x) / px - (ncols - 1) / 2 * pitch)  # px to the middle of the first column

    def sign(r, c, char, dx):
        return SmallDigitalSign(sign_pos, colors[r][c],
                                "\n" * r + _blanks(first + c * pitch + dx) + char + "\n" * (nrows - 1 - r))

    char_input, index_input, write, cursor_pin, char_switches, index_switches, write_button, cursor_switch = \
        _inputs(*spots, switches, paint=_PIN_COLOR)
    odd = len(glyphs) % 2
    if doglitchweld:
        places = repeat(Pos(pos.x + 1, pos.y + 1, pos.z))  # inside the board, behind the window
    else:  # by rows from the lowest corner of the box. The first ones are the timers, 2 blocks tall
        origin, box_width, box_height = behind
        places = (origin + (x, layer, z) for layer in count() for z in range(box_height) for x in range(box_width)
                  if layer or z != 1 or x >= 2 + odd)
    logic = []

    def gate(paint, mode, active=False):
        """A gate of the logic. One that is on at rest has to start on (active)."""
        made = LogicGate(next(places), paint, mode)
        made.controller.active = active
        logic.append(made)
        return made

    # From the tick write is on: pulse at 1 and the delays 2, 4 (and 6) ticks later, so S is on at 3, 5 and 7
    # (and 9), and every C is on but at the last of them, when only the ones of the character are
    delays = [Timer(next(places), "00FF00", (0, ticks - 1)) for ticks in ((2, 4, 6) if odd else (2, 4))]
    logic += delays
    write_off = gate("888888", "nor", True)
    pulse = gate("00FF00", "and")
    strobe = gate("00FF00", "or")
    every = gate("FF0000", "nor", True)
    _old_connect(write, [write_off, pulse])
    _old_connect(write_off, pulse)
    _old_connect(pulse, [*delays, strobe])
    _old_connect(delays, strobe)
    _old_connect(delays[-1], every)
    picks = [gate("0000FF", "or", True) for _ in glyphs]  # the C lines
    _old_connect(every, picks)

    decoder = {}
    for code in sorted(shapes):
        if code in decoder:
            continue
        # A code with the same strokes and only one bit apart, such as the lowercase letter, takes the same gate
        same = [bit for bit in range(7) if not code >> bit & 1 and shapes.get(code | 1 << bit) == shapes[code]]
        bit = next((bit for bit in same if code | 1 << bit not in decoder), None)
        found = gate("000000", "and")
        for b, (off, on) in enumerate(char_input):
            if b != bit:
                _old_connect(on if code >> b & 1 else off, found)
        _old_connect(found, [pick for pick, stroke in zip(picks, glyphs) if stroke in shapes[code]])
        decoder[code] = found
        if bit is not None:
            decoder[code | 1 << bit] = found

    # Each W reads the other X of its group: pairs, and a ring of three if they are odd
    paired = len(glyphs) - 3 * odd
    groups = [(n, n + 1) for n in range(0, paired, 2)] + [(paired, paired + 1, paired + 2)] * odd
    signs, cells = (ndarray((nrows, ncols, len(glyphs)), dtype=object) for _ in range(2))
    cursor_gates, cursor_signs = (ndarray((nrows, ncols), dtype=object) if cursor else None for _ in range(2))
    select = []
    for k in range(positions):
        r, c = divmod(k, ncols)
        ones = num_to_bit_list(k, bits)
        here = [*index_input[~ones, 0], *index_input[ones, 1]]
        chosen = gate("00FF00", "and")
        select.append(chosen)
        _old_connect([*here, strobe], chosen)
        shape, changes = shapes.get(ord(shown[r][c]), set()), []
        for n, (stroke, glyph) in enumerate(glyphs.items()):
            cells[r, c, n], signs[r, c, n] = gate("0000FF", "xor", stroke in shape), sign(r, c, *glyph)
            signs[r, c, n].controller.active = stroke in shape
            changes.append(gate("000000", "and"))
            _old_connect(cells[r, c, n], [cells[r, c, n], signs[r, c, n]])
            _old_connect(chosen, [cells[r, c, n], changes[n]])
            _old_connect(picks[n], changes[n])
            _old_connect(changes[n], cells[r, c, n])
        for group in groups:
            for n in group:
                _old_connect([cells[r, c, other] for other in group if other != n], changes[n])
        if cursor:
            cursor_gates[r, c], cursor_signs[r, c] = gate("00FFFF", "and"), sign(r, c, _CURSOR, 0)
            _old_connect([*here, cursor_pin], cursor_gates[r, c])
            _old_connect(cursor_gates[r, c], cursor_signs[r, c])
    _turn_on_when_placed([cell for cell in cells.flat if cell.controller.active], write_off, gate)
    bp.add([list(signs.flat), list(cursor_signs.flat) if cursor else [], logic, list(char_input.flat),
            list(index_input.flat), write, char_switches, index_switches, others, window]
           + [part for part in (cursor_pin, write_button, cursor_switch) if part])
    return SignSegmentScreen(signs, cells, glyphs, shapes, char_input, index_input, write, cursor_pin, char_switches,
                             index_switches, write_button, cursor_switch, logic, select, decoder, cursor_gates,
                             cursor_signs, window, others, size)
