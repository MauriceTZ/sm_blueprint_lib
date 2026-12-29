"""Test blueprint for sm.sign_character_screen: the 5x8 characters of lcd_font.ttf (the font of
1602 LCDs) drawn as a dot matrix of glitch-welded Digital Signs, dressed as an LCD 1602A module.

Run it from the repository root:
    python demo_sign_lcd.py                  -> blueprint "Sign LCD test tiny"
    python demo_sign_lcd.py --pixels large   -> blueprint "Sign LCD test"
    python demo_sign_lcd.py --help           its options: look, size, colors...
The blueprint is saved into Scrap Mechanic's blueprint folder (found through Steam); if it
exists it is overwritten. If the folder can't be found, it is written to a json file instead.

"Sign LCD test tiny" is a 16x2 screen in a module of 17x9 blocks. Its pixels are round dots: by
turns ".", "\u2e33" and "\u00b7", which have the same one at three heights. "Sign LCD test" is the
same screen about 8 times larger, 67x32 blocks, with a solid rectangle for each pixel.

They start blank. To write a character, use the switches on the pins: set its code on D7-D0 (red;
"A" is 65, 01000001, so D6 and D0 on) and its position on A4-A0 (yellow; 0-15 the top row, 16-31 the
bottom one), then press the button of E (white). It flickers for 4 ticks before its new shape. CUR
(cyan) shows the cursor, a line under the character at that position; --no-cursor leaves it out.
--no-switches leaves the switches and the button out, to use your own circuit: each signal goes to
the lower gate of its pin, and a pin with nothing wired to it is a 0. The rest of the logic is in one
block inside the bezel, or with --spread in a box behind the board, one gate per block.

What to look at: the letters should be even, centered in the window and right on its surface, also
seen from the side, and each label right over its pin. The cursor should follow the position. Each
switch should stand on the front of the lower gate of its pin, with its green light at the top.

Seen in game:
- The first time the game loads a blueprint, its gates don't start working all at once, and their
  order changes: a text that a pulse turned on in the first tick came out with random pixels missing,
  or didn't show, and was fine when the same blueprint was placed again. So wait a few seconds before
  writing on a screen just placed, and don't count on what a circuit does in its first ticks.
- Signs at three heights, and empty lines above or below a dot, put rows of pixels where the font
  says, within a tenth of its px (measured with dots of 9x11.2 px made of combining marks).
- A sign shows through a block that ends where it does: its screen from the front, so the bezel sticks out
  there, and its case from below, so in the tiny module the board is around the signs.
- With a counter wired to the pins (--no-switches) that writes the 256 codes, one every 6 ticks, all
  of them come out right, with the cursor under each one. In a video of it, every frame is, pixel by
  pixel, what LogicSimulator says, also while a character is being written.
- The 5 dots of the cursor, all in one text, line up with the columns of the letters.
- The letters show although the bodies of their signs are inside the bezel.
- Combining marks are drawn over the letter before them and take no width, so a dot can be nearly
  solid (sign_grid.SOLID_DOT and GRID_DOT). Dots made of letters alone ("#", "88", "JJJJ") look thin.
- One mark does take width in game, U+0322, although the font gives it none: with it, dots were twice
  as wide as a column, so letters looked bold and the blank pixels between lines were lost.
- Plastic is the smoothest block for the window: concrete shows brush strokes and pebbles, and
  metal, plaster, painted walls and spaceship blocks have drawings of their own. None of them glows
  at night but the small lamps of the path light; the letters do.
"""
import argparse
import re
import sys
import textwrap
from collections import Counter

from src.sm_blueprint_lib import *

ORANGE = "DF7F01"  # the signs' default color: shows the text cyan
PIXELS = ["tiny", "large"]
CHARSETS = {"all": None, "ascii": "".join(map(chr, range(33, 127))),
            "alnum": "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", "digits": "0123456789"}


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------

DESCRIPTION = """\
Builds the blueprint "Sign LCD test tiny": a character screen made of Digital Signs, dressed as an
LCD 1602A module, that starts blank. With --pixels large, "Sign LCD test". It is saved into Scrap
Mechanic's blueprint folder, over the last one."""
HOW_TO = """\
to write a character in game, with the switches on the pins:
  1. set its code on D7-D0 (red), the highest bit on the left: "A" is 65, 01000001
  2. set its position on the A pins (yellow): 0 is the top left one, and on a screen of 16
     columns the second row starts at 16
  3. press the button of E (white)
the switch of CUR (cyan) shows the cursor, a line under the character at that position. To make it
blink, wire a clock to that pin.
with --no-switches, wire your own circuit to the pins: each signal to the lower gate of its pin (one
with nothing wired is a 0). The character is written when E turns on: keep the code and the position
for 7 ticks from then.

examples:
  python demo_sign_lcd.py --module green --no-switches
  python demo_sign_lcd.py --cols 20 --rows 4 --charset ascii
  python demo_sign_lcd.py --color Red,Yellow --backlight Concrete_Block_1
  python demo_sign_lcd.py --pixels large --charset digits"""


