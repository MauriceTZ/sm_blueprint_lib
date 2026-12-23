"""Test blueprints for sm.sign_segment_screen: a character screen whose characters are about the size of
the ones of a Digital Sign's text, each one drawn with a few strokes, dressed as a small LCD 1602A module.

Run it from the repository root:
    python demo_sign_lcd_small.py             -> blueprints "Sign LCD small test" and "Sign LCD small letters"
    python demo_sign_lcd_small.py --help      its options: size, characters, strokes, look...
The blueprints are saved into Scrap Mechanic's blueprint folder (found through Steam); if they exist they are
overwritten. If the folder can't be found, they are written to json files instead.

"Sign LCD small test": a working 16x2 screen that starts with "HOLA MUNDO 1602" / "CARTELES LCD". To write a
character, on the switches below the pins: set its code on D6-D0 (red; "A" is 65, 1000001, so D6 and D0 on)
and its position on A4-A0 (yellow; 0-15 the top row, 16-31 the bottom one), then press the button of E
(white). It flickers for 5 ticks before its new shape. --cursor adds a pin, CUR, that shows two lines under
the character at that position. --no-switches leaves the switches and the button out, to use your own
circuit: each signal goes to the lower gate of its pin, and a pin with nothing wired to it is a 0. A circuit
for sign_character_screen works here too, without D7, if the strokes are even (they are by default).

"Sign LCD small letters": every letter and digit with 8, 9, 10, 11 and 12 strokes, to choose how many to use
(--strokes): 3 parts more each, per character of the screen. It has no logic. The bottom row is the one of 10
strokes with other upright bars, see below.

What to look at:
- The upright bars on the sides of the letters. They are two characters that hadn't been seen in game,
  U+02E1 and U+2097 (a small raised l and a small lowered one). If the font of the game lacks them, they
  show as boxes, and the ones of the bottom row will have to take their place: U+00B9 and U+2081, a raised
  and a lowered 1, which are known to show but have a flag at the top.
- The leg of the R and the Q with 11 and 12 strokes: U+2E1C, not seen in game either.
- The strokes of a letter should meet at its corners, as they do in the font.
- The letters should be right on the surface of the window, and each label right over its pin.
"""
import argparse
from collections import Counter

from src.sm_blueprint_lib import *
from src.sm_blueprint_lib.prebuilds.screens.sign_character_screen import _BLANK_PX, _blanks
from demo_sign_lcd import block_type, check_cursor, controls, letter_colors, save, size

ALNUM = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
CHARSETS = {"alnum": ALNUM, "digits": "0123456789", "symbols": ALNUM + "\"#$%&'()*+,-/=?@[]^_`{|}~",
            "ascii": "".join(map(chr, range(33, 127)))}
MESSAGES = {"alnum": ["HOLA MUNDO 1602", "CARTELES LCD"], "digits": ["0123456789 1602", "31415926535"],
            "symbols": ["(HOLA MUNDO) +/-", "CARTELES = LCD?"], "ascii": ["Hola mundo! 1602", "25.4 C  12:30:45"]}


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------

DESCRIPTION = """\
Builds two blueprints: "Sign LCD small test", a character screen as small as it gets, dressed as a small LCD
1602A module, and "Sign LCD small letters", its letters with each number of strokes. They are saved into
Scrap Mechanic's blueprint folder, over the last ones."""
HOW_TO = """\
strokes of each character, and parts it takes (a 16x2 screen adds about 75 for all of them):
   8  25 parts  letters like those of 7-segment displays; Z is the 2, 0 is the O and V a small u
   9  28 parts  with a diagonal: V, Z and a slashed 0
  10  31 parts  with a center bar: I, M, T and W
  11  34 parts  with a leg: capital Q and R
  12  37 parts  with the other diagonal: capital N
digits alone take 7 strokes, 22 parts. With 9 and 11, a write takes 2 ticks more.

to write a character in game, with the switches below the pins:
  1. set its code on D6-D0 (red), the highest bit on the left: "A" is 65, 1000001
  2. set its position on the A pins (yellow): 0 is the top left one, and on a screen of 16 columns the
     second row starts at 16
  3. press the button of E (white)

examples:
  python demo_sign_lcd_small.py --strokes 8 --no-switches
  python demo_sign_lcd_small.py --cols 20 --rows 4 --module green --cursor
  python demo_sign_lcd_small.py --cols 8 --rows 1 --charset "0123456789:"
"""


