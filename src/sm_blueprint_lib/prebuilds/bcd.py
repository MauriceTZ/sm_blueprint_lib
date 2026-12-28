"""Converters between binary numbers and their decimal digits (BCD, 4 bits per digit), with the double dabble algorithm:
the number is shifted a bit at a time, and all the digits are corrected at once on the way.

Everything is a pulse of one tick that goes round, so nothing has to keep the digits meanwhile. The logic of a digit is a
loop of gates that takes its 4 bits to the ones that they are after the next shift. The game removes two parts that are
connected to each other, so a loop needs three gates, or not to come back to the same digit.

Binary to BCD, 2 ticks per bit. A digit d becomes 2 * d plus the bit that comes from the digit on its right, or
2 * d - 10 and a bit for the one on its left if d is 5 or more. That is an XOR memory of two layers: 8 ANDs, and a gate
for each bit. In a loop of just two gates a digit would feed itself, so the digits move: each one goes to the logic of
the next one at every step, in a ring. As the number of steps is known, so is where each one ends. The bits of the number
enter from the highest one on, each through a Timer of its own, wherever the first digit is then.
At the last step the ring has to stop, or it would go on doubling the number: an input that all the ANDs share.

BCD to binary, 3 ticks per bit. A digit d becomes d // 2, plus 5 if the digit on its left was odd, and the bits that
leave the first digit are the number, from the lowest one on. Here the digits stay where they are, in loops of three
gates: in a ring, the bits that leave would come back to the last one. It needs no stop, as any number becomes 0.
"""
from dataclasses import dataclass, field

from numpy import array, ndarray

from ..blueprint import Blueprint
from ..parts import LogicGate, Timer
from ..pos import *
from ..utils import connect

__all__ = ["BcdConverter", "bcd_to_binary", "binary_to_bcd"]

_LIMIT = 128  # bits of the number: with more, some gates would have over 255 connections, which is what they take
_UNITS = 31  # digits that share a gate to stop them, for the same reason


@dataclass
class BcdConverter:
    """What binary_to_bcd() and bcd_to_binary() built. In both of them:"""
    number: ndarray   # [bit]: the gates of the number, bit 0 first
    digits: ndarray   # [digit, bit]: and those of its digits, the units first
    start: LogicGate  # OR: when it turns on, the conversion starts
    done: LogicGate   # OR: on for a tick when the result is there. Another one can start then
    ticks: int        # from one to the other
    parts: list = field(repr=False, default_factory=list)


class _Parts:
    """Makes gates that are already connected, as the circuit of von_neumann_cpu() does. They are placed at the end."""

    def __init__(self):
        self.parts = []

    def gate(self, mode, *inputs, color="000000"):
        """A gate, and what is connected to it: gates or lists of them."""
        self.parts.append(LogicGate((0, 0, 0), color, mode))
        for source in inputs:
            connect(source, self.parts[-1])
        return self.parts[-1]

    def after(self, source, ticks):
        """What repeats a gate some ticks later: another gate, or a Timer."""
        if ticks == 1:
            return self.gate("or", source)
        self.parts.append(Timer((0, 0, 0), "000000", divmod(ticks - 1, 40)))
        connect(source, self.parts[-1])
        return self.parts[-1]


def digits_of(bit_length: int) -> int:
    """The decimal digits that the numbers of that many bits have."""
    return len(str(2 ** bit_length - 1))


