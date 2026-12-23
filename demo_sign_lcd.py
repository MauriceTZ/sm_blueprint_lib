"""Test blueprints for sm.sign_character_screen: the 5x8 characters of lcd_font.ttf (the font of
1602 LCDs) drawn as a dot matrix of glitch-welded Digital Signs, dressed as an LCD 1602A module.

Run it from the repository root:
    python demo_sign_lcd.py             -> blueprints "Sign LCD styles" and "Sign LCD test"
    python demo_sign_lcd.py --styles    -> only "Sign LCD styles"
    python demo_sign_lcd.py --screen    -> only "Sign LCD test", with any of these:
        --module blue      blue backlight and white letters (the default), green with black
                           letters, or none for a plain backdrop
        --backlight Path_Light_Block    type of block of the window, by its name in SHAPEID
        --color Red        color of the letters: a hex one (FF8800) or a paint gun one (Red,
                           Light_Green...), or one per row (Red,Yellow)
        --dot "88"         what draws each pixel
        --cols 16 --rows 2
        --charset all      or ascii, alnum (A-Z, 0-9) or digits, which take fewer parts
        --spread           the logic one gate per block behind the screen, instead of all in one
Each blueprint is saved into Scrap Mechanic's blueprint folder (found through Steam); if it
exists it is overwritten. If the folder can't be found, it is written to a json file instead.

"Sign LCD styles" (no logic): "Hola" in white on blue and in black on green, 15 times.
    Top row: with different characters as the pixels. The more of the pixel they cover, the more
    solid the letters look. The last two add combining marks, which in the font take no width and
    are drawn over the letter before them: if the game does that too, pixels are nearly solid; if
    not, there will be boxes or stretched letters.
    Bottom row: with different types of block as the backlight.
What to look at: which pixels and which block look most like an LCD (`dot` and `backlight` in
sign_character_screen), and if it's night, whether some block glows.

"Sign LCD test": a 16x2 screen that starts with "Hola mundo! 1602" / "Carteles LCD áñ°".
The bodies of its signs are inside the black bezel: if the letters don't show, it's because of
that. To write a character, on the switches below the pins: set its code on D7-D0 (red; "A" is
65, 01000001, so D6 and D0 on) and its position on A4-A0 (yellow; 0-15 the top row, 16-31 the
bottom one), then press the button of E (white). It flickers for 4 ticks before its new shape.
Each pin is the two gates its switch drives, which is where to wire your own circuit (each bit to
both); E is one. The rest of the logic is in one block inside the bezel, or with --spread one gate
per block behind the board.
"""
import math
import re
import sys
from collections import Counter

from src.sm_blueprint_lib import *

ARGS = sys.argv[1:]
FLAGS = {arg for arg in ARGS if arg.startswith("--")}
ORANGE = "DF7F01"  # the signs' default color: shows the text cyan
MARKS = "\u033f\u035a\u0338\u034b"  # combining marks that cover the most over a "J" in the font
DOTS = [("1: #", "#"), ("2: 88", "88"), ("3: JJJJ", "JJJJ"), ("4: \u0134\u0134\u0134\u0134", "\u0134" * 4),
        ("5: \u00b6\u00b6", "\u00b6\u00b6"), ("6: \u20bf\u20bf", "\u20bf\u20bf"),
        ("7: J+marks", ("J" + MARKS) * 4), ("8: \u0134+marks", ("\u0134" + MARKS) * 4)]
BLOCKS = [("Concrete 1", ConcreteBlock1), ("Plastic", PlasticBlock), ("Path light", PathLightBlock),
          ("Metal 1", MetalBlock1), ("Painted wal", PaintedWallBlock), ("Plaster", PlasterBlock), ("Spaceship", SpaceshipBlock)]
CHARSETS = {"all": None, "ascii": "".join(map(chr, range(33, 127))),
            "alnum": "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", "digits": "0123456789"}
MESSAGES = {"ascii": ["Hola mundo! 1602", "Carteles LCD :-)"], "alnum": ["HOLA MUNDO 1602", "CARTELES LCD"],
            "digits": ["0123456789 1602", "31415926535"]}
MESSAGE = ["Hola mundo! 1602", "Carteles LCD \u00e1\u00f1\u00b0"]