def command_line():
    parser = argparse.ArgumentParser(description=DESCRIPTION, epilog=HOW_TO,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cols", type=size, default=16, metavar="N", help="characters per row (default: %(default)s)")
    parser.add_argument("--rows", type=size, default=2, metavar="N", help="rows of characters (default: %(default)s)")
    parser.add_argument("--strokes", type=int, choices=range(8, 13), default=10,
                        help="strokes of each character: 8 takes the fewest parts and 12 has the best letters "
                             "(default: %(default)s)")
    parser.add_argument("--charset", default="alnum", metavar="NAME",
                        help="characters it can show: alnum (A-Z and 0-9), digits, symbols (alnum and the symbols that "
                             "take no other strokes), ascii, or a list of them, such as \"0123456789:\" (default: "
                             "%(default)s)")
    parser.add_argument("--module", choices=[*MODULE_COLORS], default="blue",
                        help="look: blue with white letters or green with black ones (default: %(default)s)")
    parser.add_argument("--color", type=letter_colors, metavar="COLOR",
                        help="color of the letters: a hex one (FF8800), one of the paint gun (Red), or one per row "
                             "(Red,Yellow); --color list shows the ones of the paint gun")
    parser.add_argument("--backlight", type=block_type, metavar="BLOCK",
                        help="type of block of the window (default: Plastic_Block); --backlight list shows them all")
    parser.add_argument("--spread", action="store_true",
                        help="put the logic in a box behind the screen, one gate per block, instead of all of it in "
                             "one block")
    parser.add_argument("--no-switches", action="store_false", dest="switches",
                        help="leave out the switches and the button below the pins, to use your own circuit")
    parser.add_argument("--cursor", action="store_true",
                        help="add a pin, CUR, that shows a cursor; it takes a sign and a gate per character")
    return parser


# ---------------------------------------------------------------------------
# Blueprints
# ---------------------------------------------------------------------------

def screen_blueprint(ncols, nrows, charset="alnum", spread=False, **options):
    chars = CHARSETS.get(charset, charset)
    message = MESSAGES.get(charset, [chars])
    text = [message[r % len(message)][:ncols] for r in range(nrows)]
    if options.get("color"):
        options["color"] = [options["color"][r % len(options["color"])] for r in range(nrows)]
    options.update(text=text, charset=chars, doglitchweld=not spread)
    # Build it at z = 0 to see how far down it goes, and then with its lowest part on the ground
    trial = Blueprint()
    sign_segment_screen(trial, ncols, nrows, **options)
    bp = Blueprint()
    screen = sign_segment_screen(bp, ncols, nrows, (0, 0, -min(part.pos.z for part in trial.bodies[0].childs)), **options)
    parts = Counter(type(part).__name__ for part in bp.bodies[0].childs)
    look = len(screen.module) + 1 + parts["Switch"] + parts["Button"]
    print(f"Sign LCD small test: {ncols}x{nrows} characters of {len(screen.strokes)} strokes, "
          f"{parts.total()} parts: {parts.total() - look} for the screen, and {look} for its look and its switches")
    return bp, screen, text


def stroke_text(columns, char, width, first, dx):
    """Text of a sign that draws the same stroke, `width` px wide, at several columns, 36 px apart. The middle
    of the first column is `first` px to the right of the sign's center."""
    text, at = "", -len(columns) * width / 2  # the game centers it on its characters, without the blanks
    for column in columns:
        blank = _blanks(first + 36 * column + dx - width / 2 - at)
        text += blank + char
        at += sum(_BLANK_PX[c] for c in blank) + width
    return text


# Widths in px of the characters that draw the strokes
WIDTH_PX = {"\u00af": 24, "\u02e1": 8, "\u2097": 8, "_": 21, "\u2013": 24, "\u00d7": 27, "/": 18, "l": 13, "\u2e1c": 24, "\\": 18,
            "\u00b9": 17, "\u2081": 17}
# Other characters for the upright bars. Their stem is 2 px to the right of their middle
OTHER_BARS = {"b": ("\u00b9", 9), "c": ("\u2081", 9), "e": ("\u2081", -13), "f": ("\u00b9", -13)}


def letters_blueprint(module="blue"):
    """Rows of every letter and digit, one per number of strokes, and one with OTHER_BARS. A sign per stroke
    draws a whole row."""
    bp = Blueprint()
    window, paint = MODULE_COLORS[module]
    message = ALNUM[:26] + " " + ALNUM[26:]
    rows = [(strokes, f"{strokes}: {3 * strokes + 1} parts", {}) for strokes in range(8, 13)]
    rows.append((10, "10: \u00b9 and \u2081", OTHER_BARS))
    for row, (strokes, label, others) in enumerate(rows):
        z = 2 * (len(rows) - 1 - row)
        glyphs, shapes = segment_strokes(ALNUM, strokes)
        glyphs |= others
        # The signs are behind the row's label, and the text, 12 blocks wide, over a block next to them
        bp.add(PlasticBlock((3, -1, z), window, (14, 1, 2)),
               MediumDigitalSign((-2, -1, z), "DF7F01", label))
        for stroke, (char, dx) in glyphs.items():
            columns = [k for k, c in enumerate(message) if stroke in shapes.get(ord(c), ())]
            text = stroke_text(columns, char, WIDTH_PX[char], round(2.6 / PX_BLOCKS["small"]), dx)
            bp.add(SmallDigitalSign((0, 0, z), paint, text))
    print(f"Sign LCD small letters: {len(bp.bodies[0].childs)} parts")
    return bp


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------

def check_writes(bp, screen, text):
    """Writes characters with switches and a button, then compares every stroke."""
    nrows, ncols = screen.signs.shape[:2]
    shown = [list(line.ljust(ncols)) for line in text]
    tried, code, position, button, _ = controls(bp, screen)
    sim, t, count = LogicSimulator(tried), 10, ncols * nrows
    codes = sorted(screen.shapes)
    writes = [(0, codes[0]), (count - 1, codes[-1]), (0, codes[len(codes) // 2]), (min(5, count - 1), 32),
              (count // 2, codes[len(codes) // 3])]
    for index, char in writes:
        for b, switch in enumerate(code):
            sim.set_input(switch, bool(char >> b & 1), t)
        for b, switch in enumerate(position):
            sim.set_input(switch, bool(index >> b & 1), t)
        sim.press(button, t, 2)
        shown[index // ncols][index % ncols] = chr(char)
        t += 7 + 2 * (len(screen.strokes) % 2)
    sim.run(until=t + 20)
    wrong = 0
    for r in range(nrows):
        for c in range(ncols):
            on = {stroke for cell, stroke in zip(screen.cells[r, c], screen.strokes) if sim.out[cell.controller.id]}
            wrong += len(on ^ screen.shapes.get(ord(shown[r][c]), set()))
    assert wrong == 0, f"{wrong} strokes wrong after the writes"
    print(f"  {len(writes)} writes simulated with {'its' if tried is bp else 'other'} switches and button: every stroke right")


def main():
    args = command_line().parse_args()
    options = {"module": args.module, "strokes": args.strokes, "switches": args.switches, "cursor": args.cursor}
    for name in ("backlight", "color"):  # the library has its own defaults for these
        if getattr(args, name):
            options[name] = getattr(args, name)
    bp, screen, text = screen_blueprint(args.cols, args.rows, args.charset, args.spread, **options)
    check_writes(bp, screen, text)
    if args.cursor:
        check_cursor(bp, screen)
    save("Sign LCD small test", bp)
    save("Sign LCD small letters", letters_blueprint(args.module))


if __name__ == "__main__":
    main()
