"""Checks sm.sign_character_screen and the LCD font without the game (python test_sign_character_screen.py)."""
import random
import re
from collections import Counter

from numpy import ndenumerate

from src.sm_blueprint_lib import *
from src.sm_blueprint_lib.prebuilds.screens.sign_character_screen import _BLANK_EM, _LETTER_EM
from builtins import id  # the library's * import hides it with a module

FAILED = []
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


def build(ncols=4, nrows=2, text="", charset=None, **options):
    """A screen and what writes on it: its own switches and button, or with switches=False, other
    parts wired to its input gates."""
    bp = Blueprint()
    screen = sign_character_screen(bp, ncols, nrows, (0, 0, 10), text=text, charset=charset, **options)
    chars, index, write = screen.char_switches, screen.index_switches, screen.write_button
    if not options.get("switches", True):
        chars = [Switch((-20 + b, -2, 0), "222222") for b in range(8)]
        index = [Switch((-30 + b, -2, 0), "222222") for b in range(len(screen.index_input))]
        write = Switch((-40, -2, 0), "222222")
        bp.add(chars, index, write)
        for b, switch in enumerate(chars):
            connect(switch, list(screen.char_input[b]))
        for b, switch in enumerate(index):
            connect(switch, list(screen.index_input[b]))
        connect(write, screen.write)
    return bp, screen, chars, index, write


def set_value(sim, switches, value, tick):
    for b, switch in enumerate(switches):
        sim.set_input(switch, bool(value >> b & 1), tick)


def lit_pixels(char):
    return {(x, y) for y, row in enumerate(lcd_glyph(char)) for x in range(5) if row >> (4 - x) & 1}


def cells_of(part):
    """The blocks a part fills: a part at y with its default rotation fills y - 1, a block y."""
    x, y, z = part.pos.x, part.pos.y, part.pos.z
    if hasattr(part, "bounds"):
        size = part.bounds
        return {(x + i, y + j, z + k) for i in range(size.x) for j in range(size.y) for k in range(size.z)}
    assert (part.xaxis, part.zaxis) == (1, -2), "only the default rotation"
    return {(x + i, y - 1, z + k) for i in range(int(part._box.x)) for k in range(int(part._box.y))}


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
    # Strokes of several dots, "88" each: with the game's centering rule, every character must be
    # at its place
    for charset in ("0123456789", "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"):
        for module in ("blue", None):
            bp, screen, *_ = build(3, 2, charset=charset, module=module)
            origins = set()
            for (r, c, n), s in ndenumerate(screen.signs):
                lines = s.text.split("\n")
                left = -max(sum(not ch.isspace() for ch in line) for line in lines) / 2  # in cells
                drawn = []
                for row, line in enumerate(lines):
                    x = left
                    for ch in line:
                        if not ch.isspace():
                            drawn.append((row, x))
                        x += 0.5 if ch == PUNCTUATION_SPACE else 1
                want = sorted((r * 9 + y, 2 * (c * 6 + x) + k) for x, y in screen.strokes[n] for k in range(2))
                check(len(drawn) == len(want), "two characters per pixel")
                origins |= {(x - want_x, row - want_row) for (row, x), (want_row, want_x) in zip(drawn, want)}
            check(len(origins) == 1 and next(iter(origins))[1] == 0, f"dots line up: {origins}")
            check(len({(t.count("\n"), max(map(len, t.split("\n")))) for t in (s.text for s in screen.signs.flat)}) == 1,
                  "same lines and width")
    bp, screen, *_ = build(3, 2)
    width, height = screen.size
    check((width, height) == (17, 17), f"size {screen.size}")
    spots = {(s.pos.x, s.pos.y, s.pos.z) for s in screen.signs.flat}
    check(len(spots) == 1, "all the signs in one spot")
    push = len(screen.signs[0, 0, 0].text.split("\n")[0]) - len(screen.signs[0, 0, 0].text.split("\n")[0].lstrip())
    for r, c, n in [(0, 0, 0), (1, 2, 39), (0, 1, 17)]:
        lines = screen.signs[r, c, n].text.split("\n")
        row = next(i for i, line in enumerate(lines) if line.strip())
        column = len(lines[row]) - len(lines[row].lstrip()) - push
        [(x, y)] = screen.strokes[n]
        check(len(lines) == height and row == r * 9 + y and column == 2 * (c * 6 + x),
              f"stroke {(r, c, n)} drawn at line {row}, after {column} blanks")
    check(len({max(map(len, s.text.split("\n"))) for s in screen.signs.flat}) == 1, "the same full width for all")
    check({"".join(s.text.split()) for s in screen.signs.flat} == {"\u00b6\u00b6"}, "one pixel each")


