"""Checks the CPU that reads its program from memory, without the game (python test_cpu.py): the assembler, the
emulator, the circuit, which is simulated side by side with the emulator, and what docs/cpu_assembler.md says."""
import contextlib
import io
import json
import random
import re
from collections import Counter
from itertools import product, takewhile
from pathlib import Path

from demo_cpu import HELLO, number, self_test, wrong_characters
from src.sm_blueprint_lib import *
from src.sm_blueprint_lib.sign_grid import PX_BLOCKS
from src.sm_blueprint_lib.assembler import (ADD, CALL, EXT, GOTO, JC, JUMP, LOAD, MOVE, POP, PUSH, STORE, SUB, _TICKS)
from test_sign_character_screen import cells_of, mounted
from builtins import id  # the library's * import hides it with a module

SIGNS = SmallDigitalSign, LargeDigitalSign
# Widths of the characters of the labels, in px of the font of the signs (Noto Sans Medium at 48 px per em)
WIDTHS = {" ": 12, ".": 13, ",": 13, ":": 13, "'": 11, "+": 27, "-": 15, **dict.fromkeys("0123456789", 27)}
WIDTHS |= zip("abcdefghijklmnopqrstuvwxyz",
              (28, 30, 24, 30, 27, 17, 30, 30, 13, 13, 27, 13, 46, 30, 29, 30, 30, 20, 23, 18, 30, 25, 39, 26, 25, 23))
WIDTHS |= zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ",
              (31, 31, 30, 35, 27, 25, 35, 36, 17, 14, 30, 26, 44, 37, 38, 29, 38, 30, 26, 27, 35, 30, 45, 29, 28, 28))
FAILED = []


def check(ok, what):
    if not ok:
        FAILED.append(what)
        print("  FAILED:", what)


def quiet(function, *args, **options):
    """What a function returns, without what it prints."""
    with contextlib.redirect_stdout(io.StringIO()):
        return function(*args, **options)


# ---------------------------------------------------------------------------
# Assembler and emulator
# ---------------------------------------------------------------------------

def test_words():
    """Each instruction, as it is described at the top of assembler.py."""
    for text, words in (
            ("MOVE r1, r2", [0x1A01]), ("SET r1, 255", [0x11FF]), ("SET r1, 256", [0xB010, 0x1100]),
            ("SET r1, -1", [0xBFFF, 0x110F]), ("set r7 'A'", [0x1741]), ("SET r1, 0b101+3", [0x1108]),
            ("ADD r1, r2, r3", [0x4B22]), ("ADDI r1, 31, r3", [0x433F]), ("ADDI r1, 32, r3", [0xB002, 0x4320]),
            ("SUB r1, r2, r3", [0x5B22]), ("SUBI r2, 1, r4", [0x5441]), ("SUB r1, 0x5555, r1", [0xB555, 0x5125]),
            ("LOAD r3, r4", [0x2B04]), ("LOAD r3, 200", [0x23C8]), ("LOAD r3, RAM+r4", [0xB100, 0x2B04]),
            ("LOAD r3, TRAM+5", [0xB800, 0x2305]), ("STORE r1, r2", [0x6822]), ("STORE r1, SCREEN+5", [0xB200, 0x6025]),
            ("READROM r2, r1", [0x2A01]), ("READRAM r2, r1", [0xB100, 0x2A01]), ("READRAMA r2, 7", [0xB100, 0x2207]),
            ("WRITERAM r2, r1", [0xB100, 0x6841]), ("WRITERAMA r2, 7", [0xB100, 0x6047]),
            ("READTRAM r2, r1", [0xB800, 0x2A01]), ("WRITETRAM r2, r1", [0xB800, 0x6841]),
            ("PUTCHAR r2, r3", [0xB200, 0x6843]), ("PUSH r1", [0x8801]), ("PUSH 2047", [0x87FF]),
            ("PUSH 2048", [0xB080, 0x8000]), ("POP r4", [0x3400]), ("PULL r4", [0x3400]), ("RET", [0x3800]),
            ("CALL 5", [0x9005]), ("CALL r1", [0x9801]), ("CALL RAM", [0xB100, 0x9000]), ("JUMP 3", [0xF003]),
            ("JC 3", [0x7003]), ("JUMP r2", [0xA802]), ("JUMP RAM+1", [0xB100, 0xA001]), ("HALT", [0]),
            (".word 1, 0x10, 'B' -1", [1, 16, 66, 0xFFFF]), ('.asciiz "a#b\\n"', [97, 35, 98, 10, 0])):
        found = assemble(f"{text}  # a comment").words
        check(found == words + [0], f"{text}: {[f'{word:04X}' for word in found]}")  # a HALT closes the program

    program = assemble("""
        .segment rom
        table: .word 7, start, last
        text: .asciiz "Hi"
        .segment code
        start: SET r1, table
        again:
            JC again   # goes back
            JUMP last
        last:
        .segment rom
        more: .word 1""")
    check(program.words == [0x1104, 0x7001, 0xF003, 0, 7, 0, 3, 72, 105, 0, 1], f"segments: {program.words}")
    check(program.labels == {"table": 4, "text": 7, "start": 0, "again": 1, "last": 3, "more": 10}, "labels")
    lines = str(program).split("\n")
    check(lines[1:4] == ["  0000  1104                     SET r1, table", "again:",
                         "  0001  7001                     JC again   # goes back"], f"listing: {lines[1:4]}")

    # A number that grows moves the labels after it, and so can make other numbers grow
    for count in (*range(248, 262), *range(2040, 2052)):
        words = assemble("SET r1, end\nPUSH end\nCALL end\n" + "MOVE r1, r1\n" * count + "end: HALT").words
        end = len(words) - 2
        long = [end >= limit for limit in (256, 2048, 2048)]
        want = []
        for grown, op in zip(long, (0x1100, 0x8000, 0x9000)):
            want += [EXT << 12 | end >> 4, op | end & 15] if grown else [op | end]
        check(words[:len(want)] == want and len(words) == len(want) + count + 2, f"{count} instructions before a label")

    for text, message in (
            ("SET r1, 5\nFOO r1", "line 2: there is no instruction FOO"), ("ADD r1, r2", "ADD takes 3 argument"),
            ("SET 5, r1", "5 should be a register"), ("SET r1, 70000", "70000 doesn't fit"),
            ("SET r1, here", "'here' isn't a number"), ("a: HALT\na: HALT", "line 2: 'a' can't be a label"),
            ("r1: HALT", "can't be a label"), ("RAM: HALT", "can't be a label"), (".segment data", "the segments are"),
            (".text 5", "Data is"), (".asciiz 5", 'takes a "text"'), (".word r1", "can't be a register"),
            ("LOAD r1, 5+r2", "multiple of 16"), ("LOAD r1, r3+r2", "only one register"), ("SET r1, 5+", "a +"),
            ("SET + r1, 5", "a +"), ("JC r1", "JC only goes"), ("JC RAM", "JC only goes"),
            ("5: HALT", "can't be a label"), ("SET r1, 'ab'", "line 1: 'ab' should be a single character"),
            ('.asciiz "a\\x"', "line 1: there is a wrong \\"),
            (".word 1\n" * 4096, "only 4096")):
        try:
            assemble(text)
            check(False, f"{text[:20]!r} gives no error")
        except SyntaxError as error:
            check(message in str(error), f"{text[:20]!r}: {error}")


