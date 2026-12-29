"""Assembler of the CPU in prebuilds/von_neumann_cpu.py, and an emulator to try its programs without the game.
docs/cpu_assembler.md is the guide for writing them, with examples.

The CPU has 8 registers of 16 bits, r0-r7, and a single memory for everything: the program, its data, the stack and the
screen share 65536 addresses with 16 bits in each one. The highest bits of an address choose the device:

    ROM     0x0000   the program, from address 0 on, and the data of its rom segment right after it
    RAM     0x1000   fast memory. The stack is here: r0 is its pointer, which starts at 0, and it grows up
    SCREEN  0x2000   an address per position, row by row. Storing a character's code there shows it
    BCD     0x7000   5 decimal digits, an address for each one, the units first. BCD+'0' and BCD+' ' give their characters
    BIN     0x7008   the number that those digits make. Storing one there changes them, so it is a converter both ways
    TRAM    0x8000   timer memory: many words in few parts, with a cache. The CPU has to wait for the pages that aren't
                     in it or, if it's left out, for each word

A device repeats all over its part of the memory: with 32 words of RAM, 0x1020 is 0x1000 again. The rest reads 0.

Instructions. An address or a value is a number, a label, a register, or the sum of a number and a register:
    MOVE r1, r2           r2 = r1                     SET r1, 500          r1 = 500
    ADD r1, r2, r3        r3 = r1 + r2                LOAD r1, address     r1 = memory[address]
    SUB r1, 5, r3         r3 = r1 - 5                 STORE r1, address    memory[address] = r1
    PUSH r1               to the stack, and r0 + 1    POP r1               r0 - 1, and from the stack
    CALL address          PUSH the next address, and  RET                  POP the address to go on from
                          go there                    HALT                 stop
    JUMP address          go there                    JC label             go there if C is on
C is on if the last ADD went over 65535, or if the last SUB went under 0 (its first number was the smallest one).
ROM, RAM, SCREEN, BCD, BIN and TRAM are the first address of each device, so `STORE r1, SCREEN+r2` writes a character at
the position in r2. In such a sum the number and the register are joined bit by bit, so the number has to end in 4 zeros,
and 1s of both in the same place don't add up: use the start of a device or of a table that is aligned.

Names of the CPU of parser_ai.py also work. Its instructions for each memory are the same LOAD and STORE with the start
of a device added, so they take addresses from 0 on: READROM, READRAM, READRAMA, WRITERAM, WRITERAMA, READTRAM,
WRITETRAM and PUTCHAR. ADDI, SUBI and PULL are ADD, SUB and POP.

Lines: `label: INSTRUCTION arguments  # comment`. `.segment code` and `.segment rom` split the program and its data.
.word 1, 0x10, label    words
.asciiz "text"          the code of each character, and a 0

Words. Each instruction takes one, and another one before it (EXT) if its number doesn't fit:
    15-12 instruction, 11 whether it uses register B, 10-8 register D (where the result goes), 7-5 register A,
    2-0 register B. Without it, a small number: bits 4-0, and also 7-5 and 10-8 if the instruction doesn't use them
    EXT holds bits 15-4 of the number of the next instruction, and JUMP and JC bits 11-0 of an address: they stay in the
    same device
"""
import ast
import re
from dataclasses import dataclass, field

__all__ = ["ROM", "RAM", "SCREEN", "BCD", "BIN", "TRAM", "Program", "assemble", "CpuEmulator"]

ROM, RAM, SCREEN, BCD, BIN, TRAM = 0x0000, 0x1000, 0x2000, 0x7000, 0x7008, 0x8000
_DEVICES = {"ROM": ROM, "RAM": RAM, "SCREEN": SCREEN, "BCD": BCD, "BIN": BIN, "TRAM": TRAM}

