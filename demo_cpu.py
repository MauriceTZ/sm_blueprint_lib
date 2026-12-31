"""A 16 bit CPU that reads its program from memory (sm.von_neumann_cpu). The program, the RAM, the timer memory and the
screen share the same addresses, and the highest bits of each one choose the device. How to write programs, with all the
instructions, is in docs/cpu_assembler.md.

Run it from the repository root:
    python demo_cpu.py                -> blueprints "CPU hello" and "CPU test"
    python demo_cpu.py program.asm    -> blueprint "CPU program": yours
    python demo_cpu.py --cache none   -> the same ones, without the cache of the timer memory: fewer parts, but slower
    python demo_cpu.py --help         its options: size of the memories and the screen, listing...
The blueprints are saved into Scrap Mechanic's blueprint folder (found through Steam); if they exist they are
overwritten. If the folder can't be found, they are written to json files instead. Before that, each program runs in an
emulator and in a simulation of the circuit, which have to do the same.

To start the program, press the button on the white gate, in the lower right corner of the panel. A pulse of a tick is
enough. Press it again to start it again, also while it runs. The first time the game loads a blueprint its gates don't
start working all at once: wait a few seconds before that.

"CPU hello" runs the program of parser_ai.py, as it is there: it writes a text on the screen again and again, about 2.5
seconds per character.

"CPU test" tries each part of the CPU, and writes its name if it works or NO if it doesn't. In a bit over two minutes the
screen should say "ALU RAM TRAM RUN" and, under it, "BCD 10309":
    ALU    the adder, with numbers that take all of its bits, and C
    RAM    words written to the RAM and read again. It takes about half a minute
    TRAM   the same routine, with addresses of the timer memory, in more pages than its cache has. It takes 50 seconds
    RUN    two instructions copied to the RAM and to the timer memory, one of them changed on the way, and run there
    BCD    a number to its digits and back, with one of them changed on the way. The digits are the ones on the screen

What to look at on the panel, from the top down, with the highest bit on the left and a change of tone every 4 bits:
    purple    the bus. Each address and each word goes by it, for a tick
    yellow    the PC, the address of the next instruction
    blue      the registers, r0 to r7
On its right side: green while something is read, red while it's stored, orange for C, and white for the button.

With --spread the rest of the CPU is on the ground behind the panel, instead of all of it in one block, and the panel
has more things, with their names at its sides:
    cyan      under the bus, the address bus: what was on the bus a tick before, if it was an address
    white     under the PC, the IR: the lower 12 bits of the word of the instruction that runs
    the control bus, on the right side: beside each row, a green gate that puts it on the bus and a red one that takes
              what is there. Those of the bus are the ones of the memory, READ and WRITE. And in the last column, yellow
              for what adds or subtracts 1 and for SUB, and green for the adder, that puts the result on the bus
On the ground, each group of gates has a sign in front of it that says what it is and what it does. The rows, from the
front to the back, with the color of their signs:
    yellow    what starts the CPU, reads each instruction and takes it apart
    white     the instructions, with a thread of gates each
    blue      the bus, the registers and the PC
    green     the memories and the screen, with the address where each one starts
    orange    the adder, beside the RAM
"""
import argparse
import sys
from pathlib import Path

from src.sm_blueprint_lib import *

CHARSETS = {"all": None, "ascii": "".join(map(chr, range(33, 127))),
            "alnum": "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", "digits": "0123456789"}

# The program of parser_ai.py
HELLO = """
.segment rom
    string0: .asciiz "Hi!"
    string1: .asciiz "This string should not be printed."
.segment code
entry_point:
    SET r0, 0   # Initialize stack pointer to 0
    SET r3, 0   # screen index
    SET r1, string1 # pointer string position

    SET r4, 10  # garbage data to test push/pull instructions
    SET r2, 20  # garbage data to test push/pull instructions
loop:
    CALL print_string
    JUMP loop


print_string:
        PUSH r1         # Save string pointer
        PUSH r2         # r2 will hold the current character
        PUSH r4         # r4 will hold the result of the null terminator check
print_string_loop:
        READROM r2, r1  # Read from ROM at address in r1 into r2
        SUBI r2, 1, r4  # Subtract 1 from r2 and store in r4 (check for null terminator)
        JC print_string_end_loop
        PUTCHAR r2, r3  # Output character in r2 to screen at index in r3
        ADDI r1, 1, r1  # Increment ROM address in r1
        ADDI r3, 1, r3  # Increment screen index in r3
        JUMP print_string_loop
print_string_end_loop:
        POP r4          # Restore null terminator check result
        POP r2          # Restore current character
        POP r1          # Restore string pointer
        RET
END_PROGRAM:
"""