def test_emulator():
    """What each instruction does, in the emulator."""
    def run(source, **options):
        cpu = CpuEmulator(assemble(source), **options)
        check(cpu.run(10_000), f"{source[:30]!r} doesn't stop")
        return cpu

    rng, edges = random.Random(1), [0, 1, 2, 15, 16, 255, 256, 0x7FFF, 0x8000, 0xFFFE, 0xFFFF]
    pairs = [(a, b) for a in edges for b in edges] + [[rng.randrange(65536) for _ in range(2)] for _ in range(100)]
    for a, b in pairs:
        for name, result in (("ADD", a + b), ("SUB", a - b)):
            for second in ("r2", b):
                cpu = run(f"SET r1, {a}\nSET r2, {b}\n{name} r1, {second}, r3")
                want = result % 65536, not 0 <= result < 65536
                check((cpu.registers[3], cpu.carry) == want, f"{name} {a}, {second}: {cpu.registers[3]}, {cpu.carry}")

    cpu = run("""
            CALL first
            SET r7, 9
            PUSH r7
            PUSH 1234
            POP r1
            HALT
        first:
            CALL second
            RET
        second:
            MOVE r0, r6
            RET""")
    check(cpu.registers == [1, 1234, 0, 0, 0, 0, 2, 9], f"stack: {cpu.registers}")
    check(cpu.ram[:2] == [9, 1234], f"what the stack left: {cpu.ram[:3]}")

    cpu = run("""
            SET r1, 0x1234
            STORE r1, RAM+7
            LOAD r2, RAM+0x27       # the same word, as there are 32
            STORE r1, TRAM+70       # and here 64
            LOAD r3, TRAM+6
            STORE r1, 0             # the ROM doesn't change
            LOAD r4, 0
            STORE r1, 0x3000        # nobody is there
            LOAD r5, 0x3000
            LOAD r6, SCREEN         # the screen can't be read
            SET r7, 'x'
            STORE r7, SCREEN+31
            STORE r1, SCREEN        # just the lower 8 bits: "4\"""")
    check(cpu.registers[2:7] == [0x1234, 0x1234, EXT << 12 | 0x123, 0, 0], f"memories: {cpu.registers}")
    check(cpu.text() == "4" + " " * 15 + "\n" + " " * 15 + "x", f"screen: {cpu.text()!r}")

    cpu = run("SET r1, 3\nloop: ADD r2, r1, r2\nSUB r1, 1, r1\nSUB r1, 1, r3\nJC done\nJUMP loop\ndone: HALT")
    check(cpu.registers[2] == 6 and cpu.steps == 1 + 3 * 5 - 1 + 1, f"loop: {cpu.registers}, {cpu.steps} instructions")


# ---------------------------------------------------------------------------
# The circuit along with the emulator
# ---------------------------------------------------------------------------

class Traced(CpuEmulator):
    """An emulator that also keeps what is stored. `ran_pushed` is whether it ran a word right after pushing it: there
    the circuit runs the word that was before (see von_neumann_cpu.py)."""

    def __init__(self, *args):
        super().__init__(*args)
        self.stores, self.pushed, self.ran_pushed, self.made_numbers = [], None, False, 0

    def load(self, address):
        self.made_numbers += address & 0xF008 == BIN
        return super().load(address)

    def store(self, address, value):
        self.stores.append((address, value))
        super().store(address, value)

    def step(self):
        place, op, count = self._where(self.pc), self._next() >> 12, len(self.stores)
        self.ran_pushed |= self.pushed is not None and self.pushed == self._spot(place)
        more, self.pushed = super().step(), None
        if op in (PUSH, CALL) and len(self.stores) > count:
            self.pushed = self._spot(self._where(self.stores[-1][0]))
        return more

    @staticmethod
    def _spot(place):
        return place and (id(place[0]), place[1])


def tram_contents(sim, cpu, tick):
    """The words in the timer memory. They come out of its Timers in turns, 3 ticks after the clock counts each one: a
    word at a time or, with a cache, a page. Those of the pages in the cache are the ones that are there."""
    cached = not isinstance(cpu.tram, tuple)
    clock, timers = (cpu.tram.clock, cpu.tram.timers) if cached else (cpu.tram[0][:, 0], [cpu.tram[1][:, 0]])
    counts, words = [], {}
    for tick in range(tick, tick + (1 << len(clock)) + 3):
        sim.run(until=tick)
        counts.append(number(sim, clock))
        if len(counts) > 3:
            for w, bits in enumerate(timers):
                words[counts[-4] * len(timers) + w] = number(sim, bits)
    if cached:
        table = page_table(sim, cpu.tram)
        check(len({page for page, _ in table}) == len(table), f"a page is twice in the page table: {table}")
        for (page, _), dirty, frame in zip(table, cpu.tram.dirty, cpu.tram.cache):
            now = {page * len(timers) + w: number(sim, bits) for w, bits in enumerate(frame)}
            same = all(words[place] == word for place, word in now.items())
            check(same or sim.out[dirty.controller.id], f"page {page} isn't saved, and its frame isn't dirty")
            words |= now
    return [words[k] for k in sorted(words)]


def page_table(sim, tram):
    """What a timer memory with a cache has in its page table: [(page, whether it was used) of each frame]."""
    return [(number(sim, row) ^ n, sim.out[used.controller.id])
            for n, (row, used) in enumerate(zip(tram.table, tram.used))]


def follow(program, *, ram=32, tram=0, cache=None, screen=None, bcd=True, presses=((200, 1),), start=200, load=0,
           seed=0, limit=400, **options):
    """Runs a program in the circuit and in the emulator: (what differs or None, the emulator). `presses` are the ones
    of the button, as (tick, how long), and `start` is the tick of the one that counts. The emulator starts with what
    the circuit has then in the registers and the memories."""
    turn = tram // cache[1] if cache else tram  # ticks
    if len(presses) > 1 or load:
        assert turn in (0, 8), "it takes too long to read a larger timer memory"
    bp = Blueprint()
    cpu = quiet(von_neumann_cpu, bp, program, ram_words=ram, tram_words=tram, cache=cache, screen=screen, bcd=bcd,
                **options)
    sim = LogicSimulator(bp, placed=True, load_ticks=load, seed=seed)
    for tick, length in presses:
        sim.press(cpu.start_button, tick, length)
    emulator = Traced(cpu.program, ram, tram, screen or (1, 1), bcd)
    sim.run(until=start + 34)
    if turn == 8:
        emulator.tram = tram_contents(sim, cpu, start + 34)
    sim.run(until=start + 46)
    emulator.registers = [0, *(number(sim, bits) for bits in cpu.registers[1:])]  # r0 starts at 0
    emulator.ram, emulator.carry = [number(sim, bits) for bits in cpu.ram], sim.out[cpu.carry.controller.id]
    emulator.digits = [number(sim, bits) for bits in cpu.bcd or []]
    if screen:
        emulator.screen = [shown_code(sim, cpu.screen, n) for n in range(screen[0] * screen[1])]

    first, last, stores, tick = None, start + 46, [], start + 46
    while not (emulator.halted and tick > last + 40) and emulator.steps < limit:
        tick += 1
        sim.run(until=tick)
        if sim.out[cpu.write.controller.id]:
            stores.append((number(sim, cpu.bus), number(sim, cpu.late_bus)))
        if sim.out[cpu.fetch.controller.id]:
            first, last = first or tick, tick
            if emulator.halted:
                return "it goes on after a HALT", emulator
            if number(sim, cpu.pc) != emulator.pc:
                return f"instruction {emulator.steps} is at {number(sim, cpu.pc):#x}, not {emulator.pc:#x}", emulator
            if not tram and tick - first != emulator.ticks:
                return f"{tick - first} ticks until instruction {emulator.steps}, not {emulator.ticks}", emulator
            emulator.step()
        elif tick > last + 100 + 2 * turn and not emulator.halted:
            return f"it stops after {emulator.steps} instructions", emulator
    if first != start + 51:
        return f"the first instruction starts at {first}", emulator
    if stores != emulator.stores[:len(stores)] or len(emulator.stores) - len(stores) > (not emulator.halted):
        return "it doesn't store the same", emulator
    if emulator.halted:
        now = {"registers": ([number(sim, bits) for bits in cpu.registers], emulator.registers),
               "RAM": ([number(sim, bits) for bits in cpu.ram], emulator.ram), "PC": (number(sim, cpu.pc), emulator.pc),
               "BCD": ([number(sim, bits) for bits in cpu.bcd or []], emulator.digits),
               "C": (sim.out[cpu.carry.controller.id], emulator.carry),
               "wrong characters": (wrong_characters(sim, cpu.screen, emulator) if screen else 0, 0),
               "TRAM": (tram_contents(sim, cpu, tick) if tram else [], emulator.tram)}
        differ = [f"{what} {circuit}, not {right}" for what, (circuit, right) in now.items() if circuit != right]
        return "; ".join(differ) or None, emulator
    return None, emulator


