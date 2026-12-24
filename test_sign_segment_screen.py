"""Checks sm.sign_segment_screen without the game (python test_sign_segment_screen.py)."""
import random
import re
from collections import Counter

from numpy import ndenumerate

from src.sm_blueprint_lib import *
from src.sm_blueprint_lib.prebuilds.screens.sign_segment_screen import _GLYPHS, _STROKES
from builtins import id  # the library's * import hides it with a module
from test_sign_character_screen import GAME_PX, cells_of, set_value

FAILED = []
ALNUM, DIGITS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", "0123456789"
ASCII = "".join(map(chr, range(33, 127)))
# Widths in px of the characters that draw the strokes: seen in game, or from the font
WIDTH_PX = {**GAME_PX, "\u00af": 24, "_": 21, "\u2013": 24, "/": 18, "\\": 18, "\u00d7": 27, ".": 13, "\u00b7": 13, "<": 27,
            ">": 27, "!": 13, "\u2017": 20, "\u02e1": 9, "\u2097": 9, "\u2e1c": 24, "X": 28, "W": 45, "@": 44}


def check(ok, what):
    if not ok:
        FAILED.append(what)
        print("  FAILED:", what)


def build(ncols=4, nrows=2, code_bits=7, **options):
    """A screen and what drives its inputs (code, position, write, cursor): its own switches and button,
    or with switches=False, other parts wired to the lower gates of its pins, but the ones of the code from
    code_bits on."""
    bp = Blueprint()
    screen = sign_segment_screen(bp, ncols, nrows, (0, 0, 10), **options)
    chars, index, write, cursor = screen.char_switches, screen.index_switches, screen.write_button, screen.cursor_switch
    if not options.get("switches", True):
        chars, index = ([Switch((-90 + b, y, 0), "222222") for b in range(bits)]
                        for y, bits in ((0, code_bits), (2, len(screen.index_input))))
        write, cursor = Switch((-90, 4, 0), "222222"), Switch((-90, 6, 0), "222222")
        bp.add(chars, index, write, cursor)
        for b, switch in enumerate(chars):
            connect(switch, screen.char_input[b, 1])
        for b, switch in enumerate(index):
            connect(switch, screen.index_input[b, 1])
        connect(write, screen.write)
        if screen.cursor:
            connect(cursor, screen.cursor)
    return bp, screen, chars, index, write, cursor


def strokes_on(sim, screen, r, c):
    return {stroke for cell, stroke in zip(screen.cells[r, c], screen.strokes) if sim.out[cell.controller.id]}


def wrong_strokes(sim, screen, shown):
    """How many strokes differ from the characters in `shown` (rows of characters)."""
    return sum(len(strokes_on(sim, screen, r, c) ^ screen.shapes.get(ord(shown[r][c]), set()))
               for r in range(screen.cells.shape[0]) for c in range(screen.cells.shape[1]))


def cursor_at(sim, screen):
    return {at for at, gate in ndenumerate(screen.cursor_gates) if sim.out[gate.controller.id]}


