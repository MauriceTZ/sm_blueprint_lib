"""Test blueprints for sm.sign_character_screen: the 5x8 characters of lcd_font.ttf (the font of
1602 LCDs) drawn as a dot matrix of glitch-welded Digital Signs.

Run it from the repository root:
    python demo_sign_lcd.py             -> blueprints "Sign LCD styles" and "Sign LCD test"
    python demo_sign_lcd.py --styles    -> only "Sign LCD styles"
    python demo_sign_lcd.py --screen [--cols 16] [--rows 2] [--dot "#"] [--charset all] [--color Red] [--spread]
                                        -> only "Sign LCD test", of that size and pixel glyph.
                                           --charset ascii, alnum (A-Z, 0-9) or digits takes
                                           fewer parts; --color is the letters' color, a hex
                                           one (FF8800) or a paint gun one (Red, Light_Green...),
                                           or one per row (Red,Yellow); --spread puts the logic one gate per
                                           block behind the screen, instead of all in one block
Each blueprint is saved into Scrap Mechanic's blueprint folder (found through Steam); if it
exists it is overwritten. If the folder can't be found, it is written to a json file instead.

"Sign LCD styles" (no logic): "Hola!" over "25°C", drawn 5 times with different glyphs as the
pixels: "#", "8", "$", "•" (U+2022) and "■" (U+25A0, which the game shows as an empty box).
Each lit pixel is its own sign, and all the signs of one sample are in one spot, as on the
screen. What to look at: the dots of each sample should make straight, evenly spaced rows and
columns (if one is off, the signs don't line up), and which glyph looks most like an LCD
(sign_character_screen takes it as `dot`).

"Sign LCD test": a 16x2 screen that starts with "Hola mundo! 1602" / "Carteles LCD áñ°".
On the panel below it, to write a character: set its code on the 8 red "char" switches (high bit
on the left: "A" is 65, 01000001, so the 2nd and the last on), its position on the 5 yellow
"index" switches (0-15 the top row, 16-31 the bottom one, high bit on the left), then press the
white "write" button. It flickers for 4 ticks before its new shape.
Above each switch are the two gates it drives, which is where to wire your own circuit (each bit
to both); "write" has one. The rest of the logic is glitch-welded in one block behind the
backdrop, or with --spread one gate per block, wider than the screen.
"""
import math
import re
import sys
from collections import Counter

from src.sm_blueprint_lib import *
from src.sm_blueprint_lib.prebuilds.screens.sign_character_screen import _BLANK_EM

ARGS = sys.argv[1:]
FLAGS = {arg for arg in ARGS if arg.startswith("--")}
ORANGE = "DF7F01"  # the signs' default color: shows the text cyan
STYLES = [("#", "#"), ("8", "8"), ("$", "$"), ("\u2022", "U+2022 \u2022"), ("\u25a0", "U+25A0 box")]
SAMPLE = ["Hola!", "25\u00b0C"]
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


def label(bp, center_x, z, text):
    """A Large sign (8 blocks wide) centered on center_x."""
    bp.add(LargeDigitalSign((round(center_x - 4), 0, z), ORANGE, text))


def lit_pixels(lines, ncols):
    """(x, y) of the lit pixels of LCD text: 5x8 characters, a blank pixel between them."""
    out = []
    for r, line in enumerate(lines):
        for c, char in enumerate(line[:ncols]):
            rows = lcd_glyph(char)
            out += [(c * 6 + x, r * 9 + y) for y in range(8) for x in range(5) if rows[y] >> (4 - x) & 1]
    return out