def shown_code(sim, screen, position):
    """The code of a character that a simulated screen shows."""
    cells = screen.cells.reshape(-1, screen.cells.shape[-1])[position]
    on = {pixel for cell, stroke in zip(cells, screen.strokes) if sim.out[cell.controller.id] for pixel in stroke}
    for code in screen.glyphs:
        if on == {(x, y) for y, row in enumerate(lcd_glyph(chr(code))) for x in range(5) if row >> 4 - x & 1}:
            return code
    return 32 if not on else -1


def random_words(rng, count, keep_r0, devices=(ROM, RAM, RAM, SCREEN, 0x3000, BCD, TRAM)):
    """Random words to run as a program, but as assemble() writes them: an EXT goes before something that takes a
    number, and most of them choose one of the devices. keep_r0: only the stack changes it. That is for a CPU with timer
    memory or BCD, as the stack can't be there."""
    words = []
    while len(words) < count:
        op = rng.choice([MOVE, LOAD, STORE, ADD, SUB, PUSH] * 3 + [JC, POP, CALL, GOTO, JUMP] * 2 + [rng.randrange(16)])
        low = rng.randrange(4096)
        if op in (JC, JUMP, CALL, GOTO) and rng.random() < 0.85:
            low = rng.randrange(count)
        elif op == POP and rng.random() < 0.6:
            low &= 0x7FF  # a RET goes anywhere
        elif op & 3 != 3 and rng.random() < 0.35:
            device = rng.choice([*devices, rng.randrange(65536)])
            words.append(EXT << 12 | device >> 4 | rng.randrange(8))
        if keep_r0 and op in (MOVE, LOAD, ADD, SUB, POP) and not low & 0x700 and (op != POP or low < 0x800):
            low |= rng.randrange(1, 8) << 8
        words.append(op << 12 | low)
    for k, word in enumerate(words):
        if word >> 12 == EXT and (k + 1 == len(words) or words[k + 1] >> 12 & 3 == 3):
            words[k] = MOVE << 12 | 0x100
    return [MOVE << 12 | 255, *words]  # r0, so that a few POPs don't take it under 0


def test_programs():
    """The two programs of demo_cpu.py, with the default sizes, and also with another cache and without it."""
    for name, cache in (("CPU hello", (4, 8)), ("CPU test", (4, 8)), ("CPU test", (2, 4)), ("CPU test", None)):
        source = HELLO if name == "CPU hello" else self_test(cache)
        differs, emulator = follow(source, tram=64, cache=cache, screen=(16, 2), limit=600)
        check(differs is None, f"{name}, cache {cache}: {differs}")
        check(emulator.halted == (name == "CPU test"), f"{name}, cache {cache}: {emulator.steps} instructions")
        if emulator.halted:
            check(emulator.text().split() == "ALU RAM TRAM RUN BCD 10309".split(),
                  f"CPU test, cache {cache}: it shows {emulator.text()!r}")


# Ways of pressing the button: (presses, the one that counts), as follow() takes them
STARTS = [(((200, 1),), 200), (((200, 3), (500, 1)), 500), (((200, 1), (260, 1), (1333, 90)), 1333),
          (((200, 1), (203, 1), (230, 5)), 200), (((200, 100), (240, 2), (350, 1)), 350)]


def test_random():
    """Random programs, with the gates starting in disorder, some of them with several sizes and pressing the button
    several times: the circuit does what the emulator does, and takes the ticks that it says."""
    count = Counter()
    for seed in range(140):
        rng = random.Random(seed)
        presses, start = rng.choice(STARTS)
        options = {"ram": rng.choice([8, 16, 32, 32, 64, 128]), "tram": rng.choice([0, 0, 8]), "bcd": seed % 2 > 0,
                   "screen": rng.choice([None, None, None, (3, 2)]), "load": rng.choice([0, 60]), "seed": seed}
        if options["screen"]:
            options["charset"] = "0123ABCabc"
        while True:  # one that does something
            words = random_words(rng, rng.choice([20, 60, 140, 300]), options["tram"] or options["bcd"])
            emulator = Traced(Program(words), options["ram"], options["tram"], options["screen"] or (1, 1),
                              options["bcd"])
            if emulator.run(120) and emulator.steps > 20:
                break
        differs, emulator = follow(Program(words), presses=presses, start=start, limit=150, **options)
        if emulator.ran_pushed:
            continue
        check(differs is None, f"seed {seed}, {options}, {presses}: {differs}")
        count["programs"] += 1
        count["instructions"] += emulator.steps
        count["with timer memory"] += bool(options["tram"])
    check(count["programs"] > 130 and count["with timer memory"] > 30, f"few programs: {count}")
    print(f"  {count['programs']} programs, {count['instructions']} instructions")


