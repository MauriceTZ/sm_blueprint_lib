"""Test blueprints for sm.binary_to_bcd and sm.bcd_to_binary, that go from a number to its decimal digits and back.

Run it from the repository root:
    python demo_bcd.py              -> blueprints "Binary to BCD" and "BCD to binary", with numbers of 16 bits
    python demo_bcd.py --bits 8     -> the same ones with another size, from 1 to 32
The blueprints are saved into Scrap Mechanic's blueprint folder (found through Steam); if they exist they are
overwritten. If the folder can't be found, they are written to json files instead. Before that, some numbers go through
each circuit in a simulation.

"Binary to BCD": make a number with the switches, the highest bit on the left, and press the button on their right. In a
second (2 ticks per bit) the gates over the switches have its digits, 4 bits each, and the signs show them.

"BCD to binary": here the switches are for the digits, 4 for each one. When you press the button, the gates over them get
the number (3 ticks per bit). To see it in decimal, another converter gives its digits to the signs: they have to be the
ones of the switches, unless the number doesn't fit in the bits. With 16 of them, up to 65535 does.

The gate over the button turns on for a tick when the result is there.
"""
import argparse
import random

from demo_cpu import number, save
from src.sm_blueprint_lib import *
from src.sm_blueprint_lib.utils import _mounted


def display(bp, digits, pos):
    """Shows digits on Small signs, side by side from `pos`, a digit every 4 blocks. A sign for each value, all of them in
    one spot, is on while its digit has it. Returns the gates that turn them on, [digit][value]."""
    shown = []
    for k, bits in enumerate(digits):
        back = max(part.pos.y for part in bp.bodies[0].childs) + 1
        lines, values = decoder(bp, 10, (0, back, 0), with_enable=False)
        connect(bits, lines[:, 0])
        connect(bits, lines[:, 1])
        for value, gate in enumerate(values):
            sign = SmallDigitalSign(pos + (4 * (len(digits) - 1 - k), 1, 0), "FFFFFF", str(value))
            sign.controller.active = False
            connect(gate, sign)
            bp.add(sign)
        shown.append(values)
    return shown


def build(name, bits):
    """The blueprint, its converter, the switches of its input, the button, and what the signs show."""
    bp, pos = Blueprint(), Pos(0, 0, 0)
    made = (binary_to_bcd if name == "Binary to BCD" else bcd_to_binary)(bp, bits, pos)
    given = list(made.number if name == "Binary to BCD" else made.digits.flat)
    switches = [_mounted(Switch, gate, gate.color) for gate in given]
    button = _mounted(Button, made.start, "FFFFFF")
    connect(switches, given)
    connect(button, made.start)
    bp.add(switches, button)
    digits = made.digits
    if name == "BCD to binary":
        back = binary_to_bcd(bp, bits, pos + (0, max(part.pos.y for part in made.parts), 0),
                             precreated_inputs=made.number)
        connect(made.done, back.start)
        digits = back.digits
        bp.add(PlasticBlock(pos + (0, 0, 1), "222222", (made.digits.size - bits, 1, 1)))  # for the signs to stand on
    return bp, made, switches, button, display(bp, digits, pos + (0, 0, 2))


def simulate(name, bp, made, switches, button, shown, bits):
    """Sets some numbers and presses the button, as in the game."""
    sim, rng = LogicSimulator(bp, placed=True), random.Random(1)
    for value in (2 ** bits - 1, *(rng.randrange(2 ** bits) for _ in range(9))):
        text = f"{value:0{len(shown)}}"
        inputs = value if name == "Binary to BCD" else int(text, 16)
        tick = sim.tick + 10
        for k, switch in enumerate(switches):
            sim.set_input(switch, bool(inputs >> k & 1), tick)
        sim.press(button, tick, 8)
        sim.run(until=tick + 3 * made.ticks + 10)
        seen = "".join(str(max(k for k, gate in enumerate(values) if sim.out[gate.controller.id]))
                       for values in reversed(shown))
        found = number(sim, made.number), int("".join(str(number(sim, digit)) for digit in reversed(made.digits)))
        assert seen == text and found == (value, value), f"with {value} the signs show {seen}, and the gates {found}"
    print(f"{name}: {bits} bits, {len(made.parts)} parts in the converter, {len(bp.bodies[0].childs)} with the switches "
          f"and the signs\n  simulated with 10 numbers: right, {made.ticks} ticks after the button")


def main():
    parser = argparse.ArgumentParser(description='Builds the blueprints "Binary to BCD" and "BCD to binary": converters '
                                                 'between numbers and decimal digits, with switches and signs.')
    parser.add_argument("--bits", type=int, default=16, metavar="N", choices=range(1, 33),
                        help="bits of the numbers, from 1 to 32 (default: %(default)s)")
    bits = parser.parse_args().bits
    for name in ("Binary to BCD", "BCD to binary"):
        built = build(name, bits)
        simulate(name, *built, bits)
        save(name, built[0])


if __name__ == "__main__":
    main()
