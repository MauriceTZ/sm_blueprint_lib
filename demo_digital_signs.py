"""Builds test blueprints with Digital Signs to check them in game, and decodes signs saved by
the game.

Run from the repository root:
    python demo_digital_signs.py                      -> blueprint "Digital Signs test"
    python demo_digital_signs.py "My blueprint name"  -> another name
    python demo_digital_signs.py --switch             -> also wires a Switch to a sign
    python demo_digital_signs.py --experiments        -> blueprint "Digital Signs experiments"
    python demo_digital_signs.py --chars              -> blueprints "Digital Signs chars 1" to 3
    python demo_digital_signs.py --inspect "Name"     -> prints what the game saved in the signs
                                                         of a blueprint (name or blueprint.json path)

A blueprint is created in your Scrap Mechanic blueprint folder if it doesn't exist yet,
otherwise it is overwritten. If the game folder can't be found, it is written to a json file
in the current folder instead.

What to look at in "Digital Signs test" (rows from top to bottom):
    1. Each size filled to its limit: Small (6), Medium (11), Large (18 characters).
    2. The 8 styles (selected = 1..8) on Small signs, labelled "Style1".."Style8".
    3. Edge cases: an empty sign, non-ASCII text, symbols, lowercase, and Medium/Large
       signs with a non-default style.
    4. Paint colors: the same sign painted in other colors.
    With --switch: a Switch wired to the sign "switch", to see whether a sign reacts to a
    logic input (its controller has an "active" field).

What to look at in "Digital Signs experiments":
    1. Text longer than the limit: each size with limit + 2 characters and twice the limit,
       written as "0123456789ABC..." so you can see where it gets cut; and one with spaces,
       to see whether it wraps.
    2. "real" row: text with real line breaks (the newline character, "\n" in Python).
    3. "lit" row: the same texts with a backslash and an "n" (two characters, "\\n" in Python).
       The first sign of each row says which one it is.

What to look at in "Digital Signs chars 1" to 3 (which characters the signs can show):
    Each Small sign shows a character's code (hex) and the character between brackets, e.g.
    "E9[é]". A blank between the brackets means it isn't drawn, "[]" that it takes no space,
    a box or "?" that the font has no glyph for it. The Large signs on the left name each row.
    1. U+0000-00FF: the first 256 code points, control characters included. In Unicode,
       0x80-0x9F are control characters; the symbols Windows puts there (€, …, “) are on 2.
    2. Letters: those Windows 0x80-0x9F symbols, Latin Extended-A, Greek and Cyrillic.
    3. Symbols: punctuation, currency, fractions, arrows, math, box drawing, blocks, shapes,
       misc symbols, other scripts (Japanese, Chinese, Korean, Hebrew, Arabic, Thai, Hindi),
       emoji, and a last row with #RRGGBB color tags, in case the sign reads them.

The text is not visible in blueprint.json: it lives in the part's "data" string (base64 of an
LZ4-compressed Lua value). --inspect decodes it, so you can check what the game saves when you
type "\n" in a sign: place a sign, type the text, save the creation as a blueprint and run
    python demo_digital_signs.py --inspect "that blueprint's name"
"""
import json
import os
import sys

from src.sm_blueprint_lib import *

ARGS = [arg for arg in sys.argv[1:] if not arg.startswith("--")]
FLAGS = {arg for arg in sys.argv[1:] if arg.startswith("--")}

ORANGE = "DF7F01"  # default color of the signs
WIDTH = {SmallDigitalSign: 3, MediumDigitalSign: 5, LargeDigitalSign: 8}
ROW_HEIGHT = 3  # signs are 2 blocks tall, plus a 1 block gap
RULER = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"

TEST_ROWS = [
    # 1. Each size at its character limit
    [(SmallDigitalSign, "ABC123", 1, ORANGE),
     (MediumDigitalSign, "Hello World", 1, ORANGE),
     (LargeDigitalSign, "Scrap Mechanic 123", 1, ORANGE)],
    # 2. Every style
    [(SmallDigitalSign, f"Style{n}", n, ORANGE) for n in range(1, 9)],
    # 3. Edge cases
    [(SmallDigitalSign, "", 1, ORANGE),             # empty sign, as the game places it
     (SmallDigitalSign, "Ñandú", 1, ORANGE),        # non-ASCII (stored as UTF-8)
     (SmallDigitalSign, "!?#%&*", 1, ORANGE),
     (SmallDigitalSign, "abcxyz", 1, ORANGE),
     (MediumDigitalSign, "Medium st 4", 4, ORANGE),
     (LargeDigitalSign, "Large style 8", 8, ORANGE)],
    # 4. Paint colors
    [(SmallDigitalSign, "black", 1, "222222"),
     (SmallDigitalSign, "white", 1, "EEEEEE"),
     (SmallDigitalSign, "blue", 1, "0A3EE2"),
     (SmallDigitalSign, "red", 1, "D02525")],
]