def test_start():
    """It doesn't start by itself, whatever the order in which its gates begin to work, and any pulse starts it once."""
    for options in ({}, {"tram_words": 8, "cache": None}):
        bp = Blueprint()
        cpu = quiet(von_neumann_cpu, bp, HELLO, screen=None, **options)
        data = json.loads(dump_string_from_blueprint(bp))
        for seed in range(10):
            for load in (0, 3, 60):
                sim = LogicSimulator(data, placed=True, load_ticks=load, seed=seed)
                history = sim.run(until=800, watch=[cpu.fetch, cpu.write])
                check(not any(history.values()),
                      f"{options}: it starts by itself, with its gates starting in {load} ticks, seed {seed}")
        for length in (1, 2, 5, 40, 300):
            sim = LogicSimulator(data, placed=True)
            sim.press(cpu.start_button, 100, length)
            begins = [tick for tick, on in sim.run(until=200, watch=[cpu.fetch])[cpu.fetch.controller.id] if on]
            check(begins[0] == 151 and min(b - a for a, b in zip(begins, begins[1:])) >= min(_TICKS.values()),
                  f"{options}: a pulse of {length} ticks: instructions at {begins}")

    # Again while it waits for a large timer memory, or for a page of it: that wait has to end too
    source = "SET r1, 5\nLOAD r2, TRAM+50\nSET r3, 7\nSTORE r1, TRAM+60\nHALT"
    for tram_words, cache, step in ((64, None, 11), (512, None, 67), (256, (4, 8), 3)):
        bp = Blueprint()
        cpu = quiet(von_neumann_cpu, bp, source, screen=None, tram_words=tram_words, cache=cache)
        data = json.loads(dump_string_from_blueprint(bp))
        turn = tram_words // cache[1] if cache else tram_words
        for wait in range(0, 50 + 2 * turn, step):
            sim, again, run = LogicSimulator(data, placed=True), 151 + wait, []
            sim.press(cpu.start_button, 100)
            sim.press(cpu.start_button, again)
            for tick in range(again + 40, again + 300 + 2 * turn):
                sim.run(until=tick)
                if sim.out[cpu.fetch.controller.id]:
                    run.append((tick - again, number(sim, cpu.pc)))
            check([ticks for ticks, _ in run[:3]] == [51, 60, 69] and [place for _, place in run] == [*range(7)],
                  f"{tram_words} words, cache {cache}, started again {wait} ticks after the first instruction: {run}")

    # And while it converts a number, in one way or in the other, or when it has just stopped at BIN
    for source, places in (("SET r1, 40302\nSTORE r1, BIN\nLOAD r2, BIN\nHALT", [*range(7)]),
                           ("SET r1, 0x1234\nSTORE r1, BIN\nJUMP BIN", [*range(6), BIN])):
        bp = Blueprint()
        cpu = quiet(von_neumann_cpu, bp, source, screen=None, tram_words=0)
        data = json.loads(dump_string_from_blueprint(bp))
        for wait in range(0, 190, 1):
            sim, again, run = LogicSimulator(data, placed=True), 151 + wait, []
            sim.press(cpu.start_button, 100)
            sim.press(cpu.start_button, again)
            for tick in range(again + 40, again + 300):
                sim.run(until=tick)
                if sim.out[cpu.fetch.controller.id]:
                    run.append((tick - again, number(sim, cpu.pc)))
            right = [number(sim, bits) for bits in (cpu.registers[2], *cpu.bcd)] == \
                ([40302, 2, 0, 3, 0, 4] if len(places) == 7 and places[-1] == 6 else [0, 0, 6, 6, 4, 0])
            check(run[0] == (51, 0) and [place for _, place in run] == places and right,
                  f"{source.split()[-1]}, started again {wait} ticks after the first instruction: {run}")

    # If the world was loaded with something going round where it makes the digits, on odd or even ticks, that ends too
    def turned_on(gate):
        return {target.id for target in gate.controller.controllers or []}

    for before in ("", "SET r2, 1\n"):  # 9 ticks more, so that it also stores the number on both kinds of ticks
        bp = Blueprint()
        cpu = quiet(von_neumann_cpu, bp, f"{before}SET r1, 40302\nSTORE r1, BIN", screen=None, tram_words=0)
        [cell, *_] = cpu.bcd[0]
        [ring] = [gate for gate in cpu.parts if gate.color == "0000FF" and gate is not cell  # both go to the same gate
                  and turned_on(gate) & turned_on(cell) - {cell.controller.id}]
        for odd in (0, 1):
            sim = LogicSimulator(bp, placed=True)
            sim.press(ring, 5 + odd)
            sim.run(until=100)
            goes_round = any(sim.run(until=110, watch=[ring]).values())
            sim.press(cpu.start_button, 120)
            sim.run(until=300)
            digits = [number(sim, bits) for bits in cpu.bcd]
            check(goes_round and digits == [2, 0, 3, 0, 4], f"with something in the ring, {odd}: {goes_round}, {digits}")


def test_timer_memory():
    """timer_ram_multiclient by itself: a read gives what was stored, whatever its clock counts when it's asked for."""
    for size in (8, 32):
        bp = Blueprint()
        *_, [client] = quiet(timer_ram_multiclient, bp, 4, size)
        data, address, mode = client[7:10]
        ins, places = ([Button((0, 0, 0), "FFFFFF") for _ in bits[0]] for bits in (data, address))
        keep, go, store, load = (Button((0, 0, 0), "FFFFFF") for _ in range(4))
        connect(ins, data[0][:, 3]), connect(places, address[0][:, 2]), connect(keep, data[1]), connect(go, address[1])
        for button in (store, load):
            connect(button, [mode[1], mode[0][1, 2]])
        connect(load, mode[0][0, 2])
        bp.add(ins, places, keep, go, store, load)
        sim, wrong, tick = LogicSimulator(bp, placed=True), Counter(), 100
        for late in (0, 1, 2):          # ticks from the address to the request: parser_ai.py leaves 0, and the CPU 1
            for phase in range(size):
                for place, value in ((3, 9), (5, 6), (3, None)):
                    tick += size + 20
                    if value is None:   # with 6 in the register of its data
                        tick += (phase - tick) % size
                    for buttons, bits in ((places, place), (ins, value or 0)):
                        for bit, button in enumerate(buttons):
                            if bits >> bit & 1:
                                sim.press(button, tick)
                    sim.press(go, tick)
                    if value is not None:
                        sim.press(keep, tick)
                    sim.press(load if value is None else store, tick + late)
                sim.run(until=tick + size + 19)
                wrong[late] += number(sim, data[0][:, 1]) != 9
        check(not any(wrong.values()), f"{size} words: wrong reads, by the ticks before the request: {dict(wrong)}")


def second_chance(frames, order):
    """The page table that the cache has to have after going to each page: [(pages, whether each one was used, the
    pointer, how many have been missing)]."""
    pages, used, pointer, missing, states = [*range(frames)], [False] * frames, 0, 0, []
    for page in order:
        if page not in pages:
            while used[pointer]:
                used[pointer] = False
                pointer = (pointer + 1) % frames
            pages[pointer] = page
            missing += 1
        used[pages.index(page)] = True
        states.append(([*zip(pages, used)], pointer, missing))
    return states


# Copies a program from the ROM to the timer memory, and jumps to it. The program adds up a table that it writes there
LOADER = """
    SET r1, program
copy:
    LOAD r4, r1
    ADD r1, TRAM, r2
    STORE r4, r2
    ADD r1, 1, r1
    SUB r1, end, r4         # C while r1 is before the end
    JC copy
    JUMP TRAM+program
program:
    SET r1, TRAM+64
write:
    STORE r1, r1
    ADD r1, 1, r1
    SUB r1, TRAM+100, r4
    JC write
add:
    SUB r1, 1, r1
    LOAD r4, r1
    ADD r5, r4, r5
    SUB r1, TRAM+65, r4     # C when r1 is the first one
    JC done
    JUMP add
done:
    HALT
end:
"""


