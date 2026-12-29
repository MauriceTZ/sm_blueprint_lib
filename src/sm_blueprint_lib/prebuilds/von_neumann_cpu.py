"""A CPU that reads its program from memory (a Von Neumann machine), with its ROM, RAM, timer memory and screen. Its
instructions, the map of the memory and how each word is coded are in assembler.py.

Memory. Everything crosses the same bus: words, registers and addresses, each one in its own tick. A tick later the
address bus repeats what was there, but only if it was an address, and every device hears it: its highest bits choose the
one that answers. That takes no gate, as they are just more inputs of the ANDs that choose a word in each device. To read
or to store:
    tick T      the address is on the bus, and `read` or `write` is on for that tick
                (to store, the word was on the bus one tick before, and is now on the late bus)
    tick T + 1  it is on the address bus, and the lines with its bits inverted are on
    tick T + 4  the word that was read is on the bus, for a tick
The timer memory can't answer that fast. It takes the upper half of the memory, so bit 15 tells the CPU to wait until it
says that it has finished. That is just a tick more if the word is in its cache (see cpu_cache.py). BIN, the number that
the digits of BCD make, always takes the same: 27 ticks more to store it and 48 to read it (see _bcd_port).
select_device() is for adding other devices.

Instructions. Everything is a pulse of one tick that goes from gate to gate, as in parser_ai.py, but there it goes
through the gates of each line of the program, and here through those of each type of instruction. Ticks from the start
of one:
    0-2    `fetch` puts the PC on the bus, as an address to read, and adds 1 to it
    6      the word is on the bus. Its lines (tick 7) go straight to the decoders, before it is kept in the IR (tick 9)
    8      the gate of its instruction turns on. From here on, each one has its own thread
    11     register A is on the bus
    12     the value is on the bus: register B or a small number, along with what EXT left for it
To use a part, a thread turns on one of its gates: the one that puts a register on the bus, the one that takes what is
there, the one that adds 1 to the PC... If several threads need it, it is an OR. All of them are the control bus (see
`control`), and going straight to them takes no more gates or ticks.
Nothing waits for more than it needs. Several values cross the bus, the adder and the memories at once, each in its own
tick, and each thread turns `fetch` on again before it ends, as soon as the next instruction can't get in its way: 9 to
21 ticks later (assembler._TICKS). Two rules set when: a tick of the bus is for one thing only, and a register that is
written shows its new value 3 ticks after it was on the bus. Only a program that ran the very word that it has just
pushed to the stack would notice: it would run the one that was there before.

Start. Nothing moves until `start` gets a pulse, however long it is. For about a second it stops whatever was running,
since the gates of a blueprint that was just loaded can be in any state. Then it puts r0, the pointer of the stack, to 0
and jumps to address 0. The other registers and the memories keep what they had.
"""
import math
from dataclasses import dataclass, field

from numpy import array, concatenate

from ..assembler import (_BIN_TICKS, BCD, BIN, CALL, EXT, GOTO, JC, LOAD, MOVE, POP, PUSH, RAM, ROM, SCREEN, STORE, SUB,
                         TRAM, Program, assemble)
from ..blocks import PlasticBlock
from ..blueprint import Blueprint
from ..parts import Button, LargeDigitalSign, LogicGate, SmallDigitalSign, Timer
from ..pos import *
from ..sign_grid import _blanks
from ..utils import _mounted, connect, num_to_bit_list
from .adder import cla_1tick
from .bcd import bits_together, double_dabble, halve_digits
from .counter import counter, counter_decrement
from .cpu_cache import CachedTram
from .decoder import decoder
from .register import register
from .screens.sign_character_screen import SignCharacterScreen, sign_character_screen
from .timer_ram_multiclient import timer_ram_multiclient

__all__ = ["VonNeumannCPU", "von_neumann_cpu", "select_device"]

_BITS = 16
_CONNECTIONS = 255  # that a gate takes at most
_BANK = 128  # words of ROM that share the gates that they turn on
_DIGITS = 5  # of BCD: the ones that a number of 16 bits has
_SIGN_WIDTH = 8  # blocks, of a LargeDigitalSign
_GROUND_WIDTH = 104  # blocks that the rows on the ground take at most


@dataclass
class VonNeumannCPU:
    """What von_neumann_cpu() built. In the lists of bits, bit 0 is the first one."""
    program: Program
    start: LogicGate              # a pulse here starts the program, or starts it again
    start_button: Button | None
    bus: list                     # 16 ORs. An address or a word, for a tick each
    late_bus: list                # the same, a tick later
    address: list                 # 16 ANDs. The address bus: the same too, but only if it was an address
    read: LogicGate               # OR: the address on the bus is to be read
    write: LogicGate              # OR: the late bus goes to the address on the bus
    fetch: LogicGate              # OR: an instruction starts
    control: dict                 # the control bus: what turns on each part, by name ("READ", "PC OUT", "r3 IN"...)
    registers: list               # the 16 XORs that hold each register, r0 to r7
    pc: list                      # those of the PC: the address of the next instruction
    ir: list                      # and those of the IR: the lower 12 bits of the word of the instruction that runs
    carry: LogicGate              # C
    ram: list                     # the 16 XORs of each word of the RAM
    tram: tuple | CachedTram | None  # what timer_ram_multiclient returned or, with a cache, what is in cpu_cache.py
    screen: SignCharacterScreen | None
    bcd: list | None              # the 4 XORs that hold each digit, the units first
    parts: list = field(repr=False, default_factory=list)


# Kinds of groups of parts, in their order on the ground, with the color of their signs. Each one starts a row, but the
# adder: it goes on with the last one, that of the RAM, as it is tall and would hide what is behind it
_KINDS = {"control": "FFFF00", "instruction": "FFFFFF", "register": "50A0FF", "memory": "00FF80", "adder": "FF8000"}


@dataclass
class _Group:
    """Parts that are placed together. On the ground, a sign says their title and what they do."""
    kind: str
    title: str
    text: str
    columns: int | None  # parts in each of their rows, or None if they are already in their places
    parts: list = field(default_factory=list)


