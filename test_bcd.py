"""Checks the converters between binary numbers and their decimal digits, without the game (python test_bcd.py)."""
import random
from collections import Counter

import demo_bcd
from src.sm_blueprint_lib import *
from src.sm_blueprint_lib.prebuilds.bcd import digits_of
from test_sign_character_screen import cells_of
from builtins import id  # the library's * import hides it with a module

FAILED = []


def check(ok, what):
    if not ok:
        FAILED.append(what)
        print("  FAILED:", what)


class Rig:
    """A converter with a Button on each of its inputs, in the simulator."""

    def __init__(self, function, bit_length, load=0, seed=0, **options):
        self.name = f"{function.__name__} of {bit_length} bits {options}"
        self.bp, self.to_bcd = Blueprint(), function is binary_to_bcd
        self.made = made = function(self.bp, bit_length, **options)
        self.bits = bit_length
        self.buttons = [Button((0, 0, 50), "FFFFFF") for _ in range(made.number.size if self.to_bcd else made.digits.size)]
        self.go = Button((0, 0, 50), "FFFFFF")
        connect(self.buttons, list(made.number if self.to_bcd else made.digits.flat))
        connect(self.go, made.start)
        self.bp.add(self.buttons, self.go)
        self.sim = LogicSimulator(self.bp, placed=True, load_ticks=load, seed=seed)
        self.tick = load + 10

    def shown(self, gates):
        return sum(self.sim.out[gate.controller.id] << bit for bit, gate in enumerate(gates))

    def convert(self, value, *, long=1, keep=False, gap=0):
        """What it gives for a number, or for a list of digits: a list of digits, or a number. None if `done` isn't on
        just when it should. long: how many ticks the button of `start` is on. keep: leave the inputs on until the next
        time, instead of just for the tick when it reads them. gap: ticks to wait before it, since the last `done`."""
        inputs = value if self.to_bcd else sum(digit << 4 * k for k, digit in enumerate(value))
        press = self.tick + gap
        read = press + (2 if self.to_bcd else 1)
        for bit, button in enumerate(self.buttons):
            on = bool(inputs >> bit & 1)
            self.sim.set_input(button, on and keep, press)
            if not keep:
                self.sim.press(button, read) if on else None
        self.sim.press(self.go, press, long)
        end = press + 1 + self.made.ticks
        history = self.sim.run(until=end, watch=[self.made.done])[self.made.done.controller.id]
        self.tick = end - 1  # so that `start` turns on, at the earliest, when `done` does
        if [tick for tick, on in history if on] != [end]:
            return None
        return [self.shown(digit) for digit in self.made.digits] if self.to_bcd else self.shown(self.made.number)