def double_dabble(c, bits, digits, run):
    """The logic from binary to BCD. Returns the gates of each digit, [digit][bit].

    c: what makes the gates: a _Parts, or the _Circuit of von_neumann_cpu().
    bits: a gate per bit of the number, bit 0 first, on for a tick and all at once. The digits are there
        2 * len(bits) - 1 ticks later, just for a tick.
    run: gates that are on, one for every _UNITS digits, or for 3 if there are fewer. They have to be off in the tick
        when the digits are there."""
    units = max(3, digits)
    ring = [[c.gate(mode, color="0000FF") for mode in ("or", "xor", "xor", "xor")] for _ in range(units)]
    for unit, (d0, d1, d2, d3) in enumerate(ring):
        go = run[unit // _UNITS]
        one, two, four, eight = (c.gate("and", go, bit) for bit in (d0, d1, d2, d3))
        five, six, seven, nine = (c.gate("and", go, bits_on) for bits_on in ([d0, d2], [d1, d2], [d0, d1, d2], [d0, d3]))
        # A digit turns on every gate whose bits it has, and an XOR is on if they are an odd number: 7 turns on one, two
        # and four, but also five, six and seven
        following, carry = ring[(unit + 1) % units], ring[(unit + 2) % units][0]
        connect([one, five, six, seven, eight], following[1])           # 1, 3, 6 and 8 leave a 2
        connect([two, six, seven, eight, nine], following[2])           # 2, 3, 7 and 8 leave a 4
        connect([four, five, six, seven, nine], following[3])           # 4 and 9 leave an 8
        connect([five, six, eight], carry)                              # from 5 on, there is one more ten
    steps = len(bits) - 1
    for step, bit in enumerate(reversed(bits)):
        connect(c.after(bit, 2 * step) if step else bit, ring[step % units][0])
    return [ring[(digit + steps) % units] for digit in range(digits)]


def halve_digits(c, bits):
    """The logic from BCD to binary. Returns the gate where the bits of the number come out, from the lowest one on:
    the first one a tick after `bits`, and another one every 3 ticks.

    c: as in double_dabble().
    bits: a gate per bit of each digit, [digit][bit], on for a tick and all at once."""
    left = None  # bit 0 of the digit on the left
    for b0, b1, b2, b3 in reversed(bits):
        if left is None:  # the last digit has nothing on its left
            d2 = c.gate("or", b2, c.after(b3, 3), color="0000FF")
            d1 = c.gate("or", b1, c.after(d2, 2), color="0000FF")
            left = c.gate("or", b0, c.after(d1, 2), color="0000FF")
            continue
        d0, d1, d2, d3 = (c.gate(mode, bit, color="0000FF") for mode, bit in
                          (("or", b0), ("xor", b1), ("xor", b2), ("or", b3)))
        one, two, four, five = (c.gate("or", bit) for bit in (d1, d2, d3, left))    # d // 2, and 5
        connect(c.gate("xor", one, five), d0)
        connect([c.gate("or", two), c.gate("and", one, five)], d1)
        eight = c.gate("and", one, two, five)                                       # 3 + 5
        connect([c.gate("xor", four, five), eight], d2)
        connect([eight, c.gate("and", four, five)], d3)                             # 4 + 5, and so on
        left = d0
    return left


def bits_together(c, out, bit_length, ticks=1):
    """The bits that come out of halve_digits(), all of them some ticks after the last one. Bit 0 first."""
    return [c.after(out, 3 * (bit_length - 1 - bit) + ticks) for bit in range(bit_length)]


def _start(c):
    """The gate that starts a conversion, and a pulse of a tick when it turns on, however long it is on."""
    start = c.gate("or", color="FF0000")
    return start, c.gate("and", start, c.gate("nor", start))


_LATE = {True: 3, False: 1}  # ticks from the bits to what _outputs() returns, with and without `hold`


def _outputs(c, bits, write, hold):
    """The gates that show some bits, which are there just for a tick, and `done`. write: what turns on in that tick.
    hold: whether they keep them until the next time."""
    if not hold:
        return [c.gate("and", bit, write, color="0000FF") for bit in bits], c.gate("or", write, color="00FF00")
    held, write = [c.gate("xor", color="0000FF") for _ in bits], c.gate("or", write)
    connect(held, held)
    for bit, cell in zip(bits, held):
        connect(c.gate("and", c.gate("xor", bit, cell), write), cell)  # changes it if it is different
    return held, c.gate("or", c.gate("or", write), color="00FF00")


def _inputs(c, given, count):
    """The gates with what is to be converted: the given ones, or new ones to connect it to."""
    if given is None:
        return [c.gate("or", color="FF0000") for _ in range(count)]
    if len(given) != count:
        raise ValueError(f"precreated_inputs must have {count} gates, got {len(given)}")
    return list(given)


def _check(bit_length):
    if not 1 <= bit_length <= _LIMIT:
        raise ValueError(f"bit_length must be from 1 to {_LIMIT}, got {bit_length}")


def _place(bp, pos, c, given, found, digits, start, done):
    """Puts the gates to use in a panel, with the highest bit on the left: the outputs (found) over the inputs (given), so
    that what is mounted on the front of the inputs doesn't hide them, and `done` over `start` on their right. The rest
    goes behind. The digits take turns between two tones."""
    pos = check_pos(pos)
    wide = max(len(given), len(found))
    panel = [(gate, wide - 1 - bit, z) for z, gates in enumerate((given, found)) for bit, gate in enumerate(gates)]
    made, looks_up = {id(part) for part in c.parts}, {id(gate) for gate in [*given, start]}
    for gate in digits[1::2].flat:
        if id(gate) in made:
            gate.color = {"0000FF": "0000A0", "FF0000": "A00000"}[gate.color]
    for gate, x, z in [*panel, (start, wide, 0), (done, wide, 1)]:
        if id(gate) not in made:  # it was already somewhere else
            continue
        made.remove(id(gate))
        if id(gate) in looks_up:  # as every gate does by default: it fills the block in front of its position
            gate.pos = pos + (x, 1, z)
        else:
            gate.pos = pos + (x, 0, z)
            gate.rotate("south", "up")  # its face towards the player
    # Behind them, columns of two blocks: a Timer, or two gates
    rest = sorted((part for part in c.parts if id(part) in made), key=lambda part: not isinstance(part, Timer))
    column = row = 0
    for part in rest:
        part.pos = pos + (column % (wide + 1), 2 + column // (wide + 1), row)
        row = 0 if isinstance(part, Timer) or row else 1
        column += not row
    bp.add(c.parts)


def binary_to_bcd(bp: Blueprint, bit_length: int, pos: Pos | Sequence = (0, 0, 0), *, hold: bool = True,
                  precreated_inputs: Sequence | None = None) -> BcdConverter:
    """Finds the decimal digits of a binary number, 2 ticks per bit. For 16 bits, in 37 ticks and with 177 parts.

    bit_length: of the number, up to 128. It has as many digits as the largest one needs: 5 with 16 bits.
    pos: the lower left corner. See BcdConverter for the gates to use.
    hold: keep the digits until the next conversion. If not, they are only there while `done` is on, for a tick, but it
        takes 2 ticks less and an AND per bit instead of 3 gates.
    precreated_inputs: gates that already have the number, bit 0 first, to take it from them. If not, it makes one for
        each bit, to connect it to.

    It reads the number 2 ticks after `start` turns on. `start` can stay on for as long as you want, but don't turn it on
    again before `done`."""
    _check(bit_length)
    c, digits = _Parts(), digits_of(bit_length)
    number = _inputs(c, precreated_inputs, bit_length)
    start, pulse = _start(c)                                                            # 1
    load = c.gate("or", pulse)                                                          # 2
    last = c.after(load, 2 * bit_length - 1)
    # Also off before the first bit gets there: something could be going round since the parts were loaded
    run = [c.gate("nor", pulse, load, last) for _ in range(0, max(3, digits), _UNITS)]
    ring = double_dabble(c, [c.gate("and", bit, load) for bit in number], digits, run)  # 3, and 2 * bit_length + 2
    out, done = _outputs(c, [bit for digit in ring for bit in digit], c.gate("or", last), hold)
    number, out = array(number, dtype=object), array(out, dtype=object).reshape(digits, 4)
    _place(bp, pos, c, number, list(out.flat), out, start, done)
    return BcdConverter(number, out, start, done, 2 * bit_length + 2 + _LATE[hold], c.parts)


def bcd_to_binary(bp: Blueprint, bit_length: int, pos: Pos | Sequence = (0, 0, 0), *, digits: int | None = None,
                  hold: bool = True, precreated_inputs: Sequence | None = None) -> BcdConverter:
    """Finds the binary number that has some decimal digits, 3 ticks per bit. For 16 bits, in 52 ticks and with 173
    parts.

    bit_length: of the number, up to 128. If it doesn't fit, these are its lowest bits.
    pos: the lower left corner. See BcdConverter for the gates to use.
    digits: how many of them there are (default: the ones that the largest number has, 5 with 16 bits).
    hold: keep the number until the next conversion. If not, it is only there while `done` is on, for a tick, but it
        takes an AND per bit instead of 3 gates.
    precreated_inputs: gates that already have the digits, to take them from there: the 4 bits of the units, bit 0
        first, those of the tens, and so on. If not, it makes one for each bit, to connect it to.

    It reads the digits a tick after `start` turns on. `start` can stay on for as long as you want, but don't turn it on
    again before `done`. A digit from 10 to 15 also counts as that number."""
    _check(bit_length)
    digits = digits_of(bit_length) if digits is None else digits
    if digits < 1:
        raise ValueError(f"there must be a digit at least, got {digits}")
    c = _Parts()
    given = _inputs(c, precreated_inputs, 4 * digits)
    start, pulse = _start(c)                                                            # 1
    loads = [c.gate("and", bit, pulse) for bit in given]                                # 2
    out = halve_digits(c, [loads[k:k + 4] for k in range(0, 4 * digits, 4)])            # 3, 6, 9...
    # The next one, which would come in 3 ticks after `done`, can't find anything of this one: that is, the bits that
    # don't fit in the number
    ticks = max(3 * bit_length + 1 + _LATE[hold], 3 * (15 * (10 ** digits - 1) // 9).bit_length() - 2)
    ready = ticks - _LATE[hold]
    bits = bits_together(c, out, bit_length, ready - 3 * bit_length)
    number, done = _outputs(c, bits, c.after(pulse, ready - 1), hold)
    given, number = array(given, dtype=object).reshape(digits, 4), array(number, dtype=object)
    _place(bp, pos, c, list(given.flat), number, given, start, done)
    return BcdConverter(number, given, start, done, ticks, c.parts)