class _Circuit:
    """Makes gates that are already connected, in groups that are placed at the end."""

    def __init__(self):
        self.groups = []

    def group(self, title, kind=None, text="", columns=8):
        """The gates that come after it are of a new group or, with just a title, of the one that already has it."""
        if kind:
            self.groups.append(_Group(kind, title, text, columns))
        [self.now] = [group for group in self.groups if group.title == title]
        return self.now.parts

    def _add(self, part):
        self.now.parts.append(part)
        return part

    def gate_of(self, title, mode, *inputs, **options):
        """A gate of another group, that already has this title."""
        now = self.now
        self.group(title)
        made = self.gate(mode, *inputs, **options)
        self.now = now
        return made

    def gate(self, mode, *inputs, color="000000"):
        """A gate, and what is connected to it: gates or lists of them."""
        made = self._add(LogicGate((0, 0, 0), color, mode))
        for source in inputs:
            connect(source, made)
        return made

    def row(self, mode, *inputs, count=_BITS, color="000000"):
        """Several gates. Each one takes a gate of each list in the inputs, and all of them the inputs that are one."""
        made = [self.gate(mode, color=color) for _ in range(count)]
        for source in inputs:
            connect(source, made)
        return made

    def after(self, source, ticks):
        """What repeats a gate some ticks later: another gate, or a Timer."""
        if ticks == 1:
            return self.gate("or", source)
        made = self._add(Timer((0, 0, 0), "000000", divmod(ticks - 1, 40)))
        connect(source, made)
        return made

    def lines(self, bits):
        """A tick after some bits, each one inverted and as it is, as decoder() takes them: [bit, 0 or 1]."""
        return array([[self.gate("nor", bit, color="FF0000"), self.gate("or", bit, color="FF0000")] for bit in bits],
                     dtype=object)

    def build(self, title, kind, text, prebuild, *args, **options):
        """What a prebuild returns. Its parts are a group of their own, as it places them."""
        apart = Blueprint()
        made = prebuild(apart, *args, **options)
        self.groups.append(_Group(kind, title, text, None, apart.bodies[0].childs))
        return made


class _Lines:
    """What the decoders hear some bits from: [bit, 0] is on if that bit is off, and [bit, 1] if it is on. Each time is
    for one connection: a gate takes up to 255, so when one of them has them all, another one takes its place. And only
    the ones that something asks for are made."""

    def __init__(self, inverted, as_it_is):
        """What makes the gate of a bit, for each kind."""
        self.make, self.made = (inverted, as_it_is), {}

    def __getitem__(self, line):
        bit, value = line
        if line not in self.made or len(self.made[line].controller.controllers or []) == _CONNECTIONS:
            self.made[line] = self.make[value](bit)
        return self.made[line]

    def pairs(self, bits):
        """The lines of some bits, as decoder() takes them."""
        return array([[self[bit, 0], self[bit, 1]] for bit in bits], dtype=object)


def _chosen(lines, number, bits):
    """The lines that are on when some bits are those of a number."""
    return [lines[bit, number >> bit & 1] for bit in bits]


def _and(gate):
    """A gate that a prebuild made as an OR, as an AND."""
    gate.controller.mode = 0
    return gate