def styles_blueprint():
    bp = Blueprint()
    ncols = max(len(line) for line in SAMPLE)
    width, height = 6 * ncols - 1, 9 * len(SAMPLE) - 1
    pitch = FIGURE_SPACE * 2
    em_blocks = CELL_BLOCKS["small"] / CELL_EM
    span = (width - 1) * sum(_BLANK_EM[c] for c in pitch) * em_blocks  # first to last column
    z = math.ceil(height * LINE_BLOCKS["small"] / 2) + 4
    signs = 0
    for i, (dot, name) in enumerate(STYLES):
        center = i * 22  # where a sign would be, for the sample to be centered on it
        for x, y in lit_pixels(SAMPLE, ncols):
            bp.add(SmallDigitalSign((center - round(span / 2), 0, z), ORANGE,
                                    dot_matrix_text([(x, y)], width, height, dot, pitch)))
            signs += 1
        label(bp, center + 1.5, 0, name)
    # One dark block behind all the samples (a Small sign's center is 1.5 blocks right, 1 up)
    left = math.floor(-round(span / 2) + 1.5 - 1.5)
    right = math.ceil((len(STYLES) - 1) * 22 - round(span / 2) + 1.5 + span + 1.5)
    half = height * LINE_BLOCKS["small"] / 2 + 1
    bottom, top = math.floor(z + 1 - half), math.ceil(z + 1 + half)
    bp.add(ConcreteBlock1((left, 0, bottom), "222222", (right - left, 1, top - bottom)))
    print(f"Sign LCD styles: {len(STYLES)} samples, {signs} signs ({signs // len(STYLES)} each)")
    return bp


def screen_blueprint(ncols, nrows, dot=None, charset="all", colors=(ORANGE,), spread=False):
    bp = Blueprint()
    height = 9 * nrows - 1
    # High enough for the panel and its labels below, and if it spreads for the logic, which has a
    # block per row of pixels
    z = math.ceil(height * LINE_BLOCKS["small"] / 2) + 5
    if spread:
        z = max(z, height // 2)
    message = MESSAGES.get(charset, MESSAGE)
    text = [message[r % len(message)][:ncols] for r in range(nrows)]
    screen = sign_character_screen(bp, ncols, nrows, (0, 0, z), text=text, dot=dot,
                                   color=[colors[r % len(colors)] for r in range(nrows)],
                                   charset=CHARSETS[charset], doglitchweld=not spread)

    # Labels under the panel's switches: Small signs, 3x2 blocks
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
    dots = {len(s) for s in screen.strokes}
    lines = {t.count("\n") + 1 for t in texts}
    lengths = {max(map(len, t.split("\n"))) for t in texts}
    glyphs = {sum(not c.isspace() for c in t) for t in texts}
    spots = {(s.pos.x, s.pos.y, s.pos.z) for s in screen.signs.flat}
    assert len(lines) == len(lengths) == len(spots) == 1 and glyphs == dots, \
        f"pixel texts differ: lines {lines}, lengths {lengths}, glyphs {glyphs}, spots {len(spots)}"
    print(f"  texts: {len(screen.strokes)} signs per character, all in one spot, with {lines.pop()} lines of {lengths.pop()} characters")


def check_layout(screen, spread):
    """The parts of the panel have a block each; the rest of the logic is in one, unless it spreads."""
    panel = [*screen.char_input.flat, *screen.index_input.flat, screen.write,
             *screen.char_switches, *screen.index_switches, screen.write_button]
    spots = Counter((p.pos.x, p.pos.y, p.pos.z) for p in panel + screen.logic)
    used = {(g.pos.x, g.pos.y, g.pos.z) for g in screen.logic}
    assert all(spots[p.pos.x, p.pos.y, p.pos.z] == 1 for p in panel), "panel parts share a block"
    assert len(used) == (len(screen.logic) if spread else 1), f"logic in {len(used)} blocks"
    print(f"  panel: {len(panel)} parts, one per block; the other {len(screen.logic)} gates in {len(used)} block(s)")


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
        spread = "--spread" in FLAGS
        bp, screen, text = screen_blueprint(option("--cols", int, 16), option("--rows", int, 2),
                                            option("--dot", str, None), charset,
                                            option("--color", letter_colors, (ORANGE,)), spread)
        check_texts(screen)
        check_layout(screen, spread)
        check_writes(bp, screen, text, charset)
        save("Sign LCD test", bp)


if __name__ == "__main__":
    main()