def command_line():
    parser = argparse.ArgumentParser(description=DESCRIPTION, epilog=HOW_TO,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--module", choices=[*MODULE_COLORS, "none"], default="blue",
                        help="look: blue with white letters, green with black ones, or none for letters on a plain "
                             "backdrop, only with large pixels (default: %(default)s)")
    parser.add_argument("--pixels", choices=PIXELS, default="tiny",
                        help="their size: a 16x2 module is 17x9 blocks with tiny ones, which are round dots, and 67x32 "
                             "with large ones, solid rectangles (default: %(default)s)")
    parser.add_argument("--cols", type=size, default=16, metavar="N", help="characters per row (default: %(default)s)")
    parser.add_argument("--rows", type=size, default=2, metavar="N", help="rows of characters (default: %(default)s)")
    parser.add_argument("--charset", choices=CHARSETS, default="all",
                        help="characters it can show: all the font has, ascii, alnum (A-Z and 0-9) or digits; the "
                             "fewer they are, the fewer parts it takes (default: %(default)s)")
    parser.add_argument("--color", type=letter_colors, metavar="COLOR",
                        help="color of the letters: a hex one (FF8800), one of the paint gun (Red), or one per row "
                             "(Red,Yellow); --color list shows the ones of the paint gun")
    parser.add_argument("--backlight", type=block_type, metavar="BLOCK",
                        help="type of block of the module's window (default: Plastic_Block); --backlight list shows "
                             "them all")
    parser.add_argument("--dot", metavar="TEXT",
                        help="characters that draw each pixel, such as 88, instead of a solid rectangle; only with "
                             "large pixels")
    parser.add_argument("--spread", action="store_true",
                        help="put the logic in a box behind the screen, one gate per block, instead of all of it in "
                             "one block")
    parser.add_argument("--no-switches", action="store_false", dest="switches",
                        help="leave out the switches and the button on the pins, to use your own circuit")
    parser.add_argument("--no-cursor", action="store_false", dest="cursor",
                        help="leave out the cursor and its pin, CUR; it takes a sign and a gate per character")
    return parser


def size(text):
    """A number of columns or rows (--cols, --rows)."""
    if not text.isdecimal() or int(text) < 1:
        raise argparse.ArgumentTypeError(f"{text!r} is not a whole number from 1 up")
    return int(text)


def show_names(names):
    """Prints the names an option takes, and ends."""
    print(textwrap.fill(", ".join(names), 100))
    sys.exit()


def letter_colors(value):
    """The colors given with --color: hex ones or names of PAINT_COLOR, split by commas."""
    paint = {name: color for name, color in vars(PAINT_COLOR).items() if not name.startswith("_")}
    if value == "list":
        show_names(paint)
    names = {name.lower(): color for name, color in paint.items()}
    colors = [names.get(c.strip().lower(), c.strip().lstrip("#")) for c in value.split(",")]
    wrong = [c for c in colors if not re.fullmatch("[0-9a-fA-F]{6}", c)]
    if wrong:
        raise argparse.ArgumentTypeError(f"{', '.join(map(repr, wrong))} is neither a hex color (FF8800) nor one of "
                                         f"the paint gun (--color list shows them)")
    return colors


def block_type(name):
    """The class of a block from its name in SHAPEID (--backlight)."""
    found = {key: SHAPEID.SHAPEID_TO_CLASS.get(uuid) for key, uuid in vars(SHAPEID).items() if isinstance(uuid, str)}
    blocks = {key: part for key, part in found.items() if part and issubclass(part, BaseBoundablePart)}
    if name == "list":
        show_names(sorted(blocks))
    by_name = {key.lower(): part for key, part in blocks.items()}
    if name.lower() not in by_name:
        raise argparse.ArgumentTypeError(f"{name!r} is not a type of block (--backlight list shows them)")
    return by_name[name.lower()]


# ---------------------------------------------------------------------------
# Blueprint
# ---------------------------------------------------------------------------

