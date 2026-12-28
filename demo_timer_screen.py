"""Test blueprint for sm.timer_character_screen: a screen of 5x8 characters whose pixels are Timers.

Run it from the repository root:
    python demo_timer_screen.py                    -> blueprint "Timer screen"
    python demo_timer_screen.py --charset ascii    -> the same one, without accents and with fewer parts
    python demo_timer_screen.py --help             its options
The blueprint is saved into Scrap Mechanic's blueprint folder (found through Steam); if it exists it is
overwritten. If the folder can't be found, it is written to a json file instead.

The switch in front of the screen writes every character while it's on, about one per turn of the timer memory
(0.8 s with 16x2), from the top left one on: capital letters, small ones, digits and signs (twice), and then the
ones with accents and the rest. When the screen is full it goes on over the ones that were there. The ones that
the font or the charset doesn't have are blanks.

What to look at: a pixel that is on is a few bars that move along its Timer, and it should never go dark. When a
character changes, the last one goes on showing for as many turns as --ghosting.
"""
import argparse
import contextlib
import io

from src.sm_blueprint_lib import *

NAME = "Timer screen"
CHARSETS = {"all": None, "ascii": "".join(map(chr, range(32, 127))),
            "alnum": "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", "digits": "0123456789"}


def command_line():
    parser = argparse.ArgumentParser(description='Builds the blueprint "Timer screen": a screen of characters made of '
                                                 'Timers, with a switch that writes all of them.')
    parser.add_argument("--cols", type=int, default=16, metavar="N", help="characters per row (default: %(default)s)")
    parser.add_argument("--rows", type=int, default=2, metavar="N", help="rows of characters (default: %(default)s)")
    parser.add_argument("--ghosting", type=int, default=3, metavar="N",
                        help="pulses that a pixel shows at once: each one lights a bar of about 10. With more of them "
                             "it looks more solid, but a character takes longer to go away (default: %(default)s)")
    parser.add_argument("--charset", choices=CHARSETS, default="all",
                        help="characters it can show: all the font has, ascii, alnum (A-Z and 0-9) or digits "
                             "(default: %(default)s)")
    parser.add_argument("--no-writer", action="store_false", dest="writer",
                        help="leave out the switch and what it uses to write, for your own circuit")
    return parser


def code_at(count):
    """The code that is written after `count` other ones. They start at 64, the capital letters, and each group of 32
    without characters is changed for the next one."""
    return count & 0x9F | (0 if count & 0x40 else 0x40) | (0x20 if count & 0x60 else 0)


def writer(bp, screen):
    """A switch that writes every character. A counter has the code of each one, and its lowest bits are the position.
    It writes the next one at the start of a turn, if the last one is already in the timer memory. Returns the switch
    and the counter."""
    _, _, turn_start, char_input, _, timer_ram = screen
    memory = timer_ram[3][0]
    address, mode = memory[8], memory[9]
    at = Pos(11, 14, 0)
    bits, count = counter(bp, 8, at)
    switch = Switch(at + (-2, 2, 0), "FF0000")
    write = LogicGate(at + (-1, 0, 0), "00FF00")
    then_next = Timer(at + (8, 1, 0), "000000", (0, 5))
    capitals = LogicGate(at + (8, 0, 0), "000000", "nor")
    ready = LogicGate(at + (-2, 0, 0), "000000", "nor")
    connect(mode[0][1, 0], ready)  # it's on until the character is in the timer memory
    connect([switch, turn_start[0], ready], write)
    connect(write, [memory[7][1], address[1], mode[1], mode[0][1, 2], then_next])
    connect(then_next, count)
    connect(bits[[0, 1, 2, 3, 4, 5, 7], 0], char_input[[0, 1, 2, 3, 4, 5, 7]])
    connect(bits[6, 0], [capitals, char_input[5]])
    connect(capitals, char_input[6])
    connect(bits[:len(address[0]), 0], address[0][:, 2])
    bp.add(switch, write, then_next, capitals, ready)
    return switch, bits[:, 0]


def build(args):
    bp = Blueprint()
    with contextlib.redirect_stdout(io.StringIO()):  # the timer memory says its size
        screen = timer_character_screen(bp, args.cols, args.rows, monitor_ghosting=args.ghosting,
                                        charset=CHARSETS[args.charset])
    pixels = sum(1 for timer in screen[1][..., 1].flat if timer)
    count = len(bp.bodies[0].childs)
    print(f"{NAME}: {args.cols}x{args.rows} characters, {count} parts, {2 * pixels} of them in the pixels, "
          f"{packet_size(bp) / MAX_PACKET:.0%} of the most that the game can place")
    return bp, screen, writer(bp, screen) if args.writer else None


def simulate(bp, screen, switch, count, args):
    """Turns the switch on until every position has a character, and checks every pixel."""
    pixels, turn = screen[1], 1 << len(screen[5][3][0][8][0])
    gates = {(x, y, cx, cy): pixels[x, y, cx, cy, 0] for x in range(args.cols) for y in range(args.rows)
             for cx in range(5) for cy in range(8) if pixels[x, y, cx, cy, 0]}
    sim, tick = LogicSimulator(bp, placed=True), 2 * turn
    sim.set_input(switch, True, tick)
    while sum(sim.out[bit.controller.id] << k for k, bit in enumerate(count)) < args.cols * args.rows:
        tick += 1
        sim.run(until=tick)
    sim.set_input(switch, False, tick)
    end = tick + (3 + args.ghosting) * turn
    sim.run(until=end)
    history = sim.run(until=end + turn, watch=gates.values())
    lit = {key for key, gate in gates.items() if any(on for _, on in history[gate.controller.id])}
    chars, text, wrong = CHARSETS[args.charset], [], 0
    for position in range(args.cols * args.rows):
        char = chr(code_at(position))
        rows = lcd_glyph(char) if chars is None or char in chars else lcd_glyph(" ")
        x, y = args.cols - 1 - position % args.cols, args.rows - 1 - position // args.cols
        wrong += sum(((x, y, cx, 7 - r) in lit) != bool(rows[r] >> cx & 1) for r in range(8) for cx in range(5))
        text.append(char if any(rows) else " ")
    print(f"  simulated: the switch fills the screen in {tick / 40 - turn / 20:.0f} s of game, "
          f"{f'{wrong} PIXELS WRONG' if wrong else 'with every pixel right'}")
    for first in range(0, len(text), args.cols):
        print(f"  |{''.join(text[first:first + args.cols])}|")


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


def main():
    args = command_line().parse_args()
    bp, screen, written = build(args)
    if written:
        simulate(bp, screen, *written, args)
    save(NAME, bp)


if __name__ == "__main__":
    main()
