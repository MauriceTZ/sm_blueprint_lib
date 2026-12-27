"""A CPU that reads its program from memory (a Von Neumann machine), with its ROM, RAM, timer memory and screen. Its
instructions, the map of the memory and how each word is coded are in assembler.py.

Memory. Every device hangs from the same bus and hears every address: its highest bits choose the one that answers. That
takes no gate, as they are just more inputs of the ANDs that choose a word in each device. To read or to store:
    tick T      the address is on the bus, and `read` or `write` is on for that tick
                (to store, the word was on the bus one tick before, and is now on the late bus)
    tick T + 1  the lines of the address, each bit as it is and inverted, are on
    tick T + 4  the word that was read is on the bus, for a tick
The timer memory can't answer that fast. It takes the upper half of the memory, so bit 15 tells the CPU to wait until it
says that it has finished. select_device() is for adding other devices.

Instructions. Everything is a pulse of one tick that goes from gate to gate, as in parser_ai.py, but there it goes
through the gates of each line of the program, and here through those of each type of instruction. Ticks from the start
of one:
    0-2    `fetch` puts the PC on the bus, as an address to read, and adds 1 to it
    6      the word is on the bus. Its lines (tick 7) go straight to the decoders, before it is kept in the IR (tick 9)
    8      the gate of its instruction turns on. From here on, each one has its own thread
    11     register A is on the bus
    12     the value is on the bus: register B or a small number, along with what EXT left for it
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

from ..assembler import (CALL, EXT, GOTO, JC, LOAD, MOVE, POP, PUSH, RAM, ROM, SCREEN, STORE, SUB, TRAM, Program,
                         assemble)
from ..blueprint import Blueprint
from ..parts import Button, LogicGate, Timer
from ..pos import *
from ..utils import _mounted, connect, num_to_bit_list
from .adder import cla_1tick
from .counter import counter, counter_decrement
from .decoder import decoder
from .register import register
from .screens.sign_character_screen import SignCharacterScreen, sign_character_screen
from .timer_ram_multiclient import timer_ram_multiclient

__all__ = ["VonNeumannCPU", "von_neumann_cpu", "select_device"]

_BITS = 16
_BANK = 128  # words of ROM that share their lines: a gate takes up to 255 connections


@dataclass
class VonNeumannCPU:
    """What von_neumann_cpu() built. In the lists of bits, bit 0 is the first one."""
    program: Program
    start: LogicGate              # a pulse here starts the program, or starts it again
    start_button: Button | None
    bus: list                     # 16 ORs. An address or a word, for a tick each
    late_bus: list                # the same, a tick later
    read: LogicGate               # OR: the address on the bus is to be read
    write: LogicGate              # OR: the late bus goes to the address on the bus
    fetch: LogicGate              # OR: an instruction starts
    registers: list               # the 16 XORs that hold each register, r0 to r7
    pc: list                      # and those of the PC: the address of the next instruction
    carry: LogicGate              # C
    ram: list                     # the 16 XORs of each word of the RAM
    tram: tuple | None            # what timer_ram_multiclient returned
    screen: SignCharacterScreen | None
    parts: list = field(repr=False, default_factory=list)


class _Circuit:
    """Makes gates that are already connected, in groups that are placed together at the end."""

    def __init__(self):
        self.groups = []  # lists of parts

    def group(self, columns=_BITS):
        """The gates that come after it are placed together, in rows of that many. Returns them."""
        self.parts, self.columns = [], columns
        self.groups.append(self.parts)
        return self.parts

    def _add(self, part):
        part.pos = Pos(len(self.parts) % self.columns, len(self.parts) // self.columns, 0)
        self.parts.append(part)
        return part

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

    def build(self, prebuild, *args, **options):
        """What a prebuild returns. Its parts are a group of their own, as it places them."""
        apart = Blueprint()
        made = prebuild(apart, *args, **options)
        self.groups.append(apart.bodies[0].childs)
        return made


def _chosen(lines, number, bits):
    """The lines that are on when some bits are those of a number."""
    return [lines[k, number >> bit & 1] for k, bit in enumerate(bits)]


def _and(gate):
    """A gate that a prebuild made as an OR, as an AND."""
    gate.controller.mode = 0
    return gate


def von_neumann_cpu(bp: Blueprint, program: Program | str, pos: Pos | Sequence = (0, 0, 0), *, ram_words: int = 32,
                    tram_words: int = 64, screen: tuple | None = (16, 2), charset: str | None = None,
                    module: str = "blue", doglitchweld: bool = True, switches: bool = True) -> VonNeumannCPU:
    """A 16 bit CPU with its program in a ROM. Press its button to start it.

    program: what assemble() returns, or a source for it.
    pos: the lower left corner of the panel. The rest is over it and behind.
    ram_words: 8 to 128, a power of 2. Each word takes 48 gates. The stack is in this memory.
    tram_words: 8 to 512, a power of 2, or 0 to leave the timer memory out. It takes about 200 parts whatever its size,
        but an access takes that many ticks at most, and half on average.
    screen: its columns and rows, or None to leave it out. It is a sign_character_screen with tiny pixels, and `module`
        and `charset` are its options. The fewer characters it can show, the fewer parts.
    doglitchweld: put the logic in a single block behind the panel. If not, on the ground behind it, a part per block.
    switches: also make the Button, on the front of `start`. Leave it off to wire your own.

    The panel shows, from the top down, the bus, the PC and the registers r0 to r7, with their highest bit on the left.
    On its right side: read, write, the carry and, in the lower corner, start."""
    pos = check_pos(pos)
    if not isinstance(program, Program):
        program = assemble(program)
    for name, words, most in (("ram_words", ram_words, 128), ("tram_words", tram_words or 8, 512)):
        if words not in (8, 16, 32, 64, 128, 256, 512) or words > most:
            raise ValueError(f"{name} must be a power of 2 from 8 to {most}, got {words}")
    c = _Circuit()

    # ---- Bus and registers -----------------------------------------------------------------------------------------
    c.group()
    bus = c.row("or", color="FF00FF")
    late_bus = c.row("or", bus)
    read, write, fetch = (c.gate("or") for _ in range(3))
    lines = c.lines(bus)
    registers = [c.build(register, _BITS) for _ in range(8)]  # each one: its bits, as [output, held, _, input], write
    for bits, _, _ in registers:                              # and output
        connect(bus, bits[:, 3])
        connect(bits[:, 0], bus)
    r0_up = c.build(counter, _BITS, precreated_swxors=registers[0][0][:, 1])[1]
    r0_down = c.build(counter_decrement, _BITS, precreated_swxors=registers[0][0][:, 1])[1]
    # The PC in two parts, as a jump only changes the lower 12 bits. Its input is the late bus: when it is known that a
    # word is a jump, the word has already left the bus
    pc_low, pc_high = c.build(register, 12), c.build(register, 4)
    connect(late_bus, [*pc_low[0][:, 3], *pc_high[0][:, 3]])
    connect([*pc_low[0][:, 0], *pc_high[0][:, 0]], bus)
    pc = concatenate([pc_low[0][:, 1], pc_high[0][:, 1]])
    pc_up = c.build(counter, _BITS, precreated_swxors=pc)[1]

    # ---- Fetch -----------------------------------------------------------------------------------------------------
    c.group()
    running = c.gate("nor")

    def then_fetch(gate):
        """The next instruction starts a tick after this gate."""
        connect(gate, [fetch, pc_low[2], pc_high[2]])

    tram, done = None, None
    if tram_words:
        tram = c.build(timer_ram_multiclient, _BITS, tram_words, 1)
        done = _tram_port(c, tram, bus, late_bus, read, write)

    def answer(token):
        """A tick after the address was on the bus, a gate asks whether its device has finished. Returns the gates that
        say so, 2 ticks before the word is on the bus: one for the devices that take a fixed time, another for the timer
        memory."""
        if not tram:
            return [c.after(token, 1)]
        waiting = c.gate("xor", c.gate("and", token, lines[15, 1]))
        connect(waiting, waiting)
        answered = c.gate("and", waiting, done)
        connect(c.after(answered, 1), waiting)
        return [c.gate("and", token, lines[15, 0]), answered]

    asked = c.gate("and", fetch, running)                                # 1
    connect(asked, [read, pc_up])                                        # 2, and the PC changes at 4
    here = c.gate("or", *answer(c.after(asked, 2)))                      # 5
    on_bus = c.gate("and", here, running)                                # 6: the word is on the bus
    decode = c.after(on_bus, 1)                                          # 7: and its lines are on

    # ---- Decoders --------------------------------------------------------------------------------------------------
    def instruction(op, *others):
        """On at tick 8 if the word has that instruction, and the other gates are on."""
        return c.gate("and", decode, _chosen(lines[12:], op, range(4)), *others)

    ir, ir_write = c.build(register, 12, OE=False)
    connect(bus[:12], ir[:, 2])
    connect(on_bus, ir_write)
    ir = ir[:, 0]                                                        # 9

    # Register A, for the instructions that may use it, on the bus at 11
    read_a = c.row("and", lines[14, 1], count=8)                         # 8
    decoder(None, 8, precreated_inputs_binary=lines[5:8], precreated_outputs=read_a, precreated_output_enable=decode)
    # The value, on the bus at 12, for the ones that take it: register B, or a number of the word...
    takes_value = c.gate("nand", lines[13, 1], lines[12, 1])             # 8
    read_b = c.row("and", lines[11, 1], count=8)                         # 8
    decoder(None, 8, precreated_inputs_binary=lines[:3], precreated_outputs=read_b, precreated_output_enable=decode)
    for k, (_, _, output) in enumerate(registers):
        connect([read_a[k], c.gate("and", read_b[k], takes_value)], output)
    decoded = c.gate("or", decode)                                       # 8
    value_next = c.gate("and", decoded, takes_value)                     # 9
    number = c.row("and", ir[:11], c.gate("nor", ir[11]), count=11)      # 11
    connect(c.after(value_next, 1), number[:5])                          # 10
    connect(c.after(c.gate("and", decode, lines[14, 0]), 2), number[5:8])
    connect(c.after(c.gate("and", decode, lines[14, 0], lines[15, 1]), 2), number[8:])
    connect(number, bus[:11])
    # ...along with the higher bits that EXT left, if it was the instruction before
    extra, extra_write, extra_output = c.build(register, 12)
    connect(bus[:12], extra[:, 3])
    connect(extra[:, 0], bus[4:])
    connect([on_bus, bus[15], bus[13], bus[12]], _and(extra_write))      # 7: EXT, or a jump, which doesn't use it
    pending = c.gate("xor")
    connect(pending, pending)
    connect([pending, value_next], _and(extra_output))                   # 10
    connect(c.after(extra_output, 1), pending)

    # Register D, which takes what is on the bus while this is on
    to_register = c.gate("or")
    write_d = [_and(r[1]) for r in registers]
    decoder(None, 8, precreated_inputs_binary=c.lines(ir[8:11]), precreated_outputs=write_d,
            precreated_output_enable=to_register)

    # ---- Adder -----------------------------------------------------------------------------------------------------
    # Its paths take the same time, so what goes in for a tick comes out for a tick, 5 later: it needs no registers
    adder = c.build(cla_1tick, _BITS)
    connect(late_bus, adder[0])                                          # 13: register A
    connect(bus, adder[1])                                               # 13: the value
    connect(adder[8], bus)                                               # 19
    subtract, adder_output = adder[9], adder[10]
    [[carry, _, carry_input]], carry_write = c.build(register, 1, OE=False)
    connect(adder[6][-1], carry_input)                                   # 17

    # ---- Threads ---------------------------------------------------------------------------------------------------
    c.group()
    ram_bit = bus[int(math.log2(RAM))]  # with r0 on the bus, makes its address
    r0_output, to_pc = registers[0][2], [pc_low[1], pc_high[1]]

    move = instruction(MOVE)
    then_fetch(move)                                                     # 9
    connect(c.after(move, 3), to_register)                               # 12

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

    loads = c.after(instruction(LOAD), 3)
    connect(loads, read)                                                 # 12
    arrives = answer(c.after(loads, 2))                                  # 14
    for gate in arrives:
        then_fetch(gate)                                                 # 15
    connect(c.gate("or", *arrives), to_register)                         # 16

    stores = c.after(instruction(STORE), 3)
    connect(stores, write)                                               # 12
    for gate in answer(c.after(stores, 2)):                              # 14
        then_fetch(gate)                                                 # 15

    push = c.after(instruction(PUSH), 2)
    connect(push, [r0_output, r0_up])                                    # 11: r0 on the bus at 13, when it changes
    push = c.after(push, 1)
    then_fetch(push)                                                     # 12
    connect(c.after(push, 1), [ram_bit, write])                          # 13

    pop = instruction(POP)  # and RET, which has bit 11 on
    connect(pop, r0_down)                                                # 9: r0 changes at 11
    pop = c.after(pop, 2)
    connect(pop, r0_output)                                              # 11: on the bus at 13
    connect(c.after(pop, 2), [ram_bit, read])                            # 13: and the word at 17
    pop = c.after(instruction(POP, lines[11, 0]), 3)
    then_fetch(pop)                                                      # 12
    connect(c.after(pop, 5), to_register)                                # 17
    connect(c.after(instruction(POP, lines[11, 1]), 10), to_pc)          # 19

    call = c.after(instruction(CALL), 3)
    connect(call, [pc_low[2], pc_high[2]])                               # 12: the PC on the bus at 14
    call = c.after(call, 1)
    connect(call, [r0_output, r0_up])                                    # 13: r0 on the bus at 15, when it changes
    call = c.after(call, 1)
    connect(call, to_pc)                                                 # 14: the value, on the late bus at 13
    connect(c.after(call, 1), [ram_bit, write])                          # 15

    connect(c.after(instruction(GOTO), 5), to_pc)                        # 14

    ext = instruction(EXT)
    connect(ext, pending)                                                # 9
    then_fetch(ext)                                                      # 9

    # The jumps don't wait for the lines of the word: they are known by the bits that are on (see assembler.py)
    jump = c.gate("and", on_bus, bus[12:])                               # 7
    jump_if = c.gate("and", on_bus, bus[12:15], carry)                   # 7
    connect([jump, jump_if], pc_low[1])                                  # 8
    then_fetch(c.after(instruction(JC, c.gate("nor", carry)), 1))        # 10
    then_fetch(c.after(pc_low[1], 1))  # 2 ticks after the PC is written: its new value is ready then

    # ---- Memories --------------------------------------------------------------------------------------------------
    _rom(c, program.words, bus, read)
    ram = _ram(c, ram_words, bus, late_bus, read, write)
    shown, screen_parts = None, []
    if screen:
        apart = Blueprint()
        shown = sign_character_screen(apart, *screen, pixels="tiny", module=module, charset=charset, cursor=False,
                                      doglitchweld=doglitchweld, switches=False)
        screen_parts = apart.bodies[0].childs
        _screen_port(c, shown, bus, late_bus, write)

    # ---- Start -----------------------------------------------------------------------------------------------------
    c.group()
    start = c.gate("or", color="FFFFFF")
    ready = c.gate("nor", start, c.after(start, 1))
    pulse = c.gate("and", start, ready)
    # Nothing can start or be decoded for 37 ticks, nor `start` be used again: a pulse twice, twice, twice... as long
    held = [pulse]
    for ticks in (1, 2, 4, 8, 16):
        held.append(c.gate("or", held[-1], c.after(held[-1], ticks)))
    connect(held, running)
    connect(held[1:], ready)
    if tram:
        # By then every instruction has ended, or waits for the timer memory: say that it has finished
        client = tram[3][0]
        connect(c.after(pulse, 24), [client[10], client[9][1]])
    connect(c.after(pulse, 35), decoded)    # if EXT left something, use it
    go = c.after(pulse, 46)
    connect(go, [*to_pc, ir_write])         # with 0 on the bus, the PC and the IR are 0, and the PC starts...
    connect(c.after(go, 3), to_register)    # ...and so is register 0, which is the one that the IR chooses now

    # ---- Places ----------------------------------------------------------------------------------------------------
    held_bits = [list(bits[:, 1]) for bits, _, _ in registers]
    rows = [(bus, "FF00FF", "A000A0"), (pc, "FFFF00", "A0A000"), *((bits, "0000FF", "0000A0") for bits in held_bits)]
    side = [(read, "00FF00"), (write, "FF0000"), (carry, "FF8000")]
    button = _place(c, pos, rows, side, start, shown, screen_parts, doglitchweld, switches)
    parts = [part for group in c.groups for part in group] + screen_parts + ([button] if button else [])
    bp.add(parts)
    return VonNeumannCPU(program, start, button, bus, late_bus, read, write, fetch, held_bits, list(pc), carry, ram,
                         tram, shown, parts)


def select_device(bp: Blueprint, cpu: VonNeumannCPU, start: int, pos: Pos | Sequence) -> tuple[LogicGate, LogicGate]:
    """To add a device to the memory of a CPU: two gates, on when it reads from the 4096 addresses that begin at `start`
    and when it stores there. `start` is a multiple of 0x1000 that no other device has: 0x3000 to 0x7000 are free.

    They turn on for a tick, 2 ticks after the address was on the bus. A word that is read has to turn on the gates that
    are connected to the bus a tick after that, and a word to store was on the late bus along with the address:
        reads, writes = select_device(bp, cpu, 0x3000, (20, 0, 0))
        connect(reads, ands), connect(switches, ands), connect(ands, cpu.bus)
        connect(cpu.late_bus, timers_of_2_ticks), connect(timers_of_2_ticks, a_register), connect(writes, its_write)"""
    pos, device = check_pos(pos), start >> 12
    taken = {ROM >> 12, RAM >> 12, *[SCREEN >> 12] * bool(cpu.screen), *range(TRAM >> 12, 16 if cpu.tram else 0)}
    if start != device << 12 or device not in range(16) or device in taken:
        raise ValueError(f"start must be a multiple of 0x1000 that no other device has, got {start:#x}")
    lines, chosen = [], []
    for k, bit in enumerate(cpu.bus[12:]):
        lines.append(LogicGate(pos + (k, 0, 0), "FF0000", "or" if device >> k & 1 else "nor"))                      # 1
        connect(bit, lines[-1])
    for k, what in enumerate((cpu.read, cpu.write)):
        asked = LogicGate(pos + (4 + k, 0, 0), "FF0000", "or")                                                      # 1
        connect(what, asked)
        chosen.append(LogicGate(pos + (4 + k, 1, 0), "0000FF", "and"))                                              # 2
        connect([*lines, asked], chosen[-1])
        bp.add(asked)
    bp.add(lines, chosen)
    return tuple(chosen)


# ---------------------------------------------------------------------------
# Devices. The ticks in their comments count from T, when the address is on the bus
# ---------------------------------------------------------------------------

def _rom(c, words, bus, read):
    """A gate for each word that isn't 0, which turns on the bits that it has."""
    address = [*range(len(words).bit_length()), *range(12, 16)]  # the lower bits, and the ones that choose the device
    for first in range(0, len(words), _BANK):
        bank = [(n, word) for n, word in enumerate(words[first:first + _BANK], first) if word]
        if not bank:
            continue
        c.group()
        lines, reads = c.lines([bus[bit] for bit in address]), c.gate("or", read)           # 1
        out = array(c.row("or", color="0000FF"), dtype=object)
        for n, word in bank:
            chosen = c.gate("and", reads, _chosen(lines, ROM | n, address))                 # 2
            connect(chosen, out[num_to_bit_list(word, _BITS)])                              # 3
        connect(out, bus)                                                                   # 4