def test_parts():
    bp, screen, *_ = build(4, 2)
    parts = bp.bodies[0].childs
    kinds = Counter(type(p).__name__ for p in parts)
    count, bits = 8, len(screen.index_input)
    shared = 16 + 2 * bits + 9 + 40 + len(LCD_GLYPHS)
    check(kinds["SmallDigitalSign"] == 40 * count + 1 and kinds["LogicGate"] == (2 * 40 + 2) * count + shared,
          f"parts: {dict(kinds)}")
    inputs = Counter(target.id for p in parts for target in getattr(getattr(p, "controller", None), "controllers", None) or [])
    check(all(inputs[s.controller.id] == 1 for s in screen.signs.flat), "one input per sign")
    check(kinds["ConcreteBlock1"] == 17, "17 blocks and the labels' sign make the module")
    check(all(inputs[s.controller.id] == 1 and s.controller.id in {t.id for t in c.controller.controllers}
              for s, c in zip(screen.signs.flat, screen.cells.flat)), "each sign driven by its cell")
    check(kinds["Switch"] == 8 + bits and kinds["Button"] == 1, "a switch per bit and a button")
    outputs = max(len(p.controller.controllers or []) for p in parts if hasattr(p, "controller"))
    check(outputs <= 255 and max(inputs.values()) <= 255, "255 connections per gate")
    LogicSimulator(bp)  # refuses parts connected both ways, which the game would disconnect


def test_layout():
    for ncols, nrows, charset in ((16, 2, None), (1, 1, None), (2, 1, "0123456789"), (20, 4, "0123456789")):
        for options in ({}, {"module": "green", "switches": False}, {"doglitchweld": False}, {"module": None},
                        {"module": None, "doglitchweld": False}, {"module": None, "backdrop": None}):
            label = f"{ncols}x{nrows} {charset or 'all'} {options}"
            bp = Blueprint()
            screen = sign_character_screen(bp, ncols, nrows, (3, 5, 20), charset=charset, **options)
            parts, module = bp.bodies[0].childs, options.get("module", "blue")
            weld = options.get("doglitchweld", True)
            spots = {(g.pos.x, g.pos.y, g.pos.z) for g in screen.logic}
            check(len(spots) == (1 if weld else len(screen.logic)), f"{label}: logic in {len(spots)} spots")
            # Only the signs share blocks between them, and the glitch-welded logic; with a module
            # they are inside the bezel
            piles = [list(screen.signs.flat)] + ([screen.logic] if weld else [])
            hidden = []
            if module:
                bezel = set().union(*(cells_of(p) for p in screen.module if isinstance(p, ConcreteBlock1) and p.bounds.y == 3))
                piles.append([p for p in screen.module if isinstance(p, SmallDigitalSign)])
                hidden = [pile[0] for pile in piles]
                check(all(cells_of(p) | {(x, y - 1, z) for x, y, z in cells_of(p)} <= bezel for p in hidden),
                      f"{label}: signs or logic outside the bezel")
            piled = {id(p) for pile in piles for p in pile}
            groups = [pile[0] for pile in piles if not module] + [p for p in parts if id(p) not in piled]
            filled = Counter(cell for p in groups for cell in cells_of(p))
            check(max(filled.values()) == 1, f"{label}: parts overlap")
            # Every input gate, switch and button with nothing in front (towards -y), nor the text
            reach = [*screen.char_input.flat, *screen.index_input.flat, screen.write,
                     *screen.char_switches, *screen.index_switches] + [screen.write_button] * bool(screen.write_button)
            covered = [p for p in reach for x, y, z in cells_of(p) if any((x, j, z) in filled for j in range(y - 9, y))]
            check(not covered and not {id(p) for p in reach} & piled, f"{label}: {len(covered)} inputs out of reach")
            if module:
                check(not [cell for cell in cells_of(screen.backdrop) if any((cell[0], j, cell[2]) in filled for j in range(cell[1] - 9, cell[1]))],
                      f"{label}: something in front of the window")
                board = set().union(*(cells_of(p) for p in screen.module if isinstance(p, ConcreteBlock1) and p.pos.y == 6))
                (x0, x1), (z0, z1) = ((min(c[i] for c in board), max(c[i] for c in board)) for i in (0, 2))
                holes = {(x, z) for x in (x0 + 1, x0 + 2, x1 - 2, x1 - 1) for z in (z0 + 1, z0 + 2, z1 - 2, z1 - 1)}
                check(len(board) == (x1 - x0 + 1) * (z1 - z0 + 1) - 16, f"{label}: the board has {len(board)} blocks")
                check(not weld or not {(x, z) for x, y, z in filled} & holes, f"{label}: a mounting hole is blocked")
            bits = [*zip(screen.char_input, screen.char_switches), *zip(screen.index_input, screen.index_switches)]
            check(all((n.pos.x, n.pos.z - 1) == (o.pos.x, o.pos.z) == (s.pos.x, s.pos.z + 1) for (n, o), s in bits),
                  f"{label}: each switch under its gates")
            check(len(bits) == (0 if options.get("switches") is False else 8 + len(screen.index_input)), f"{label}: switches")
            code, index = ([o.pos.x for _, o in gates[::-1]] for gates in (screen.char_input, screen.index_input))
            order = code + [screen.write.pos.x] + index if module else code + index + [screen.write.pos.x]
            check(order == sorted(set(order)), f"{label}: high bits on the left, in groups")
            if screen.backdrop:
                check(screen.backdrop.pos.y == screen.signs[0, 0, 0].pos.y, f"{label}: the backdrop touches the signs' back")
            if screen.backdrop and weld:  # all in one piece
                seen, todo = set(), [next(iter(filled))]
                while todo:
                    x, y, z = cell = todo.pop()
                    if cell in filled and cell not in seen:
                        seen.add(cell)
                        todo += [(x + 1, y, z), (x - 1, y, z), (x, y + 1, z), (x, y - 1, z), (x, y, z + 1), (x, y, z - 1)]
                check(len(seen) == len(filled), f"{label}: {len(filled) - len(seen)} blocks not attached to the rest")
    bp = Blueprint()
    screen = sign_character_screen(bp, 2, 1, module=None, logic_pos=(40, 3, 2), panel_pos=(50, 1, 7))
    check(screen.logic[0].pos == Pos(40, 3, 2) and screen.char_switches[7].pos == Pos(50, 1, 7), "logic_pos and panel_pos")
    for wrong in ({"module": "red"}, {"panel_pos": (0, 0, 0)}):
        try:
            sign_character_screen(Blueprint(), 2, 1, **wrong)
            check(False, f"{wrong} was accepted")
        except ValueError:
            pass


