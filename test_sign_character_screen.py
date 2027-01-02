"""Checks sm.sign_character_screen and the LCD font without the game (python test_sign_character_screen.py)."""
import random
import re
import sys
from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
from itertools import product
from operator import add

from numpy import ndenumerate, ndindex

import demo_sign_lcd
from src.sm_blueprint_lib import *
from src.sm_blueprint_lib.prebuilds.screens.sign_character_screen import _BLANK_PX, _LETTER_PX, _blanks, _raised
from builtins import id  # the library's * import hides it with a module

FAILED = []
# Widths in px measured in game. The marks take none; the font says the same of others, but U+0322 takes 10
GAME_PX = {**_BLANK_PX, **_LETTER_PX, **dict.fromkeys("0123456789", 27), "l": 13, "J": 14, "\u2018": 9, "\u2044": 6, "\u00b6": 31,
           **dict.fromkeys("\u0305\u0312\u031b\u0321\u032f\u0330\u0334\u0335\u0337\u0338\u033b\u033c\u033f\u0346\u034b\u034c\u035a"
                           "\u0369\u036b", 0), "\u0322": 10}
# What draws tiny pixels and their cursor: the width of each character and the box (left, right, bottom, top) of its
# drawing, in px from its start and its baseline, from the font
TINY_INK = {".": (13, 3, 10, 0, 7), "\u2e33": (13, 3, 10, 7, 14), "\u00b7": (13, 3, 10, 14, 21), "\u0348": (0, -6, 6, -11, -3),
            "\u0329": (0, -3, 3, -11, -3)}
TINY_PITCH = 7, 67 / 9  # px from a pixel to the next one
SIDES = (1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)
# (character code, pixel 5 * y + x) pairs for test_minimum
PAIRS_ALL = [
    (33, 17), (34, 16), (39, 7), (40, 26), (45, 24), (46, 31), (47, 22), (61, 28), (62, 36), (76, 10),
    (92, 34), (95, 38), (96, 18), (99, 25), (106, 8), (110, 35), (119, 15), (120, 33), (164, 23), (167, 11),
    (168, 6), (172, 39), (175, 9), (179, 20), (180, 12), (183, 27), (184, 37), (186, 14), (188, 4), (191, 21),
    (208, 29), (221, 13), (222, 0), (225, 30), (230, 19), (236, 1), (237, 3), (238, 2), (240, 5), (247, 32),
]
PAIRS_ASCII = [
    (33, 37), (34, 16), (37, 11), (38, 10), (39, 12), (40, 26), (41, 28), (42, 29), (43, 22), (44, 27),
    (46, 32), (47, 14), (51, 13), (58, 17), (60, 20), (62, 24), (63, 19), (65, 35), (70, 9), (92, 34),
    (94, 15), (95, 36), (96, 18), (102, 7), (106, 8), (107, 5), (108, 6), (113, 39), (117, 33), (118, 31),
    (119, 30), (120, 21), (123, 38), (125, 23), (126, 25),
]


def check(ok, what):
    if not ok:
        FAILED.append(what)
        print("  FAILED:", what)


def build(ncols=4, nrows=2, charset=None, code_bits=8, **options):
    """A screen and what drives its inputs (code, position, write, cursor): its own switches and button,
    or with switches=False, other parts wired to the lower gates of its pins, except the ones of the
    code from code_bits on."""
    bp = Blueprint()
    screen = sign_character_screen(bp, ncols, nrows, (0, 0, 10), charset=charset, **options)
    chars, index, write, cursor = screen.char_switches, screen.index_switches, screen.write_button, screen.cursor_switch
    if not options.get("switches", True):
        chars = [Switch((-20 + b, -2, 0), "222222") for b in range(code_bits)]
        index = [Switch((-30 + b, -2, 0), "222222") for b in range(len(screen.index_input))]
        write, cursor = Switch((-40, -2, 0), "222222"), Switch((-42, -2, 0), "222222")
        bp.add(chars, index, write, cursor)
        for b, switch in enumerate(chars):
            connect(switch, screen.char_input[b, 1])
        for b, switch in enumerate(index):
            connect(switch, screen.index_input[b, 1])
        connect(write, screen.write)
        if screen.cursor:
            connect(cursor, screen.cursor)
    return bp, screen, chars, index, write, cursor


def set_value(sim, switches, value, tick):
    for b, switch in enumerate(switches):
        sim.set_input(switch, bool(value >> b & 1), tick)


def lit_pixels(char):
    return {(x, y) for y, row in enumerate(lcd_glyph(char)) for x in range(5) if row >> (4 - x) & 1}


def show(screen, text):
    """Saves a screen with a text on it, as a world does: the gates that hold it and their signs are on."""
    for r, line in enumerate(text):
        for c, char in enumerate(line):
            for cell, sign, stroke in zip(screen.cells[r, c], screen.signs[r, c], screen.strokes):
                cell.controller.active = sign.controller.active = set(stroke) <= lit_pixels(char)


def axes_of(part):
    """Where the x, y and z axes of a part point to, from its rotation. A Switch stands on the lower end of its y axis."""
    def vector(axis):
        return [(axis > 0) - (axis < 0) if abs(axis) == k + 1 else 0 for k in range(3)]
    x, z = vector(part.xaxis), vector(part.zaxis)
    return x, [z[(k + 1) % 3] * x[(k + 2) % 3] - z[(k + 2) % 3] * x[(k + 1) % 3] for k in range(3)], z


def cells_of(part):
    """The blocks a part fills: from its position, its size along its axes."""
    at = part.pos.x, part.pos.y, part.pos.z
    if hasattr(part, "bounds"):
        size = part.bounds
        return {(at[0] + i, at[1] + j, at[2] + k) for i in range(size.x) for j in range(size.y) for k in range(size.z)}
    axes, size = axes_of(part), part._box
    back = [min(0, axis[k]) for k in range(3) for axis in axes if axis[k]]  # towards the lower end of each axis
    return {tuple(at[k] + back[k] + sum(axis[k] * n for axis, n in zip(axes, steps)) for k in range(3))
            for steps in ndindex(int(size.x), int(size.y), int(size.z))}