def _ram(c, words, bus, late_bus, read, write):
    """A memory of 3 gates per bit: the XOR that holds it, an AND to read it and another one to change it. To store a
    word it reads the one that was there, and the bits that differ from it are the ones to change: that takes an XOR per
    column, instead of one more gate per bit. The old word gets to the bus too, in a tick when nobody uses it."""
    address = [*range(int(math.log2(words))), *range(12, 16)]
    c.group()
    lines = c.lines([bus[bit] for bit in address])                                          # 1
    asked, writes = c.gate("or", read, write), c.gate("or", write)                          # 1
    late_lines = array([[c.after(line, 2) for line in pair] for pair in lines[:-4]], dtype=object)          # 3
    change = c.after(c.gate("and", writes, _chosen(lines[-4:], RAM, range(12, 16))), 1)     # 3
    data = [c.after(bit, 3) for bit in late_bus]                                            # 3: what is to be stored
    differ = c.row("xor", data)                                                             # 4
    grid, cells = c.group(3 * _BITS), []
    for n in range(words):
        cell = c.row("xor", color="0000FF")
        connect(cell, cell)
        cells.append(cell)
        out = c.row("and", cell)                                                            # 3
        connect(out, bus)                                                                   # 4
        connect(out, differ)                                                                # 4
        connect(c.row("and", differ), cell)                                                 # 5, and the cell at 6
    c.group()
    outs, flips = ([grid[(3 * n + k) * _BITS:][:_BITS] for n in range(words)] for k in (1, 2))
    for n in range(words):
        connect(c.gate("and", asked, _chosen(lines, RAM | n, address)), outs[n])            # 2
        connect(c.gate("and", change, _chosen(late_lines, n, address[:-4])), flips[n])      # 4
    return cells