def test_module():
    """Where the game puts the letters and the pin labels, in blocks, from the centering rule: a text
    is centered on its sign without counting blanks, and its lines start there."""
    em, line = CELL_BLOCKS["small"] / CELL_EM, LINE_BLOCKS["small"]
    def blank(text):
        return sum(_BLANK_EM[ch] for ch in text if ch.isspace()) * em
    for ncols, nrows, charset in ((16, 2, None), (1, 1, None), (5, 1, "0123456789"), (20, 4, None)):
        label = f"{ncols}x{nrows} {charset or 'all'}"
        bp = Blueprint()
        screen = sign_character_screen(bp, ncols, nrows, (3, 5, 20), charset=charset)
        window, sign = screen.backdrop, screen.signs[0, 0, 0]
        # The first column's middle: for one pixel per sign, the sign's center plus the blanks before
        if charset is None:
            (x, y), text = screen.strokes[0][0], sign.text.split("\n")
            first = sign.pos.x + 1.5 + blank(text[y].split("\u00b6")[0]) - x * screen.pixel_blocks[0]
        else:
            narrow = min(screen.signs.flat, key=lambda s: measured_cells(s.text))
            pushed = min(len(line) - len(line.lstrip(FIGURE_SPACE)) for s in screen.signs[:, 0].flat for line in s.text.split("\n") if line)
            first = sign.pos.x + 1.5 + (pushed + 1 - measured_cells(narrow.text) / 2) * CELL_BLOCKS["small"]
        left = first - window.pos.x
        right = window.pos.x + window.bounds.x - (first + (screen.size[0] - 1) * screen.pixel_blocks[0])
        check(abs(left - right) < 0.6 and left > 2, f"{label}: {left:.2f} blocks left of the text, {right:.2f} right")
        up = window.pos.z + window.bounds.z - (sign.pos.z + 1) - screen.size[1] * line / 2
        down = sign.pos.z + 1 - window.pos.z - screen.size[1] * line / 2
        check(abs(up - down) < 0.01 and up > 1, f"{label}: {up:.2f} blocks above the text, {down:.2f} below")
        # Each label over its pin, between the pin and the bezel
        [tags] = [p for p in screen.module if isinstance(p, SmallDigitalSign)]
        *empty, names = tags.text.split("\n")
        size = lambda t: sum(_LETTER_EM.get(ch, CELL_EM) for ch in t if not ch.isspace()) * em
        pins = {f"D{b}": o.pos.x for b, (_, o) in enumerate(screen.char_input)} | {"E": screen.write.pos.x} \
            | {f"A{b}": o.pos.x for b, (_, o) in enumerate(screen.index_input)}
        at, found = tags.pos.x + 1.5 - size(names) / 2, {}
        for word in re.findall(r"\s+|\S+", names):
            if not word.isspace():
                found[word] = at + size(word) / 2
            at += blank(word) + size(word)
        check(set(found) == set(pins) | {"BLK", "BLA"}, f"{label}: labels {list(found)}")
        off = max(abs(found[pin] - x - 0.5) for pin, x in pins.items())
        check(off < 0.1, f"{label}: a label {off:.2f} blocks off its pin")
        z = tags.pos.z + 1 - len(empty) / 2 * line
        top = screen.char_input[0][0].pos.z + 1  # of the pins
        check(top + 0.2 < z < top + 2, f"{label}: labels {z - top:.2f} blocks over the pins")