def von_neumann_cpu(bp: Blueprint, program: Program | str, pos: Pos | Sequence = (0, 0, 0), *, ram_words: int = 32,
                    tram_words: int = 64, cache: tuple | None = (4, 8), screen: tuple | None = (16, 2),
                    charset: str | None = None, module: str = "blue", bcd: bool = True, doglitchweld: bool = True,
                    switches: bool = True, labels: bool = True) -> VonNeumannCPU:
    """A 16 bit CPU with its program in a ROM. Press its button to start it.

    program: what assemble() returns, or a source for it.
    pos: the lower left corner of the panel. The rest is over it and behind.
    ram_words: 8 to 128, a power of 2. Each word takes 48 gates. The stack is in this memory.
    tram_words: the timer memory, a power of 2, or 0 to leave it out. It has 8 to 2048 pages of the cache: from 64 to
        16384 words with pages of 8. All of them take about the same parts.
    cache: (pages, words) of the RAM that is before the timer memory, with the pages in use: 2, 4 or 8 pages of 2, 4 or
        8 words. What is there takes a tick more than from the RAM, so a program can also run from the timer memory. The
        wait for a page that isn't there is of half as many ticks as pages the timer memory has, on average, and some
        25 more. None leaves it out: about 2400 parts fewer than with (4, 8), but then an access takes as many ticks as
        words the timer memory has at most, and half on average, and it can only have 8 to 512.
    screen: its columns and rows, or None to leave it out. It is a sign_character_screen with tiny pixels, and `module`
        and `charset` are its options. The fewer characters it can show, the fewer parts.
    bcd: have the device that converts between numbers and their decimal digits, with the logic of binary_to_bcd() and
        bcd_to_binary(). It takes 337 parts.
    doglitchweld: put the logic in a single block behind the panel. If not, on the ground behind it, a part per block,
        in rows by kind: control, instructions, bus and registers, memories, and the adder at the back.
    switches: also make the Button, on the front of `start`. Leave it off to wire your own.
    labels: with doglitchweld=False, also put signs that say what each group of gates does and what the panel shows.

    The panel shows, from the top down, the bus, the PC and the registers r0 to r7, with their highest bit on the left.
    On its right side: read, write, the carry and, in the lower corner, start. With doglitchweld=False it also shows the
    address bus, under the bus, and the IR, under the PC, and on the right side all the gates of `control`: beside each
    row, the green one puts it on the bus and the red one takes what is there. Those of the bus are read and write."""
    pos = check_pos(pos)
    if not isinstance(program, Program):
        program = assemble(program)
    if not tram_words:
        cache = None
    for name, words, most in (("ram_words", ram_words, 128),
                              ("tram_words, without a cache,", 8 if cache else tram_words or 8, 512)):
        if words not in (8, 16, 32, 64, 128, 256, 512) or words > most:
            raise ValueError(f"{name} must be a power of 2 from 8 to {most}, got {words}")
    c = _Circuit()
    c.group("START", "control", "stops what was running, puts the\nPC and r0 to 0, and starts")  # its gates come last

    # ---- Bus and registers -----------------------------------------------------------------------------------------
    c.group("BUS", "register", "what it had a tick ago, and each\nbit as it is and inverted", _BITS)
    bus = c.row("or", color="FF00FF")
    late_bus = c.row("or", bus)
    # The gates that say what to do with the address that is on the bus, and a third one that is on with either of them
    read, write, asks = c.gate("or"), c.gate("or"), c.gate("or")
    to_read, to_write = [read, asks], [write, asks]

    def line(mode, *inputs):
        return c.gate_of("BUS", mode, *inputs, color="FF0000")

    # A tick later, for the instructions, whatever was on the bus, and for the devices, just the addresses. They share
    # the lines that are inverted: what turns a device on always has something else that says that it is an address
    lines = _Lines(lambda bit: line("nor", bus[bit]), lambda bit: line("or", bus[bit]))
    heard = _Lines(lambda bit: lines[bit, 0], lambda bit: line("and", bus[bit], asks))
    address = [heard[bit, 1] for bit in range(_BITS)]
    registers = []  # each one: its bits, as [output, held, _, input], write and output
    for k in range(8):
        text = "its bits are on the panel. These\ngates read and change them"
        if k == 0:
            text = "the pointer of the stack. Its bits\nare on the panel"
        registers.append(c.build(f"r{k}", "register", text, register, _BITS))
        connect(bus, registers[k][0][:, 3])
        connect(registers[k][0][:, 0], bus)
    r0_up = c.build("r0 + 1", "register", "after a PUSH or a CALL", counter, _BITS,
                    precreated_swxors=registers[0][0][:, 1])[1]
    r0_down = c.build("r0 - 1", "register", "before a POP or a RET", counter_decrement, _BITS,
                      precreated_swxors=registers[0][0][:, 1])[1]
    # The PC in two parts, as a jump only changes the lower 12 bits. Its input is the late bus: when it is known that a
    # word is a jump, the word has already left the bus
    pc_low = c.build("PC", "register", "where the next instruction is. Its\nbits are on the panel", register, 12)
    pc_high = c.build("PC 12-15", "register", "its 4 higher bits, that a jump to\na label doesn't change", register, 4)
    connect(late_bus, [*pc_low[0][:, 3], *pc_high[0][:, 3]])
    connect([*pc_low[0][:, 0], *pc_high[0][:, 0]], bus)
    pc = concatenate([pc_low[0][:, 1], pc_high[0][:, 1]])
    pc_up = c.build("PC + 1", "register", "after it reads each word of the\nprogram", counter, _BITS,
                    precreated_swxors=pc)[1]

    # ---- Fetch -----------------------------------------------------------------------------------------------------
    c.group("FETCH", "control", "reads the word that the PC points\nto, which is the next instruction")
    fetch, running = c.gate("or"), c.gate("nor")

    def then_fetch(gate):
        """The next instruction starts a tick after this gate."""
        connect(gate, [fetch, pc_low[2], pc_high[2]])

    tram, done = None, None
    if cache:
        tram = CachedTram(c, TRAM, tram_words, *cache, bus, late_bus, heard, read, write, asks)
        c.group("FETCH")
    elif tram_words:
        tram = c.build(f"TRAM {TRAM:#06x}", "memory", "timer memory: its words go round\nin Timers, one behind another",
                       timer_ram_multiclient, _BITS, tram_words, 1)
        done = _tram_port(c, tram, bus, late_bus, heard, read, write)
        c.group("FETCH")

    is_number, is_other = (c.gate(mode, [bus[bit] for bit in _NUMBER_BITS]) for mode in ("and", "nand")) if bcd \
        else (None, None)

    def answer(token, op=None):
        """A tick after the address was on the bus, a gate asks whether its device has finished. Returns the gates that
        say so, 2 ticks before the word is on the bus: one for the devices that take a fixed time, others for the timer
        memory and another one for BIN. `op`: LOAD or STORE, or None to read an instruction."""
        if cache:
            answers = tram.answer(token, op == STORE)
        elif tram:
            waiting = c.gate("xor", c.gate("and", token, lines[15, 1]))
            connect(waiting, waiting)
            answered = c.gate("and", waiting, done)
            connect(c.after(answered, 1), waiting)
            answers = [c.gate("and", token, lines[15, 0]), answered]
        else:
            answers = [c.gate("and", token)]
        if bcd and op:  # it doesn't wait for an instruction from BIN: it is a 0, and stops there
            connect(is_other, answers[0])
            if not tram:
                answers.append(c.gate("and", token, lines[15, 1]))  # what isn't there, but is like BIN in the rest
            late = c.gate("and", token, is_number, lines[15, 0])
            answers.append(_unless_stopped(c, late, _BIN_TICKS[op], running))
        return answers

    asked = c.gate("and", fetch, running)                                # 1
    connect(asked, [*to_read, pc_up])                                    # 2, and the PC changes at 4
    here = c.gate("or", *answer(c.after(asked, 2)))                      # 5
    on_bus = c.gate("and", here, running)                                # 6: the word is on the bus
    decode = c.after(on_bus, 1)                                          # 7: and its lines are on

    # ---- Decoders --------------------------------------------------------------------------------------------------
    def instruction(op, *others):
        """On at tick 8 if the word has that instruction, and the other gates are on."""
        return c.gate("and", decode, _chosen(lines, op << 12, range(12, 16)), *others)

    text = "keeps the word of the instruction.\nIts bits are on the panel"
    ir, ir_write = c.build("IR", "control", text, register, 12, OE=False)
    connect(bus[:12], ir[:, 2])
    connect(on_bus, ir_write)
    ir = ir[:, 0]                                                        # 9

    # Register A, for the instructions that may use it, on the bus at 11
    c.group("REGISTERS A AND B", "control", "put on the bus the registers that\nthe instruction reads")
    read_a = c.row("and", lines[14, 1], count=8)                         # 8
    decoder(None, 8, precreated_inputs_binary=lines.pairs(range(5, 8)), precreated_outputs=read_a,
            precreated_output_enable=decode)
    # The value, on the bus at 12, for the ones that take it: register B, or a number of the word...
    c.group("NUMBER", "control", "puts on the bus the number of the\ninstruction, if it has one")
    takes_value = c.gate("nand", lines[13, 1], lines[12, 1])             # 8
    c.group("REGISTERS A AND B")
    read_b = c.row("and", lines[11, 1], count=8)                         # 8
    decoder(None, 8, precreated_inputs_binary=lines.pairs(range(3)), precreated_outputs=read_b,
            precreated_output_enable=decode)
    for k, (_, _, output) in enumerate(registers):
        connect([read_a[k], c.gate("and", read_b[k], takes_value)], output)
    c.group("NUMBER")
    decoded = c.gate("or", decode)                                       # 8
    value_next = c.gate("and", decoded, takes_value)                     # 9
    number = c.row("and", ir[:11], c.gate("nor", ir[11]), count=11)      # 11
    connect(c.after(value_next, 1), number[:5])                          # 10
    connect(c.after(c.gate("and", decode, lines[14, 0]), 2), number[5:8])
    connect(c.after(c.gate("and", decode, lines[14, 0], lines[15, 1]), 2), number[8:])
    connect(number, bus[:11])
    # ...along with the higher bits that EXT left, if it was the instruction before
    extra, extra_write, extra_output = c.build("LONG NUMBER", "control", "the 12 bits that EXT leaves for the\n"
                                               "next instruction", register, 12)
    connect(bus[:12], extra[:, 3])
    connect(extra[:, 0], bus[4:])
    connect([on_bus, bus[15], bus[13], bus[12]], _and(extra_write))      # 7: EXT, or a jump, which doesn't use it

    # Register D, which takes what is on the bus while this is on
    c.group("REGISTER D", "control", "chooses the register that takes\nwhat is on the bus")
    to_register = c.gate("or")
    write_d = [_and(r[1]) for r in registers]
    decoder(None, 8, precreated_inputs_binary=c.lines(ir[8:11]), precreated_outputs=write_d,
            precreated_output_enable=to_register)

    # ---- Adder -----------------------------------------------------------------------------------------------------
    # Its paths take the same time, so what goes in for a tick comes out for a tick, 5 later: it needs no registers
    adder = c.build("ADDER", "adder", "adds the bus and what it had a\ntick ago, or subtracts them", cla_1tick,
                    _BITS)
    connect(late_bus, adder[0])                                          # 13: register A
    connect(bus, adder[1])                                               # 13: the value
    connect(adder[8], bus)                                               # 19
    subtract, adder_output = adder[9], adder[10]
    text = "the carry of the last ADD, or the\nborrow of the last SUB"
    [[carry, _, carry_input]], carry_write = c.build("C", "register", text, register, 1, OE=False)
    connect(adder[6][-1], carry_input)                                   # 17

    # ---- Threads ---------------------------------------------------------------------------------------------------
    ram_bit = bus[int(math.log2(RAM))]  # with r0 on the bus, makes its address
    r0_output, to_pc = registers[0][2], [pc_low[1], pc_high[1]]

    c.group("MOVE AND SET", "instruction", "copy a register, or a number, to a\nregister")
    move = instruction(MOVE)
    then_fetch(move)                                                     # 9
    connect(c.after(move, 3), to_register)                               # 12

    c.group("ADD AND SUB", "instruction", "send two numbers to the adder,\nand the result to register D")
    arithmetic = c.gate("and", decode, lines[15, 0], lines[14, 1], lines[13, 0])  # ADD and SUB
    sums = c.after(arithmetic, 5)
    then_fetch(sums)                                                     # 14
    sums = c.after(sums, 3)
    connect(sums, [adder_output, carry_write])                           # 17: out of the adder at 18, and C at 19
    connect(c.after(sums, 2), to_register)                               # 19
    minus = c.after(instruction(SUB), 3)
    minus_later = c.after(minus, 1)
    connect([minus, minus_later], subtract)                              # 12 and 13: it reaches several places
    connect(c.after(minus_later, 4), carry_input)                        # 17: C is a borrow

    c.group("LOAD", "instruction", "reads any address, and the word\ngoes to register D")
    loads = c.after(instruction(LOAD), 3)
    connect(loads, to_read)                                              # 12
    arrives = answer(c.after(loads, 2), LOAD)                            # 14
    for gate in arrives:
        then_fetch(gate)                                                 # 15
    connect(c.gate("or", *arrives), to_register)                         # 16

    c.group("STORE", "instruction", "register A goes to any address,\nalso to the ones of the screen")
    stores = c.after(instruction(STORE), 3)
    connect(stores, to_write)                                            # 12
    for gate in answer(c.after(stores, 2), STORE):                       # 14
        then_fetch(gate)                                                 # 15

    c.group("PUSH", "instruction", "a register, or a number, goes to\nthe stack, and r0 goes up")
    push = c.after(instruction(PUSH), 2)
    connect(push, [r0_output, r0_up])                                    # 11: r0 on the bus at 13, when it changes
    push = c.after(push, 1)
    then_fetch(push)                                                     # 12
    connect(c.after(push, 1), [ram_bit, *to_write])                      # 13

    c.group("POP AND RET", "instruction", "r0 goes down, and the stack gives\nback a register, or the PC")
    goes_down = instruction(POP)  # and RET, which has bit 11 on
    connect(goes_down, r0_down)                                          # 9: r0 changes at 11
    pop = c.after(goes_down, 2)
    connect(pop, r0_output)                                              # 11: on the bus at 13
    connect(c.after(pop, 2), [ram_bit, *to_read])                        # 13: and the word at 17
    pop = c.after(instruction(POP, lines[11, 0]), 3)
    then_fetch(pop)                                                      # 12
    connect(c.after(pop, 5), to_register)                                # 17
    connect(c.after(instruction(POP, lines[11, 1]), 10), to_pc)          # 19

    c.group("CALL", "instruction", "the PC goes to the stack, to come\nback later, and takes an address")
    call = c.after(instruction(CALL), 3)
    connect(call, [pc_low[2], pc_high[2]])                               # 12: the PC on the bus at 14
    call = c.after(call, 1)
    connect(call, [r0_output, r0_up])                                    # 13: r0 on the bus at 15, when it changes
    call = c.after(call, 1)
    connect(call, to_pc)                                                 # 14: the value, on the late bus at 13
    connect(c.after(call, 1), [ram_bit, *to_write])                      # 15

    c.group("JUMP AND JC", "instruction", "the PC takes an address. JC does\nit only if C is on")
    connect(c.after(instruction(GOTO), 5), to_pc)                        # 14

    # The jumps don't wait for the lines of the word: they are known by the bits that are on (see assembler.py)
    c.group("JUMP AND JC")
    jump = c.gate("and", on_bus, bus[12:])                               # 7
    jump_if = c.gate("and", on_bus, bus[12:15], carry)                   # 7
    connect([jump, jump_if], pc_low[1])                                  # 8
    then_fetch(c.after(instruction(JC, c.gate("nor", carry)), 1))        # 10
    then_fetch(c.after(pc_low[1], 1))  # 2 ticks after the PC is written: its new value is ready then

    c.group("EXT", "instruction", "leaves the higher bits of a number\nfor the next instruction")
    ext, pending = instruction(EXT), c.gate("xor")
    connect(pending, pending)
    connect(ext, pending)                                                # 9
    then_fetch(ext)                                                      # 9
    connect([pending, value_next], _and(extra_output))                   # 10, in the next one
    connect(c.after(extra_output, 1), pending)

    # ---- Memories --------------------------------------------------------------------------------------------------
    _rom(c, program.words, bus, heard, read)
    shown, screen_parts = None, []
    if screen:
        apart = Blueprint()
        shown = sign_character_screen(apart, *screen, pixels="tiny", module=module, charset=charset, cursor=False,
                                      doglitchweld=doglitchweld, switches=False)
        screen_parts = apart.bodies[0].childs
        _screen_port(c, shown, bus, late_bus, heard, write)
    ram, data = _ram(c, ram_words, bus, late_bus, heard, write)
    digits, stop = _bcd_port(c, bus, heard, data, read, write, running) if bcd else (None, None)

    # ---- Start -----------------------------------------------------------------------------------------------------
    c.group("START")
    start = c.gate("or", color="FFFFFF")
    ready = c.gate("nor", start, c.after(start, 1))
    pulse = c.gate("and", start, ready)
    # Nothing can start or be decoded for 37 ticks, nor `start` be used again: a pulse twice, twice, twice... as long
    held = [pulse]
    for ticks in (1, 2, 4, 8, 16):
        held.append(c.gate("or", held[-1], c.after(held[-1], ticks)))
    connect(held, running)
    connect(held[1:], ready)
    if cache:
        tram.stop(held[-1], c.after(pulse, 24))
    elif tram:
        # By then every instruction has ended, or waits for the timer memory: say that it has finished
        client = tram[3][0]
        connect(c.after(pulse, 24), [client[10], client[9][1]])
    connect(c.after(pulse, 35), decoded)    # if EXT left something, use it
    go = c.after(pulse, 46)
    connect(go, [*to_pc, ir_write])         # with 0 on the bus, the PC and the IR are 0, and the PC starts...
    last = c.after(go, 3)
    connect(last, to_register)              # ...and so is register 0, which is the one that the IR chooses now
    if bcd:
        connect([go, last], stop)           # what was going round there since the parts were loaded, on odd or even ticks

    # ---- Places ----------------------------------------------------------------------------------------------------
    held_bits = [list(bits[:, 1]) for bits, _, _ in registers]
    control = {"READ": read, "WRITE": write, "PC OUT": pc_low[2], "PC IN": pc_low[1], "PC + 1": pc_up, "IR IN": ir_write}
    for k, (_, takes, gives) in enumerate(registers):
        control |= {f"r{k} OUT": gives, f"r{k} IN": takes}
    control |= {"r0 + 1": r0_up, "r0 - 1": goes_down, "ADDER": adder_output, "SUB": subtract}
    rows = {"BUS": (bus, "FF00FF", "A000A0"), "ADDR": (address, "00FFFF", "00A0A0"), "PC": (pc, "FFFF00", "A0A000"),
            "IR": (ir, "FFFFFF", "A0A0A0"), **{f"r{k}": (bits, "0000FF", "0000A0") for k, bits in enumerate(held_bits)}}
    parts = [part for group in c.groups for part in group.parts] + screen_parts
    button, more = _place(c, pos, rows, {**control, "C": carry}, start, shown, screen_parts, doglitchweld, switches,
                          labels)
    parts += [button] * bool(button) + more
    bp.add(parts)
    return VonNeumannCPU(program, start, button, bus, late_bus, address, read, write, fetch, control, held_bits,
                         list(pc), list(ir), carry, ram, tram, shown, digits, parts)