TEST = """
.segment code
    SET r2, SCREEN          # where the next text goes
    SET r6, 0               # errors

# 65535 + 1 is 0 with C on, less 1 it's 65535 with C on, and from there to 0 again
    SET r4, 65535
    ADD r4, 1, r4
    JC no_carry_lost
    ADD r6, 1, r6
no_carry_lost:
    SUB r4, 1, r4
    JC no_borrow_lost
    ADD r6, 1, r6
no_borrow_lost:
    SUB r4, 0x5555, r4
    ADD r4, 0x5556, r4
    ADD r6, r4, r6
    SET r1, alu
    CALL report

# The same routine for both memories: only the addresses change
    SET r1, RAM+4
    SET r5, 4
    SET r7, 1
    CALL memory
    SET r1, ram
    CALL report
    SET r1, TRAM+5
    SET r5, {words}
    SET r7, {apart}
    CALL memory
    SET r1, tram
    CALL report

# An instruction is a word like any other: copy two, change one of them, and run the copies
    LOAD r4, piece
    STORE r4, TRAM
    ADD r4, 1, r4           # it added 5, and now 6
    STORE r4, RAM+4
    LOAD r4, piece+1
    STORE r4, TRAM+1
    STORE r4, RAM+5
    SET r4, 100
    CALL RAM+4
    CALL TRAM
    SUB r4, 111, r6
    SET r1, run
    CALL report
{decimal}    HALT

piece:
    ADD r4, 5, r4
    RET

memory:                     # writes its address in r5 words from r1 on, each one r7 after the last, and reads them
    SUB r5, 1, r3
fill:
    STORE r1, r1
    ADD r1, r7, r1
    SUB r3, 1, r3
    JC filled
    JUMP fill
filled:
    SUB r5, 1, r3
look:
    SUB r1, r7, r1
    LOAD r4, r1
    SUB r4, r1, r4
    SUB r4, 1, r4           # C if it was 0: there is what was stored
    JC right
    ADD r6, 1, r6
right:
    SUB r3, 1, r3
    JC looked
    JUMP look
looked:
    RET

report:                     # the text at r1 if there were no errors, or NO
    SUB r6, 1, r6
    SET r6, 0
    JC print
    SET r1, no
print:                      # the text at r1, from the address in r2 on, and a space
    LOAD r3, r1
    ADD r1, 1, r1
    SUB r3, 1, r4
    JC printed
    STORE r3, r2
    ADD r2, 1, r2
    JUMP print
printed:
    ADD r2, 1, r2
    RET

.segment rom
alu:  .asciiz "ALU"
ram:  .asciiz "RAM"
tram: .asciiz "TRAM"
run:  .asciiz "RUN"
bcd:  .asciiz "BCD"
no:   .asciiz "NO"
"""
DECIMAL = """
# 50309 to its digits, the first of them to a 1, and back to a number
    SET r2, SCREEN+{second_row}
    SET r4, 50309
    STORE r4, BIN
    SET r4, '1'
    STORE r4, BCD+4
    LOAD r4, BIN
    SUB r4, 10309, r6
    SET r1, bcd
    CALL report
    SET r3, 4
digit:                      # and its digits to the screen
    LOAD r4, BCD+'0'+r3
    STORE r4, r2
    ADD r2, 1, r2
    ADD r3, -1, r3
    JC digit
"""


def self_test(cache=None, bcd=True, columns=16):
    """The program of "CPU test". With a cache, the timer memory is tried in more pages than fit in it, so that some of
    them have to go and come back. columns: of the screen, as what it says of BCD goes in the second row."""
    words, apart = (cache[0] + 3, cache[1] + 1) if cache else (4, 1)
    return TEST.format(words=words, apart=apart, decimal=DECIMAL.format(second_row=columns) if bcd else "")


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------