def test_shapes():
    """Every character has a drawing, with as many strokes as the docs say, and letters and digits their own one."""
    check(set(SEGMENT_SHAPES) == set(ASCII.upper()), "a shape for every printable ASCII character")
    check(set("".join(SEGMENT_SHAPES.values())) - {" "} == set(_GLYPHS), "strokes nobody uses, or that aren't drawn")
    for strokes, alike in ((8, {"5S", "2Z", "0O"}), (9, {"5S"}), (10, {"5S"}), (11, {"5S"}), (12, {"5S"})):
        glyphs, shapes = segment_strokes(None, strokes)
        check(list(glyphs) == list(_STROKES[:strokes]) or set(glyphs) == set(_STROKES[:strokes]), f"{strokes}: {list(glyphs)}")
        same = {}
        for char in ALNUM:
            same.setdefault(frozenset(shapes[ord(char)]), []).append(char)
            check(shapes[ord(char)] == shapes[ord(char.lower())], f"{strokes}: {char} and its lowercase letter")
        found = {"".join(sorted(chars)) for chars in same.values() if len(chars) > 1}
        check(found == alike, f"{strokes} strokes: drawn alike {found}")
    for charset, strokes, count in ((DIGITS, 10, 7), (DIGITS + "-", 10, 7), (DIGITS + ":.", 10, 9), (ALNUM + "-+*/=()?$%'\"", 10, 10),
                                    (ALNUM + "-*=()?$%'\"", 8, 8), (ASCII, 10, 16), ("01", 10, 2), ("abcdefg", 10, 7), ("SOKsok", 10, 6)):
        glyphs, shapes = segment_strokes(charset, strokes)
        check(len(glyphs) == count, f"{charset}: {len(glyphs)} strokes")
        check(all(shapes[ord(c)] and shapes[ord(c)] <= set(glyphs) for c in charset), f"{charset}: strokes of each character")
    check(segment_strokes("0123")[1][ord("0")] == {"0"} and segment_strokes(DIGITS)[1][ord("0")] == set("abcdef"),
          "a 0 has no diagonal unless there is an O")
    for wrong in ({"charset": "\u00f1"}, {"charset": " "}, {"strokes": 7}, {"strokes": 13}):
        try:
            segment_strokes(**wrong)
            check(False, f"{wrong} was accepted")
        except ValueError:
            pass


def test_texts():
    """With the game's centering rule, the character of every stroke must be at its place, in the small font."""
    for ncols, nrows, options in ((16, 2, {}), (3, 2, {"charset": ASCII}), (1, 1, {}), (20, 4, {"strokes": 9}), (6, 1, {"charset": "XW@"}),
                                  (16, 2, {"strokes": 12, "cursor": True}), (40, 2, {"charset": DIGITS})):
        _, screen, *_ = build(ncols, nrows, **options)
        pitch, middle, label = 48 if "XW" in options.get("charset", "") else 36, screen.backdrop, f"{ncols}x{nrows} {options}"
        px, spots = PX_BLOCKS["small"], set()
        signs = [(at, sign, screen.strokes[list(screen.strokes)[at[2]]]) for at, sign in ndenumerate(screen.signs)]
        if screen.cursor:
            signs += [((*at, None), sign, ("\u2017", 0)) for at, sign in ndenumerate(screen.cursor_signs)]
        for (r, c, _), sign, (char, dx) in signs:
            spots.add((sign.pos.x, sign.pos.y, sign.pos.z))
            rows = sign.text.split("\n")
            check(len(rows) == nrows and [bool(row.strip()) for row in rows] == [k == r for k in range(nrows)],
                  f"{label}: a line per row, and the character on its own")
            blanks = sum(WIDTH_PX[b] for b in rows[r][:-1])
            check(rows[r][-1] == char and not rows[r][:-1].strip() and blanks + WIDTH_PX[char] > 186, f"{label}: {rows[r]!r}")
            # It is centered on that character alone: its middle lands as far as the blanks before it say
            at = sign.pos.x + 1.5 + blanks * px
            want = middle.pos.x + middle.bounds.x / 2 + ((c - (ncols - 1) / 2) * pitch + dx) * px
            check(abs(at - want) < 0.6 * px, f"{label}: {char} at {r}, {c} is {(at - want) / px:.1f} px off")
        check(len(spots) == 1 and spots == {(middle.pos.x - 3, 0, 10)}, f"{label}: all the signs in one spot, left of the window")
        margin = (middle.bounds.x - screen.size[0]) / 2
        check(margin >= 0.69 and middle.bounds.z >= screen.size[1], f"{label}: {margin:.2f} blocks beside the text")
        check(middle.pos.z + middle.bounds.z / 2 == 11, f"{label}: the window is centered on the signs")