def _screen_port(c, screen, bus, late_bus, write):
    """Keeps every word that is stored and its address for the screen, which needs them for a few ticks, and turns its
    `write` on if they are for it."""
    bits = len(screen.index_input)
    kept, keep = c.build(register, 8 + bits, OE=False)
    connect([*late_bus[:8], *bus[:bits]], kept[:, 2])                                       # 1
    connect(write, keep)                                                                    # 1, and it has them at 3
    connect(kept[:8, 0], screen.char_input[:, 0])
    connect(kept[:8, 0], screen.char_input[:, 1])
    connect(kept[8:, 0], screen.index_input[:, 0])
    connect(kept[8:, 0], screen.index_input[:, 1])
    c.group()
    lines = c.lines(bus[12:])                                                               # 1
    chosen = c.gate("and", c.gate("or", write), _chosen(lines, SCREEN, range(12, 16)))      # 2
    connect(c.after(chosen, 1), screen.write)                                               # 4


def _tram_port(c, tram, bus, late_bus, read, write):
    """Gives the timer memory each address that has bit 15 on, and each word that is stored. Returns what turns on when
    it has finished, 3 ticks before the word that it read is on the bus."""
    client = tram[3][0]
    data, address, request, done, out, output = (client[k] for k in (7, 8, 9, 11, 12, 13))
    c.group()
    chosen, asked = c.gate("or", bus[int(math.log2(TRAM))]), c.gate("or", read, write)      # 1
    # Only the addresses that are for it: the CPU can ask for two in a row, and a register takes 3 ticks to change
    connect(late_bus[:len(address[0])], address[0][:, 2])
    connect([chosen, asked], _and(address[1]))                                              # 2
    connect(late_bus, data[0][:, 3])
    connect(write, data[1])                                                                 # 1
    reads, writes = (c.gate("and", chosen, c.gate("or", what)) for what in (read, write))   # 2
    connect([reads, writes], request[1])                                                    # 3
    connect([reads, writes], request[0][1, 2])  # there is something to do
    connect(reads, request[0][0, 2])            # and it is to read
    connect(done, output)
    connect(out, bus)
    return done