def select_device(bp: Blueprint, cpu: VonNeumannCPU, start: int, pos: Pos | Sequence) -> tuple[LogicGate, LogicGate]:
    """To add a device to the memory of a CPU: two gates, on when it reads from the 4096 addresses that begin at `start`
    and when it stores there. `start` is a multiple of 0x1000 that no other device has: 0x3000 to 0x6000 are free, and
    0x7000 if it doesn't have BCD.

    They turn on for a tick, 2 ticks after the address was on the bus, and one after it was on the address bus: its lower
    bits are there for a device with several addresses. A word that is read has to turn on the gates that are connected
    to the bus a tick after that, and a word to store was on the late bus along with the address:
        reads, writes = select_device(bp, cpu, 0x3000, (20, 0, 0))
        connect(reads, ands), connect(switches, ands), connect(ands, cpu.bus)
        connect(cpu.late_bus, timers_of_2_ticks), connect(timers_of_2_ticks, a_register), connect(writes, its_write)"""
    pos, device = check_pos(pos), start >> 12
    taken = {ROM >> 12, RAM >> 12, *[SCREEN >> 12] * bool(cpu.screen), *[BCD >> 12] * bool(cpu.bcd),
             *range(TRAM >> 12, 16 if cpu.tram else 0)}
    if start != device << 12 or device not in range(16) or device in taken:
        raise ValueError(f"start must be a multiple of 0x1000 that no other device has, got {start:#x}")
    lines, chosen = [], []
    for k in range(4):
        if device >> k & 1:
            lines.append(cpu.address[12 + k])                                                                       # 1
        else:
            lines.append(LogicGate(pos + (k, 0, 0), "FF0000", "nor"))                                               # 1
            connect(cpu.bus[12 + k], lines[-1])
            bp.add(lines[-1])
    for k, what in enumerate((cpu.read, cpu.write)):
        asked = LogicGate(pos + (4 + k, 0, 0), "FF0000", "or")                                                      # 1
        connect(what, asked)
        chosen.append(LogicGate(pos + (4 + k, 1, 0), "0000FF", "and"))                                              # 2
        connect([*lines, asked], chosen[-1])
        bp.add(asked)
    bp.add(chosen)
    return tuple(chosen)


