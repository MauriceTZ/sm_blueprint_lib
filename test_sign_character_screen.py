"""Checks sm.sign_character_screen and the LCD font without the game (python test_sign_character_screen.py)."""
import random
from collections import Counter

from numpy import ndenumerate

from src.sm_blueprint_lib import *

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


def build(ncols=4, nrows=2, text="", charset=None):
    """A screen with a Switch per input bit and a Switch as the write input."""
    bp = Blueprint()
    screen = sign_character_screen(bp, ncols, nrows, (0, 0, 10), text=text, charset=charset)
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
    # Strokes of several dots: with the game's centering rule, every dot must be at its pixel
    for charset in ("0123456789", "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"):
        bp, screen, *_ = build(3, 2, charset=charset)
        origins = set()
        for (r, c, n), s in ndenumerate(screen.signs):
            lines = s.text.split("\n")
            left = -max(sum(not ch.isspace() for ch in line) for line in lines) / 2  # in cells
            dots = []
            for row, line in enumerate(lines):
                x = left
                for ch in line:
                    if not ch.isspace():
                        dots.append((x, row))
                    x += 0.5 if ch == PUNCTUATION_SPACE else 1
            want = sorted((c * 6 + x, r * 9 + y) for x, y in screen.strokes[n])
            origins |= {(x - 2 * px, y - py) for (x, y), (px, py) in zip(sorted(dots), want)}
            check(len(dots) == len(want), "dots per sign")
        check(len(origins) == 1 and next(iter(origins))[1] == 0, f"dots line up: {origins}")
        check(len({(t.count("\n"), max(map(len, t.split("\n")))) for t in (s.text for s in screen.signs.flat)}) == 1,
              "same lines and width")
    bp, screen, *_ = build(3, 2)
    width, height = screen.size
    check((width, height) == (17, 17), f"size {screen.size}")
    spots = {(s.pos.x, s.pos.y, s.pos.z) for s in screen.signs.flat}
    check(len(spots) == 1, "all the signs in one spot")
    for r, c, n in [(0, 0, 0), (1, 2, 39), (0, 1, 17)]:
        lines = screen.signs[r, c, n].text.split("\n")
        row = next(i for i, line in enumerate(lines) if line.strip())
        column = len(lines[row]) - len(lines[row].lstrip())
        [(x, y)] = screen.strokes[n]
        check(len(lines) == height and row == r * 9 + y and column == 2 * (c * 6 + x),
              f"stroke {(r, c, n)} drawn at line {row}, after {column} blanks")
    check(len({max(map(len, s.text.split("\n"))) for s in screen.signs.flat}) == 1, "the same full width for all")
    check({sum(not ch.isspace() for ch in s.text) for s in screen.signs.flat} == {1}, "one glyph each")


def test_parts():
    bp, screen, *_ = build(4, 2)
    parts = bp.bodies[0].childs
    kinds = Counter(type(p).__name__ for p in parts)
    count, bits = 8, len(screen.index_input)
    shared = 16 + 2 * bits + 9 + 40 + len(LCD_GLYPHS)
    check(kinds["SmallDigitalSign"] == 40 * count and kinds["LogicGate"] == (2 * 40 + 2) * count + shared,
          f"parts: {dict(kinds)}")
    inputs = Counter(target.id for p in parts for target in getattr(getattr(p, "controller", None), "controllers", None) or [])
    check(all(inputs[s.controller.id] == 1 for s in screen.signs.flat), "one input per sign")
    check(all(inputs[s.controller.id] == 1 and s.controller.id in {t.id for t in c.controller.controllers}
              for s, c in zip(screen.signs.flat, screen.cells.flat)), "each sign driven by its cell")
    for charset in (None, "".join(map(chr, range(33, 127)))):  # even and odd number of strokes
        links = {(p.controller.id, t.id) for p in build(3, 2, charset=charset)[0].bodies[0].childs
                 if hasattr(p, "controller") for t in p.controller.controllers or []}
        check(not [1 for a, b in links if a != b and (b, a) in links],
              "no two parts connected both ways (the game removes those)")
    logic = Counter((p.pos.x, p.pos.y, p.pos.z) for p in parts if isinstance(p, (LogicGate, Switch)))
    check(max(logic.values()) == 1, "no two logic parts in one block")
    sign = screen.signs[0, 0, 0]
    outputs = max(len(p.controller.controllers or []) for p in parts if hasattr(p, "controller"))
    check(outputs <= 255 and max(inputs.values()) <= 255, "255 connections per gate")
    check(screen.backdrop.pos.y == sign.pos.y + 2, "the backdrop is behind the signs")
    LogicSimulator(bp)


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


def random_writes(charset):
    """Writes a character every 7 ticks, code and index set at the same tick as write."""
    rng = random.Random(7)
    bp, screen, chars, index, write = build(4, 2, ["12", "34"], charset)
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
    for test in (test_font, test_minimum, test_texts, test_parts, test_initial_text, test_writes, test_timing):
        before = len(FAILED)
        test()
        print(f"{test.__name__}: {'OK' if len(FAILED) == before else 'FAILED'}")
    print("ALL OK" if not FAILED else f"{len(FAILED)} FAILED")