# ---------------------------------------------------------------------------
# Places
# ---------------------------------------------------------------------------

def _place(c, pos, rows, side, start, screen, screen_parts, doglitchweld, switches):
    """Puts every part in its place: the bits to look at on the panel, the screen over it, and the rest behind. Returns
    the button, if there is one.

    rows: from the top down, the bits of each one and its two colors, which take turns every 4 bits.
    side: the gates on their right, also from the top down, each one with its color."""
    height, middle = len(rows), pos + (_BITS // 2, 0, 0)
    panel = [(gate, colors[bit // 4 % 2], (_BITS - 1 - bit, 0, height - 1 - k))
             for k, (bits, *colors) in enumerate(rows) for bit, gate in enumerate(bits)]
    panel += [(gate, color, (_BITS, 0, height - 1 - k)) for k, (gate, color) in enumerate(side)]
    for gate, color, place in panel:
        gate.pos, gate.color = pos + place, color
        gate.rotate("south", "up")  # its face towards the player
    start.pos = pos + (_BITS, 1, 0)  # this one looks up, and so it fills the block in front of its position
    button = _mounted(Button, start, "FFFFFF") if switches else None
    if button:
        connect(button, start)

    if screen:
        # Its board, centered on the panel, right over it
        board = max(screen.module, key=lambda part: part.bounds.x * part.bounds.z if hasattr(part, "bounds") else 0)
        move = middle.x - board.bounds.x // 2 - board.pos.x, pos.y + 1 - board.pos.y, pos.z + height - board.pos.z
        for part in screen_parts:
            part.pos = part.pos + move

    outside = {id(start), *(id(gate) for gate, _, _ in panel)}
    rest = [[part for part in parts if id(part) not in outside] for parts in c.groups]
    if doglitchweld:
        for part in (part for parts in rest for part in parts):
            part.pos = middle + (0, 1, height // 2)
            part.rotate("up", "right")  # as they are by default: the Timers, 2 blocks long, stand up
    else:
        _spread([parts for parts in rest if parts],
                Pos(pos.x, max([pos.y, *(part.pos.y for part in screen_parts)]) + 4, pos.z))
    return button


def _spread(groups, corner, width=80):
    """Puts groups of parts on the ground, side by side in rows, from a corner to the back and to the right."""
    x = y = deep = 0
    for parts in groups:
        low = [min(getattr(part.pos, axis) for part in parts) for axis in "xyz"]
        wide, long = (max(getattr(part.pos, axis) for part in parts) - least + 3 for axis, least in zip("xy", low))
        if x and x + wide > width:
            x, y, deep = 0, y + deep, 0
        for part in parts:
            part.pos = part.pos + (corner.x + x - low[0], corner.y + y - low[1], corner.z - low[2])
        x, deep = x + wide, max(deep, long)