# ---------------------------------------------------------------------------
# Devices. The ticks in their comments count from T, when the address is on the bus, and `lines` are those of the
# addresses: what turns on at T + 1 with each of their bits
# ---------------------------------------------------------------------------

def _rom(c, words, bus, lines, read):
    """A gate for each word that isn't 0, which turns on the bits that it has."""
    address = [*range(len(words).bit_length()), *range(12, 16)]  # the lower bits, and the ones that choose the device
    for first in range(0, len(words), _BANK):
        bank = [(n, word) for n, word in enumerate(words[first:first + _BANK], first) if word]
        if not bank:
            continue
        c.group(f"ROM {ROM | first:#06x}", "memory", "the program: each word is a gate\nthat turns on the bits it has",
                _BITS)
        reads = c.gate("or", read)                                                          # 1
        out = array(c.row("or", color="0000FF"), dtype=object)
        for n, word in bank:
            chosen = c.gate("and", reads, _chosen(lines, ROM | n, address))                 # 2
            connect(chosen, out[num_to_bit_list(word, _BITS)])                              # 3
        connect(out, bus)                                                                   # 4


def _ram(c, words, bus, late_bus, lines, write):
    """A memory of 3 gates per bit: the XOR that holds it, an AND to read it and another one to change it. To store a
    word it reads the one that was there, and the bits that differ from it are the ones to change: that takes an XOR per
    column, instead of one more gate per bit. The old word gets to the bus too, in a tick when nobody uses it.
    Returns the XORs of each word, and what has the late bus of 3 ticks before."""
    inside, device = range(int(math.log2(words))), range(12, 16)
    c.group("RAM ACCESS", "memory", "chooses the word to read or to\nchange, and what to change in it", _BITS)
    late_lines = array([[c.after(line, 2) for line in pair] for pair in lines.pairs(inside)], dtype=object)      # 3
    change = c.after(c.gate("and", c.gate("or", write), _chosen(lines, RAM, device)), 1)    # 3
    data = [c.after(bit, 3) for bit in late_bus]                                            # 3: what is to be stored
    differ = c.row("xor", data)                                                             # 4
    grid, cells = c.group(f"RAM {RAM:#06x}", "memory", "a row per word: 16 gates keep it,\n16 read it and 16 change it",
                          3 * _BITS), []
    for n in range(words):
        cell = c.row("xor", color="0000FF")
        connect(cell, cell)
        cells.append(cell)
        out = c.row("and", cell)                                                            # 3
        connect(out, bus)                                                                   # 4
        connect(out, differ)                                                                # 4
        connect(c.row("and", differ), cell)                                                 # 5, and the cell at 6
    c.group("RAM ACCESS")
    outs, flips = ([grid[(3 * n + k) * _BITS:][:_BITS] for n in range(words)] for k in (1, 2))
    for n in range(words):
        connect(c.gate("and", _chosen(lines, RAM | n, [*inside, *device])), outs[n])        # 2: to read, or to write
        connect(c.gate("and", change, _chosen(late_lines, n, inside)), flips[n])            # 4
    return cells, data


