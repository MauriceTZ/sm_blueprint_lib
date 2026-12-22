"""Checks sm.sign_character_screen and the LCD font without the game (python test_sign_character_screen.py)."""
import random
from collections import Counter

from src.sm_blueprint_lib import *

FAILED = []


def check(ok, what):
    if not ok:
        FAILED.append(what)
        print("  FAILED:", what)


def build(ncols=4, nrows=2, text=""):
    """A screen with a Switch per input bit and a Switch as the write input."""
    bp = Blueprint()
    screen = sign_character_screen(bp, ncols, nrows, (0, 0, 10), text=text)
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


def wrong_pixels(sim, screen, shown):
    """How many cells differ from the characters in `shown` (rows of characters)."""
    nrows, ncols = screen.cells.shape[:2]
    wrong = 0
    for r in range(nrows):
        for c in range(ncols):
            rows = lcd_glyph(shown[r][c])
            for y in range(8):
                for x in range(5):
                    wrong += sim.out[screen.cells[r, c, y, x].controller.id] != bool(rows[y] >> (4 - x) & 1)
    return wrong


def test_font():
    check(len(LCD_GLYPHS) == 189, f"{len(LCD_GLYPHS)} glyphs")
    check(lcd_glyph("A") == (0, 14, 17, 17, 17, 31, 17, 17), "the A")
    check(lcd_glyph(1) == (0,) * 8 and lcd_glyph(" ") == (0,) * 8, "no glyph is blank")
    try:
        check(read_lcd_font() == LCD_GLYPHS, "the table is what the font has")
    except ImportError:
        print("  (fontTools not installed: the table wasn't compared with the font)")
    # Why one sign per pixel: every pixel is used, and no two are lit by the same characters
    lit_by = [frozenset(c for c, rows in LCD_GLYPHS.items() if rows[y] >> (4 - x) & 1)
              for y in range(8) for x in range(5)]
    check(all(lit_by) and len(set(lit_by)) == 40, "every pixel needs a sign of its own")


def test_texts():
    text = dot_matrix_text(2, 1, 5, 3, "#", FIGURE_SPACE * 2)
    check(text == "\n" + FIGURE_SPACE * 4 + "#" + FIGURE_SPACE * 4 + "\n", f"one dot: {text!r}")
    bp, screen, *_ = build(3, 2)
    width, height = screen.size
    check((width, height) == (17, 17), f"size {screen.size}")
    spots = {(s.pos.x, s.pos.y, s.pos.z) for s in screen.signs.flat}
    check(len(spots) == 1, "all the signs in one spot")
    for r, c, y, x in [(0, 0, 0, 0), (1, 2, 7, 4), (0, 1, 3, 2)]:
        lines = screen.signs[r, c, y, x].text.split("\n")
        row = next(i for i, line in enumerate(lines) if line.strip())
        column = len(lines[row]) - len(lines[row].lstrip())
        check(len(lines) == height and row == r * 9 + y and column == 2 * (c * 6 + x),
              f"pixel {(r, c, y, x)} drawn at line {row}, after {column} blanks")
    check(len({len(s.text) for s in screen.signs.flat}) == 1, "the same full width for all")
    check({sum(not ch.isspace() for ch in s.text) for s in screen.signs.flat} == {1}, "one glyph each")


