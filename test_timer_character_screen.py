"""Checks sm.timer_character_screen without the game (python test_timer_character_screen.py)."""
import contextlib
import io
import random
import string
from collections import Counter

from numpy import ndindex

from src.sm_blueprint_lib import *

FAILED = []
ASCII = "".join(map(chr, range(32, 127)))


def check(ok, what):
    if not ok:
        FAILED.append(what)
        print("  FAILED:", what)


class Rig:
    """A screen and the buttons that write on it, as the PUTCHAR of parser_ai.py does."""

    def __init__(self, ncols, nrows, load=0, seed=0, **options):
        self.bp, self.ncols, self.nrows = Blueprint(), ncols, nrows
        with contextlib.redirect_stdout(io.StringIO()):  # the timer memory says its size
            self.screen = timer_character_screen(self.bp, ncols, nrows, **options)
        self.parts = list(self.bp.bodies[0].childs)
        _, self.pixels, _, char_input, _, timer_ram = self.screen
        self.memory = timer_ram[3][0]
        address, mode = self.memory[8], self.memory[9]
        self.turn = 1 << len(address[0])
        self.code, self.position = self.buttons(8), self.buttons(len(address[0]))
        self.write_code, self.write_position, self.start, self.read, self.output = self.buttons(5)
        connect(self.code, char_input)
        connect(self.position, address[0][:, 2])
        connect(self.write_code, self.memory[7][1])
        connect(self.write_position, address[1])
        connect(self.start, [mode[1], mode[0][1, 2]])
        connect(self.read, mode[0][0, 2])
        connect(self.output, self.memory[13])
        self.sim, self.tick = LogicSimulator(self.bp, placed=not load, load_ticks=load, seed=seed), 50 + load
        self.gates = {key: gate for *key, gate in
                      ((x, y, cx, cy, self.pixels[x, y, cx, cy, 0]) for x, y, cx, cy in ndindex(self.pixels.shape[:4]))
                      if gate for key in [tuple(key)]}

    def buttons(self, count):
        made = [Button((-3 - k, 0, 0), "FFFFFF") for k in range(count)]
        self.bp.add(made)
        return made

    def press(self, buttons, number, tick):
        for bit, button in enumerate(buttons):
            if number >> bit & 1:
                self.sim.press(button, tick)

    def write(self, position, code):
        """Writes a character. Returns how many ticks it takes to say that it's done."""
        at = self.tick
        self.press(self.code, code, at)
        self.press(self.position, position, at + 2)
        for button in (self.write_code, self.write_position, self.start):
            self.sim.press(button, at + 2)
        return self.wait()

    def wait(self):
        """Until the timer memory says that it's done. Returns how many ticks that is, from the last request."""
        done = self.memory[11]
        for tick in range(self.tick + 3, self.tick + 2 * self.turn + 30):
            self.sim.run(until=tick)
            if self.sim.out[done.controller.id]:
                took, self.tick = tick - self.tick - 2, tick + 1
                return took
        self.tick = tick
        return None

    def read_code(self, position):
        at = self.tick
        self.press(self.position, position, at + 2)
        for button in (self.write_position, self.start, self.read):
            self.sim.press(button, at + 2)
        took = self.wait()
        self.sim.set_input(self.output, True, self.tick)
        self.sim.run(until=self.tick + 3)
        code = sum(self.sim.out[gate.controller.id] << bit for bit, gate in enumerate(self.memory[12]))
        self.sim.set_input(self.output, False, self.tick + 3)
        self.tick += 8
        return code if took else None

    def wrong(self, text, ghosting):
        """The positions that don't show their character of the text, a list of codes: each pixel that is on has to have
        that many pulses in its Timer at every moment, and one more at the tick when the next one comes, and the rest,
        none."""
        delay = max(timer.controller.seconds * 40 + timer.controller.ticks + 1
                    for timer in self.pixels[..., 1].flat if timer)
        self.tick += delay + 2 * self.turn
        self.sim.run(until=self.tick)
        history = self.sim.run(until=self.tick + 3 * self.turn, watch=self.gates.values())
        self.tick += 3 * self.turn
        check(delay == self.turn * ghosting + 1, f"the Timers of the pixels take {delay} ticks")
        bad = []
        for position, code in enumerate(text):
            x, y = self.ncols - 1 - position % self.ncols, self.nrows - 1 - position // self.ncols
            rows = lcd_glyph(code)
            for cx, cy in ndindex(5, 8):
                gate = self.gates.get((x, y, cx, cy))
                changes = history[gate.controller.id] if gate else []
                ups, downs = [t for t, on in changes if on], [t for t, on in changes if not on]
                once_a_turn = len(ups) == 3 and ups[2] - ups[1] == ups[1] - ups[0] == self.turn \
                    and all(t + 1 in downs or t == self.tick for t in ups)
                if not (once_a_turn if rows[7 - cy] >> cx & 1 else not changes):
                    bad.append((position, chr(code), (cx, cy)))
        return bad