def _screen_port(c, screen, bus, late_bus, lines, write):
    """Keeps every word that is stored and its address for the screen, which needs them for a few ticks, and turns its
    `write` on if they are for it."""
    bits = len(screen.index_input)
    text = "keeps the character and its place\nwhile the screen draws it"
    kept, keep = c.build(f"SCREEN {SCREEN:#06x}", "memory", text, register, 8 + bits, OE=False)
    connect([*late_bus[:8], *bus[:bits]], kept[:, 2])                                       # 1
    connect(write, keep)                                                                    # 1, and it has them at 3
    connect(kept[:8, 0], screen.char_input[:, 0])
    connect(kept[:8, 0], screen.char_input[:, 1])
    connect(kept[8:, 0], screen.index_input[:, 0])
    connect(kept[8:, 0], screen.index_input[:, 1])
    c.group("SCREEN ACCESS", "memory", "turns on the E of the screen when\nsomething is stored there")
    chosen = c.gate("and", c.gate("or", write), _chosen(lines, SCREEN, range(12, 16)))      # 2
    connect(c.after(chosen, 1), screen.write)                                               # 4


_NUMBER_BITS = [3, 12, 13, 14]  # the ones that are on in BIN. Bit 15 has to be off


def _unless_stopped(c, gate, ticks, running):
    """What repeats a gate some ticks later, but not if the CPU started again in the meantime: it takes that long that it
    could come when the new program is already running."""
    half = ticks // 2
    if ticks < 34:  # that is before anything else can start
        return c.after(gate, ticks)
    return c.after(c.gate("and", c.after(gate, half - 1), running), ticks - half)


