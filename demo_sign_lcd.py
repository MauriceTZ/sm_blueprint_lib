"""Test blueprints for sm.sign_character_screen: the 5x8 characters of lcd_font.ttf (the font of
1602 LCDs) drawn as a dot matrix of glitch-welded Digital Signs.

Run it from the repository root:
    python demo_sign_lcd.py             -> blueprints "Sign LCD styles" and "Sign LCD test"
    python demo_sign_lcd.py --styles    -> only "Sign LCD styles"
    python demo_sign_lcd.py --screen [--cols 16] [--rows 2] [--dot "#"] [--charset all]
                                        -> only "Sign LCD test", of that size and pixel glyph.
                                           --charset ascii, alnum (A-Z, 0-9) or digits takes
                                           fewer parts
Each blueprint is saved into Scrap Mechanic's blueprint folder (found through Steam); if it
exists it is overwritten. If the folder can't be found, it is written to a json file instead.

"Sign LCD styles" (no logic): "Hola!" over "25°C", drawn 5 times with different glyphs as the
pixels: "#", "8", "$", "•" (U+2022) and "■" (U+25A0, which the game shows as an empty box).
Each lit pixel is its own sign, and all the signs of one sample are in one spot, as on the
screen. What to look at: the dots of each sample should make straight, evenly spaced rows and
columns (if one is off, the signs don't line up), and which glyph looks most like an LCD
(sign_character_screen takes it as `dot`).

"Sign LCD test": a 16x2 screen that starts with "Hola mundo! 1602" / "Carteles LCD áñ°".
To write a character: set its code on the 8 "char" switches (high bit on the left: "A" is 65,
01000001, so the 2nd and the last on), its position on the 5 "index" switches (0-15 the top
row, 16-31 the bottom one, high bit on the left), then press the "write" button. Behind the
black backdrop, the memory cells (blue gates) show the same picture, one block per pixel. The character
being written flickers for 4 ticks before its new shape.
"""
import math
import sys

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


def label(bp, center_x, z, text, y=0):
    """A Large sign (8 blocks wide) centered on center_x."""
    sign = LargeDigitalSign((round(center_x - 4), y, z), ORANGE, text)
    bp.add(sign)
    return sign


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
    bp.add(ConcreteBlock1((left, 2, bottom), "222222", (right - left, 1, top - bottom)))
    print(f"Sign LCD styles: {len(STYLES)} samples, {signs} signs ({signs // len(STYLES)} each)")
    return bp


def screen_blueprint(ncols, nrows, dot=None, charset="all"):
    bp = Blueprint()
    height = 9 * nrows - 1
    # High enough for the logic behind (one block per pixel row) and for the panel below
    z = max(height // 2, math.ceil(height * LINE_BLOCKS["small"] / 2) + 5)
    message = MESSAGES.get(charset, MESSAGE)
    text = [message[r % len(message)][:ncols] for r in range(nrows)]
    screen = sign_character_screen(bp, ncols, nrows, (0, 0, z), text=text, dot=dot,
                                   charset=CHARSETS[charset])

    # Panel in front, below the screen: char switches, index switches, write button
    bits = len(screen.index_input)
    char_switches = [Switch((-13 + 7 - b, -2, 1), "222222") for b in range(8)]
    index_switches = [Switch((-3 + bits - 1 - b, -2, 1), "222222") for b in range(bits)]
    button = Button((9, -2, 1), "222222")
    bp.add(char_switches, index_switches, button)
    for b, switch in enumerate(char_switches):
        connect(switch, list(screen.char_input[b]))
    for b, switch in enumerate(index_switches):
        connect(switch, list(screen.index_input[b]))
    connect(button, screen.write)
    label(bp, -9.5, 3, "char", y=-2)
    label(bp, -3 + (bits - 1) / 2, 3, "index", y=-2)
    label(bp, 9.5, 3, "write", y=-2)

    count = sum(1 for _ in bp.bodies[0].childs)
    gates = sum(1 for p in bp.bodies[0].childs if isinstance(p, LogicGate))
    print(f"Sign LCD test: {ncols}x{nrows} characters, {screen.size[0]}x{screen.size[1]} pixels, "
          f"{screen.signs.size} signs, {gates} gates, {count} parts")
    return bp, screen, char_switches, index_switches, button, text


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


def check_logic_cells(bp):
    taken = {}
    for part in bp.bodies[0].childs:
        if isinstance(part, (LogicGate, Switch, Button)):
            key = (part.pos.x, part.pos.y, part.pos.z)
            assert key not in taken, f"two logic parts at {key}"
            taken[key] = part
    print(f"  {len(taken)} logic parts, none sharing a block")


def check_writes(bp, screen, char_switches, index_switches, button, text, charset="all"):
    """Writes characters with the switches and the button, then compares every pixel."""
    ncols, nrows = screen.signs.shape[1], screen.signs.shape[0]
    shown = [list(line.ljust(ncols)) for line in text]
    sim = LogicSimulator(bp)
    t = 10
    count = ncols * nrows
    chars = CHARSETS[charset] or "A\u00e9B#"
    writes = [(0, chars[0]), (count - 1, chars[1]), (0, chars[2]), (min(5, count - 1), " "), (count // 2, chars[3])]
    for index, char in writes:
        for b, switch in enumerate(char_switches):
            sim.set_input(switch, bool(ord(char) >> b & 1), t)
        for b, switch in enumerate(index_switches):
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
        built = screen_blueprint(option("--cols", int, 16), option("--rows", int, 2), option("--dot", str, None), charset)
        bp, screen = built[0], built[1]
        check_texts(screen)
        check_logic_cells(bp)
        check_writes(*built, charset)
        save("Sign LCD test", bp)


if __name__ == "__main__":
    main()