def option(name, convert, default):
    """The value given after `name` on the command line (e.g. --cols 16), or `default`."""
    if name not in ARGS:
        return default
    i = ARGS.index(name)
    if i + 1 == len(ARGS):
        sys.exit(f"{name} needs a value")
    return convert(ARGS[i + 1])


def letter_colors(value):
    """The colors given with --color: hex ones or names of PAINT_COLOR, split by commas."""
    names = {name.lower(): color for name, color in vars(PAINT_COLOR).items() if not name.startswith("_")}
    colors = [names.get(c.strip().lower(), c.strip().lstrip("#")) for c in value.split(",")]
    wrong = [c for c in colors if not re.fullmatch("[0-9a-fA-F]{6}", c)]
    if wrong:
        sys.exit(f"--color: {', '.join(map(repr, wrong))} is neither a hex color (FF8800) nor one of the paint "
                 f"gun's: {', '.join(name for name in vars(PAINT_COLOR) if not name.startswith('_'))}")
    return colors


def block_type(name):
    """The class of a block from its name in SHAPEID (--backlight)."""
    found = SHAPEID.SHAPEID_TO_CLASS.get(getattr(SHAPEID, name, None))
    if found is None or not issubclass(found, BaseBoundablePart):
        sys.exit(f"--backlight: {name!r} is not a type of block, like Path_Light_Block or Plastic_Block")
    return found