def _bcd_port(c, bus, lines, data, read, write, running):
    """The 5 digits of BCD, and BIN, which is the number that they make. Storing something in BIN converts it to digits.
    Reading it converts the digits to a number, and leaves them as they are. In both the CPU waits (see answer()).
    data: what has each bit of the late bus of 3 ticks before. Returns the XORs of each digit, and the gate that empties
    the loops of the converter if something is connected to it."""
    c.group("BCD ACCESS", "memory", "chooses the digit or the number to\nread, or to change", 8)
    def asked(what, address, *bits):
        """On at tick 2 if the address has those bits, and the ones that choose the device, as the given one."""
        return c.gate("and", what, _chosen(lines, address, [*bits, 3, 12, 13, 14, 15]))

    reads, writes = c.gate("or", read), c.gate("or", write)                                 # 1
    read_digit, write_digit = ([asked(what, BCD | n, 0, 1, 2) for n in range(_DIGITS)] for what in (reads, writes))
    read_number, write_number = asked(reads, BIN), asked(writes, BIN)                       # 2
    # Bits 4 and 5 of the address go to the word, to read characters. With just the second one, bit 4 is on only in the
    # digits that aren't a zero on the left
    ones, blanks = asked(reads, BCD | 0x10, 4), asked(reads, BCD | 0x20, 5)                 # 2
    connect(c.gate("or", ones), bus[4])                                                     # 3
    connect(c.gate("or", blanks), bus[5])

    c.group(f"BCD {BCD:#06x}", "memory", "5 decimal digits, with 4 gates per\nbit, and which are zeros on the left",
            _BITS)
    digits, differ, change = [], [], []
    for n in range(_DIGITS):
        cell = c.row("xor", count=4, color="0000FF")
        connect(cell, cell)
        digits.append(cell)
        connect(c.row("and", cell, read_digit[n], count=4), bus[:4])                        # 3
        differ.append(c.row("xor", cell, data[:4], count=4))                                # 4
        change.append(c.gate("or", c.after(write_digit[n], 1)))                             # 4
        connect(c.row("and", differ[n], change[n], count=4), cell)                          # 5, and the cell at 6
    for n in range(_DIGITS):
        shown = c.gate("and", read_digit[n], blanks)                                        # 3
        connect(shown, bus[4])
        if n:
            connect(c.gate("or", digits[n:]), shown)

    c.group("BINARY TO BCD", "memory", "doubles the digits for each bit of\nthe number, the highest one first", _BITS)
    taken = c.row("and", data, c.after(write_number, 1))                                    # 4
    last = c.after(write_number, 2 * _BITS)                                                 # 34
    stop = c.gate("nor", last)                                                              # 35
    connect(double_dabble(c, taken, _DIGITS, [stop]), differ)                               # 35. There is nothing in
    connect(c.gate("or", last), change)                                                     # `data` in that tick

    c.group("BCD TO BINARY", "memory", "halves the digits for each bit of\nthe number, the lowest one first", _BITS)
    out = halve_digits(c, [c.row("and", cell, read_number, count=4) for cell in digits])    # 4, 7, 10... 49
    ready = _unless_stopped(c, read_number, _BIN_TICKS[LOAD], running)                      # 50
    connect(c.row("and", bits_together(c, out, _BITS), ready), bus)                         # 51
    return digits, stop


def _tram_port(c, tram, bus, late_bus, lines, read, write):
    """Gives the timer memory each address that has bit 15 on, and each word that is stored. Returns what turns on when
    it has finished, 3 ticks before the word that it read is on the bus."""
    client = tram[3][0]
    data, address, request, done, out, output = (client[k] for k in (7, 8, 9, 11, 12, 13))
    c.group("TRAM ACCESS", "memory", "gives it the address and the word,\nand says what to do with them")
    # Only the addresses that are for it: the CPU can ask for two in a row, and a register takes 3 ticks to change
    connect(late_bus[:len(address[0])], address[0][:, 2])
    connect(lines[15, 1], address[1])                                                       # 2
    connect(late_bus, data[0][:, 3])
    connect(write, data[1])                                                                 # 1
    reads, writes = (c.gate("and", lines[15, 1], c.gate("or", what)) for what in (read, write))             # 2
    connect([reads, writes], request[1])                                                    # 3
    connect([reads, writes], request[0][1, 2])  # there is something to do
    connect(reads, request[0][0, 2])            # and it is to read
    connect(done, output)
    connect(out, bus)
    return done


# ---------------------------------------------------------------------------
# Places
# ---------------------------------------------------------------------------

# Colors of the gates on the right side of the panel: one that puts something on the bus, one that takes what is there,
# one that does something else, and C
_GIVES, _TAKES, _DOES, _CARRY = "00FF00", "FF0000", "FFFF00", "FF8000"


def _right_side(rows, doglitchweld):
    """What the panel has beside its rows: the name of each gate, its color, its column and the number of its row."""
    if doglitchweld:
        return [("READ", _GIVES, 0, 0), ("WRITE", _TAKES, 0, 1), ("C", _CARRY, 0, 2)]
    # A column with what puts each row on the bus, and another one with what takes it from there. In the row of the bus,
    # that is a word of the memory. Then, the rest
    side = [("READ", _GIVES, 0, 0), ("WRITE", _TAKES, 1, 0), ("IR IN", _TAKES, 1, rows.index("IR"))]
    for k, name in enumerate(rows):
        if name[0] == "r" or name == "PC":
            side += [(f"{name} OUT", _GIVES, 0, k), (f"{name} IN", _TAKES, 1, k)]
    rest = {"PC + 1": _DOES, "r0 + 1": _DOES, "r0 - 1": _DOES, "ADDER": _GIVES, "SUB": _DOES, "C": _CARRY}
    return side + [(name, color, 2, rows.index("r0") + k) for k, (name, color) in enumerate(rest.items())]