def mounted(driver, gate):
    """If a Switch or a Button stands on the front of a gate: as one on the ground, tipped over towards the viewer. A
    Switch has two lights to its right, a green one at the back and a red one at the front, so green is at the top."""
    [(x, y, z)], [ahead] = cells_of(gate), cells_of(driver)
    return ahead == (x, y - 1, z) and axes_of(driver) == ([1, 0, 0], [0, -1, 0], [0, 0, -1])


def loose(parts):
    """The parts that fall off when the lift is taken away: the ones that don't hold to the largest group. Two parts hold to
    each other if a face of one rests on a face of the other: any face of the blocks and the logic, the base of a Switch or
    a Button, and the back of a sign. What is inside of a block doesn't hold to it."""
    stacks, faces, groups = {}, {}, []  # the parts of a stack fill the same blocks, so they touch the same things
    for part in parts:
        _, up, ahead = axes_of(part)
        away = up if isinstance(part, (Switch, Button)) else ahead if isinstance(part, SmallDigitalSign) else None
        stacks.setdefault((frozenset(cells_of(part)), away and tuple(-step for step in away)), []).append(part)
    for cells, only in stacks:
        for cell, side in product(cells, [only] if only else SIDES):
            if (face := tuple(map(add, cell, side))) not in cells:
                faces.setdefault((cell, face), []).append((cells, only))
    touching = {stack: set() for stack in stacks}
    for (cell, face), here in faces.items():
        for stack in here:
            touching[stack].update(faces.get((face, cell), ()))
    while touching:
        stack, more = touching.popitem()
        if not more:
            groups += [[part] for part in stacks[stack]]
            continue
        group = list(stacks[stack])
        while more:
            if (stack := more.pop()) in touching:
                group += stacks[stack]
                more |= touching.pop(stack)
        groups.append(group)
    largest = max(groups, key=len)
    return [part for group in groups if group is not largest for part in group]


def width_px(text):
    """Width of a line of text in px of the font. It only takes characters whose width was checked in game."""
    return sum(GAME_PX[c] for c in text)


def drawn_px(text, dot):
    """[(line, px)]: where the game draws each `dot` of a sign's text, from the sign's center to the
    middle of the dot. A text is centered on its widest line without its blanks, and its lines start there."""
    lines = text.split("\n")
    left = -max(width_px("".join(line.split())) for line in lines) / 2
    return [(row, left + width_px(line[:at.start()]) + width_px(dot) / 2) for row, line in enumerate(lines)
            for at in re.finditer(re.escape(dot), line)]


def wrong_pixels(sim, screen, shown):
    """How many pixels differ from the characters in `shown` (rows of characters)."""
    nrows, ncols = screen.cells.shape[:2]
    wrong = 0
    for r in range(nrows):
        for c in range(ncols):
            on = set()
            for cell, stroke in zip(screen.cells[r, c], screen.strokes):
                if sim.out[cell.controller.id]:
                    on |= set(stroke)
            wrong += len(on ^ lit_pixels(shown[r][c]))
    return wrong


def cursor_at(sim, screen):
    """The positions (row, column) that show the cursor now."""
    return {at for at, gate in ndenumerate(screen.cursor_gates) if sim.out[gate.controller.id]}


def test_font():
    check(len(LCD_GLYPHS) == 189, f"{len(LCD_GLYPHS)} glyphs")
    check(lcd_glyph("A") == (0, 14, 17, 17, 17, 31, 17, 17), "the A")
    check(lcd_glyph(1) == (0,) * 8 and lcd_glyph(" ") == (0,) * 8, "no glyph is blank")
    try:
        check(read_lcd_font() == LCD_GLYPHS, "the table is what the font has")
    except ImportError:
        print("  (fontTools not installed: the table wasn't compared with the font)")