# The instructions, bits 15-12 of a word. The circuit counts on how they are grouped:
# - bit 14 on: they read register A, or it doesn't matter
# - bits 13 and 12 on: they don't take a value (see _value)
# - 1111 and 0111, the jumps: they are known by the bits that are on, without waiting for the ones that are off
HALT, MOVE, LOAD, POP, ADD, SUB, STORE, JC, PUSH, CALL, GOTO, EXT = range(12)
JUMP = 15
_USES_B = 1 << 11

# How many ticks each one takes, from one instruction to the next
_TICKS = {MOVE: 9, LOAD: 15, POP: 12, ADD: 14, SUB: 14, STORE: 15, JC: 10, PUSH: 12, CALL: 16, GOTO: 16, EXT: 9,
          JUMP: 10}
_RET_TICKS = 21
_BIN_TICKS = {LOAD: 48, STORE: 27}  # how much longer they take with BIN, which has to find the number or its digits

# The other names: (instruction, start of the device that its address is in)
_ALIASES = {"ADDI": ("ADD", None), "SUBI": ("SUB", None), "PULL": ("POP", None), "READROM": ("LOAD", ROM),
            "READRAM": ("LOAD", RAM), "READRAMA": ("LOAD", RAM), "READTRAM": ("LOAD", TRAM),
            "WRITERAM": ("STORE", RAM), "WRITERAMA": ("STORE", RAM), "WRITETRAM": ("STORE", TRAM),
            "PUTCHAR": ("STORE", SCREEN)}
_ARGUMENTS = {"MOVE": 2, "SET": 2, "ADD": 3, "SUB": 3, "LOAD": 2, "STORE": 2, "PUSH": 1, "POP": 1, "CALL": 1, "RET": 0,
              "JUMP": 1, "JC": 1, "HALT": 0}

_TOKEN = re.compile(r'''"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\#.*|[+,]|[^\s,+"'#]+''')


@dataclass
class _Line:
    """An instruction, or some words of data."""
    number: int        # in the source
    text: str
    name: str
    args: list         # each one, a list with the terms that it adds up
    address: int = 0
    size: int = 1      # in words


@dataclass
class Program:
    """What assemble() returns."""
    words: list                                 # the contents of the ROM, from address 0
    labels: dict = field(default_factory=dict)  # the address of each one
    lines: list = field(default_factory=list)   # (address, its words, the line of the source)

    def __str__(self):
        """The listing: the address of each line, its words and its text."""
        names = {}
        for name, address in self.labels.items():
            names.setdefault(address, []).append(name)
        out, seen = [], set()
        for address, words, text in self.lines:
            for name in names.get(address, []) if address not in seen else []:
                out.append(f"{name}:")
            seen.add(address)
            shown = " ".join(f"{word:04X}" for word in words[:4]) + " ..." * (len(words) > 4)
            out.append(f"  {address:04X}  {shown:24s} {text}")
        return "\n".join(out)