def test_parts():
    for options, strokes, characters in (({}, 10, 36), ({"strokes": 8}, 8, 36), ({"strokes": 9}, 9, 36), ({"charset": DIGITS}, 7, 10),
                                         ({"charset": ASCII}, 16, 66), ({"charset": "01"}, 2, 2)):
        for ncols, nrows in ((16, 2), (5, 1)):
            count, label = ncols * nrows, f"{ncols}x{nrows} {options}"
            bp, screen, *_ = build(ncols, nrows, switches=False, **options)
            parts = [p for p in bp.bodies[0].childs if p.pos.x > -80]  # but the switches of build
            bits, odd = len(screen.index_input), strokes % 2
            used = len(parts) - len(screen.module) - 1  # but the window, the bezel, the board and the labels
            want = (3 * strokes + 1) * count + 15 + 2 * bits + strokes + 6 + odd + len(set(map(id, screen.glyphs.values())))
            check(used == want, f"{label}: {used} parts, not {want}")
            check(len(set(map(id, screen.glyphs.values()))) == characters, f"{label}: a gate per character")
            check(len(screen.module) == 6, f"{label}: {len(screen.module)} more parts for the look, and the window")
            inputs = Counter(target.id for p in parts for target in getattr(getattr(p, "controller", None), "controllers", None) or [])
            check(all(inputs[s.controller.id] == 1 for s in screen.signs.flat), f"{label}: one input per sign")
            LogicSimulator(bp)  # refuses parts connected both ways, which the game would disconnect
    bp, screen, *_ = build(4, 2)
    more = Counter(type(p).__name__ for p in build(4, 2, cursor=True)[0].bodies[0].childs) - Counter(type(p).__name__ for p in bp.bodies[0].childs)
    check(more == {"SmallDigitalSign": 8, "LogicGate": 9, "Switch": 1}, f"the cursor takes {dict(more)}")
    check([screen.cursor, screen.cursor_switch, screen.cursor_gates, screen.cursor_signs] == [None] * 4, "nothing of a cursor without it")
    for ncols, nrows, cursor in ((85, 3, False), (32, 4, True)):  # the most that fit
        bp, screen, *_ = build(ncols, nrows, charset="01", cursor=cursor)
        parts = [p for p in bp.bodies[0].childs if hasattr(p, "controller")]
        inputs = Counter(target.id for p in parts for target in p.controller.controllers or [])
        outputs = max(len(p.controller.controllers or []) for p in parts)
        check(outputs <= 255 and max(inputs.values()) <= 255, f"{ncols}x{nrows}: up to {outputs} connections per gate")
        try:
            sign_segment_screen(Blueprint(), ncols * nrows + 1, 1, cursor=cursor)
            check(False, f"{ncols * nrows + 1} positions were accepted")
        except ValueError:
            pass
    for wrong in ({"charset": "-"}, {"text": "\u00f1"}, {"text": "+"}, {"module": "red"}, {"color": ["FF0000"]}):
        try:
            build(4, 2, **wrong)
            check(False, f"{wrong} was accepted")
        except ValueError:
            pass