DESCRIPTION = """\
Builds a 16 bit CPU that reads its program from memory, with a ROM, a RAM, a timer memory and a screen
that share the same addresses: the blueprint "CPU program", with yours. Without a file, "CPU hello" and
"CPU test". They are saved into Scrap Mechanic's blueprint folder, over the last ones."""
HOW_TO = """\
to start the program in game, press the button on the white gate, in the lower right corner of the
panel. Press it again to start it again.

a program:
      SET r1, text             # an address: the text is in the memory, like the program
      SET r2, 0
  next:
      LOAD r3, r1              # the character that r1 points to
      SUB r3, 1, r4
      JC end                   # C is on if it was a 0, the end of the text
      STORE r3, SCREEN+r2      # shows it at the position in r2
      ADD r1, 1, r1
      ADD r2, 1, r2
      JUMP next
  end:
      HALT
  .segment rom
  text: .asciiz "Hello"
the names of parser_ai.py also work: PUTCHAR r3, r2 is STORE r3, SCREEN+r2. The guide with all the
instructions, the map of the memory and more examples is docs/cpu_assembler.md.

examples:
  python demo_cpu.py program.asm --list
  python demo_cpu.py program.asm --ram 128 --tram 512 --screen 20x4
  python demo_cpu.py program.asm --tram 4096 --cache 8x8
  python demo_cpu.py program.asm --screen none --tram 0
  python demo_cpu.py --spread"""