def assemble(source: str) -> Program:
    """Turns a program into the words of the ROM. What it understands is in the docstring of this file. An error is a
    SyntaxError with the number of the line."""
    segments, segment = {"code": [], "rom": []}, "code"
    labels, pending = {}, []  # each label, the line that it is on, or None if it is the end of a segment
    for number, text in enumerate(source.split("\n"), 1):
        tokens = [token for token in _TOKEN.findall(text) if not token.startswith("#")]
        while tokens and tokens[0].endswith(":"):
            name = tokens.pop(0)[:-1]
            if not name or name in labels or name in _DEVICES or _register(name) is not None or _is_number(name):
                raise SyntaxError(f"line {number}: {name!r} can't be a label, or is one already")
            labels[name] = None
            pending.append(name)
        if not tokens:
            continue
        name = tokens.pop(0)
        if name == ".segment":
            if len(tokens) != 1 or tokens[0] not in segments:
                raise SyntaxError(f"line {number}: the segments are {' and '.join(segments)}")
            for label in pending:
                labels[label] = segment
            segment, pending = tokens[0], []
            continue
        line = _Line(number, text.split(":", 1)[-1].strip() if text.lstrip().split()[0].endswith(":") else text.strip(),
                     name, _arguments(tokens, number))
        if name.startswith("."):
            if name not in (".word", ".asciiz") or not line.args:
                raise SyntaxError(f"line {number}: what is {line.text!r}? Data is .word or .asciiz")
            if name == ".asciiz":
                if len(line.args) != 1 or len(line.args[0]) != 1 or line.args[0][0][0] != '"':
                    raise SyntaxError(f'line {number}: .asciiz takes a "text"')
                line.args = [[str(ord(char))] for char in _characters(line.args[0][0], number)] + [["0"]]
            line.size = len(line.args)
        for label in pending:
            labels[label] = line
        pending = []
        segments[segment].append(line)
    for label in pending:
        labels[label] = segment

    # Numbers that don't fit in an instruction take a word more, and that moves the labels after it, which can make
    # other numbers grow: again until nothing changes
    lines = [line for part in segments.values() for line in part]
    ends = {}
    while True:
        address = 0
        for name, part in segments.items():
            for line in part:
                line.address = address
                address += line.size
            ends[name] = address
            address += name == "code"  # a 0, HALT, so that the CPU doesn't run into the data
        where = {name: line.address if isinstance(line, _Line) else ends[line] for name, line in labels.items()}
        coded = [_words(line, {**where, **_DEVICES}) for line in lines]
        if all(len(words) == line.size for words, line in zip(coded, lines)):
            break
        for words, line in zip(coded, lines):
            line.size = max(line.size, len(words))
    if address > RAM - ROM:
        raise SyntaxError(f"the program takes {address} words, and only {RAM - ROM} fit in the ROM")
    contents = [0] * address
    for words, line in zip(coded, lines):
        contents[line.address:line.address + line.size] = words
    return Program(contents, where, [(line.address, words, line.text) for words, line in zip(coded, lines)])


def _register(name):
    """The number of a register, or None if it isn't one."""
    return int(name[1]) if re.fullmatch("[rR][0-7]", name) else None


def _is_number(text):
    try:
        int(text, 0)
    except ValueError:
        return False
    return True


def _characters(quoted, number):
    """What is written in quotes, with escapes such as \\n."""
    try:
        return ast.literal_eval(quoted)
    except SyntaxError:
        raise SyntaxError(f"line {number}: there is a wrong \\ in {quoted}") from None


def _arguments(tokens, number):
    """The arguments of a line, each one as the list of terms that it adds up. Commas are optional between them."""
    args, joined = [], False
    for token in tokens:
        if token == "+":
            if not args or joined:
                raise SyntaxError(f"line {number}: there is a + with nothing before it")
            joined = True
        elif token != ",":
            if joined:
                args[-1].append(token)
            else:
                args.append([token])
            joined = False
    if joined:
        raise SyntaxError(f"line {number}: there is a + with nothing after it")
    return args


def _value(line, terms, names):
    """(number, register or None) that some terms add up to."""
    total, register = 0, None
    for term in terms:
        if _register(term) is not None:
            if register is not None:
                raise SyntaxError(f"line {line.number}: only one register fits in {'+'.join(terms)}")
            register = _register(term)
        elif term in names:
            total += names[term]
        elif term[0] == "'":
            char = _characters(term, line.number)
            if len(char) != 1:
                raise SyntaxError(f"line {line.number}: {term} should be a single character")
            total += ord(char)
        elif _is_number(term):
            total += int(term, 0)
        else:
            raise SyntaxError(f"line {line.number}: {term!r} isn't a number, a register or a label")
    if not -0x8000 <= total <= 0xFFFF:
        raise SyntaxError(f"line {line.number}: {total} doesn't fit in 16 bits")
    return total & 0xFFFF, register