def test_layout():
    for ncols, nrows, charset in ((16, 2, None), (1, 1, None), (2, 1, "01"), (20, 4, DIGITS), (8, 1, None), (40, 2, "01")):
        for options in ({}, {"module": "green", "switches": False, "cursor": True}, {"doglitchweld": False}, {"doglitchweld": False, "strokes": 9, "cursor": True}):
            label = f"{ncols}x{nrows} {charset} {options}"
            bp = Blueprint()
            screen = sign_segment_screen(bp, ncols, nrows, (3, 5, 20), charset=charset, **options)
            parts, weld = bp.bodies[0].childs, options.get("doglitchweld", True)
            spots = {(g.pos.x, g.pos.y, g.pos.z) for g in screen.logic}
            check(len(spots) == (1 if weld else len(screen.logic)), f"{label}: logic in {len(spots)} spots")
            # The signs share blocks between them, inside the left bar of the bezel, and so does the glitch-welded
            # logic, inside the board and with something in front
            tags = [p for p in screen.module if isinstance(p, SmallDigitalSign)]
            piles = [[*screen.signs.flat, *(screen.cursor_signs.flat if screen.cursor else [])], tags] + ([screen.logic] if weld else [])
            solid = [cells_of(p) for p in [screen.backdrop, *screen.module] if hasattr(p, "bounds")]
            for pile in piles:
                for p in {type(p): p for p in pile}.values():
                    check(any(cells_of(p) <= block for block in solid), f"{label}: a {type(p).__name__} isn't inside a block")
                    around = [] if isinstance(p, SmallDigitalSign) else [-1, 1]
                    check(all({(x, y + side, z) for x, y, z in cells_of(p)} <= set().union(*solid) for side in around), f"{label}: a {type(p).__name__} shows")
            piled = {id(p) for pile in piles for p in pile}
            filled = Counter(cell for p in parts if id(p) not in piled for cell in cells_of(p))
            check(max(filled.values()) == 1, f"{label}: parts overlap")
            # Every input gate, switch and button with nothing in front (towards -y), nor the text
            reach = [*screen.char_input.flat, *screen.index_input.flat, screen.write, *screen.char_switches, *screen.index_switches]
            reach += [part for part in (screen.cursor, screen.write_button, screen.cursor_switch) if part]
            covered = [p for p in reach for x, y, z in cells_of(p) if any((x, j, z) in filled for j in range(y - 9, y))]
            check(not covered and not {id(p) for p in reach} & piled, f"{label}: {len(covered)} inputs out of reach")
            window = cells_of(screen.backdrop)
            check(not [(x, y, z) for x, y, z in window if any((x, j, z) in filled for j in range(y - 9, y))], f"{label}: something in front of the window")
            [board] = [p for p in screen.module if isinstance(p, PlasticBlock) and p.pos.y == 5]
            behind = {(x, z) for x, _, z in cells_of(board)}
            over = [p for p in parts if id(p) not in {id(s) for s in (*screen.char_switches, *screen.index_switches, screen.write_button, screen.cursor_switch)}
                    and not {(x, z) for x, _, z in cells_of(p)} <= behind]
            check(not over, f"{label}: {len(over)} parts stick out from the board")
            bits = [*zip(screen.char_input, screen.char_switches), *zip(screen.index_input, screen.index_switches)]
            check(all((n.pos.x, n.pos.z - 1) == (o.pos.x, o.pos.z) == (s.pos.x, s.pos.z + 1) for (n, o), s in bits), f"{label}: each switch under its gates")
            code, index = ([o.pos.x for _, o in gates[::-1]] for gates in (screen.char_input, screen.index_input))
            order = code + [screen.write.pos.x] + ([screen.cursor.pos.x] if screen.cursor else []) + index
            check(order == list(range(order[0], order[0] + len(order))), f"{label}: the pins side by side, high bits on the left")
            seen, todo = set(), [next(iter(filled))]  # all in one piece
            while todo:
                x, y, z = cell = todo.pop()
                if cell in filled and cell not in seen:
                    seen.add(cell)
                    todo += [(x + 1, y, z), (x - 1, y, z), (x, y + 1, z), (x, y - 1, z), (x, y, z + 1), (x, y, z - 1)]
            check(len(seen) == len(filled), f"{label}: {len(filled) - len(seen)} blocks not attached to the rest")
            # Each label over its pin, between it and the bezel
            px, line = PX_BLOCKS["small"], LINE_BLOCKS["small"]
            *empty, names = tags[0].text.split("\n")
            pins = {f"D{b}": o.pos.x for b, (_, o) in enumerate(screen.char_input)} | {"E": screen.write.pos.x} \
                | {f"A{b}": o.pos.x for b, (_, o) in enumerate(screen.index_input)} | ({"CUR": screen.cursor.pos.x} if screen.cursor else {})
            def width(text):
                return sum(GAME_PX[char] for char in text)
            at, found = tags[0].pos.x + 1.5 - width("".join(names.split())) / 2 * px, {}
            for word in re.findall(r"\s+|\S+", names):
                if not word.isspace():
                    found[word] = at + width(word) / 2 * px
                at += width(word) * px
            check(set(found) == set(pins) and max(abs(found[pin] - x - 0.5) for pin, x in pins.items()) < 0.02, f"{label}: labels {found}")
            z = tags[0].pos.z + 1.1 - len(empty) / 2 * line - screen.char_input[0, 0].pos.z - 1  # capitals are a bit high
            check(0.35 < z < 0.65, f"{label}: labels {z:.2f} blocks over the pins")