def picture(bp, x, z, text, color, dot, block, backlight):
    """A window of 14x8 blocks at (x, z) with `text` in 5x8 characters, by signs on its left: one
    per column of pixels, so that they can't shift each other."""
    bp.add(block((x, 0, z), backlight, (14, 1, 8)))
    width, height = 6 * len(text) - 1, 8
    pixel = CELL_BLOCKS["small"] * 2  # two figure spaces
    push = FIGURE_SPACE * round((1.5 + 7 - (width - 1) / 2 * pixel) / CELL_BLOCKS["small"])
    for column in range(width):
        lit = [y for y in range(height) if lcd_glyph(text[column // 6])[y] >> (4 - column % 6) & 1] if column % 6 < 5 else []
        if lit:
            lines = [push + FIGURE_SPACE * 2 * column + dot if y in lit else "" for y in range(height)]
            bp.add(SmallDigitalSign((x - 3, 0, z + 3), color, "\n".join(lines)))


def styles_blueprint():
    bp = Blueprint()
    for z, samples in ((24, [(name, dot, ConcreteBlock1) for name, dot in DOTS]),
                       (2, [(name, "\u00b6\u00b6", block) for name, block in BLOCKS])):
        for k, (name, dot, block) in enumerate(samples):
            for up, look in ((8, "blue"), (0, "green")):
                backlight, letters = MODULE_COLORS[look]
                picture(bp, k * 19, z + up, "Hola", letters, dot, block, backlight)
            bp.add(MediumDigitalSign((k * 19 + 4, 0, z - 2), ORANGE, name))
    signs = sum(isinstance(p, BaseDigitalSignPart) for p in bp.bodies[0].childs)
    print(f"Sign LCD styles: {len(DOTS)} pixels and {len(BLOCKS)} blocks, {signs} signs")
    return bp


def screen_blueprint(ncols, nrows, charset="all", spread=False, **options):
    message = MESSAGES.get(charset, MESSAGE)
    text = [message[r % len(message)][:ncols] for r in range(nrows)]
    if options.get("color"):
        options["color"] = [options["color"][r % len(options["color"])] for r in range(nrows)]
    options.update(text=text, charset=CHARSETS[charset], doglitchweld=not spread)
    # Build it at z = 0 to see how far down it goes, and then with its lowest part on the ground
    trial = Blueprint()
    sign_character_screen(trial, ncols, nrows, **options)
    z = -min(part.pos.z for part in trial.bodies[0].childs)
    if options.get("module", "blue") is None:
        z += 2  # labels
    bp = Blueprint()
    screen = sign_character_screen(bp, ncols, nrows, (0, 0, z), **options)
    if options.get("module", "blue") is None:
        # Labels under the panel's switches: Small signs, 3x2 blocks (a module has its own)
        char, index, write = screen.char_switches[-1].pos, screen.index_switches[-1].pos, screen.write_button.pos
        index_x = index.x + (len(screen.index_switches) - 3) // 2
        bp.add(SmallDigitalSign(char + (2, 0, -2), ORANGE, "char"),
               SmallDigitalSign((index_x, index.y, index.z - 2), ORANGE, "index"),
               SmallDigitalSign((max(write.x - 1, index_x + 3), write.y, write.z - 2), ORANGE, "write"))

    count = sum(1 for _ in bp.bodies[0].childs)
    gates = sum(1 for p in bp.bodies[0].childs if isinstance(p, LogicGate))
    print(f"Sign LCD test: {ncols}x{nrows} characters, {screen.size[0]}x{screen.size[1]} pixels, "
          f"{screen.signs.size} signs, {gates} gates, {count} parts")
    return bp, screen, text


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------

def check_texts(screen):
    texts = [s.text for s in screen.signs.flat]
    each = min(sum(not c.isspace() for c in t) for t in texts) // min(len(s) for s in screen.strokes)
    dots = {len(s) * each for s in screen.strokes}  # characters each sign draws
    lines = {t.count("\n") + 1 for t in texts}
    lengths = {max(map(len, t.split("\n"))) for t in texts}
    glyphs = {sum(not c.isspace() for c in t) for t in texts}
    spots = {(s.pos.x, s.pos.y, s.pos.z) for s in screen.signs.flat}
    assert len(lines) == len(lengths) == len(spots) == 1 and glyphs == dots, \
        f"pixel texts differ: lines {lines}, lengths {lengths}, glyphs {glyphs}, spots {len(spots)}"
    print(f"  texts: {len(screen.strokes)} signs per character, all in one spot, with {lines.pop()} lines of {lengths.pop()} characters")


def check_layout(screen, spread):
    """The gates to write with and the switches have a block each; the rest of the logic is in one, unless it spreads."""
    panel = [*screen.char_input.flat, *screen.index_input.flat, screen.write,
             *screen.char_switches, *screen.index_switches, screen.write_button]
    spots = Counter((p.pos.x, p.pos.y, p.pos.z) for p in panel + screen.logic)
    used = {(g.pos.x, g.pos.y, g.pos.z) for g in screen.logic}
    assert all(spots[p.pos.x, p.pos.y, p.pos.z] == 1 for p in panel), "two input parts share a block"
    assert len(used) == (len(screen.logic) if spread else 1), f"logic in {len(used)} blocks"
    print(f"  inputs: {len(panel)} parts, one per block; the other {len(screen.logic)} gates in {len(used)} block(s)")


def check_writes(bp, screen, text, charset="all"):
    """Writes characters with the switches and the button, then compares every pixel."""
    ncols, nrows = screen.signs.shape[1], screen.signs.shape[0]
    shown = [list(line.ljust(ncols)) for line in text]
    sim = LogicSimulator(bp)
    t = 10
    count = ncols * nrows
    chars = CHARSETS[charset] or "A\u00e9B#"
    writes = [(0, chars[0]), (count - 1, chars[1]), (0, chars[2]), (min(5, count - 1), " "), (count // 2, chars[3])]
    for index, char in writes:
        for b, switch in enumerate(screen.char_switches):
            sim.set_input(switch, bool(ord(char) >> b & 1), t)
        for b, switch in enumerate(screen.index_switches):
            sim.set_input(switch, bool(index >> b & 1), t)
        sim.press(screen.write_button, t, 2)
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
    print(f"  {len(writes)} writes simulated (switches + button): every pixel right")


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
    only_styles, only_screen = "--styles" in FLAGS, "--screen" in FLAGS
    if not only_screen:
        save("Sign LCD styles", styles_blueprint())
    if not only_styles:
        charset = option("--charset", str, "all")
        if charset not in CHARSETS:
            sys.exit(f"--charset must be one of {', '.join(CHARSETS)}")
        spread, options = "--spread" in FLAGS, {}
        for name, convert in (("module", lambda look: None if look == "none" else look), ("backlight", block_type),
                              ("color", letter_colors), ("dot", str)):
            if f"--{name}" in FLAGS:
                options[name] = option(f"--{name}", convert, None)
        if options.get("module", "blue") not in (None, *MODULE_COLORS):
            sys.exit(f"--module must be {', '.join(MODULE_COLORS)} or none")
        bp, screen, text = screen_blueprint(option("--cols", int, 16), option("--rows", int, 2), charset, spread, **options)
        check_texts(screen)
        check_layout(screen, spread)
        check_writes(bp, screen, text, charset)
        save("Sign LCD test", bp)


if __name__ == "__main__":
    main()