def screen_blueprint(name, ncols, nrows, charset="all", spread=False, **options):
    if options.get("color"):
        options["color"] = [options["color"][r % len(options["color"])] for r in range(nrows)]
    options.update(charset=CHARSETS[charset], doglitchweld=not spread)
    # Build it at z = 0 to see how far down it goes, and then with its lowest part on the ground
    trial = Blueprint()
    sign_character_screen(trial, ncols, nrows, **options)
    z = -min(part.pos.z for part in trial.bodies[0].childs)
    if options["module"] is None:
        z += 2  # labels
    bp = Blueprint()
    screen = sign_character_screen(bp, ncols, nrows, (0, 0, z), **options)
    if options["module"] is None:
        # Labels under the gates of the panel: Small signs, 3x2 blocks (a module has its own)
        char, index, write = (gate.pos for gate in (screen.char_input[-1, 1], screen.index_input[-1, 1], screen.write))
        index_x = index.x + (len(screen.index_input) - 3) // 2
        write_x = max(write.x - 1, index_x + 3)
        bp.add(SmallDigitalSign(char + (2, 0, -2), ORANGE, "char"),
               SmallDigitalSign((index_x, index.y, index.z - 2), ORANGE, "index"),
               SmallDigitalSign((write_x, write.y, write.z - 2), ORANGE, "write"))
        if screen.cursor:
            cursor = screen.cursor.pos
            bp.add(SmallDigitalSign((max(cursor.x - 1, write_x + 3), cursor.y, cursor.z - 2), ORANGE, "cursor"))

    count = sum(1 for _ in bp.bodies[0].childs)
    gates = sum(1 for p in bp.bodies[0].childs if isinstance(p, LogicGate))
    signs = screen.signs.size + (screen.cursor_signs.size if screen.cursor else 0)
    print(f"{name}: {ncols}x{nrows} characters, {screen.size[0]}x{screen.size[1]} pixels, {signs} signs, {gates} "
          f"gates, {count} parts")
    return bp, screen


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------

def check_large_texts(screen, dot):
    """Large pixels: every sign draws the dots of its stroke, in as many lines as the rest."""
    signs = {n: {s.text.count(dot) for s in screen.signs[..., n].flat} for n in range(len(screen.strokes))}
    assert all(signs[n] == {len(stroke)} for n, stroke in enumerate(screen.strokes)), "a sign doesn't draw its stroke"
    every, extra = list(screen.signs.flat), ""
    if screen.cursor:
        every, extra = every + list(screen.cursor_signs.flat), f" and {screen.cursor_signs.shape[2]} for the cursor"
    texts = [s.text for s in every]
    lines, spots = {t.count("\n") + 1 for t in texts}, {(s.pos.x, s.pos.y, s.pos.z) for s in every}
    assert lines == {screen.size[1]} and len(spots) == 1, f"texts with {lines} lines, signs in {len(spots)} spots"
    print(f"  texts: {len(screen.strokes)} signs per character{extra}, all in one spot, with {screen.size[1]} lines "
          f"and up to {max(map(len, texts))} characters")


def check_tiny_texts(screen):
    """Tiny pixels: a sign for each one, all inside the left end of the bezel, at up to three heights."""
    signs, extra, window = list(screen.signs.flat), "", screen.backdrop.pos
    assert all(len(stroke) == 1 for stroke in screen.strokes), "a sign with more than a pixel"
    assert all(len(s.text.split()) == 1 for s in signs), "a sign that draws more than a dot"
    if screen.cursor:
        signs, extra = signs + list(screen.cursor_signs.flat), " and 1 for the cursor"
    spots = {(s.pos.x, s.pos.y, s.pos.z) for s in signs}
    end = min(part.pos.x for part in screen.module if isinstance(part, PlasticBlock) and part.bounds.y == 2)
    assert len(spots) <= 3 and {spot[:2] for spot in spots} == {(end, window.y + 1)}, "signs out of the bezel"
    lines, chars = max(s.text.count("\n") + 1 for s in signs), max(len(s.text) for s in signs)
    print(f"  texts: {len(screen.strokes)} signs per character{extra}, in {len(spots)} spots one over another, with up "
          f"to {lines} lines and {chars} characters")


def check_layout(screen, spread):
    """The gates of the inputs have a block each, and the switches stand on the front of them, on the lower gate of each
    bit; the other gates share one block, unless they spread."""
    lower = [*screen.char_input[:, 1], *screen.index_input[:, 1], screen.write] + [screen.cursor] * bool(screen.cursor)
    drivers = [*screen.char_switches, *screen.index_switches, screen.write_button, screen.cursor_switch]
    drivers = [driver for driver in drivers if driver]
    gates = lower + [*screen.char_input[:, 0], *screen.index_input[:, 0]]
    spots = Counter((g.pos.x, g.pos.y, g.pos.z) for g in gates + screen.logic)
    assert all(spots[g.pos.x, g.pos.y, g.pos.z] == 1 for g in gates), "two input gates share a block"
    assert len(drivers) in (0, len(lower)), f"{len(drivers)} switches for {len(lower)} pins"
    assert all(d.pos == g.pos + (0, -1, 1) and (d.xaxis, d.zaxis) == (1, -3) for d, g in zip(drivers, lower)), \
        "a switch that doesn't stand on its gate"
    used = {(g.pos.x, g.pos.y, g.pos.z) for g in screen.logic}
    assert len(used) == (len(screen.logic) if spread else 1), f"logic in {len(used)} blocks"
    print(f"  inputs: {len(gates)} gates, one per block, with {len(drivers) or 'no'} switches and buttons on them; the "
          f"other {len(screen.logic)} gates in {len(used)} block(s)")