def test_colors():
    red, green, blue = "FF0000", "00FF00", "0000FF"
    for module, want in (("blue", "FFFFFF"), ("green", "000000")):
        check({s.color for s in build(3, 2, module=module)[1].signs.flat} == {want}, f"{module}: letters {want}")
    for color, want in ((red, [[red] * 3] * 2), ([red, green], [[red] * 3, [green] * 3]), ([green, [red, blue, green]], [[green] * 3, [red, blue, green]])):
        _, screen, *_ = build(3, 2, color=color, cursor=True)
        got = [[{s.color for s in [*screen.signs[r, c], screen.cursor_signs[r, c]]} for c in range(3)] for r in range(2)]
        check(got == [[{c} for c in row] for row in want], f"color={color}: {got}")


def test_initial_text():
    """It shows from tick 2 when the lift places it, with every gate off, and stays on when a world loads with
    the gates as they were."""
    for ncols, nrows, text in ((4, 2, ["Hi 5", "kO"]), (16, 4, ["8" * 16] * 4), (1, 1, "x")):
        lit = sum(len(segment_strokes()[1][ord(char)]) for line in text for char in line if char != " ")
        bp, screen, chars, index, write, _ = build(ncols, nrows, text=text)
        shown, cells = [line.ljust(ncols) for line in text], list(screen.cells.flat)
        for placed, since in ((True, 2), (False, 0)):
            sim = LogicSimulator(bp, placed=placed)
            history = sim.run(until=30, watch=cells)
            check(wrong_strokes(sim, screen, shown) == 0, f"{text}, placed={placed}: the text it starts with")
            check(sorted(change for changes in history.values() for change in changes) == [(since, True)] * (lit if placed else 0),
                  f"{text}, placed={placed}: each stroke turns on once, at tick {since}")
            for t, code in ((40, ord("E")), (60, 32), (80, ord("7"))):  # write turns on and off, and the text stays
                set_value(sim, chars, code, t)
                sim.press(write, t, 9)
                sim.run(until=t + 19)
                check(wrong_strokes(sim, screen, [chr(code) + shown[0][1:]] + shown[1:]) == 0, f"{text}, placed={placed}: {chr(code)!r} at 0")
        check(all(s.controller.active == c.controller.active for s, c in zip(screen.signs.flat, cells)), "each sign starts as its cell")
        blank = [p for p in build(ncols, nrows)[0].bodies[0].childs if isinstance(p, LogicGate)]
        check(sum(isinstance(p, LogicGate) for p in bp.bodies[0].childs) - len(blank) == 1 + -(-lit // 255), f"{text}: gates to turn on {lit} strokes")


def test_writes():
    for options in ({}, {"strokes": 8}, {"strokes": 9}, {"strokes": 11}, {"strokes": 12}, {"charset": DIGITS}, {"charset": ASCII},
                    {"charset": "01"}, {"charset": "ABC"}, {"charset": DIGITS + ":.-"}):
        slow = 2 * (len(segment_strokes(options.get("charset"), options.get("strokes", 10))[0]) % 2)
        random_writes(7 + slow, **options)
        random_writes(7 + slow, switches=False, **options)
        random_writes(6 + slow, late=1, **options)  # as fast as it goes: code and position change 1 tick after write
    random_writes(7, doglitchweld=False)
    random_writes(9, doglitchweld=False, strokes=9)
    random_writes(7, switches=False, code_bits=6)  # nothing wired to D6


def random_writes(period, late=0, **options):
    """Writes a character every `period` ticks, code and position set `late` ticks after write, with the cursor on."""
    rng, label = random.Random(7), f"{options}: one write every {period} ticks"
    bp, screen, chars, index, write, cursor = build(4, 2, cursor=True, **options)
    shown, sim, t = [list("    "), list("    ")], LogicSimulator(bp, placed=True), 5
    sim.set_input(cursor, True, 0)
    codes = sorted(screen.shapes) + [32, 0, 127]
    if options.get("code_bits") == 6:
        codes = [code for code in codes if code < 64]
    for _ in range(120):
        position, code = rng.randrange(8), rng.choice(codes)
        set_value(sim, chars, code, t + late)
        set_value(sim, index, position, t + late)
        sim.set_input(write, True, t)
        sim.set_input(write, False, t + 1)
        sim.run(until=t + late)
        shown[position // 4][position % 4] = chr(code)
        t += period
    sim.run(until=t + 20)
    check(wrong_strokes(sim, screen, shown) == 0, label)
    check(cursor_at(sim, screen) == {divmod(position, 4)}, f"{label}: the cursor at the last one")


def test_every_state():
    """Any set of strokes, also ones that aren't a character's, ends up as the new character."""
    for strokes in (8, 9, 10):
        bp, screen, chars, index, write, _ = build(1, 1, strokes=strokes)
        cells, rng = list(screen.cells.flat), random.Random(1)
        for state in range(2 ** strokes) if strokes == 8 else rng.sample(range(2 ** strokes), 200):
            code = rng.choice(sorted(screen.shapes))
            for n, cell in enumerate(cells):
                cell.controller.active = bool(state >> n & 1)
            sim = LogicSimulator(bp)
            set_value(sim, chars, code, 5)
            sim.press(write, 5, 40)
            sim.run(until=30)
            check(strokes_on(sim, screen, 0, 0) == screen.shapes[code], f"{strokes} strokes: {chr(code)} over the state {state:b}")


def test_timing():
    """The position and the code are read only on some ticks after write turns on: at other times they are others."""
    for options, last, reads, done in (({}, 6, (4, 5), 9), ({"strokes": 8, "switches": False}, 6, (4, 5), 9), ({"strokes": 9}, 8, (6, 7), 11),
                                       ({"strokes": 9, "switches": False}, 8, (6, 7), 11)):
        bp, screen, chars, index, write, _ = build(2, 1, text="8B", **options)
        sim = LogicSimulator(bp)
        sim.set_input(write, True, 10)  # and it stays on
        set_value(sim, index, 1, 11)
        set_value(sim, index, 0, 11 + last)
        set_value(sim, chars, ord("H"), 5)
        set_value(sim, chars, ord("A"), 10 + reads[0])
        set_value(sim, chars, ord("H"), 11 + reads[1])
        history = sim.run(until=90, watch=list(screen.cells.flat))
        check(wrong_strokes(sim, screen, ["8A"]) == 0, f"{options}: one write per rising edge, inputs right only when they are read")
        check(not any(history[c.controller.id] for c in screen.cells[0, 0]), f"{options}: the other position never changes")
        ticks = {t for c in screen.cells[0, 1] for t, _ in history[c.controller.id]}
        check(min(ticks) == 15 and max(ticks) <= 11 + done, f"{options}: it changes on ticks {sorted(ticks)}")


def test_cursor():
    for ncols, nrows, options in ((16, 2, {}), (5, 1, {"switches": False, "strokes": 9}), (1, 1, {})):
        label = f"{ncols}x{nrows} {options}"
        bp, screen, _, index, _, cursor = build(ncols, nrows, text="8" * ncols, cursor=True, **options)
        sim, count, t = LogicSimulator(bp), ncols * nrows, 20
        cells = list(screen.cells.flat)
        moved = sim.run(until=9, watch=cells)
        check(not cursor_at(sim, screen), f"{label}: no cursor until its input is on")
        sim.set_input(cursor, True, 10)
        for position in range(2 ** len(index)):
            set_value(sim, index, position, t)
            for id_, changes in sim.run(until=t + 9, watch=cells).items():
                moved[id_] += changes
            check(cursor_at(sim, screen) == ({divmod(position, ncols)} if position < count else set()), f"{label}: the cursor at {position}")
            t += 10
        sim.set_input(cursor, False, t)
        sim.run(until=t + 5)
        check(not cursor_at(sim, screen) and not any(moved.values()), f"{label}: it goes away, and no character changed")
        check(all(s.controller.id in {x.id for x in g.controller.controllers} for g, s in zip(screen.cursor_gates.flat, screen.cursor_signs.flat)), f"{label}: a sign per gate")


if __name__ == "__main__":
    for test in (test_shapes, test_texts, test_parts, test_layout, test_colors, test_initial_text, test_writes, test_every_state, test_timing, test_cursor):
        before = len(FAILED)
        test()
        print(f"{test.__name__}: {'OK' if len(FAILED) == before else 'FAILED'}")
    print("ALL OK" if not FAILED else f"{len(FAILED)} FAILED")