def _words(line, names):
    """The words of a line, with its labels where they are now."""
    if line.name.startswith("."):
        values = [_value(line, terms, names) for terms in line.args]
        if any(register is not None for _, register in values):
            raise SyntaxError(f"line {line.number}: data can't be a register")
        return [number for number, _ in values]
    name, device = _ALIASES.get(line.name.upper(), (line.name.upper(), None))
    if name not in _ARGUMENTS:
        raise SyntaxError(f"line {line.number}: there is no instruction {line.name}")
    if len(line.args) != _ARGUMENTS[name]:
        raise SyntaxError(f"line {line.number}: {line.name} takes {_ARGUMENTS[name]} argument(s), not {len(line.args)}")

    def register(terms):
        number, which = _value(line, terms, names)
        if which is None or number:
            raise SyntaxError(f"line {line.number}: {'+'.join(terms)} should be a register")
        return which

    def coded(op, terms, *, d=0, a=0, start=None):
        """The words of an instruction that takes a value."""
        number, b = _value(line, terms, names)
        if start is not None:
            number |= start
        word = op << 12 | d << 8 | a << 5
        if b is not None:
            if number & 15:
                raise SyntaxError(f"line {line.number}: a number that goes with a register has to be a multiple of 16")
            words = [word | _USES_B | b]
        else:
            fits = 32 if op in (ADD, SUB, STORE) else 256 if op in (MOVE, LOAD) else 2048
            if number < fits:
                return [word | number]
            words = [word | number & 15]
        return [EXT << 12 | number >> 4] + words if number >> 4 else words

    match name, line.args:
        case "MOVE", [value, where]:
            return coded(MOVE, value, d=register(where))
        case "SET", [where, value]:
            return coded(MOVE, value, d=register(where))
        case ("ADD" | "SUB"), [first, second, where]:
            return coded(ADD if name == "ADD" else SUB, second, a=register(first), d=register(where))
        case "LOAD", [where, address]:
            return coded(LOAD, address, d=register(where), start=device)
        case "STORE", [value, address]:
            return coded(STORE, address, a=register(value), start=device)
        case "PUSH", [value]:
            return coded(PUSH, value)
        case "POP", [where]:
            return [POP << 12 | register(where) << 8]
        case "CALL", [address]:
            return coded(CALL, address)
        case "RET", _:
            return [POP << 12 | _USES_B]
        case "HALT", _:
            return [HALT]
        case ("JUMP" | "JC"), [address]:
            number, which = _value(line, address, names)
            if which is None and number >> 12 == line.address + 1 >> 12:
                return [(JUMP if name == "JUMP" else JC) << 12 | number & 0xFFF]
            if name == "JC":
                raise SyntaxError(f"line {line.number}: JC only goes to a label or a number in its own device")
            return coded(GOTO, address)