def controls(bp, screen):
    """(blueprint to simulate, Switches of the code, of the position, Button, Switch of the cursor). Without
    switches, others are wired to the pins in a copy of the blueprint, so the one that is saved doesn't have them."""
    if screen.write_button is not None:
        return bp, screen.char_switches, screen.index_switches, screen.write_button, screen.cursor_switch
    code, position = ([Switch((0, 0, 0), ORANGE) for _ in pins] for pins in (screen.char_input, screen.index_input))
    button, cursor = Button((0, 0, 0), ORANGE), Switch((0, 0, 0), ORANGE)
    for switch, gates in zip(code + position, [*screen.char_input, *screen.index_input]):
        connect(switch, gates[1])
    connect(button, screen.write)
    if screen.cursor:
        connect(cursor, screen.cursor)
    copy = Blueprint()
    copy.add(bp.bodies[0].childs, code, position, button, cursor)
    return copy, code, position, button, cursor


def check_writes(bp, screen, charset="all"):
    """Places the screen, writes characters with switches and a button, and compares every pixel."""
    nrows, ncols = screen.signs.shape[:2]
    shown = [[" "] * ncols for _ in range(nrows)]  # it starts blank
    tried, code, position, button, _ = controls(bp, screen)
    sim, t = LogicSimulator(tried, placed=True), 5
    count = ncols * nrows
    chars = CHARSETS[charset] or "A\u00e9B#"
    writes = [(0, chars[0]), (count - 1, chars[1]), (0, chars[2]), (count - 1, " "), (count // 2, chars[3])]
    for index, char in writes:
        for b, switch in enumerate(code):
            sim.set_input(switch, bool(ord(char) >> b & 1), t)
        for b, switch in enumerate(position):
            sim.set_input(switch, bool(index >> b & 1), t)
        sim.press(button, t, 2)
        shown[index // ncols][index % ncols] = char
        t += 7
    sim.run(until=t + 20)
    wrong = 0
    for r in range(nrows):
        for c in range(ncols):
            rows = lcd_glyph(shown[r][c])
            on = {p for cell, stroke in zip(screen.cells[r, c], screen.strokes)
                  if sim.out[cell.controller.id] for p in stroke}
            wrong += len(on ^ {(x, y) for y in range(8) for x in range(5) if rows[y] >> (4 - x) & 1})
    assert wrong == 0, f"{wrong} pixels wrong after the writes"
    whose = "its" if tried is bp else "other"
    print(f"  {len(writes)} writes simulated from blank with {whose} switches and button: every pixel right")


def check_cursor(bp, screen):
    """Moves the cursor around, and turns it off."""
    tried, _, position, _, cursor = controls(bp, screen)
    sim, count, t = LogicSimulator(tried, placed=True), screen.cursor_gates.size, 10
    for index, on in ((0, True), (count - 1, True), (count // 2, True), (0, False)):
        for b, switch in enumerate(position):
            sim.set_input(switch, bool(index >> b & 1), t)
        sim.set_input(cursor, on, t)
        sim.run(until=t + 9)
        shown = [k for k, gate in enumerate(screen.cursor_gates.flat) if sim.out[gate.controller.id]]
        assert shown == [index] * on, f"cursor at {shown} with the position {index} and CUR {'on' if on else 'off'}"
        t += 10
    print("  cursor simulated: at the position while CUR is on, and nowhere while it's off")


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
    parser = command_line()
    args = parser.parse_args()
    if args.pixels == "tiny" and (args.module == "none" or args.dot):
        parser.error("--module none and --dot need --pixels large")
    options = {"pixels": args.pixels, "module": None if args.module == "none" else args.module,
               "switches": args.switches, "cursor": args.cursor}
    for option in ("backlight", "color", "dot"):  # the library has its own defaults for these
        if getattr(args, option):
            options[option] = getattr(args, option)
    name = "Sign LCD test tiny" if args.pixels == "tiny" else "Sign LCD test"
    bp, screen = screen_blueprint(name, args.cols, args.rows, args.charset, args.spread, **options)
    if args.pixels == "tiny":
        check_tiny_texts(screen)
    else:
        several = any(len(stroke) > 1 for stroke in screen.strokes)
        check_large_texts(screen, args.dot or (GRID_DOT if several else SOLID_DOT))
    check_layout(screen, args.spread)
    check_writes(bp, screen, args.charset)
    if args.cursor:
        check_cursor(bp, screen)
    save(name, bp)


if __name__ == "__main__":
    main()