def _place(c, pos, rows, lights, start, screen, screen_parts, doglitchweld, switches, labels):
    """Puts every part in its place: the bits to look at on the panel, the screen over it, and the rest behind. Returns
    the button, if there is one, and the parts that it adds: signs, and blocks where a row of the panel has no gate.

    rows: from the top down, by their names, the bits of each one and their two colors, which take turns every 4 bits.
    lights: the gates that go on their right side, also by their names."""
    if doglitchweld:
        rows = {name: row for name, row in rows.items() if name not in ("ADDR", "IR")}
    side = _right_side(list(rows), doglitchweld)
    height, middle, last = len(rows), pos + (_BITS // 2, 0, 0), _BITS + max(column for _, _, column, _ in side)
    panel = [(gate, colors[bit // 4 % 2], _BITS - 1 - bit, k)
             for k, (bits, *colors) in enumerate(rows.values()) for bit, gate in enumerate(bits)]
    panel += [(lights[name], color, _BITS + column, k) for name, color, column, k in side]
    for gate, color, x, k in panel:
        gate.pos, gate.color = pos + (x, 0, height - 1 - k), color
        gate.rotate("south", "up")  # its face towards the player
    start.pos = pos + (last, 1, 0)  # this one looks up, and so it fills the block in front of its position
    button = _mounted(Button, start, "FFFFFF") if switches else None
    if button:
        connect(button, start)

    if screen:
        # Its board, centered on the panel, right over it
        board = max(screen.module, key=lambda part: part.bounds.x * part.bounds.z if hasattr(part, "bounds") else 0)
        move = middle.x - board.bounds.x // 2 - board.pos.x, pos.y + 1 - board.pos.y, pos.z + height - board.pos.z
        for part in screen_parts:
            part.pos = part.pos + move

    outside = {id(start), *(id(gate) for gate, *_ in panel)}
    for group in c.groups:
        group.parts = [part for part in group.parts if id(part) not in outside]
    if doglitchweld:
        for part in (part for group in c.groups for part in group.parts):
            part.pos = middle + (0, 1, height // 2)
            part.rotate("up", "right")  # as they are by default: the Timers, 2 blocks long, stand up
        return button, []

    # The IR has just 12 bits, and neither it nor the address bus puts anything on the bus
    blocks = [PlasticBlock(pos + (x, 0, height - 1 - k), "222222", (wide, 1, 1))
              for x, k, wide in ((_BITS, 1, 2), (0, 3, 4), (_BITS, 3, 1))]
    back = max([pos.y, *(part.pos.y for part in screen_parts)])  # a gate fills the block in front of its position
    signs = _spread([group for group in c.groups if group.parts],
                    Pos(middle.x - _GROUND_WIDTH // 2, back + 10, pos.z))  # with room to stand before the first row
    names = [(name, colors[0], -3, k) for k, (name, (_, *colors)) in enumerate(rows.items())]
    names += [(name, color, last, k) for k, (name, color) in enumerate((("READ", _GIVES), ("WRITE", _TAKES),
                                                                        ("OUT", _GIVES), ("IN", _TAKES)))]
    names += [(name, color, last + 1, k) for name, color, column, k in side if _BITS + column == last]
    for name, color, x, k in [*names, ("START", "FFFFFF", last + 1, height - 1)]:
        # A sign is as tall as two rows and as two lines of its text: an empty line takes the name to one of them
        signs.append(SmallDigitalSign(pos + (x, 1, height - 2 - k // 2 * 2),
                                      _KINDS["register"] if color == "0000FF" else color,
                                      "\n" + name if k % 2 else name + "\n"))
    if screen:
        # On the back of its logic, to be read from the back: what is on the ground is there
        corner = min(part.pos.x for part in screen_parts) + _SIGN_WIDTH, back, pos.z + height
        signs += _signs(corner, "memory", "SCREEN", "each dot is a sign, and 2 gates\nthat keep it on or off", xaxis=-1,
                        zaxis=2)
    return button, blocks + signs * labels


def _spread(groups, corner):
    """Puts groups of parts on the ground, in rows from a corner to the right and to the back, by their kinds. Returns
    their signs, which stand right in front of each group."""
    kinds, signs, last = list(_KINDS), [], None
    x = y = deep = 0
    for group in sorted(groups, key=lambda group: kinds.index(group.kind)):
        if group.columns:
            for k, part in enumerate(group.parts):
                part.pos = Pos(k % group.columns, k // group.columns, 0)
        low, high = ([limit(getattr(part.pos, axis) for part in group.parts) for axis in "xyz"] for limit in (min, max))
        # Its front is what is right behind the sign: a gate of the adder sticks out, but farther to the right
        low[1] = min(part.pos.y for part in group.parts if part.pos.x < low[0] + _SIGN_WIDTH)
        wide, long = max(high[0] - low[0] + 1, _SIGN_WIDTH), high[1] - low[1] + 1
        if x and (group.kind not in (last, "adder") or x + wide > _GROUND_WIDTH):
            x, y, deep = 0, y + deep + 5, 0  # its sign, and 4 blocks to walk
        for part in group.parts:
            part.pos = part.pos + (corner.x + x - low[0], corner.y + y - low[1], corner.z - low[2])
        signs += _signs(corner + (x, y - 1, 0), group.kind, group.title, group.text)
        x, deep, last = x + wide + 3, max(deep, long), group.kind
    return signs


def _signs(pos, kind, title, text, **axes):
    """Two signs in one spot: a title in the normal font and, under it, up to two lines of text in the small one. An
    empty line raises the first one and lowers the second one, which gets that font because of the blanks at its end:
    they make it too wide for the normal one."""
    return [LargeDigitalSign(pos, _KINDS[kind], title + "\n", **axes),
            LargeDigitalSign(pos, _KINDS[kind], "\n" + text + _blanks(500), **axes)]