def newline_row(newline, label):
    return [(SmallDigitalSign, f"{label}{newline}LF", 1, ORANGE),
            (SmallDigitalSign, f"ABCDEF{newline}123456", 1, ORANGE),      # a full line each
            (MediumDigitalSign, newline.join(["line 1", "line 2", "line 3"]), 1, ORANGE),
            (LargeDigitalSign, f"Scrap Mechanic 123{newline}sm_blueprint_lib", 1, ORANGE)]


EXPERIMENT_ROWS = [
    # 1. Longer than the limit: limit + 2 and twice the limit, and one with spaces
    [(cls, RULER[:length], 1, ORANGE)
     for cls in (SmallDigitalSign, MediumDigitalSign, LargeDigitalSign)
     for length in (cls.MAX_TEXT_LENGTH + 2, cls.MAX_TEXT_LENGTH * 2)]
    + [(MediumDigitalSign, "Hello big World", 1, ORANGE)],
    # 2. Real line breaks (the newline character)
    newline_row("\n", "real"),
    # 3. Backslash + n (two characters)
    newline_row("\\n", "lit"),
]


def chars(text):
    return [ord(c) for c in text]


# Character tables for --chars: (title, [(row label, code points), ...]). Groups longer than
# 16 characters continue on the next rows.
CHAR_TABLES = [
    ("U+0000-00FF", [(f"U+{start:04X}", list(range(start, start + 16)))
                     for start in range(0x00, 0x100, 16)]),
    ("Letters", [
        # What "extended ASCII" 0x80-0x9F means on Windows; in Unicode they live elsewhere
        ("Win-1252 80-9F", chars(bytes(range(0x80, 0xA0)).decode("cp1252", errors="ignore"))),
        ("Latin Ext-A", chars("ĀāĂăĄąĆćČčĎďĘęĚěĞğİıŁłŃńŇňŐőŒœŘřŚśŞşŠšŢţŤťŮůŰűŸŹźŻżŽž")),
        ("Greek", [*range(0x391, 0x3A2), *range(0x3A3, 0x3AA), *range(0x3B1, 0x3CA)]),
        ("Cyrillic", [*range(0x410, 0x450), *chars("ЁёЇїІіЄєЎў")]),
    ]),
    ("Symbols", [
        ("Punctuation", [*range(0x2010, 0x2028), *chars("‰′″‹›‼⁄")]),
        ("Currency etc", chars("€₽₹₩₺₿₴₱₫₪ℓ™№℃℉Ω")),
        ("Fractions", chars("⅓⅔⅛⅜⅝⅞⁰⁴⁵⁶⁷⁸⁹₀₁₂")),
        ("Arrows", chars("←↑→↓↔↕↖↗↘↙⇐⇑⇒⇓⇔↺")),
        ("Math", chars("−√∞∫≈≠≡≤≥∂∆∇∑∏∈∅")),
        ("Box drawing", chars("─│┌┐└┘├┤┬┴┼═║╔╗╚╝╠╣╦╩╬╭╮╯╰━┃┏┓┗┛")),
        ("Blocks", list(range(0x2580, 0x25A0))),
        ("Shapes", chars("■□▪▫▲△►▼▽◄◆◇○●◎◯")),
        ("Misc symbols", chars("☀☁☂☃★☆☎☐☑☒☺☻♠♣♥♦♪♫⚠⚡✓✔✗✘✚❤❗➜")),
        ("Other scripts", chars("あいうアイウ中文字한국어שمกअ")),
        ("Emoji", chars("😀😂😎👍👋🔥⭐🎵🚗🏠💡🔧⚙🛠🐟🍕")),
    ]),
]
# Last row of the "Symbols" table: color tags as used in the game's other texts (#RRGGBB),
# in case the sign reads them instead of showing them
MARKUP_TEXTS = ["#FF0000red", "#00FF00green", "#0000FFblue", "##two", "a#FFFFFFb"]


def code_label(code):
    """Code of a character and the character between brackets, e.g. "E9[é]" or "2588[█]":
    a blank between the brackets means it isn't drawn, "[]" that it takes no space."""
    return f"{code:02X}[{chr(code)}]" if code <= 0xFF else f"{code:04X}[{chr(code)}]"


def build_char_table(title, groups, markup=False):
    """A label column (Large signs) and up to 16 Small signs per row, touching each other."""
    signs = []

    def add(cls, x, z, text):
        sign = cls((x, 0, z), ORANGE, text)
        signs.append((sign, text, 1))

    rows = []  # (label or None, codes)
    for label, codes in groups:
        for start in range(0, len(codes), 16):
            rows.append((label if start == 0 else None, codes[start:start + 16]))
    row_count = len(rows) + 1 + (1 if markup else 0)  # + title (+ markup row)
    z = (row_count - 1) * 2
    add(LargeDigitalSign, 0, z, title)
    for label, codes in rows:
        z -= 2
        if label:
            add(LargeDigitalSign, 0, z, label)
        for column, code in enumerate(codes):
            add(SmallDigitalSign, 9 + column * WIDTH[SmallDigitalSign], z, code_label(code))
    if markup:
        z -= 2
        add(LargeDigitalSign, 0, z, "Markup #RRGGBB")
        for column, text in enumerate(MARKUP_TEXTS):
            add(MediumDigitalSign, 9 + column * WIDTH[MediumDigitalSign], z, text)
    return signs


