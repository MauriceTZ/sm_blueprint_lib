"""Builds a test blueprint with Digital Signs to check them in game.

Run from the repository root:
    python demo_digital_signs.py                      -> blueprint "Digital Signs test"
    python demo_digital_signs.py "My blueprint name"  -> another name
    python demo_digital_signs.py --switch             -> also wires a Switch to a sign

The blueprint is created in your Scrap Mechanic blueprint folder if it doesn't exist yet,
otherwise it is overwritten. If the game folder can't be found, the blueprint is written to
digital_signs_test_blueprint.json in the current folder instead.

What to look at in game (rows from top to bottom):
    1. Each size filled to its limit: Small (6), Medium (11), Large (18 characters).
    2. The 8 styles (selected = 1..8) on Small signs, labelled "Style1".."Style8".
    3. Edge cases: an empty sign, non-ASCII text, symbols, lowercase, and Medium/Large
       signs with a non-default style.
    4. Paint colors: the same sign painted in other colors.
    With --switch: a Switch wired to the sign "switch", to see whether a sign reacts to a
    logic input (its controller has an "active" field).
"""
import sys

from src.sm_blueprint_lib import *

NAME = next((arg for arg in sys.argv[1:] if not arg.startswith("--")), "Digital Signs test")
WIRE_SWITCH = "--switch" in sys.argv

ORANGE = "DF7F01"  # default color of the signs
WIDTH = {SmallDigitalSign: 3, MediumDigitalSign: 5, LargeDigitalSign: 8}
ROW_HEIGHT = 3  # signs are 2 blocks tall, plus a 1 block gap

# With the default rotation of interactable parts (xaxis=1, zaxis=-2) a sign stands upright:
# it spans x..x+width and z..z+2.
signs = []      # (sign, text, style) for the checks below
rows = [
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

bp = Blueprint()
top_z = (len(rows) - 1) * ROW_HEIGHT
for row_index, row in enumerate(rows):
    x = 0
    z = top_z - row_index * ROW_HEIGHT  # first row on top
    for cls, text, style, color in row:
        sign = cls((x, 0, z), color, (text, style))
        signs.append((sign, text, style))
        x += WIDTH[cls] + 1

if WIRE_SWITCH:
    # Last row: a Switch to the left of a sign it is wired to
    switch = Switch((-2, 0, 0), "222222")
    target = SmallDigitalSign((x, 0, 0), ORANGE, "switch")
    switch.connect(target)
    signs.append((target, "switch", 1))
    bp.add(switch)

bp.add([sign for sign, _, _ in signs])

# Checks before saving: every sign holds what was set, also after a dump/load round trip
loaded = load_blueprint_from_string(dump_string_from_blueprint(bp))
loaded_signs = [part for part in loaded.bodies[0].childs if isinstance(part, BaseDigitalSignPart)]
assert len(loaded_signs) == len(signs), "some signs were lost on dump/load"
for (sign, text, style), back in zip(signs, loaded_signs):
    assert (sign.text, sign.selected) == (text, style), f"{sign.text!r} {sign.selected}"
    assert type(back) is type(sign) and (back.text, back.selected) == (text, style), \
        f"{type(back).__name__} {back.text!r} {back.selected} after dump/load"

print(f"{len(signs)} signs" + (" + 1 switch" if WIRE_SWITCH else "") + ", all checks OK")
for sign, text, style in signs:
    print(f"  {type(sign).__name__:18} {text!r:22} style {style}  color {sign.color}")

# Save into the game's blueprint folder, or to a json file if it can't be found
try:
    blueprint_folder = get_paths()[0]
except Exception:  # get_paths() can fail when Steam isn't installed where it looks
    blueprint_folder = None

if blueprint_folder is None:
    out = "digital_signs_test_blueprint.json"
    with open(out, "w", encoding="utf-8") as fp:
        fp.write(dump_string_from_blueprint(bp))
    print(f"Scrap Mechanic blueprint folder not found, wrote {out}")
else:
    if find_blueprint(NAME) is None:
        # Creates the folder, description.json and icon; the content is saved right below
        make_new_blueprint(NAME, Blueprint())
    save_blueprint(NAME, bp)
    print(f"Saved blueprint {NAME!r} in {blueprint_folder}")