class CpuEmulator:
    """Runs a Program as the CPU does, instruction by instruction.

    cpu = CpuEmulator(assemble(source))
    cpu.run()             until it stops, or for a number of instructions
    print(cpu.text())     what is on the screen
    registers, pc, carry, ram, tram, screen (the codes) and digits (of BCD, the units first) are what is in each place,
    and `ticks` how long the CPU would have taken (40 per second), without what it waits for the TRAM."""

    def __init__(self, program: Program, ram_words: int = 32, tram_words: int = 64, screen: tuple = (16, 2),
                 bcd: bool = True):
        self.program, self.size = program, screen
        self.rom_words = 1 << len(program.words).bit_length()  # with a 0 after the last one, which stops it
        self.registers, self.ram, self.tram = [0] * 8, [0] * ram_words, [0] * tram_words
        self.screen, self.digits = [32] * (screen[0] * screen[1]), [0] * 5 * bcd
        self.pc = self.extra = self.ticks = self.steps = 0
        self.carry = self.halted = False

    def _where(self, address):
        """(list, index) of an address, or None if there is nothing there."""
        device = address >> 12
        if device == ROM >> 12:
            place = self.program.words, address & self.rom_words - 1
        elif device == RAM >> 12:
            place = self.ram, address & len(self.ram) - 1
        elif device == SCREEN >> 12:
            place = self.screen, address & (1 << (len(self.screen) - 1).bit_length()) - 1
        else:
            place = self.tram if address & TRAM else [], address & max(len(self.tram) - 1, 0)
        return place if place[1] < len(place[0]) else None

    def _digits_at(self, address):
        """Which digits an address is for: a slice of the ones of BCD, all of them for BIN, or None for other devices."""
        if not self.digits or address >> 12 != BCD >> 12:
            return None
        return slice(None) if address & 8 else slice(address & 7, (address & 7) + 1)

    def load(self, address: int) -> int:
        digits = self._digits_at(address)
        if digits is not None:
            word = sum(digit * 10 ** k for k, digit in enumerate(self.digits[digits]))
            if address & 8:
                return word & 0xFFFF
            # Bits 4 and 5 come from the address, to make a character of a digit. With just the second one, a zero on the
            # left is a blank, 0x20, and any other digit has both
            shown = address & 0x20 and (digits.start == 0 or any(self.digits[digits.start:]))
            return word | address & 0x30 | (0x10 if shown else 0)
        place = self._where(address)
        return place[0][place[1]] if place and place[0] is not self.screen else 0

    def store(self, address: int, value: int):
        digits = self._digits_at(address)
        if digits is not None:
            count = len(self.digits[digits])
            self.digits[digits] = [value // 10 ** k % 10 for k in range(5)] if address & 8 else [value & 15] * count
            return
        place = self._where(address)
        if place and place[0] is not self.program.words:
            place[0][place[1]] = value & 0xFF if place[0] is self.screen else value

    def _next(self):
        """The word of the next instruction. A program can't run from BCD or BIN: it reads a 0 there, and stops."""
        return self.load(self.pc) if self._digits_at(self.pc) is None else 0

    def step(self) -> bool:
        """Runs an instruction. False if the CPU has stopped."""
        if self.halted:
            return False
        r, word = self.registers, self._next()
        op, uses_b, d, a, b = word >> 12, word & _USES_B, word >> 8 & 7, word >> 5 & 7, word & 7
        self.pc = self.pc + 1 & 0xFFFF
        self.steps += 1
        if op not in _TICKS:
            self.halted = True
            return False
        self.ticks += _RET_TICKS if op == POP and uses_b else _TICKS[op]
        if op == EXT:
            self.extra = word << 4 & 0xFFFF
            return True
        if op & 3 == 3:
            value = 0
        elif uses_b:
            value = r[b] | self.extra
        else:
            value = word & (0x1F if op in (ADD, SUB, STORE) else 0xFF if op in (MOVE, LOAD) else 0x7FF) | self.extra
        if op & 3 != 3:
            self.extra = 0
        if op in _BIN_TICKS and value & 8 and self._digits_at(value) is not None:
            self.ticks += _BIN_TICKS[op]
        match op:
            case 1:
                r[d] = value
            case 2:
                r[d] = self.load(value)
            case 3:
                r[0] = r[0] - 1 & 0xFFFF
                value = self.load(RAM | r[0])
                if uses_b:
                    self.pc = value
                else:
                    r[d] = value
            case 4:
                self.carry, r[d] = r[a] + value > 0xFFFF, r[a] + value & 0xFFFF
            case 5:
                self.carry, r[d] = r[a] < value, r[a] - value & 0xFFFF
            case 6:
                self.store(value, r[a])
            case 8 | 9:
                self.store(RAM | r[0], value if op == PUSH else self.pc)
                r[0] = r[0] + 1 & 0xFFFF
                if op == CALL:
                    self.pc = value
            case 10:
                self.pc = value
            case _:
                if op == JUMP or self.carry:
                    self.pc = self.pc & 0xF000 | word & 0xFFF
        return True

    def run(self, steps: int = 100_000) -> bool:
        """Runs up to that many instructions. True if it stopped by itself."""
        for _ in range(steps):
            if not self.step():
                return True
        return self.halted

    def text(self) -> str:
        """What the screen shows, a line per row."""
        cols, _ = self.size
        codes = [chr(code) if code >= 32 else " " for code in self.screen]
        return "\n".join("".join(codes[k:k + cols]) for k in range(0, len(codes), cols))