def describe_text(text):
    """Text as Python writes it, plus what kind of line breaks it holds."""
    notes = []
    if "\n" in text:
        notes.append("real line break (newline character)")
    if "\\n" in text:
        notes.append('backslash + "n" (two characters)')
    return f"{text!r} ({len(text)} characters)" + (": " + ", ".join(notes) if notes else "")


def inspect(name_or_path):
    """Prints the decoded "data" of every part that has one (signs and other scripted parts)."""
    if os.path.isfile(name_or_path):
        path = name_or_path
    else:
        try:
            found = find_blueprint(name_or_path) is not None
        except Exception:  # get_paths() can fail when Steam isn't installed where it looks
            sys.exit("Scrap Mechanic blueprint folder not found; pass the path to blueprint.json")
        if not found:
            sys.exit(f"Blueprint {name_or_path!r} not found")
        path = get_blueprint_path(name_or_path)
    with open(path, encoding="utf-8") as fp:
        blueprint = json.load(fp)
    shape_names = {value: key for key, value in vars(SHAPEID).items() if isinstance(value, str)}
    count = 0
    for body in blueprint.get("bodies", []):
        for child in body.get("childs", []):
            data = (child.get("controller") or {}).get("data")
            if not data:
                continue
            count += 1
            state = decode_lua_data(data)
            print(f"{shape_names.get(child['shapeId'], child['shapeId'])} at {child['pos']}")
            print(f"  data:  {data}")
            print(f"  state: {state!r}")
            if isinstance(state, dict) and isinstance(state.get("text"), str):
                print(f"  text:  {describe_text(state['text'])}")
    print(f"{count} part(s) with data in {path}")


def build(rows):
    """Places the rows top to bottom. With the default rotation of interactable parts
    (xaxis=1, zaxis=-2) a sign stands upright: it spans x..x+width and z..z+2."""
    signs = []  # (sign, text, style)
    top_z = (len(rows) - 1) * ROW_HEIGHT
    x = 0
    for row_index, row in enumerate(rows):
        x = 0
        z = top_z - row_index * ROW_HEIGHT  # first row on top
        for cls, text, style, color in row:
            sign = cls((x, 0, z), color, (text, style))
            signs.append((sign, text, style))
            x += WIDTH[cls] + 1
    return signs, x


def check(bp, signs):
    """Every sign holds what was set, also after a dump/load round trip."""
    loaded = load_blueprint_from_string(dump_string_from_blueprint(bp))
    loaded_signs = [part for part in loaded.bodies[0].childs if isinstance(part, BaseDigitalSignPart)]
    assert len(loaded_signs) == len(signs), "some signs were lost on dump/load"
    for (sign, text, style), back in zip(signs, loaded_signs):
        assert (sign.text, sign.selected) == (text, style), f"{sign.text!r} {sign.selected}"
        assert type(back) is type(sign) and (back.text, back.selected) == (text, style), \
            f"{type(back).__name__} {back.text!r} {back.selected} after dump/load"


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
        print(f"Scrap Mechanic blueprint folder not found, wrote {out}")
    else:
        if find_blueprint(name) is None:
            # Creates the folder, description.json and icon; the content is saved right below
            make_new_blueprint(name, Blueprint())
        save_blueprint(name, bp)
        print(f"Saved blueprint {name!r} in {blueprint_folder}")


def main():
    if "--inspect" in FLAGS:
        if not ARGS:
            sys.exit("Usage: python demo_digital_signs.py --inspect \"blueprint name or path\"")
        inspect(ARGS[0])
        return

    if "--chars" in FLAGS:
        prefix = ARGS[0] if ARGS else "Digital Signs chars"
        for number, (title, groups) in enumerate(CHAR_TABLES, 1):
            signs = build_char_table(title, groups, markup=(title == "Symbols"))
            bp = Blueprint()
            bp.add([sign for sign, _, _ in signs])
            check(bp, signs)
            print(f"{title}: {len(signs)} signs, all checks OK")
            save(f"{prefix} {number}", bp)
        return

    experiments = "--experiments" in FLAGS
    name = ARGS[0] if ARGS else ("Digital Signs experiments" if experiments else "Digital Signs test")
    signs, x = build(EXPERIMENT_ROWS if experiments else TEST_ROWS)

    bp = Blueprint()
    if "--switch" in FLAGS:
        # Last row: a Switch to the left of a sign it is wired to
        switch = Switch((-2, 0, 0), "222222")
        target = SmallDigitalSign((x, 0, 0), ORANGE, "switch")
        switch.connect(target)
        signs.append((target, "switch", 1))
        bp.add(switch)
    bp.add([sign for sign, _, _ in signs])

    check(bp, signs)
    print(f"{len(signs)} signs" + (" + 1 switch" if "--switch" in FLAGS else "") + ", all checks OK")
    for sign, text, style in signs:
        print(f"  {type(sign).__name__:18} style {style}  color {sign.color}  {describe_text(text)}")
    save(name, bp)


if __name__ == "__main__":
    main()