def test_characters():
    """Characters at random moments and positions, some of them over others, in screens of several sizes, also if they
    aren't a power of 2. The first ones, with their parts starting to work in disorder."""
    letters = [code for code in LCD_GLYPHS if code != 0xAD] + [ord(" ")]
    for ncols, nrows, ghosting in ((8, 1, 3), (5, 1, 1), (1, 1, 2), (3, 2, 2), (16, 2, 2), (6, 3, 1)):
        for load in ((0, 60) if ncols < 16 else (0,)):
            rng, count = random.Random(ncols), ncols * nrows
            rig = Rig(ncols, nrows, load, monitor_ghosting=ghosting)
            text = [0] * count
            order = [*rng.sample(range(count), count), *(rng.randrange(count) for _ in range(count))]
            for position in order:
                text[position] = rng.choice(letters)
                rig.tick += rng.randrange(2 * rig.turn)
                took = rig.write(position, text[position])
                check(took and took <= rig.turn + 12, f"{ncols}x{nrows}: a character takes {took} ticks")
            bad = rig.wrong(text, ghosting)
            check(not bad, f"{ncols}x{nrows}, load {load}: {len(bad)} pixels wrong, such as {bad[:3]}")


def test_every_code():
    """The 256 codes: the ones without a character are blank."""
    rig = Rig(8, 2)
    for first in range(0, 256, 16):
        for position in range(16):
            rig.write(position, first + position)
        bad = rig.wrong([*range(first, first + 16)], 1)
        check(not bad, f"codes from {first}: {len(bad)} pixels wrong, such as {bad[:3]}")


def test_charset():
    """With a charset, the rest of the characters are blank, and the pixels that it doesn't use aren't there."""
    for charset, pixels in ((ASCII, 35), ("-", 5), (string.digits, 35)):
        rig = Rig(8, 1, charset=charset)
        tried = [ord(c) for c in random.Random(1).choices(ASCII, k=4) + random.Random(2).choices(charset, k=4)]
        for position, code in enumerate(tried):
            rig.write(position, code)
        bad = rig.wrong([code if chr(code) in charset else 0 for code in tried], 1)
        check(not bad, f"charset {charset[:12]!r}: {len(bad)} pixels wrong, such as {bad[:3]}")
        check(len(rig.gates) == 8 * pixels, f"charset {charset[:12]!r}: {len(rig.gates)} pixels")


def test_reading():
    """The timer memory gives back the codes that were written."""
    rig = Rig(8, 1)
    codes = [ord(c) for c in "\u00f1Hola 7!"]
    for position, code in enumerate(codes):
        rig.write(position, code)
    read = [rig.read_code(position) for position in range(8)]
    check(read == codes, f"read {read}, not {codes}")


def cells_of(part):
    """The blocks a part fills."""
    x, z = ([(k == abs(axis) - 1) * (1 if axis > 0 else -1) for k in range(3)] for axis in (part.xaxis, part.zaxis))
    y = [z[1] * x[2] - z[2] * x[1], z[2] * x[0] - z[0] * x[2], z[0] * x[1] - z[1] * x[0]]
    at, size = (part.pos.x, part.pos.y, part.pos.z), part._box
    back = [min(0, axis[k]) for k in range(3) for axis in (x, y, z) if axis[k]]
    return {tuple(at[k] + back[k] + sum(axis[k] * n for axis, n in zip((x, y, z), steps)) for k in range(3))
            for steps in ndindex(int(size.x), int(size.y), int(size.z))}


def test_parts():
    """How many parts it takes, and that each one is in blocks of its own."""
    for ncols, nrows, charset, most in ((16, 2, None, 2970), (8, 4, None, 2970), (8, 1, None, 1014),
                                        (20, 4, None, 6870), (16, 2, ASCII, 2550), (1, 1, None, 447)):
        rig = Rig(ncols, nrows, charset=charset)
        label = f"{ncols}x{nrows}, {'ASCII' if charset else 'every character'}"
        check(len(rig.parts) == most, f"{label}: {len(rig.parts)} parts, not {most}")
        used = Counter(cell for part in rig.parts for cell in cells_of(part))
        shared = [cell for cell, count in used.items() if count > 1]
        check(not shared, f"{label}: parts one inside another at {shared[:4]}")


def main():
    for test in (test_characters, test_every_code, test_charset, test_reading, test_parts):
        before = len(FAILED)
        test()
        print(f"{test.__name__}: {'OK' if len(FAILED) == before else 'FAILED'}", flush=True)
    print("ALL OK" if not FAILED else f"{len(FAILED)} FAILED")
    return bool(FAILED)


if __name__ == "__main__":
    raise SystemExit(main())