def test_colors():
    red, green, blue = "FF0000", "00FF00", "0000FF"
    for module, want in (("blue", "FFFFFF"), ("green", "000000"), (None, "DF7F01")):
        check({s.color for s in build(3, 2, module=module)[1].signs.flat} == {want}, f"{module}: letters {want}")
    for color, want in ((red, [[red] * 3] * 2), ((255, 0, 0), [[red] * 3] * 2), ([red, green], [[red] * 3, [green] * 3]),
                        ([(0, 255, 0), [red, blue, (0, 255, 0)]], [[green] * 3, [red, blue, green]])):
        bp, screen, *_ = build(3, 2, color=color)
        got = [[{s.color for s in screen.signs[r, c]} for c in range(3)] for r in range(2)]
        check(got == [[{c} for c in row] for row in want], f"color={color}: {got}")
        check(len(bp.bodies[0].childs) == len(build(3, 2)[0].bodies[0].childs), "colors take no extra parts")
    for wrong in ([red], [red, green, blue], [[red] * 2] * 2, [[red] * 3]):
        try:
            build(3, 2, color=wrong)
            check(False, f"color={wrong} was accepted")
        except ValueError:
            pass


def test_initial_text():
    text = ["Hi!", "\u00e9\u00b0"]
    bp, screen, *_ = build(4, 2, text)
    shown = [line.ljust(4) for line in text]
    sim = LogicSimulator(bp)
    sim.run(until=20)
    check(wrong_pixels(sim, screen, shown) == 0, "the text it starts with")
    check(all(s.controller.active == c.controller.active for s, c in zip(screen.signs.flat, screen.cells.flat)),
          "each sign starts as its cell")


def test_writes():
    for charset in (None, "".join(map(chr, range(33, 127))), "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", "0123456789"):
        random_writes(charset)
    random_writes("0123456789", doglitchweld=False, switches=False)
    random_writes("0123456789", module=None)


def random_writes(charset, **options):
    """Writes a character every 7 ticks, code and index set at the same tick as write."""
    rng = random.Random(7)
    bp, screen, chars, index, write = build(4, 2, ["12", "34"], charset, **options)
    shown = [list("12  "), list("34  ")]
    sim = LogicSimulator(bp)
    t = 5
    codes = (sorted(LCD_GLYPHS) if charset is None else list(map(ord, charset))) + [32, 0]
    for _ in range(40):
        position, code = rng.randrange(8), rng.choice(codes)
        set_value(sim, chars, code, t)
        set_value(sim, index, position, t)
        sim.set_input(write, True, t)
        sim.set_input(write, False, t + 1)
        shown[position // 4][position % 4] = chr(code)
        t += 7
    sim.run(until=t + 20)
    check(wrong_pixels(sim, screen, shown) == 0, f"{charset}: 40 random writes, one every 7 ticks")


def test_timing():
    bp, screen, chars, index, write = build(2, 1, "8b")
    sim = LogicSimulator(bp)
    set_value(sim, chars, ord("A"), 10)
    set_value(sim, index, 1, 10)
    sim.set_input(write, True, 10)  # and it stays on
    set_value(sim, chars, ord("B"), 17)  # too late to matter
    set_value(sim, index, 0, 17)
    history = sim.run(until=80, watch=list(screen.cells.flat))
    check(wrong_pixels(sim, screen, ["8A"]) == 0, "one write per rising edge, inputs kept 7 ticks")
    check(not any(history[c.controller.id] for c in screen.cells[0, 0]), "the other position never changes")
    ticks = {t for c in screen.cells[0, 1] for t, _ in history[c.controller.id]}
    check(max(ticks) == 20, f"the character is there 10 ticks after write: {sorted(ticks)}")


if __name__ == "__main__":
    for test in (test_font, test_minimum, test_texts, test_parts, test_layout, test_module, test_colors, test_initial_text, test_writes, test_timing):
        before = len(FAILED)
        test()
        print(f"{test.__name__}: {'OK' if len(FAILED) == before else 'FAILED'}")
    print("ALL OK" if not FAILED else f"{len(FAILED)} FAILED")