def digits(number, count):
    return [number // 10 ** k % 10 for k in range(count)]


def some_numbers(bits, count, seed=1):
    """All the numbers of that many bits, in disorder, or some of them, with the first ones and the last one."""
    rng = random.Random(seed)
    if 2 ** bits <= count:
        return rng.sample(range(2 ** bits), 2 ** bits)
    return [0, 1, 9, 10, 2 ** bits - 1, 2 ** bits // 2, *(rng.randrange(2 ** bits) for _ in range(count - 6))]


def test_numbers():
    """Every size gives the right digits and the right number, one right after another, whether it keeps them or not."""
    for bits in (*range(1, 13), 16, 20, 32, 64):
        for hold in (True, False):
            number, count = Rig(binary_to_bcd, bits, hold=hold), digits_of(bits)
            wrong = [n for n in some_numbers(bits, 300 if bits < 32 else 40) if number.convert(n) != digits(n, count)]
            check(not wrong, f"{number.name}: wrong with {len(wrong)} numbers: {wrong[:5]}")
            decimal = Rig(bcd_to_binary, bits, hold=hold)
            wrong = [n for n in some_numbers(bits, 300 if bits < 32 else 40) if decimal.convert(digits(n, count)) != n]
            check(not wrong, f"{decimal.name}: wrong with {len(wrong)} numbers: {wrong[:5]}")


def test_times():
    """What the documentation says of 16 bits: ticks and parts, with and without keeping the result."""
    for function, options, ticks, parts in ((binary_to_bcd, {}, 37, 177), (binary_to_bcd, {"hold": False}, 35, 135),
                                            (bcd_to_binary, {}, 52, 173), (bcd_to_binary, {"hold": False}, 52, 139)):
        made = function(Blueprint(), 16, **options)
        check((made.ticks, len(made.parts)) == (ticks, parts),
              f"{function.__name__} {options}: {made.ticks} ticks and {len(made.parts)} parts")


def test_start():
    """It doesn't matter how long `start` is on, nor when it turns on, nor the order in which the gates begin to work the
    first time that the game loads them."""
    rng = random.Random(7)
    for function in (binary_to_bcd, bcd_to_binary):
        for seed in range(12):
            hold = seed % 3 > 0
            rig = Rig(function, 16, load=rng.choice([0, 3, 60]), seed=seed, hold=hold)
            for _ in range(12):
                number, long, gap = rng.randrange(65536), rng.choice([1, 2, 5, 30]), rng.choice([0, 1, 2, 3, 50])
                given, wanted = (number, digits(number, 5)) if rig.to_bcd else (digits(number, 5), number)
                found = rig.convert(given, long=long, keep=rng.random() < 0.5, gap=gap)
                check(found == wanted, f"{rig.name}, seed {seed}: {given} gives {found}")
            before = rig.shown(rig.made.digits.flat if rig.to_bcd else rig.made.number)
            rig.sim.run(until=rig.tick + 500)
            after = rig.shown(rig.made.digits.flat if rig.to_bcd else rig.made.number)
            check(after == (before if hold else 0), f"{rig.name}: it doesn't keep what it says")
            changes = rig.sim.run(until=rig.tick + 600, watch=rig.made.parts)
            check(not any(changes.values()), f"{rig.name}: something goes on after it has finished")

    # If the world was loaded with something going round in the ring, on odd or even ticks, the next conversion ends it
    for odd in (0, 1):
        rig = Rig(binary_to_bcd, 16)
        shown = {id(gate) for gate in rig.made.digits.flat}
        ring = [part for part in rig.made.parts if part.color == "0000FF" and id(part) not in shown]
        rig.sim.press(ring[5], 5 + odd)
        rig.sim.run(until=100)
        goes_round = any(rig.sim.run(until=110, watch=ring).values())
        rig.tick = 120
        check(goes_round and rig.convert(40302) == [2, 0, 3, 0, 4], f"with something in the ring, {odd}: {goes_round}")


def test_any_digit():
    """From BCD to binary, digits from 10 to 15 count as those numbers, and what doesn't fit is left out, also of the
    next number, whenever it comes."""
    rng = random.Random(9)
    for bits, count in ((16, 5), (8, 5), (20, 3), (4, 1), (1, 1)):
        rig = Rig(bcd_to_binary, bits, digits=count)
        for given in [[15] * count, *([rng.randrange(16) for _ in range(count)] for _ in range(60))]:
            found, wanted = rig.convert(given, gap=rng.randrange(4)), sum(d * 10 ** k for k, d in enumerate(given)) % 2 ** bits
            check(found == wanted, f"{rig.name}: {given} gives {found}, not {wanted}")


def test_layout():
    """The gates to use are in a panel, the inputs at the bottom and the highest bit on the left, with the rest behind
    and a part per block."""
    for function in (binary_to_bcd, bcd_to_binary):
        for bits in (1, 8, 16, 32):
            for pos in ((0, 0, 0), (-3, 7, 2)):
                bp = Blueprint()
                made, label = function(bp, bits, pos), f"{function.__name__} of {bits} bits at {pos}"
                cells = [cell for part in made.parts for cell in cells_of(part)]
                check(len(set(cells)) == len(cells), f"{label}: parts in the same block")
                check(sorted(map(id, bp.bodies[0].childs)) == sorted(map(id, made.parts)), f"{label}: `parts`")
                x, y, z = pos
                wide = max(bits, made.digits.size)
                rows = [made.number, made.digits.flat][::1 if function is binary_to_bcd else -1]
                panel = [(gate, wide - 1 - k, row) for row, gates in enumerate(rows) for k, gate in enumerate(gates)]
                panel += [(made.start, wide, 0), (made.done, wide, 1)]
                check(all(cells_of(gate) == {(x + right, y, z + up)} for gate, right, up in panel), f"{label}: the panel")
                check(min(cell[1] for cell in cells) == y and sum(cell[1] == y for cell in cells) == len(panel)
                      and {cell[2] - z for cell in cells} <= {0, 1} and {cell[0] - x for cell in cells} <= {*range(wide + 1)},
                      f"{label}: something out of its box")


def test_given_gates():
    """It can take the number from gates that are already there, without moving them."""
    for function, count in ((binary_to_bcd, 16), (bcd_to_binary, 20)):
        bp = Blueprint()
        held, write = register(bp, count, pos=(0, 20, 0), OE=False)
        def look():
            return [(cells_of(gate), gate.color) for gate in held[:, 0]]
        before = look()
        made = function(bp, 16, precreated_inputs=held[:, 0])
        check(before == look(), f"{function.__name__} moves its inputs")
        parts = bp.bodies[0].childs
        check(len(set(map(id, parts))) == len(parts) == len(made.parts) + held.size + 1, f"{function.__name__}: its parts")
        keys = [Button((0, 0, 50), "FFFFFF") for _ in range(count)]
        store, go = Button((0, 0, 50), "FFFFFF"), Button((0, 0, 50), "FFFFFF")
        connect(keys, held[:, -1]), connect(store, write), connect(go, made.start)
        bp.add(keys, store, go)
        sim = LogicSimulator(bp, placed=True)
        for bit, key in enumerate(keys):
            if (40302 if count == 16 else 0x40302) >> bit & 1:
                sim.press(key, 10, 5)
        sim.press(store, 11), sim.press(go, 20)
        sim.run(until=21 + made.ticks)
        out = [sum(sim.out[gate.controller.id] << k for k, gate in enumerate(gates)) for gates in (*made.digits, made.number)]
        check(out[:5] == [2, 0, 3, 0, 4] if count == 16 else out[-1] == 40302, f"{function.__name__}: {out}")


def test_demo():
    """The blueprints of demo_bcd.py work, and are in one piece where only the signs of a digit are together."""
    for name in ("Binary to BCD", "BCD to binary"):
        for bits in (1, 8, 16, 32):
            bp, made, *rest = demo_bcd.build(name, bits)
            demo_bcd.simulate(name, bp, made, *rest, bits)
            signs = [part for part in bp.bodies[0].childs if isinstance(part, SmallDigitalSign)]
            filled = Counter(cell for part in bp.bodies[0].childs if part not in signs for cell in cells_of(part))
            shared = [cell for cell, count in filled.items() if count > 1]
            check(not shared, f"{name} of {bits} bits: parts together at {shared[:3]}")
            spots = {frozenset(cells_of(sign)) for sign in signs}
            check(len(signs) == 10 * len(spots) == 10 * len(made.digits) and not filled.keys() & set().union(*spots),
                  f"{name} of {bits} bits: {len(spots)} places for {len(signs)} signs")
            blocks = set(filled).union(*spots)
            seen, todo = set(), [next(iter(blocks))]
            while todo:
                x, y, z = cell = todo.pop()
                if cell in blocks and cell not in seen:
                    seen.add(cell)
                    todo += [(x + 1, y, z), (x - 1, y, z), (x, y + 1, z), (x, y - 1, z), (x, y, z + 1), (x, y, z - 1)]
            check(seen == blocks, f"{name} of {bits} bits: {len(blocks - seen)} blocks apart from the rest")


def test_limits():
    """The largest ones don't pass the connections of a gate, and what can't be gives an error."""
    for function in (binary_to_bcd, bcd_to_binary):
        rig = Rig(function, 128)
        parts = rig.made.parts
        ins = Counter(target.id for part in parts for target in part.controller.controllers or [])
        outs = max(len(part.controller.controllers or []) for part in parts)
        check(max(ins.values()) <= 255 and outs <= 255, f"{rig.name}: {max(ins.values())} inputs, {outs} outputs")
        number = 3 ** 80
        given, wanted = (number, digits(number, 39)) if rig.to_bcd else (digits(number, 39), number)
        check(rig.convert(given) == wanted, f"{rig.name}: wrong with 3 ** 80")
        for bits, options in ((0, {}), (129, {}), (16, {"precreated_inputs": []})):
            try:
                function(Blueprint(), bits, **options)
                check(False, f"{function.__name__} of {bits} bits {options} gives no error")
            except ValueError:
                pass
    try:
        bcd_to_binary(Blueprint(), 16, digits=0)
        check(False, "no digits, and no error")
    except ValueError:
        pass


if __name__ == "__main__":
    for test in (test_numbers, test_times, test_start, test_any_digit, test_layout, test_given_gates, test_demo,
                 test_limits):
        before = len(FAILED)
        test()
        print(f"{test.__name__}: {'OK' if len(FAILED) == before else 'FAILED'}")
    print("ALL OK" if not FAILED else f"{len(FAILED)} FAILED")