def test_minimum():
    """The fewest signs per position. Upper bound: character_strokes draws every character.
    Lower bound: lit (character, pixel) pairs of which no two fit in one stroke, so each needs its
    own. A stroke drawing p in g and q in h has both pixels and is part of both characters."""
    ascii_, alnum = "".join(map(chr, range(33, 127))), "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    for charset, signs in ((None, 40), (ascii_, 35), (alnum, 27), ("0123456789", 10)):
        strokes = [{(n % 5, n // 5) for n in range(40) if s >> n & 1} for s in character_strokes(charset)]
        chars = map(chr, LCD_GLYPHS) if charset is None else charset
        drawn = all(set().union(*(s for s in strokes if s <= lit_pixels(c))) == lit_pixels(c) for c in chars)
        check(len(strokes) == signs and drawn, f"{charset}: {len(strokes)} strokes, all drawn: {drawn}")
    for pairs, signs in ((PAIRS_ALL, 40), (PAIRS_ASCII, 35)):
        lit = [(lit_pixels(code), (n % 5, n // 5)) for code, n in pairs]
        check(len(lit) == signs and all(p in g for g, p in lit), f"{signs} lit pairs")
        check(not any(p in h and q in g for i, (g, p) in enumerate(lit) for h, q in lit[:i]),
              f"no two of the {signs} pairs fit in one stroke")


def test_texts():
    text = dot_matrix_text([(2, 1)], 5, 3, "#", FIGURE_SPACE * 2)
    check(text == "\n" + FIGURE_SPACE * 4 + "#" + FIGURE_SPACE * 4 + "\n", f"one dot: {text!r}")
    for name, dot, px in (("SOLID_DOT", SOLID_DOT, 56), ("GRID_DOT", GRID_DOT, 54)):
        check(set(dot) <= set(GAME_PX), f"{name}: characters not checked in game: {set(dot) - set(GAME_PX)}")
        check(width_px(dot) == px and dot[0].isalpha(), f"{name}: {width_px(dot)} px wide")
    check(is_grid_text(GRID_DOT + "8 ") and measured_cells(" " + GRID_DOT * 3 + "\n8") == 6 and not is_grid_text(SOLID_DOT),
          "GRID_DOT counts as two cells")
    texts, offset = align_grid([GRID_DOT, "\n" + GRID_DOT * 2])
    check([drawn_px(t, GRID_DOT) for t in texts] == [[(0, 0)], [(1, 0), (1, 54)]] and offset == 1, "align_grid with GRID_DOT")
    for px in [0, 5, 8, *range(20, 400)]:
        check(width_px(_blanks(px)) == px and not _blanks(px).strip(), f"{px} px of blanks")
    check(width_px(_blanks(19)) in (18, 20), "blanks as near as can be")
    # With the game's centering rule, every dot of every stroke must be at its place
    for charset, dot in ((None, None), (None, "\u00b6\u00b6"), ("0123456789", None), ("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", None),
                         ("0123456789", "88"), ("0123456789", "8")):
        for module in ("blue", None):
            label = f"{charset} {dot} {module}"
            bp, screen, *_ = build(3, 2, charset, module=module, dot=dot)
            origins, sizes = set(), set()
            for (r, c, n), s in ndenumerate(screen.signs):
                drawn = drawn_px(s.text, dot or (GRID_DOT if len(charset or "") in (10, 36) else SOLID_DOT))
                want = sorted((r * 9 + y, 54 * (c * 6 + x)) for x, y in screen.strokes[n])
                check(len(drawn) == len(want), f"{label}: a dot per pixel")
                origins |= {(x - want_x, row - want_row) for (row, x), (want_row, want_x) in zip(drawn, want)}
                sizes.add((s.text.count("\n") + 1, max(map(width_px, s.text.split("\n"))) > 6 * 27))
            # The cursor: 5 dots right under the character, in one sign if they line up
            for (r, c), _ in ndenumerate(screen.cursor_gates):
                signs, wanted = screen.cursor_signs[r, c], sorted((r * 9 + 8, 54 * (c * 6 + x)) for x in range(5))
                drawn = sorted(at for s in signs for at in drawn_px(s.text, dot or GRID_DOT))
                check(len(drawn) == 5 and len(signs) == (5 if dot == "\u00b6\u00b6" else 1), f"{label}: a cursor of {len(drawn)} dots in {len(signs)} signs")
                origins |= {(x - want_x, row - want_row) for (row, x), (want_row, want_x) in zip(drawn, wanted)}
                sizes |= {(s.text.count("\n") + 1, max(map(width_px, s.text.split("\n"))) > 6 * 27) for s in signs}
            left = [x for x, _ in origins]  # half a cell is 13.5 px and the punctuation space 13
            check(max(left) - min(left) <= (0.5 if dot == "8" else 0) and {row for _, row in origins} == {0}, f"{label}: dots line up: {origins}")
            check(sizes == {(screen.size[1], True)}, f"{label}: as many lines as pixels, all in the small font: {sizes}")
            check(len({(s.pos.x, s.pos.y, s.pos.z) for s in [*screen.signs.flat, *screen.cursor_signs.flat]}) == 1, "all the signs in one spot")
    sizes = [build(3, 2, cursor=cursor)[1].size for cursor in (True, False)]
    check(sizes == [(17, 18), (17, 17)], f"sizes in pixels with a cursor and without it: {sizes}")
    # Without a module, a text that fits a sign uses the normal font: as wide as the text with the cursor is
    for cursor, columns in ((True, 0.242), (False, 0.388)):
        found = sign_character_screen(Blueprint(), 1, 1, module=None, dot="8", pitch=FIGURE_SPACE, cursor=cursor).pixel_blocks[0]
        check(abs(found - columns) < 0.001, f"1x1 with a pitch of one cell, cursor={cursor}: columns of {found:.3f} blocks")


def test_parts():
    bp, screen, *_ = build(4, 2)
    parts = bp.bodies[0].childs
    kinds = Counter(type(p).__name__ for p in parts)
    count, bits = 8, len(screen.index_input)
    shared = 16 + 2 * bits + 9 + 40 + len(LCD_GLYPHS)
    check(kinds["SmallDigitalSign"] == 41 * count + 1 and kinds["LogicGate"] == (2 * 40 + 3) * count + shared + 1,
          f"parts: {dict(kinds)}")
    bp2, plain, *_ = build(4, 2, cursor=False)
    less = kinds - Counter(type(p).__name__ for p in bp2.bodies[0].childs)
    check(less == {"SmallDigitalSign": count, "LogicGate": count + 1, "Switch": 1, "PlasticBlock": 1}, f"the cursor takes {dict(less)}")
    check([plain.cursor, plain.cursor_switch, plain.cursor_gates, plain.cursor_signs] == [None] * 4, "nothing of a cursor without it")
    inputs = Counter(target.id for p in parts for target in getattr(getattr(p, "controller", None), "controllers", None) or [])
    check(all(inputs[s.controller.id] == 1 for s in screen.signs.flat), "one input per sign")
    check(kinds["PlasticBlock"] == 18, "18 blocks and the labels' sign make the module")
    check(all(inputs[s.controller.id] == 1 and s.controller.id in {t.id for t in c.controller.controllers}
              for s, c in [*zip(screen.signs.flat, screen.cells.flat), *zip(screen.cursor_signs.flat, screen.cursor_gates.flat)]),
          "each sign driven by its cell, or by its cursor's gate")
    check(kinds["Switch"] == 8 + bits + 1 and kinds["Button"] == 1, "a switch per bit and for the cursor, and a button")
    outputs = max(len(p.controller.controllers or []) for p in parts if hasattr(p, "controller"))
    check(outputs <= 255 and max(inputs.values()) <= 255, "255 connections per gate")
    LogicSimulator(bp)  # refuses parts connected both ways, which the game would disconnect
    bp, screen, *_ = build(23, 11, charset="1")  # the most positions that fit, 253, and an odd number of strokes
    outputs = max(len(p.controller.controllers or []) for p in bp.bodies[0].childs if hasattr(p, "controller"))
    check(outputs == 255 and len(screen.strokes) == 1, f"253 positions: up to {outputs} connections per gate")
    try:
        sign_character_screen(Blueprint(), 127, 2, charset="1")
        check(False, "254 positions were accepted")
    except ValueError:
        pass


def check_inputs(screen, filled, piled, label, cursor, switches):
    """Each gate of the inputs with nothing in front (towards -y) but its switch or button, which stands on it."""
    pairs = [*screen.char_input, *screen.index_input]
    drivers = [*screen.char_switches, *screen.index_switches, screen.write_button, screen.cursor_switch]
    drivers = [driver for driver in drivers if driver]
    gates = [lower for _, lower in pairs] + [screen.write] + ([screen.cursor] if cursor else [])
    check(len(drivers) == (len(gates) if switches else 0), f"{label}: {len(drivers)} switches and buttons")
    check(all(mounted(driver, gate) for driver, gate in zip(drivers, gates)), f"{label}: a switch that doesn't stand on its gate")
    check(all((n.pos.x, n.pos.y, n.pos.z - 1) == (o.pos.x, o.pos.y, o.pos.z) for n, o in pairs), f"{label}: a NOR that isn't over its OR")
    ahead = set().union(*map(cells_of, drivers)) if drivers else set()
    reach = [*screen.char_input.flat, *screen.index_input.flat, screen.write, *drivers] + ([screen.cursor] if cursor else [])
    covered = [p for p in reach for x, y, z in cells_of(p) if any((x, j, z) in filled and (x, j, z) not in ahead for j in range(y - 9, y))]
    check(not covered and not {id(p) for p in reach} & piled, f"{label}: {len(covered)} inputs out of reach")


def test_layout():
    every = ({}, {"module": "green", "switches": False}, {"doglitchweld": False}, {"module": None}, {"module": None, "doglitchweld": False},
             {"module": None, "backdrop": None}, {"cursor": False}, {"module": None, "cursor": False})
    for ncols, nrows, charset, count in ((16, 2, None, 8), (1, 1, None, 8), (2, 1, "0123456789", 8), (20, 4, "0123456789", 4)):
        for options in every[:count]:
            label = f"{ncols}x{nrows} {charset or 'all'} {options}"
            bp = Blueprint()
            screen = sign_character_screen(bp, ncols, nrows, (3, 5, 20), charset=charset, **options)
            parts, module, cursor = bp.bodies[0].childs, options.get("module", "blue"), options.get("cursor", True)
            weld = options.get("doglitchweld", True)
            spots = {(g.pos.x, g.pos.y, g.pos.z) for g in screen.logic}
            check(len(spots) == (1 if weld else len(screen.logic)), f"{label}: logic in {len(spots)} spots")
            # Only the signs share blocks between them, and the glitch-welded logic; with a module
            # they are inside the bezel
            piles = [[*screen.signs.flat, *(screen.cursor_signs.flat if cursor else [])]] + ([screen.logic] if weld else [])
            hidden = []
            if module:
                bezel = set().union(*(cells_of(p) for p in screen.module if isinstance(p, PlasticBlock) and p.bounds.y == 2))
                piles.append([p for p in screen.module if isinstance(p, SmallDigitalSign)])
                hidden = [pile[0] for pile in piles]
                check(all(cells_of(p) | {(x, y - 1, z) for x, y, z in cells_of(p)} <= bezel for p in hidden),
                      f"{label}: signs or logic outside the bezel")
            piled = {id(p) for pile in piles for p in pile}
            groups = [pile[0] for pile in piles if not module] + [p for p in parts if id(p) not in piled]
            filled = Counter(cell for p in groups for cell in cells_of(p))
            check(max(filled.values()) == 1, f"{label}: parts overlap")
            check_inputs(screen, filled, piled, label, cursor, options.get("switches", True))
            if module:
                check(not [cell for cell in cells_of(screen.backdrop) if any((cell[0], j, cell[2]) in filled for j in range(cell[1] - 9, cell[1]))],
                      f"{label}: something in front of the window")
                board = set().union(*(cells_of(p) for p in screen.module if isinstance(p, PlasticBlock) and p.pos.y == 5))
                (x0, x1), (z0, z1) = ((min(c[i] for c in board), max(c[i] for c in board)) for i in (0, 2))
                holes = {(x, z) for x in (x0 + 1, x0 + 2, x1 - 2, x1 - 1) for z in (z0 + 1, z0 + 2, z1 - 2, z1 - 1)}
                check(len(board) == (x1 - x0 + 1) * (z1 - z0 + 1) - 16, f"{label}: the board has {len(board)} blocks")
                check(not {(x, z) for x, y, z in filled} & holes, f"{label}: a mounting hole is blocked")
                over = {cell for g in screen.logic for cell in cells_of(g) if not (x0 <= cell[0] <= x1 and z0 <= cell[2] <= z1)}
                check(not over, f"{label}: {len(over)} gates stick out from behind the board")
            code, index = ([o.pos.x for _, o in gates[::-1]] for gates in (screen.char_input, screen.index_input))
            single = [screen.write.pos.x] + ([screen.cursor.pos.x] if cursor else [])
            order = code + single + index if module else code + index + single
            check(order == sorted(set(order)), f"{label}: high bits on the left, in groups")
            if screen.backdrop:  # the text is drawn 0.1 block in front of the signs' cells
                check(screen.backdrop.pos.y == screen.signs[0, 0, 0].pos.y - bool(module),
                      f"{label}: the window is in the layer of the signs, and a plain backdrop right behind them")
            if screen.backdrop:
                check(not loose(parts), f"{label}: {len(loose(parts))} parts fall off without the lift")
    bp = Blueprint()
    screen = sign_character_screen(bp, 2, 1, module=None, logic_pos=(40, 3, 2), panel_pos=(50, 1, 7))
    check(screen.logic[0].pos == Pos(40, 3, 2) and screen.char_input[7, 1].pos == Pos(50, 1, 7), "logic_pos and panel_pos")
    for wrong in ({"module": "red"}, {"panel_pos": (0, 0, 0)}):
        try:
            sign_character_screen(Blueprint(), 2, 1, **wrong)
            check(False, f"{wrong} was accepted")
        except ValueError:
            pass


def test_module():
    """Where the game puts the letters and the pin labels, in blocks, from the centering rule."""
    px, line = PX_BLOCKS["small"], LINE_BLOCKS["small"]
    sizes = [round(size[font], 3) for font in ("small", "normal") for size in (CELL_BLOCKS, LINE_BLOCKS)]
    check(sizes == [0.242, 0.600, 0.388, 0.963], f"sizes measured on screenshots of the game: {sizes}")
    for ncols, nrows, charset in ((16, 2, None), (1, 1, None), (5, 1, "0123456789"), (20, 4, None)):
        label = f"{ncols}x{nrows} {charset or 'all'}"
        bp = Blueprint()
        screen = sign_character_screen(bp, ncols, nrows, (3, 5, 20), charset=charset)
        window, sign = screen.backdrop, screen.signs[0, 0, 0]
        dots = drawn_px(sign.text, GRID_DOT if charset else SOLID_DOT)
        first = sign.pos.x + 1.5 + (min(at for _, at in dots) - 54 * min(x for x, _ in screen.strokes[0]) - 27) * px
        left, right = first - window.pos.x, window.pos.x + window.bounds.x - (first + 54 * screen.size[0] * px)
        check(abs(left - right) < 0.02 and left > 3, f"{label}: {left:.2f} blocks left of the text, {right:.2f} right")
        up = window.pos.z + window.bounds.z - (sign.pos.z + 1) - screen.size[1] * line / 2
        down = sign.pos.z + 1 - window.pos.z - screen.size[1] * line / 2
        check(abs(up - down) < 0.01 and up > 1, f"{label}: {up:.2f} blocks above the text, {down:.2f} below")
        # Each label over its pin, between the pin and the bezel
        [tags] = [p for p in screen.module if isinstance(p, SmallDigitalSign)]
        *empty, names = tags.text.split("\n")
        pins = {f"D{b}": o.pos.x for b, (_, o) in enumerate(screen.char_input)} | {"E": screen.write.pos.x, "CUR": screen.cursor.pos.x} \
            | {f"A{b}": o.pos.x for b, (_, o) in enumerate(screen.index_input)}
        at, found = tags.pos.x + 1.5 - width_px("".join(names.split())) / 2 * px, {}
        for word in re.findall(r"\s+|\S+", names):
            if not word.isspace():
                found[word] = at + width_px(word) / 2 * px
            at += width_px(word) * px
        check(set(found) == set(pins) | {"BLK", "BLA"}, f"{label}: labels {list(found)}")
        off = max(abs(found[pin] - x - 0.5) for pin, x in pins.items())
        check(off < 0.02, f"{label}: a label {off:.2f} blocks off its pin")
        z = tags.pos.z + 1 - len(empty) / 2 * line
        top = screen.char_input[0][0].pos.z + 1  # of the pins
        check(top + 0.5 < z < top + 2, f"{label}: labels {z - top:.2f} blocks over the pins")


def tiny_box(sign):
    """(left, right, bottom, top) of what a sign with a tiny pixel draws, in px from the corner of the blueprint. The game
    centers the lines on the sign, and the start of each one is to the left of it by half of what it draws, without its blanks."""
    lines, px = sign.text.split("\n"), PX_BLOCKS["small"]
    [(row, line)] = [(n, line) for n, line in enumerate(lines) if line.strip()]
    at = (sign.pos.x + 1.5) / px - sum(TINY_INK[c][0] for c in line if not c.isspace()) / 2
    base = (sign.pos.z + 1) / px + ((len(lines) - 1) / 2 - row) * LINE_PX - 6  # the middle of a line is 6 px over its baseline
    boxes = []
    for c in line:
        width, *box = TINY_INK[c] if c in TINY_INK else (GAME_PX[c],)
        if box:
            boxes.append((at + box[0], at + box[1], base + box[2], base + box[3]))
        at += width
    left, right, bottom, top = zip(*boxes)
    return min(left), max(right), min(bottom), max(top)


def test_tiny_pixels():
    """With the game's centering rule, tiny pixels make an even grid in the middle of the window, and nothing overlaps."""
    for sixths in range(-60, 61):
        blocks, text = _raised(sixths, ".")
        halves = len(text) - text.index(".") - 1 - text.index(".")
        check(abs(blocks) <= 1 and 10 * blocks + 3 * halves == sixths and text.strip() == ".", f"{sixths} sixths of a line: {blocks} blocks, {text!r}")
    check(abs(3 - 5 * LINE_BLOCKS["small"]) < 0.005, "3 blocks are as tall as 5 lines")
    px, (across, down) = PX_BLOCKS["small"], TINY_PITCH
    for ncols, nrows, options in ((16, 2, {}), (16, 2, {"cursor": False}), (3, 1, {"charset": "AB"}), (1, 1, {}), (5, 3, {"module": "green"}), (20, 4, {})):
        label = f"{ncols}x{nrows} {options}"
        _, screen, *_ = build(ncols, nrows, pixels="tiny", **options)
        window, spots, origins, rows, small = screen.backdrop, set(), set(), {}, True
        signs = [*screen.signs.flat, *(screen.cursor_signs.flat if screen.cursor else [])]
        for (r, c, n), sign in ndenumerate(screen.signs):
            [(x, y)] = screen.strokes[n]
            left, right, bottom, top = tiny_box(sign)
            origins.add((round((left + right) / 2 - (6 * c + x) * across, 3), round(right - left)))
            rows.setdefault(9 * r + y, set()).add((round(bottom, 3), round(top, 3)))
        for sign in signs:
            spots.add((sign.pos.x - window.pos.x, sign.pos.y, sign.pos.z - 10))
            small &= max(sum(GAME_PX[c] for c in line if c.isspace()) for line in sign.text.split("\n")) > 186
        check(small and spots <= {(-4, 0, up) for up in (-1, 0, 1)}, f"{label}: all in the small font, a block away from the window: {spots}")
        [(first, width)] = origins if len(origins) == 1 else [(0, 99)]
        check(width <= across, f"{label}: even columns, with dots {width} px wide")
        check(all(len(found) == 1 for found in rows.values()), f"{label}: the dots of a row at the same height")
        rows = {y: next(iter(found)) for y, found in rows.items()}
        tops = [(bottom + top) / 2 + y * down for y, (bottom, top) in rows.items()]
        check(max(tops) - min(tops) < 1, f"{label}: rows up to {max(tops) - min(tops):.2f} px off")
        check(all(rows[y][0] >= rows[y + 1][1] - 0.01 for y in rows if y + 1 in rows), f"{label}: a row over the next one")
        # In the middle of the window, or as near as rows can be, and with a margin
        wide, tall = screen.size
        check(screen.size == (6 * ncols - 1, 9 * nrows - (not screen.cursor)), f"{label}: {screen.size} pixels")
        check(max(abs(found - want * px) for found, want in zip(screen.pixel_blocks, TINY_PITCH)) < 1e-9, f"{label}: pixels of {screen.pixel_blocks} blocks")
        off = (first + (wide - 1) / 2 * across) * px - window.pos.x - window.bounds.x / 2
        check(abs(off) <= px and window.bounds.x - wide * across * px > 1, f"{label}: {off:.2f} blocks off to the side")
        up = ((max(tops) + min(tops)) / 2 - (tall - 1) / 2 * down) * px - window.pos.z - window.bounds.z / 2
        check(abs(up) < 0.11 and window.bounds.z - tall * down * px - 2 * abs(up) > 0.4, f"{label}: {up:.2f} blocks off from the middle")
        for (r, c, _), sign in ndenumerate(screen.cursor_signs) if screen.cursor else []:
            left, right, bottom, top = tiny_box(sign)
            start = first + 6 * c * across - width / 2
            check(abs(left - start) <= 1 and abs(right - start - 4 * across - width) <= 1.5, f"{label}: a cursor from {left - start:.1f} to {right - start:.1f} px")
            check(abs((bottom + top) / 2 + (9 * r + 8) * down - sum(tops) / len(tops)) < 1.5, f"{label}: a cursor off its row")
    for charset, signs in ((None, 40), ("".join(map(chr, range(33, 127))), 35), ("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", 35), ("0123456789", 35), ("-", 5)):
        found = build(2, 1, charset, pixels="tiny")[1].signs.shape[2]
        check(found == signs, f"{charset}: {found} signs per position with tiny pixels")
    for wrong in ({"pixels": "small"}, {"pixels": "tiny", "module": None}, {"pixels": "tiny", "dot": "8"}, {"pixels": "tiny", "pitch": FIGURE_SPACE}):
        try:
            sign_character_screen(Blueprint(), 2, 1, **wrong)
            check(False, f"{wrong} was accepted")
        except ValueError:
            pass


def test_tiny_module():
    for ncols, nrows, charset in ((16, 2, None), (1, 1, None), (2, 1, "01"), (20, 4, "0123456789"), (40, 2, "01")):
        for options in ({}, {"module": "green", "switches": False, "cursor": False}, {"doglitchweld": False}):
            label = f"tiny {ncols}x{nrows} {charset or 'all'} {options}"
            bp = Blueprint()
            screen = sign_character_screen(bp, ncols, nrows, (3, 5, 20), charset=charset, pixels="tiny", **options)
            parts, weld = bp.bodies[0].childs, options.get("doglitchweld", True)
            spots = {(g.pos.x, g.pos.y, g.pos.z) for g in screen.logic}
            check(len(spots) == (1 if weld else len(screen.logic)), f"{label}: logic in {len(spots)} spots")
            # The signs share blocks between them, inside the left end of the bezel and with a block of it in front, and so
            # does the glitch-welded logic
            [tags] = [p for p in screen.module if isinstance(p, SmallDigitalSign)]
            signs = [tags, *screen.signs.flat, *(screen.cursor_signs.flat if screen.cursor else [])]
            blocks = [p for p in [screen.backdrop, *screen.module] if isinstance(p, PlasticBlock)]
            bezel = set().union(*(cells_of(p) for p in blocks if p.bounds.y == 2))
            check(all({(x, y + side, z) for x, y, z in cells_of(p) for side in (-1, 0)} <= bezel for p in signs + (screen.logic if weld else [])),
                  f"{label}: signs or logic outside the bezel")
            piled = {id(p) for p in signs + (screen.logic if weld else [])}
            filled = Counter(cell for p in parts if id(p) not in piled for cell in cells_of(p))
            check(max(filled.values()) == 1, f"{label}: parts overlap")
            check_inputs(screen, filled, piled, label, options.get("cursor", True), options.get("switches", True))
            # Nothing covers the text for who looks from below or from a side: what sticks out is far enough from the window
            window = screen.backdrop
            for x, y, z in filled:
                out = window.pos.y - y  # blocks
                beside = max(window.pos.x - x - 1, x - window.pos.x - window.bounds.x)
                over = max(window.pos.z - z - 1, z - window.pos.z - window.bounds.z)
                check(out <= 0 or beside >= out or over >= 3 * out, f"{label}: the block at {(x, y, z)} covers the window")
            # Nor do the signs show: they have something on every side, or other signs
            hidden = set().union(*(cells_of(p) for p in signs))
            bare = [cell for cell in hidden for axis in range(3) for side in (-1, 1)
                    if tuple(c + side * (k == axis) for k, c in enumerate(cell)) not in hidden | filled.keys()]
            check(not bare, f"{label}: the signs show at {bare[:3]}")
            [board] = [p for p in blocks if p.pos.y == 5]
            behind = {(x, z) for x, _, z in cells_of(board)}
            over = [p for p in parts if not {(x, z) for x, _, z in cells_of(p)} <= behind]
            check(not over, f"{label}: {len(over)} parts stick out from the board")
            if (ncols, nrows) == (16, 2):
                check((board.bounds.x, board.bounds.z) == (17, 9), f"{label}: a board of {board.bounds}")
            code, index = ([o.pos.x for _, o in gates[::-1]] for gates in (screen.char_input, screen.index_input))
            order = code + [screen.write.pos.x] + ([screen.cursor.pos.x] if screen.cursor else []) + index
            check(order == list(range(order[0], order[0] + len(order))), f"{label}: the pins side by side, high bits on the left")
            check(not loose(parts), f"{label}: {len(loose(parts))} parts fall off without the lift")
            # Each label over its pin, with a block between it and the bezel, which sticks out
            check(min(z for _, _, z in bezel) == screen.char_input[0, 0].pos.z + 3, f"{label}: the bezel hides the labels")
            px, (*empty, names) = PX_BLOCKS["small"], tags.text.split("\n")
            pins = {f"D{b}": o.pos.x for b, (_, o) in enumerate(screen.char_input)} | {"E": screen.write.pos.x} \
                | {f"A{b}": o.pos.x for b, (_, o) in enumerate(screen.index_input)} | ({"CUR": screen.cursor.pos.x} if screen.cursor else {})
            at, found = tags.pos.x + 1.5 - width_px("".join(names.split())) / 2 * px, {}
            for word in re.findall(r"\s+|\S+", names):
                if not word.isspace():
                    found[word] = at + width_px(word) / 2 * px
                at += width_px(word) * px
            check(set(found) == set(pins) and max(abs(found[pin] - x - 0.5) for pin, x in pins.items()) < 0.02, f"{label}: labels {found}")
            z = tags.pos.z + 1.1 - len(empty) / 2 * LINE_BLOCKS["small"] - screen.char_input[0, 0].pos.z - 1  # capitals are a bit high
            check(0.35 < z < 0.65, f"{label}: labels {z:.2f} blocks over the pins")


def test_colors():
    red, green, blue = "FF0000", "00FF00", "0000FF"
    for module, want in (("blue", "FFFFFF"), ("green", "000000"), (None, "DF7F01")):
        check({s.color for s in build(3, 2, module=module)[1].signs.flat} == {want}, f"{module}: letters {want}")
    for color, want in ((red, [[red] * 3] * 2), ((255, 0, 0), [[red] * 3] * 2), ([red, green], [[red] * 3, [green] * 3]),
                        ([(0, 255, 0), [red, blue, (0, 255, 0)]], [[green] * 3, [red, blue, green]])):
        bp, screen, *_ = build(3, 2, color=color)
        got = [[{s.color for s in [*screen.signs[r, c], *screen.cursor_signs[r, c]]} for c in range(3)] for r in range(2)]
        check(got == [[{c} for c in row] for row in want], f"color={color}: {got}")
        check(len(bp.bodies[0].childs) == len(build(3, 2)[0].bodies[0].childs), "colors take no extra parts")
    for wrong in ([red], [red, green, blue], [[red] * 2] * 2, [[red] * 3]):
        try:
            build(3, 2, color=wrong)
            check(False, f"color={wrong} was accepted")
        except ValueError:
            pass


def test_start():
    """The lift places a screen with every gate off, and the first time the game loads it, each one starts to work at some
    moment, in any order: it is blank all the while, and then it can be written. A world loads with the gates as they were."""
    for options in ({}, {"pixels": "tiny", "charset": "0123456789"}):
        bp, screen, chars, index, write, _ = build(4, 2, **options)
        signs, watched = [*screen.signs.flat, *screen.cursor_signs.flat], [*screen.cells.flat, *screen.cursor_gates.flat]
        check(not any(sign.controller.active for sign in signs), f"{options}: a sign saved on")
        for load_ticks, seed in [(0, 0)] + [(ticks, seed) for ticks in (3, 40) for seed in range(6)]:
            label, sim = f"{options}, gates that start in {load_ticks} ticks, order {seed}", LogicSimulator(bp, placed=True, load_ticks=load_ticks, seed=seed)
            history = sim.run(until=load_ticks + 20, watch=watched)
            check(not any(history.values()), f"{label}: something shows")
            set_value(sim, chars, ord("7"), load_ticks + 21)
            set_value(sim, index, 6, load_ticks + 21)
            sim.press(write, load_ticks + 21, 3)
            sim.run(until=load_ticks + 60)
            check(wrong_pixels(sim, screen, ["    ", "  7 "]) == 0, f"{label}: a write once all of them work")
        show(screen, ["1234", " 56 "])
        sim = LogicSimulator(bp)
        history = sim.run(until=40, watch=watched)
        check(not any(history.values()) and wrong_pixels(sim, screen, ["1234", " 56 "]) == 0, f"{options}: what a world was saved with")


def test_writes():
    for charset in (None, "".join(map(chr, range(33, 127))), "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", "0123456789"):
        random_writes(charset)
        random_writes(charset, switches=False)
        random_writes(charset, period=6, late=1)  # as fast as it goes: code and index change 1 tick after write
    random_writes("0123456789", module=None, doglitchweld=False)
    random_writes(None, pixels="tiny")
    random_writes("0123456789", pixels="tiny", doglitchweld=False)
    random_writes("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", switches=False, code_bits=7)  # nothing wired to D7


def random_writes(charset, period=7, late=0, **options):
    """Writes a character every `period` ticks, code and index set `late` ticks after write, with the cursor on."""
    rng = random.Random(7)
    bp, screen, chars, index, write, cursor = build(4, 2, charset, **options)
    shown = [list("    "), list("    ")]
    sim = LogicSimulator(bp, placed=True)
    sim.set_input(cursor, True, 0)
    t = 5
    codes = (sorted(LCD_GLYPHS) if charset is None else list(map(ord, charset))) + [32, 0]
    for _ in range(40):
        position, code = rng.randrange(8), rng.choice(codes)
        set_value(sim, chars, code, t + late)
        set_value(sim, index, position, t + late)
        sim.set_input(write, True, t)
        sim.set_input(write, False, t + 1)
        shown[position // 4][position % 4] = chr(code)
        t += period
    sim.run(until=t + 20)
    check(wrong_pixels(sim, screen, shown) == 0, f"{charset} {options}: 40 random writes, one every {period} ticks")
    check(cursor_at(sim, screen) == {divmod(position, 4)}, f"{charset} {options}: the cursor under the last one written")


def test_timing():
    for switches in (True, False):
        one_write(switches)


def one_write(switches):
    """The index is read on ticks 1 to 6 after write turns on, and the code on 4 and 5: at other times they are others."""
    bp, screen, chars, index, write, _ = build(2, 1, switches=switches)
    show(screen, ["8b"])
    sim = LogicSimulator(bp)
    sim.set_input(write, True, 10)  # and it stays on
    set_value(sim, index, 1, 11)
    set_value(sim, index, 0, 17)
    set_value(sim, chars, ord("B"), 5)
    set_value(sim, chars, ord("A"), 14)
    set_value(sim, chars, ord("B"), 16)
    history = sim.run(until=80, watch=list(screen.cells.flat))
    check(wrong_pixels(sim, screen, ["8A"]) == 0, "one write per rising edge, inputs right only when they are read")
    check(not any(history[c.controller.id] for c in screen.cells[0, 0]), "the other position never changes")
    ticks = {t for c in screen.cells[0, 1] for t, _ in history[c.controller.id]}
    check(max(ticks) == 20, f"the character is there 10 ticks after write: {sorted(ticks)}")


def test_cursor():
    """It shows at the position on index_input while its input is on, and the characters don't change."""
    for ncols, nrows, options in ((16, 2, {}), (5, 1, {"switches": False}), (3, 2, {"module": None, "doglitchweld": False}),
                                  (2, 2, {"dot": "#"}), (1, 1, {}), (4, 2, {"pixels": "tiny"})):
        label = f"{ncols}x{nrows} {options}"
        bp, screen, _, index, _, cursor = build(ncols, nrows, "0123456789", **options)
        show(screen, ["8" * ncols])
        sim, count = LogicSimulator(bp), ncols * nrows
        gates, cells = list(screen.cursor_gates.flat), [c.controller.id for c in screen.cells.flat]
        sim.run(until=9)
        check(not cursor_at(sim, screen), f"{label}: no cursor until its input is on")
        sim.set_input(cursor, True, 10)
        t, late = 20, 0
        changes = sim.run(until=t, watch=cells)
        check(cursor_at(sim, screen) == {(0, 0)}, f"{label}: the cursor at the position on the input, 0 at rest")
        for position in [*range(count), count // 2, *range(count, 2 ** len(index))]:  # and the ones the screen doesn't have
            set_value(sim, index, position, t)
            moves = sim.run(until=t + 9, watch=gates + cells)
            changes = {id_: changes[id_] + moves[id_] for id_ in cells}
            late = max([late] + [tick - t for gate in gates for tick, _ in moves[gate.controller.id]])
            check(cursor_at(sim, screen) == ({divmod(position, ncols)} if position < count else set()), f"{label}: the cursor at {position}")
            t += 10
        check(late <= 4, f"{label}: it takes {late} ticks to move")
        set_value(sim, index, 0, t)
        sim.set_input(cursor, False, t + 10)
        last = sim.run(until=t + 13, watch=cells)
        check(not cursor_at(sim, screen), f"{label}: no cursor once its input is off")
        check(not any(changes[id_] + last[id_] for id_ in cells), f"{label}: a character changed")
        check(wrong_pixels(sim, screen, ["8" * ncols] + [" " * ncols] * (nrows - 1)) == 0, f"{label}: the text stays")


def test_demo():
    """The blueprints of demo_sign_lcd.py pass its own checks, which are done before saving them."""
    real = demo_sign_lcd.save, sys.argv
    demo_sign_lcd.save = lambda name, bp: None
    try:
        for options in ("", "--module green --no-switches --no-cursor", "--spread --cols 5 --rows 1 --charset digits",
                        "--pixels large --charset digits", "--pixels large --module none --cols 5 --charset digits"):
            sys.argv = ["demo_sign_lcd.py", *options.split()]
            try:
                with redirect_stdout(StringIO()):
                    demo_sign_lcd.main()
            except AssertionError as error:
                check(False, f"demo_sign_lcd.py {options}: {error}")
    finally:
        demo_sign_lcd.save, sys.argv = real


if __name__ == "__main__":
    for test in (test_font, test_minimum, test_texts, test_parts, test_layout, test_module, test_tiny_pixels, test_tiny_module, test_colors, test_start, test_writes, test_timing, test_cursor, test_demo):
        before = len(FAILED)
        test()
        print(f"{test.__name__}: {'OK' if len(FAILED) == before else 'FAILED'}")
    print("ALL OK" if not FAILED else f"{len(FAILED)} FAILED")