def command_line():
    parser = argparse.ArgumentParser(description=DESCRIPTION, epilog=HOW_TO,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("file", nargs="?", type=Path, help="the text file with your program")
    parser.add_argument("--ram", type=int, default=32, metavar="WORDS",
                        help="size of the RAM, where the stack is: 8, 16, 32, 64 or 128 words of 16 bits "
                             "(default: %(default)s)")
    parser.add_argument("--tram", type=int, default=64, metavar="WORDS",
                        help="size of the timer memory: a power of 2 from 64 to 16384, or 0 to leave it out. All of "
                             "them take about the same parts (default: %(default)s)")
    parser.add_argument("--cache", type=two_numbers, default=(4, 8), metavar="PAGESxWORDS",
                        help="the RAM that keeps the pages of the timer memory that are in use: 2, 4 or 8 pages of 2, "
                             "4 or 8 words each. The CPU only waits for the ones that aren't there, and --tram can be "
                             "8 to 2048 pages. With none it takes about 2400 parts fewer, but the CPU waits up to "
                             "--tram ticks for each word, and --tram can only be 8 to 512 (default: 4x8)")
    parser.add_argument("--screen", type=two_numbers, default=(16, 2), metavar="COLSxROWS",
                        help="characters of the screen, or none to leave it out (default: 16x2)")
    parser.add_argument("--charset", choices=CHARSETS, default="all",
                        help="characters it can show: all the font has, ascii, alnum (A-Z and 0-9) or digits; the "
                             "fewer they are, the fewer parts it takes (default: %(default)s)")
    parser.add_argument("--module", choices=MODULE_COLORS, default="blue",
                        help="look of the screen (default: %(default)s)")
    parser.add_argument("--no-bcd", action="store_false", dest="bcd",
                        help="leave out what converts between numbers and decimal digits (BCD and BIN), 337 parts")
    parser.add_argument("--spread", action="store_true",
                        help="put the logic on the ground behind the panel, a part per block, with signs that say what "
                             "each group of gates does, instead of all of it in one block. The panel also shows the "
                             "address bus, the IR and the control bus")
    parser.add_argument("--no-labels", action="store_false", dest="labels", help="leave out the signs of --spread")
    parser.add_argument("--no-button", action="store_false", dest="button",
                        help="leave out the button: connect something else to the white gate")
    parser.add_argument("--list", action="store_true", help="show the address and the words of each line")
    parser.add_argument("--ticks", type=int, default=6000, metavar="N",
                        help="how long to simulate it before saving it, 40 per second of game (default: %(default)s, "
                             "a few seconds of yours)")
    return parser


def two_numbers(text):
    """(columns, rows) or (pages, words), or None (--screen and --cache)."""
    if text == "none":
        return None
    first, _, second = text.partition("x")
    if not (first.isdecimal() and second.isdecimal() and int(first) and int(second)):
        raise argparse.ArgumentTypeError(f"{text!r} is neither a size such as 16x2 nor none")
    return int(first), int(second)


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------

def number(sim, gates):
    """The number that some gates hold in a simulation, with the lowest bit first."""
    return sum(sim.out[gate.controller.id] << bit for bit, gate in enumerate(gates))


def wrong_characters(sim, screen, emulator):
    """How many characters of a simulated screen aren't the ones of the emulator."""
    count = 0
    for cells, code in zip(screen.cells.reshape(-1, screen.cells.shape[-1]), emulator.screen):
        rows = lcd_glyph(chr(code)) if code in screen.glyphs else [0] * 8  # what it can't show is blank
        on = {pixel for cell, stroke in zip(cells, screen.strokes) if sim.out[cell.controller.id] for pixel in stroke}
        count += on != {(x, y) for y in range(8) for x in range(5) if rows[y] >> 4 - x & 1}
    return count


def simulate(bp, cpu, emulator, ticks):
    """Runs the circuit for that many ticks, or until it stops, and the emulator along with it. Returns when the last
    instruction started, and whether it stopped."""
    sim = LogicSimulator(bp, placed=True)
    sim.press(cpu.start_button or cpu.start, 1)
    last = 0
    for tick in range(ticks):
        sim.run(until=tick)
        if sim.out[cpu.fetch.controller.id]:
            assert number(sim, cpu.pc) == emulator.pc, \
                f"after {emulator.steps} instructions the circuit is at {number(sim, cpu.pc):#x}, not {emulator.pc:#x}"
            emulator.step()
            last = tick
            if emulator.halted:
                break
    if not emulator.halted:  # the last instruction has only begun: it doesn't count
        return last, False
    sim.run(until=last + 40)
    wrong = [f"r{k}" for k, bits in enumerate(cpu.registers) if number(sim, bits) != emulator.registers[k]]
    wrong += ["RAM"] * ([number(sim, bits) for bits in cpu.ram] != emulator.ram)
    wrong += ["BCD"] * ([number(sim, bits) for bits in cpu.bcd or []] != emulator.digits)
    wrong += ["screen"] * bool(cpu.screen and wrong_characters(sim, cpu.screen, emulator))
    assert not wrong, f"at the end the circuit and the emulator differ in {', '.join(wrong)}"
    return last, True


# ---------------------------------------------------------------------------
# Blueprint
# ---------------------------------------------------------------------------

def save(name, bp):
    """Saves into the game's blueprint folder, or to a json file if it can't be found."""
    try:
        blueprint_folder = get_paths()[0]
    except Exception:  # get_paths() can fail when Steam isn't installed where it looks
        blueprint_folder = None
    if blueprint_folder is None:
        out = name.lower().replace(" ", "_") + "_blueprint.json"
        with open(out, "w", encoding="utf-8") as fp:
            fp.write(dump_string_from_blueprint(bp))
        print(f"  Scrap Mechanic blueprint folder not found, wrote {out}")
    else:
        if find_blueprint(name) is None:
            # Creates the folder, description.json and icon; the content is saved right below
            make_new_blueprint(name, Blueprint())
        save_blueprint(name, bp)
        print(f"  saved {name!r} in {blueprint_folder}")


def build(name, source, args):
    program = assemble(source)
    if args.list:
        print(program)
    bp = Blueprint()
    cpu = von_neumann_cpu(bp, program, ram_words=args.ram, tram_words=args.tram, cache=args.cache, screen=args.screen,
                          charset=CHARSETS[args.charset], module=args.module, bcd=args.bcd,
                          doglitchweld=not args.spread, switches=args.button, labels=args.labels)
    size = packet_size(bp)
    print(f"{name}: {len(program.words)} words of program, {len(cpu.parts)} parts, {size / MAX_PACKET:.0%} of the most "
          f"that the game can place")
    emulator = CpuEmulator(program, args.ram, args.tram, args.screen or (1, 1), args.bcd)
    ticks, stopped = simulate(bp, cpu, emulator, args.ticks)
    print(f"  simulated: {emulator.steps} instructions in {ticks / 40:.0f} s of game, "
          f"{'until it stopped, ' * stopped}the same as in the emulator")
    if args.screen:
        frame = "  +" + "-" * args.screen[0] + "+"
        print(frame, *(f"  |{line}|" for line in emulator.text().split("\n")), frame, sep="\n")
    if size > MAX_PACKET:
        print("  too large: the game won't place it. Try smaller memories, a smaller screen or a shorter --charset")
    save(name, bp)


def main():
    parser = command_line()
    args = parser.parse_args()
    columns = args.screen[0] if args.screen else 16
    programs = {"CPU hello": HELLO, "CPU test": self_test(args.cache, args.bcd, columns)}
    try:
        if args.file:
            programs = {"CPU program": args.file.read_text(encoding="utf-8-sig")}
        for name, source in programs.items():
            build(name, source, args)
    except (SyntaxError, ValueError, OSError) as error:
        sys.exit(f"{args.file or parser.prog}: {error}")


if __name__ == "__main__":
    main()