def test_cache():
    """The timer memory with a cache: which pages it keeps, random programs in its smallest sizes, with the gates
    starting in disorder and pressing the button several times, and a program that runs from it."""
    for frames, words, tram in ((2, 2, 16), (4, 4, 128), (8, 4, 128), (4, 8, 512)):
        label, rng = f"{frames} pages of {words} out of {tram} words", random.Random(frames)
        often = rng.sample(range(tram // words), frames + 1)
        order = [rng.choice(often) if rng.random() < 0.8 else rng.randrange(tram // words) for _ in range(100)]
        source = [f"SET r{k}, {rng.randrange(256, 65536)}" for k in range(2, 8)]
        for page in order:
            source.append(f"{rng.choice(['LOAD r1', f'STORE r{rng.randrange(2, 8)}'])}, "
                          f"TRAM+{page * words + rng.randrange(words)}")
        bp = Blueprint()
        cpu = quiet(von_neumann_cpu, bp, "\n".join(source), screen=None, tram_words=tram, cache=(frames, words))
        sim, states, missing, waited, fetches = LogicSimulator(bp, placed=True), [], 0, False, 0
        sim.press(cpu.start_button, 5)
        emulator = CpuEmulator(cpu.program, 32, tram)
        while not emulator.halted and sim.tick < 100_000:
            sim.run(until=sim.tick + 1)
            waits = sim.out[cpu.tram.busy.controller.id]
            missing, waited = missing + (waits and not waited), waits
            if sim.out[cpu.fetch.controller.id]:
                if fetches > 12 and fetches % 2 == 0:  # two words for each instruction: there is an EXT before it
                    states.append((page_table(sim, cpu.tram), number(sim, cpu.tram.pointer), missing))
                fetches += 1
                emulator.step()
        check(tram_contents(sim, cpu, sim.tick) == emulator.tram, f"{label}: it doesn't have what was stored")
        check(number(sim, cpu.registers[1]) == emulator.registers[1], f"{label}: the last word that it read")
        want = second_chance(frames, order)
        wrong = next((k for k, (state, right) in enumerate(zip(states, want)) if state != right), len(states))
        check(states == want, f"{label}: after {wrong} accesses {states[wrong:wrong + 1]}, not {want[wrong:wrong + 1]}")
        check(20 < missing < 90, f"{label}: {missing} pages were missing, so this doesn't try much")

    count = Counter()
    for seed in range(60):
        rng = random.Random(seed)
        (presses, start), cache = rng.choice(STARTS), (rng.choice([2, 4, 8]), rng.choice([2, 4, 8]))
        while True:  # one that stores several words in the timer memory
            words = random_words(rng, rng.choice([60, 140]), True, (ROM, RAM, RAM, BCD, TRAM, TRAM, TRAM, TRAM))
            emulator = Traced(Program(words), 32, 8 * cache[1], (1, 1))
            if emulator.run(150) and sum(address >= TRAM for address, _ in emulator.stores) > 3:
                break
        differs, emulator = follow(Program(words), tram=8 * cache[1], cache=cache, presses=presses, start=start,
                                   load=rng.choice([0, 60]), seed=seed, limit=200)
        if emulator.ran_pushed:
            continue
        check(differs is None, f"seed {seed}, cache {cache}, {presses}: {differs}")
        count["programs"] += 1
        count["instructions"] += emulator.steps
    check(count["programs"] > 50, f"few programs: {count}")
    print(f"  {count['programs']} programs, {count['instructions']} instructions")

    differs, emulator = follow(LOADER, tram=128, cache=(4, 8), limit=1000)
    check(differs is None and emulator.registers[5] == sum(range(TRAM + 64, TRAM + 100)) % 65536,
          f"a program in the timer memory: {differs}, {emulator.registers}")
    for cache, most in ((None, 200), ((4, 8), 16)):
        bp = Blueprint()
        cpu = quiet(von_neumann_cpu, bp, LOADER, screen=None, tram_words=128, cache=cache)
        sim, there, emulator = LogicSimulator(bp, placed=True), [], CpuEmulator(cpu.program, 32, 128)
        sim.press(cpu.start_button, 5)
        while not emulator.halted and sim.tick < 50_000:
            sim.run(until=sim.tick + 1)
            if sim.out[cpu.fetch.controller.id]:
                there += [sim.tick] * (emulator.pc >= TRAM)
                emulator.step()
        each = (there[-1] - there[0]) / (len(there) - 1) if len(there) > 30 else None
        check(each and 12 < each < most, f"cache {cache}: {each} ticks for each instruction in the timer memory")


def test_decimal():
    """BCD and BIN: the digits of some numbers and their characters, the numbers of some digits, and random programs that
    use them all the time, with the gates starting in disorder and pressing the button several times."""
    places = [f"BCD+{more}{k}" for more in ("", "'0'+", "' '+") for k in reversed(range(5))]
    for n in (0, 7, 10, 305, 2026, 40302, 65535):
        source = [f"SET r1, {n}\nSTORE r1, BIN"]
        source += [f"LOAD r1, {place}\nSTORE r1, RAM+{k}" for k, place in enumerate([*places, "BCD+5", "BIN"])]
        differs, emulator = follow("\n".join(source))
        found = emulator.ram[:15]
        check(differs is None, f"{n}: {differs}")
        check(found[:5] == [int(digit) for digit in f"{n:05}"] and bytes(found[5:]) == f"{n:05}{n:5}".encode(),
              f"the digits of {n}: {found}")
        check(emulator.ram[15:17] == [0, n], f"after the digits of {n}: {emulator.ram[15:17]}")
    source = "\n".join(f"SET r1, {ord(digit)}\nSTORE r1, BCD+{k}" for k, digit in enumerate(reversed("61234")))
    differs, emulator = follow(f"{source}\nLOAD r2, BIN\nSET r1, 15\nSTORE r1, BCD+4\nLOAD r3, BIN\nLOAD r4, BCD+4")
    check(differs is None, f"a number made of digits: {differs}")
    check(emulator.registers[2:5] == [61234, 151234 % 65536, 15], f"a number made of digits: {emulator.registers}")

    count = Counter()
    for seed in range(60):
        rng = random.Random(seed)
        presses, start = rng.choice(STARTS)
        while True:  # one that uses them several times
            words = random_words(rng, rng.choice([60, 140]), True, (BCD, BCD, BCD, BCD, RAM))
            emulator = Traced(Program(words), 32, 0, (1, 1))
            if emulator.run(150) and sum(address >> 12 == BCD >> 12 for address, _ in emulator.stores) > 3:
                break
        differs, emulator = follow(Program(words), presses=presses, start=start, load=rng.choice([0, 60]), seed=seed,
                                   limit=200)
        if emulator.ran_pushed:
            continue
        check(differs is None, f"seed {seed}, {presses}: {differs}")
        count["programs"] += 1
        count["instructions"] += emulator.steps
        count["to digits"] += sum(address & 0xF008 == BIN for address, _ in emulator.stores)
        count["to numbers"] += emulator.made_numbers
    check(count["programs"] > 50 and count["to digits"] > 50 and count["to numbers"] > 20, f"few programs: {count}")
    print(f"  {count['programs']} programs, {count['instructions']} instructions")


def test_devices():
    """The two devices of the README: some switches to read, and a register to store in."""
    source = "loop: LOAD r1, 0x3000\nADD r1, r1, r1\nSTORE r1, 0x4000\nLOAD r2, 0x4000\nADD r3, r2, r3\nJUMP loop"
    for tram_words, cache in ((0, None), (8, None), (64, (4, 8))):
        bp = Blueprint()
        cpu = quiet(von_neumann_cpu, bp, source, screen=None, tram_words=tram_words, cache=cache)
        switches = [Switch((20 + bit, -5, 0), "222222") for bit in range(8)]
        reads, _ = select_device(bp, cpu, 0x3000, (20, 0, 0))
        ands = [LogicGate((20 + bit, 3, 0), "000000", "and") for bit in range(8)]
        connect(reads, ands), connect(switches, ands), connect(ands, cpu.bus)
        _, writes = select_device(bp, cpu, 0x4000, (30, 0, 0))
        kept, write = register(bp, 16, pos=(30, 6, 0), OE=False)
        late = [Timer((30 + bit, 3, 0), "000000", (0, 1)) for bit in range(16)]
        connect(cpu.late_bus, late), connect(late, kept[:, -1]), connect(writes, write)
        bp.add(switches, ands, late)
        sim, tick = LogicSimulator(bp, placed=True), 300
        sim.press(cpu.start_button, 5)
        for value in (0, 1, 255, 0xA5, 0x5A, 0):
            for bit, switch in enumerate(switches):
                sim.set_input(switch, bool(value >> bit & 1), tick)
            tick += 200  # two rounds of the program
            sim.run(until=tick)
            stored = number(sim, kept[:, 0])
            check(stored == 2 * value, f"with {value} in the switches, it stores {stored}")
        check(number(sim, cpu.registers[3]) == 0, "what isn't there reads 0")
        for start in (0, 0x1000, 0x3001, 0x7000, 0x10000, *[0x8000, 0xF000] * bool(tram_words)):
            try:
                select_device(Blueprint(), cpu, start, (0, 0, 0))
                check(False, f"a device at {start:#x}")
            except ValueError:
                pass


# ---------------------------------------------------------------------------
# Parts
# ---------------------------------------------------------------------------

def test_buses():
    """The address bus repeats a tick later what was on the bus if it was an address, and nothing else. And each gate of
    `control` does what its name says, a few ticks later, and just when it is on."""
    source = "\n".join(f"SET r{k}, {k * 9001 % 65536}\nMOVE r{k}, r{k % 7 + 1}" for k in range(1, 8)) + """
        SET r0, 3
        MOVE r0, r2
        PUSH r1
        CALL next
        ADD r3, 0x7000, r5
        SUB r3, r4, r5
        JC near
        HALT
    near:
        STORE r5, TRAM+3
        LOAD r6, TRAM+3
        STORE r6, SCREEN+2
        LOAD r7, near
        SUB r7, 1, r7
        HALT
    next:
        POP r6
        PUSH r6
        RET"""
    for options in ({}, {"cache": None, "bcd": False}, {"screen": None, "tram_words": 0, "ram_words": 8}):
        bp = Blueprint()
        cpu = quiet(von_neumann_cpu, bp, source, **options)
        sim = LogicSimulator(bp, placed=True)
        sim.press(cpu.start_button, 20)
        seen = {name: [] for name in ("bus", "late", "address", "PC", "IR", *(f"r{k}" for k in range(8)), *cpu.control)}
        for tick in range(1500):
            sim.run(until=tick)
            for name, bits in zip(seen, (cpu.bus, cpu.late_bus, cpu.address, cpu.pc, cpu.ir, *cpu.registers)):
                seen[name].append(number(sim, bits))
            for name, gate in cpu.control.items():
                seen[name].append(sim.out[gate.controller.id])
        bus, wrong = seen["bus"], Counter()
        for t in range(10, 1490):
            wrong["address"] += seen["address"][t + 1] != (bus[t] if seen["READ"][t] or seen["WRITE"][t] else 0)
            for name in ("PC", "IR", *(f"r{k}" for k in range(8))):
                held, mask = seen[name], 0xFFF if name in ("PC", "IR") else 0xFFFF  # a jump only changes the lower ones
                if name != "IR" and seen[f"{name} OUT"][t]:
                    wrong[f"{name} OUT"] += bus[t + 2] & held[t] != held[t]
                if seen[f"{name} IN"][t]:
                    wrong[f"{name} IN"] += (held[t + 2] ^ seen["late" if name == "PC" else "bus"][t - 1]) & mask != 0
            for name, move, late in (("PC", 1, 0), ("r0", 1, 0), ("r0", -1, 1)):
                if seen[f"{name} {move:+}".replace("+", "+ ").replace("-", "- ")][t]:
                    wrong[f"{name} {move:+}"] += seen[name][t + 2 + late] != (seen[name][t + late] + move) % 65536
            if seen["ADDER"][t]:  # the first number was on the bus 6 ticks before, and the second one, 5
                wrong["ADDER"] += bus[t + 2] != (bus[t - 6] + (-1 if seen["SUB"][t - 5] else 1) * bus[t - 5]) % 65536
        check(not +wrong, f"{options}: ticks when a gate doesn't do what it says: {dict(+wrong)}")
        check(cpu.control["READ"] is cpu.read and cpu.control["WRITE"] is cpu.write, f"{options}: READ and WRITE")
        check(all(any(seen[name]) for name in cpu.control), f"{options}: a gate of `control` is never on")
        check(not any(seen[name][t] for name in cpu.control for t in (10, 1499)), f"{options}: `control` with it stopped")


def test_layout():
    """Each gate of the panel has its own block, in order, with the button on `start` and the rest behind."""
    for options in ({}, {"doglitchweld": False}, {"screen": None, "tram_words": 0, "bcd": False, "pos": (5, -3, 2)},
                    {"screen": (8, 1), "tram_words": 512, "ram_words": 8, "doglitchweld": False, "pos": (-4, 7, 1)},
                    {"screen": (20, 4), "charset": "0123456789", "switches": False, "module": "green"},
                    {"screen": None, "cache": None, "doglitchweld": False}, {"screen": None, "cache": (2, 2)}):
        label, bp = str(options), Blueprint()
        cpu = quiet(von_neumann_cpu, bp, HELLO, **options)
        parts, pos = bp.bodies[0].childs, check_pos(options.get("pos", (0, 0, 0)))
        check(sorted(map(id, parts)) == sorted(map(id, cpu.parts)), f"{label}: `parts` has what it added")
        filled = Counter(cell for part in parts if not isinstance(part, SIGNS) for cell in cells_of(part))
        welded = options.get("doglitchweld", True)
        rows = [cpu.bus, *[cpu.address] * (not welded), cpu.pc, *[cpu.ir] * (not welded), *cpu.registers]
        for z, bits in enumerate(reversed(rows)):
            places = [{(pos.x + 15 - bit, pos.y, pos.z + z)} for bit in range(len(bits))]
            check([cells_of(gate) for gate in bits] == places, f"{label}: row {z} of the panel")
        if welded:
            side = {(16, 9): cpu.read, (16, 8): cpu.write, (16, 7): cpu.carry, (16, 0): cpu.start}
        else:
            side = {(x, z): cpu.control[name] for x, z, name in (
                (16, 11, "READ"), (17, 11, "WRITE"), (16, 9, "PC OUT"), (17, 9, "PC IN"), (17, 8, "IR IN"),
                *((16, 7 - k, f"r{k} OUT") for k in range(8)), *((17, 7 - k, f"r{k} IN") for k in range(8)),
                (18, 7, "PC + 1"), (18, 6, "r0 + 1"), (18, 5, "r0 - 1"), (18, 4, "ADDER"), (18, 3, "SUB"))}
            check(len(side) == len(cpu.control), f"{label}: {len(cpu.control)} gates in `control`")
            side |= {(18, 2): cpu.carry, (18, 0): cpu.start}
            empty = {(pos.x + x, pos.y, pos.z + z) for x, z in ((16, 10), (17, 10), *((k, 8) for k in range(4)), (16, 8))}
            blocks = [part for part in parts if isinstance(part, PlasticBlock) and cells_of(part) & empty]
            check(set().union(*map(cells_of, blocks)) == empty, f"{label}: blocks where the panel has no gate")
        check(all(cells_of(gate) == {(pos.x + x, pos.y, pos.z + z)} for (x, z), gate in side.items()),
              f"{label}: the right side of the panel")
        check(all(filled[cell] == 1 for row in [*rows, side.values()] for gate in row for cell in cells_of(gate)),
              f"{label}: something shares a block of the panel")
        shared = {cell for cell, count in filled.items() if count > 1}
        if welded:
            own = {(pos.x + 8, pos.y + 1, pos.z + 5 + k) for k in range(2)}  # the second one, just for Timers
            check(own <= shared and len(shared) == 2 + bool(cpu.screen), f"{label}: parts together in {sorted(shared)}")
        else:
            check(not shared, f"{label}: {len(shared)} blocks with several parts")
        check(min(z for _, _, z in filled) == pos.z, f"{label}: it goes under its position")
        if options.get("switches", True):
            [target] = cpu.start_button.controller.controllers
            check(mounted(cpu.start_button, cpu.start), f"{label}: the button isn't on the front of `start`")
            check(target.id == cpu.start.controller.id, f"{label}: the button isn't connected to `start`")
        else:
            check(not cpu.start_button and not any(isinstance(part, Button) for part in parts), f"{label}: a button")


def room(sign, lines, font):
    """The px that are left between some lines of text and the nearest side of their sign. The game centers them without
    counting their blanks, which so take them to the right."""
    left = max(sum(WIDTHS[char] for char in line if char != " ") for line in lines) / 2
    right = max(sum(WIDTHS[char] for char in line) for line in lines) - left
    return sign._box.x / 2 / PX_BLOCKS[font] - max(left, right)


def test_labels():
    """With the logic on the ground, each group of gates has a sign right in front of it, with a title and a text that
    fit in it, and each row of the panel has its name beside it."""
    titles = ["START", "FETCH", "IR", "REGISTERS A AND B", "NUMBER", "LONG NUMBER", "REGISTER D", "MOVE AND SET",
              "ADD AND SUB", "LOAD", "STORE", "PUSH", "POP AND RET", "CALL", "JUMP AND JC", "EXT", "BUS",
              *(f"r{k}" for k in range(8)), "r0 + 1", "r0 - 1", "PC", "PC 12-15", "PC + 1", "C", "ROM 0x0000",
              "RAM ACCESS", "RAM 0x1000", "ADDER"]
    tram, screen = ["TRAM 0x8000", "TRAM ACCESS"], ["SCREEN 0x2000", "SCREEN ACCESS", "SCREEN"]
    cache = ["TRAM 0x8000", "TRAM ADDRESS", "TRAM DATA", "TRAM CLOCK", "PAGE TABLE", "CACHE ACCESS", "PAGE FAULT",
             "SECOND CHANCE", "CACHE"]
    bcd = ["BCD 0x7000", "BCD ACCESS", "BINARY TO BCD", "BCD TO BINARY"]
    for source, options, more in ((HELLO, {}, cache + screen + bcd),
                                  (HELLO, {"screen": None, "tram_words": 0, "ram_words": 8, "bcd": False}, []),
                                  (HELLO, {"screen": (20, 4), "tram_words": 512, "ram_words": 128, "pos": (3, 5, 2),
                                           "cache": None}, tram + screen + bcd),
                                  (HELLO, {"screen": None, "cache": (2, 2)}, cache + bcd),
                                  (HELLO, {"tram_words": 16384, "cache": (8, 8)}, cache + screen + bcd),
                                  (".word 1\n" * 300, {"screen": None, "cache": None},
                                   [*tram, *bcd, "ROM 0x0080", "ROM 0x0100"])):
        label, bp, pos = str(options), Blueprint(), check_pos(options.get("pos", (0, 0, 0)))
        cpu = quiet(von_neumann_cpu, bp, source, doglitchweld=False, **options)
        parts = bp.bodies[0].childs
        filled = {cell for part in parts if not isinstance(part, SIGNS) for cell in cells_of(part)}
        large = [part for part in parts if isinstance(part, LargeDigitalSign)]
        check(sorted(sign.text.strip() for sign in large[::2]) == sorted(titles + more),
              f"{label}: titles {[sign.text.strip() for sign in large[::2]]}")
        taken, front = set(), {}
        for title, text in zip(large[::2], large[1::2]):
            cells, name = cells_of(title), title.text.strip()
            check(cells == cells_of(text) and not cells & (filled | taken), f"{label}: {name} is over something")
            taken |= cells
            behind = -1 if name == "SCREEN" else 1  # that one is to be read from the back
            check(title.zaxis == text.zaxis == (2 if name == "SCREEN" else -2), f"{label}: {name} faces the other way")
            check(any((x, y + behind, z) in filled for x, y, z in cells), f"{label}: {name} doesn't touch its gates")
            lines = text.text.strip().split("\n")
            check(title.text == name + "\n" and room(title, [name], "normal") > 5, f"{label}: the title {name}")
            check(text.text.startswith("\n") and len(lines) < 3 and room(text, lines, "small") > 5, f"{label}: {lines}")
            check(len(text.text) - len(text.text.rstrip()) > 9, f"{label}: the text of {name} gets the normal font")
            if name != "SCREEN":
                front.setdefault(min(cells)[1], []).append((min(cells)[0], name))

        # Whose each gate is: of the last sign to its left, in the row right in front of it. One of the adder is as far
        # to the front as its sign
        gates = Counter()
        for part in parts:
            x, y, _ = min(cells_of(part))
            if y >= min(front) and not isinstance(part, SIGNS):
                row = front[max(place for place in front if place <= y)]
                gates[max((place, name) for place, name in row if place <= x)[1]] += 1
        want = {**{f"r{k}": 3 * 16 for k in range(8)}, "PC": 3 * 12, "PC 12-15": 3 * 4 + 2, "C": 3,
                "MOVE AND SET": 2, "PUSH": 4, "RAM 0x1000": 48 * len(cpu.ram)}
        check(all(gates[name] == count for name, count in want.items()), f"{label}: gates {gates}")
        check(len(gates) == len(titles + more) - ("SCREEN" in more), f"{label}: a sign without gates")

        names = {part.text.strip(): part for part in parts  # those of the screen are higher
                 if isinstance(part, SmallDigitalSign) and part.pos.z < pos.z + 12}
        rows = {name: (-3, 11 - k) for k, name in enumerate(["BUS", "ADDR", "PC", "IR", *(f"r{k}" for k in range(8))])}
        rows |= {"READ": (18, 11), "WRITE": (18, 10), "OUT": (18, 9), "IN": (18, 8), "PC + 1": (19, 7), "r0 + 1": (19, 6),
                 "r0 - 1": (19, 5), "ADDER": (19, 4), "SUB": (19, 3), "C": (19, 2), "START": (19, 0)}
        check(names.keys() == rows.keys(), f"{label}: names of the panel {list(names)}")
        check(not filled & set().union(*map(cells_of, names.values())), f"{label}: a name of the panel over something")
        for name, (x, z) in rows.items():
            place = min(cells_of(names[name]))
            check(place == (pos.x + x, pos.y, pos.z + z - z % 2), f"{label}: the sign of {name} is at {place}")
            check(names[name].text == (name + "\n" if z % 2 else "\n" + name), f"{label}: {name} is beside another row")
            check(room(names[name], [name], "normal") > 5, f"{label}: {name} doesn't fit")

        plain = Blueprint()
        quiet(von_neumann_cpu, plain, source, doglitchweld=False, labels=False, **options)
        check(len(plain.bodies[0].childs) == len(parts) - len(large) - len(names), f"{label}: signs without labels")


def test_limits():
    """Sizes that it doesn't have give an error, and with the largest ones no gate has too many connections."""
    for options in ({"ram_words": 20}, {"ram_words": 4}, {"ram_words": 256}, {"tram_words": 32}, {"tram_words": 96},
                    {"tram_words": 32768}, {"cache": (3, 4)}, {"cache": (4, 16)}, {"cache": (1, 8)},
                    {"cache": (4, 4), "tram_words": 16384}, {"cache": None, "tram_words": 4},
                    {"cache": None, "tram_words": 96}, {"cache": None, "tram_words": 1024}):
        try:
            von_neumann_cpu(Blueprint(), "HALT", **options)
            check(False, f"{options} gives no error")
        except ValueError:
            pass
    check(quiet(von_neumann_cpu, Blueprint(), "HALT", tram_words=0).tram is None, "a cache without a timer memory")
    parts = [len(quiet(von_neumann_cpu, Blueprint(), "HALT", bcd=bcd).parts) for bcd in (True, False)]
    check(parts[0] - parts[1] == 337, f"BCD takes {parts[0] - parts[1]} parts")
    source = "JUMP last\n" + ".word 0xFFFF\n" * 4090 + "last: SET r1, 5\nSTORE r1, RAM"
    for options in ({"tram_words": 0}, {"tram_words": 16384, "cache": (8, 8)}, {"tram_words": 512, "cache": None}):
        bp = Blueprint()
        cpu = quiet(von_neumann_cpu, bp, source, ram_words=128, screen=(20, 4), **options)
        wires = [part.controller.controllers or [] for part in bp.bodies[0].childs if hasattr(part, "controller")]
        ins, outs = Counter(target.id for targets in wires for target in targets), max(map(len, wires))
        check(max(ins.values()) <= 255 and outs <= 255,
              f"{options}: a gate with {max(ins.values())} inputs, or {outs} outputs")
        sim = LogicSimulator(bp, placed=True)
        sim.press(cpu.start_button, 5)
        sim.run(until=200)
        check(number(sim, cpu.ram[0]) == 5, f"{options}: the largest program doesn't run")


# ---------------------------------------------------------------------------
# The guide
# ---------------------------------------------------------------------------

def test_guide():
    """The programs of docs/cpu_assembler.md show what it says, and its tables are right."""
    guide = (Path(__file__).parent / "docs" / "cpu_assembler.md").read_text(encoding="utf-8")

    def table(titles):
        """The cells of each row of the table with those titles."""
        lines = guide.split(f"{titles}\n")[1].split("\n")[1:]
        return [[cell.strip() for cell in line[1:-1].split("|")] for line in takewhile(bool, lines)]

    def quoted(text):
        return re.findall("`(.+?)`", text)

    def result(source, *numbers):
        """The registers after running some code with those numbers in r1, r2..."""
        emulator = CpuEmulator(assemble("\n".join(f"SET r{k}, {n}" for k, n in enumerate(numbers, 1)) + f"\n{source}"))
        emulator.run()
        return emulator.registers

    programs = 0
    blocks = re.findall(r"^```(\w+)\n(.*?)^```$", guide, re.S | re.M)
    for (kind, source), (after, shown) in zip(blocks, blocks[1:]):
        if kind == "gas" and after != "text":  # a piece of a program
            assemble(f"{source}\nthere:")
        elif kind == "gas":
            programs += 1
            differs, emulator = follow(source, tram=64, cache=(4, 8), screen=(16, 2), limit=1000)
            check(differs is None, f"program {programs} of the guide: {differs}")
            check(emulator.halted and emulator.text() == "\n".join(re.findall(r"\|(.*)\|", shown)),
                  f"program {programs} of the guide shows {emulator.text()!r}")
    check(programs == 3, f"{programs} programs in the guide")

    # What the pieces do
    pieces = {source.split(":")[0]: source for kind, source in blocks if kind == "gas"}
    for r1, r2 in ((0, 0), (7, 6), (300, 217), (65535, 65535), (1, 65535)):
        found = result(f"CALL multiply\nHALT\n{pieces['multiply']}", r1, r2)
        check(found[3] == r1 * r2 & 0xFFFF, f"multiply: {r1} * {r2} = {found[3]}")
    for r1, r2 in ((0, 5), (4, 5), (5, 5), (65535, 1000), (40000, 33000)):
        found = result(f"CALL divide\nHALT\n{pieces['divide']}", r1, r2)
        check((found[3], found[1]) == divmod(r1, r2), f"divide: {r1} / {r2} = {found[3]}, and {found[1]} left")
    of_a_text = next(source for _, source in blocks if ".asciiz \" 2026\"" in source)
    for text in (" 2026", "    0", "65535", "00042"):
        found = result(of_a_text.replace(" 2026", text))
        check(found[1] == int(text), f"the number of the text {text!r} is {found[1]}")
    for _, code in table("| to... | write |"):
        assemble("\n".join(quoted(code)))

    for condition, code in table("| if | write |"):
        condition = condition.replace("`", "").translate({ord("="): "==", ord("≠"): "!=", ord("≥"): ">="})
        for r1, r2 in product((0, 1, 9, 10, 11, 0x7FFF, 0x8000, 0xFFFF), repeat=2):
            emulator = CpuEmulator(assemble("\n".join([f"SET r1, {r1}\nSET r2, {r2}", *quoted(code), "HALT",
                                                      "there: SET r3, 1"])))
            emulator.run()
            check(emulator.registers[3] == eval(condition), f"{condition} with {r1} and {r2}")

    for example, _, ticks in table("| instruction | what it does | ticks |"):
        if ticks:
            emulator = CpuEmulator(assemble(re.sub("value|address|label", "x", example.strip("`")) + "\nx:"))
            emulator.step()
            check(emulator.ticks == int(ticks), f"{example} takes {emulator.ticks} ticks")

    for there, here in table("| there | here |"):
        for example in quoted(there):
            theirs, ours = (assemble(re.sub("value|address|position", "7", text)).words
                            for text in (example, *quoted(here)))
            check(theirs == ours, f"{example} is not {here}")

    # Where each jump goes from the ROM, and from copies of it in the RAM and in the timer memory
    for examples, coded, where, ticks in table("| with `label` at `0x0025` | words | where it goes | ticks |"):
        for example, words in zip(quoted(examples), quoted(coded)):
            size = len(words.split())
            program = assemble(f"{example}\n.word {'0, ' * (0x24 - size)}0\nlabel:")
            check(words == " ".join(f"{word:04X}" for word in program.words[:size]), f"the words of {example}")
            goes = []
            for device in (ROM, RAM, TRAM):
                emulator = CpuEmulator(program, 64, 64)
                emulator.ram[:0x25] = emulator.tram[:0x25] = program.words[:0x25]
                emulator.pc, emulator.carry = device, True
                emulator.registers[:2] = 0x30, 0x8021
                emulator.ram[0x2F] = 0x8021  # the last word of the stack
                for _ in range(size):
                    emulator.step()
                goes.append(emulator.pc)
            said = [int(address, 16) for address in re.findall("`(0x.+?)`", where)] or [0x8021]
            check(goes == (said if len(said) > 1 else said * 3), f"{example} goes to {goes}")
            check(emulator.ticks == int(ticks), f"{example} takes {emulator.ticks} ticks")


if __name__ == "__main__":
    for test in (test_words, test_emulator, test_programs, test_random, test_start, test_timer_memory, test_cache,
                 test_decimal, test_buses, test_devices, test_layout, test_labels, test_limits, test_guide):
        before = len(FAILED)
        test()
        print(f"{test.__name__}: {'OK' if len(FAILED) == before else 'FAILED'}")
    print("ALL OK" if not FAILED else f"{len(FAILED)} FAILED")