def test_parts():
    bp, screen, *_ = build(4, 2)
    parts = bp.bodies[0].childs
    kinds = Counter(type(p).__name__ for p in parts)
    count, bits = 8, len(screen.index_input)
    shared = 16 + 2 * bits + 3 + 40 + len(LCD_GLYPHS) + count
    check(kinds["SmallDigitalSign"] == 40 * count and kinds["LogicGate"] == 3 * 40 * count + shared,
          f"parts: {dict(kinds)}")
    inputs = Counter(target.id for p in parts for target in getattr(getattr(p, "controller", None), "controllers", None) or [])
    check(all(inputs[s.controller.id] == 1 for s in screen.signs.flat), "one input per sign")
    check(all(inputs[s.controller.id] == 1 and s.controller.id in {t.id for t in c.controller.controllers}
              for s, c in zip(screen.signs.flat, screen.cells.flat)), "each sign driven by its cell")
    logic = Counter((p.pos.x, p.pos.y, p.pos.z) for p in parts if isinstance(p, (LogicGate, Switch)))
    check(max(logic.values()) == 1, "no two logic parts in one block")
    sign = screen.signs[0, 0, 0, 0]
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
    rng = random.Random(7)
    bp, screen, chars, index, write = build(4, 2, ["ab", "cd"])
    shown = [list("ab  "), list("cd  ")]
    sim = LogicSimulator(bp)
    t = 5
    codes = sorted(LCD_GLYPHS) + [32, 0]
    for _ in range(40):
        position, code = rng.randrange(8), rng.choice(codes)
        set_value(sim, chars, code, t - 1)
        set_value(sim, index, position, t - 1)
        sim.set_input(write, True, t)
        sim.set_input(write, False, t + 1)
        shown[position // 4][position % 4] = chr(code)
        t += 3
    sim.run(until=t + 20)
    check(wrong_pixels(sim, screen, shown) == 0, "40 random writes, one every 3 ticks")


def test_timing():
    def run(steps, end=60):
        """steps: (tick, what, value) with what in "char", "index", "write"."""
        bp, screen, chars, index, write = build(2, 1)
        sim = LogicSimulator(bp)
        for tick, what, value in steps:
            if what == "write":
                sim.set_input(write, value, tick)
            else:
                set_value(sim, chars if what == "char" else index, value, tick)
        cell = screen.cells[0, 1, 5, 2]  # middle of the bar of the "A" at position 1
        history = sim.run(until=end, watch=[cell])
        return sim, screen, history[cell.controller.id]

    # The pixels change 5 ticks after write turns on
    sim, screen, changes = run([(9, "char", ord("A")), (9, "index", 1), (10, "write", True)])
    check(changes[:1] == [(15, True)], f"pixel change at {changes[:1]}, expected 15")
    check(wrong_pixels(sim, screen, [" A"]) == 0, "A written at 1")
    # The code 1 tick before, the index up to 1 tick after
    sim, screen, _ = run([(9, "char", ord("A")), (11, "index", 1), (10, "write", True)])
    check(wrong_pixels(sim, screen, [" A"]) == 0, "index set 1 tick after write")
    sim, screen, _ = run([(10, "char", ord("A")), (10, "index", 1), (10, "write", True)])
    check(wrong_pixels(sim, screen, [" A"]) > 0, "code set with write is too late (as documented)")
    # Holding write on writes once: a later code isn't written
    sim, screen, _ = run([(9, "char", ord("A")), (9, "index", 1), (10, "write", True), (20, "char", ord("B"))])
    check(wrong_pixels(sim, screen, [" A"]) == 0, "one write per rising edge")
    # Two writes to the same position, 3 ticks apart
    sim, screen, _ = run([(9, "char", ord("A")), (9, "index", 1), (10, "write", True), (11, "write", False),
                          (12, "char", ord("B")), (13, "write", True)])
    check(wrong_pixels(sim, screen, [" B"]) == 0, "same position, 3 ticks apart")
    # Two writes 2 ticks apart to different positions: each code 1 tick before its write, the
    # index of the first kept until 1 tick after it
    sim, screen, _ = run([(9, "char", ord("A")), (9, "index", 0), (10, "write", True), (11, "write", False),
                          (11, "char", ord("B")), (12, "index", 1), (12, "write", True)])
    check(wrong_pixels(sim, screen, ["AB"]) == 0, "different positions, 2 ticks apart")
    # The simple rule (in place 1 tick before write, kept 2 ticks after): a write every 4 ticks
    rng = random.Random(3)
    steps, shown, t = [], [list("  ")], 10
    for _ in range(12):
        position, code = rng.randrange(2), rng.choice(sorted(LCD_GLYPHS))
        steps += [(t - 1, "char", code), (t - 1, "index", position), (t, "write", True), (t + 1, "write", False)]
        shown[0][position] = chr(code)
        t += 4
    sim, screen, _ = run(steps, end=t + 20)
    check(wrong_pixels(sim, screen, shown) == 0, "12 writes, one every 4 ticks")


if __name__ == "__main__":
    for test in (test_font, test_texts, test_parts, test_initial_text, test_writes, test_timing):
        before = len(FAILED)
        test()
        print(f"{test.__name__}: {'OK' if len(FAILED) == before else 'FAILED'}")
    print("ALL OK" if not FAILED else f"{len(FAILED)} FAILED")
