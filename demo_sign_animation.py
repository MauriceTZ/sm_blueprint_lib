"""Tests whether layered Digital Signs can make animations, ASCII art and video.

The idea: several signs in the same spot (glitch-welded) draw their texts on top of each other,
a text with line breaks reaches far outside its sign, and a sign with a logic input only shows
its text while the input is on. Turning signs on one after another plays frames. Here every
sign gets at most one input, as if it were a Timer.

Run from the repository root:
    python demo_sign_animation.py               -> "Sign layers test" and "Sign animation test"
    python demo_sign_animation.py --layers      -> only "Sign layers test"
    python demo_sign_animation.py --animation   -> only "Sign animation test"

A blueprint is created in your Scrap Mechanic blueprint folder if it doesn't exist yet,
otherwise it is overwritten. If the folder can't be found, it is written to a json file in
the current folder instead.

"Sign layers test" (no logic), left to right:
    1. Lines: 4 signs in one spot, each with one word on its own line, using empty lines:
       red ONE, green TWO, blue THREE, yellow FOUR. If the words appear one under another,
       texts overlay and empty lines count; if they pile up in the middle, empty lines are
       dropped.
    2. Columns: red "<<<<" + 12 spaces and blue 12 spaces + ">>>>" in one spot. If they show
       as "<<<<    >>>>" on one line, trailing spaces count too.
    3. Same text: "SAME TEXT" in red and in blue in one spot, to see how identical glyphs
       overlap.
    4. Widths: each line is "|" + 10 copies of a character + "|", so the right "|" shows how
       wide 10 of them are. One sign for spaces (space, NBSP, tab, U+2002-200A, U+202F,
       next to a line of digits) and one for glyphs. This is what a character grid needs.
    5. ASCII art: a shaded sphere, 40x20 characters, in one Small sign.
    6. Grid art: the same sphere drawn only with characters of one width (see "Character
       grid" below), 40x16, so every column lines up.
    7. Color grid: a sphere split into 6 colored slices, one sign per color in one spot, on
       the same grid. Every layer ends with the same full line of "~", so each of them is
       measured full width and the sphere is centered on its sign (see "Centering"); seen
       in game: it is. The line takes the color of whichever layer ends on top.
    8. Ruler: rows and columns of 1-block concrete blocks next to a sign in the small font
       (9 lines of 40 "8") and one in the normal font (5 lines of "8888"), to measure how
       many blocks a grid cell and a line take. Measured: a cell is 0.261 block in the small
       font and 0.420 in the normal one, a line 0.651 and 1.052 blocks (the small font is
       0.62 of the normal one); both texts are centered on their sign.

"Sign animation test" (each has a Switch: on plays in a loop, off stops at the end of a loop;
wait for it to stop before turning it on again):
    1. Ball: a ball bouncing, 24 frames of 3 ticks, over a background sign that is always on.
       Every frame has the background's walls and floor, so all frames line up the same way.
    2. Speed: counters 0-9 that change every 1, 2, 4 and 8 ticks (40, 20, 10 and 5 frames per
       second). Recorded at 60 fps, all four show their 10 digits always in order, at 39.7,
       20.0, 10.1 and 5.1 changes per second, with no skipped, doubled or blank frame: signs
       follow their input every tick.
    3. Video: a sphere lit by a light that turns around it, 16 frames of 4 ticks, 24x12
       characters. Its last line is spaces and a dot, meant to place every frame the same
       way; it doesn't, because leading spaces don't count for centering (see "Centering"),
       so the frames jump sideways. Kept to compare with the grid video.
    4. Grid video: the same video on the character grid, 30x12, 16 frames of 4 ticks.

Seen in game: texts overlay; where identical glyphs of different signs overlap, one of them
covers the others, but which one isn't predictable (the second sign in "Same text", the first
in "Color grid"). Frames switch cleanly: one frame on at a time, nothing blank or doubled.

Centering (measured in game): a text is centered on its widest line, but each line is
measured without its blank characters, wherever they are (leading, trailing or in between,
they count as zero width). Every line is then drawn from that left edge with its blanks at
full width. Empty lines do count for the height. The font size, instead, is chosen from the
full width. So a picture with blanks lands (full width - measured width) / 2 to the right of
the sign's center, and signs that must line up need the same measured width. No invisible
character counts: U+200B and U+FEFF are invisible but have no width, U+2060 is invisible but
is skipped like a space, U+200C, U+200D and U+034F show marks, and U+180E, U+2800 and U+3164
show boxes. A picture is centered on its sign only if one of its lines is fully drawn.

Character grid (measured in game): the font is proportional, with the widths of Noto Sans /
Open Sans, but the digits, "+", "=" and the figure space U+2007 measured exactly the same
width, 0.572 em. In
those fonts "~", "^", "<", ">", "¬", "±", "×", "÷", "$", "¢", "£", "¤" and "¥" share it too,
so text made only of these characters is a true grid. A line is 1.41 em tall, so a grid cell
is 2.49 times as tall as it is wide (measured with the ruler, in both fonts).

How the frames are switched: one sign per frame, all in one spot. A loop of delays turns on
one frame after another, each for the same number of ticks: an OR gate (frame 0) takes the
start pulse and the end of the loop, an AND gate with the switch lets the loop go on, and a
Timer per frame passes the pulse along. Each frame sign is driven by one part. The loop is
simulated before saving, to check that exactly one frame is on at each tick.
"""
import math
import sys
from collections import Counter

from src.sm_blueprint_lib import *

ORANGE = "DF7F01"  # default color of the signs: cyan text with style 1
RED, GREEN, BLUE, YELLOW = "D02525", "25D040", "0A3EE2", "E8D020"
SLICE_COLORS = [RED, "F06010", YELLOW, GREEN, BLUE, "8F2DD0"]  # red, orange, yellow, green, blue, purple
FLAGS = set(sys.argv[1:])

SIGN_Z = 6           # height of the signs (labels go below them)
LOGIC_Y = 3          # logic parts go behind the signs, on the ground


# ---------------------------------------------------------------------------
# Building blocks
# ---------------------------------------------------------------------------

class Builder:
    """Collects the parts of one blueprint, plus what the checks need."""

    def __init__(self, name):
        self.name = name
        self.bp = Blueprint()
        self.signs = []
        self.loops = []  # (label, stages, frame_ticks, switch)

    def sign(self, cls, pos, text, color=ORANGE):
        sign = cls(pos, color, text)
        self.bp.add(sign)
        self.signs.append(sign)
        return sign

    def stack(self, x, z, layers):
        """Small signs in one spot (glitch-welded): layers is a list of (text, color)."""
        return [self.sign(SmallDigitalSign, (x, 0, z), text, color) for text, color in layers]

    def label(self, center_x, text, z=0):
        """A Large sign centered under an exhibit."""
        return self.sign(LargeDigitalSign, (round(center_x - 4), 0, z), text)


def cells(x0, width=6):
    """Positions on the ground behind the signs, row by row."""
    i = 0
    while True:
        yield x0 + i % width, LOGIC_Y + i // width, 0
        i += 1


def delay_timer(pos, ticks):
    """A Timer that delays its input by `ticks` ticks (at least 1)."""
    seconds, rest = divmod(ticks - 1, 40)
    return Timer(pos, "0000FF", (seconds, rest))


def frame_loop(b, frames, frame_ticks, switch, grid, label):
    """Turns on the frame signs one after another, frame_ticks ticks each, in a loop that
    starts when the switch turns on and stops at the end of a loop once it is off.
    Returns the part that drives each frame."""
    n, d = len(frames), frame_ticks
    assert n >= 2 and d >= 1
    parts = []

    def new(part):
        parts.append(part)
        return part

    # Start pulse, d ticks long, when the switch turns on: switch AND NOT (switch d-1 ticks ago)
    nor = new(LogicGate(next(grid), "00FF00", "nor"))
    start = new(LogicGate(next(grid), "00FF00", "and"))
    if d >= 2:
        late = new(delay_timer(next(grid), d - 1))
        connect(switch, late)
        connect(late, nor)
    else:
        connect(switch, nor)
    connect(switch, start)
    connect(nor, start)

    # Frame 0: an OR gate that takes the start pulse and the end of the loop
    head = new(LogicGate(next(grid), "FFFF00", "or"))
    connect(start, head)
    stages = [head]

    # Frame 1: through an AND gate with the switch, so the loop stops once it is off
    gate = new(LogicGate(next(grid), "FF0000", "and"))
    connect(head, gate)
    connect(switch, gate)
    if d >= 2:
        stages.append(new(delay_timer(next(grid), d - 1)))
        connect(gate, stages[-1])
    else:
        stages.append(gate)

    # Frames 2..n-1: a Timer each
    for _ in range(2, n):
        stages.append(new(delay_timer(next(grid), d)))
        connect(stages[-2], stages[-1])

    # Back to frame 0: d ticks counting the OR gate's own tick
    if d >= 2:
        back = new(delay_timer(next(grid), d - 1))
        connect(stages[-1], back)
        connect(back, head)
    else:
        connect(stages[-1], head)

    for stage, frame in zip(stages, frames):
        connect(stage, frame)
    b.bp.add(parts)
    b.loops.append((label, stages, d, switch))
    return stages


# ---------------------------------------------------------------------------
# Pictures
# ---------------------------------------------------------------------------

RAMP = " .:-=+*#%@"  # from dark to bright


def sphere(width, height, light):
    """A shaded sphere as text rows. Characters are about twice as tall as they are wide,
    so width = 2 * height looks round. Rows keep their leading spaces, not trailing ones."""
    length = math.sqrt(sum(c * c for c in light))
    lx, ly, lz = (c / length for c in light)
    rows = []
    for j in range(height):
        y = 1 - (j + 0.5) / height * 2  # up is positive
        row = ""
        for i in range(width):
            x = (i + 0.5) / width * 2 - 1
            d = x * x + y * y
            if d > 1:
                row += " "
                continue
            z = math.sqrt(1 - d)
            bright = max(0.0, x * lx + y * ly + z * lz)
            # The sphere is never blank: its darkest character is "."
            row += RAMP[1 + min(len(RAMP) - 2, int(bright * (len(RAMP) - 1)))]
        rows.append(row.rstrip())
    return rows


def ball_frames(steps=12, rows=6, step_spaces=2):
    """A ball bouncing across and back: (background, frames). Every text has a wall "|" on
    each row and the same floor, which is the widest line, so they all line up."""
    floor = "+" + "-" * 34
    sun = {0: "\\|/", 1: "-O-", 2: "/|\\"}
    background = "\n".join(["|" + (" " * 28 + sun[r] if r in sun else "") for r in range(rows)] + [floor])
    path = list(range(steps + 1)) + list(range(steps - 1, 0, -1))  # 0..12..1
    frames = []
    for c in path:
        height = abs(math.sin(math.pi * c / (steps / 2)))  # two bounces each way
        ball_row = rows - 1 - round(height * (rows - 1))
        lines = ["|" + (" " * (c * step_spaces) + "o" if r == ball_row else "") for r in range(rows)]
        frames.append("\n".join(lines + [floor]))
    return background, frames


def video_frames(count=16, width=24, height=12):
    """A sphere lit by a light that turns around it. The last line, spaces and a dot, is
    wider than any row of the picture, so every frame is placed the same way."""
    anchor = " " * (width * 4) + "."
    frames = []
    for k in range(count):
        angle = 2 * math.pi * k / count
        rows = sphere(width, height, (math.cos(angle), 0.35, math.sin(angle)))
        frames.append("\n".join(rows + [anchor]))
    return frames


# The character grid: the figure space (blank) and 9 characters of the same width, from light
# to dark, picked to spread evenly by how much ink each has in Noto Sans
GRID_RAMP = "\u2007~¬÷×¤7398"
FIGURE_SPACE = GRID_RAMP[0]
CELL_ASPECT = 2.49  # a grid cell is 1.41 em tall and 0.572 em wide (measured with the ruler)
# Measured with the ruler, in blocks (0.25 m): width of a grid cell and height of a line
CELL_BLOCKS = {"small": 0.261, "normal": 0.420}
LINE_BLOCKS = {"small": 0.651, "normal": 1.052}


def sphere_cells(rows, light):
    """A sphere seen from the front on the character grid, as wide as it is tall: for each
    cell, None outside the sphere, else (brightness 0-1, angle around the center)."""
    cols = round(rows * CELL_ASPECT)
    length = math.sqrt(sum(c * c for c in light))
    lx, ly, lz = (c / length for c in light)
    grid = []
    for j in range(rows):
        y = 1 - (j + 0.5) / rows * 2  # up is positive
        row = []
        for i in range(cols):
            x = (i + 0.5) / cols * 2 - 1
            d = x * x + y * y
            if d > 1:
                row.append(None)
            else:
                bright = max(0.0, x * lx + y * ly + math.sqrt(1 - d) * lz)
                row.append((bright, math.atan2(y, x)))
        grid.append(row)
    return grid


def grid_char(bright):
    """The darkest character inside the sphere is the lightest glyph, never the blank."""
    return GRID_RAMP[1 + min(len(GRID_RAMP) - 2, int(bright * (len(GRID_RAMP) - 1)))]


def grid_text(cells, keep=lambda cell: True):
    """Text of a grid: every row has exactly one character per cell (the figure space where
    there is nothing, or where keep() says no), so every row has the same width."""
    return "\n".join("".join(grid_char(cell[0]) if cell and keep(cell) else FIGURE_SPACE for cell in row)
                     for row in cells)


def measured_cells(text):
    """Width the game centers a grid text on: its widest line counting drawn characters only
    (blanks count as zero width, wherever they are)."""
    return max(sum(1 for c in line if not c.isspace()) for line in text.split("\n"))


def with_full_line(text, cols, char="~"):
    """Adds a full line of `char` under the picture (and an empty line above it, to keep it
    vertically centered). Every layer that gets the same line is measured `cols` cells
    wide, so all of them are centered on their sign and line up."""
    return "\n" + text + "\n" + char * cols


def slice_layers(cells, colors):
    """One text per color: the cells whose angle falls in that color's slice."""
    n = len(colors)
    def slice_of(cell):
        return int((cell[1] + math.pi) / (2 * math.pi) * n) % n
    return [(with_full_line(grid_text(cells, lambda cell, k=k: slice_of(cell) == k), len(cells[0])), color)
            for k, color in enumerate(colors)]


def grid_video_frames(count=16, rows=12):
    """The video's turning light, drawn on the character grid."""
    return [grid_text(sphere_cells(rows, (math.cos(2 * math.pi * k / count), 0.35, math.sin(2 * math.pi * k / count))))
            for k in range(count)]


def widths_text(entries):
    """One line per character: "|" + 10 of it + "|" and its name after."""
    return "\n".join(f"|{char * 10}|  {name}" for name, char in entries)


SPACES = [("digit 0", "0"), ("space", " "), ("NBSP 00A0", "\u00a0"), ("tab", "\t"),
          ("en 2002", "\u2002"), ("em 2003", "\u2003"), ("3/em 2004", "\u2004"),
          ("4/em 2005", "\u2005"), ("6/em 2006", "\u2006"), ("figure 2007", "\u2007"),
          ("punct 2008", "\u2008"), ("thin 2009", "\u2009"), ("hair 200A", "\u200a"),
          ("narrow 202F", "\u202f")]
GLYPHS = [(c, c) for c in "018#@MWil.:-=_oO*+%|"] + [("box 2588", "\u2588")]


# ---------------------------------------------------------------------------
# Blueprints
# ---------------------------------------------------------------------------

def layers_blueprint():
    b = Builder("Sign layers test")

    # 1. Lines: one word per layer, each on its own line
    words = [("ONE", RED), ("TWO", GREEN), ("THREE", BLUE), ("FOUR", YELLOW)]
    b.stack(0, SIGN_Z, [("\n".join(word if i == k else "" for i in range(len(words))), color)
                        for k, (word, color) in enumerate(words)])
    b.label(1.5, "Lines")

    # 2. Columns: trailing spaces vs leading spaces
    b.stack(14, SIGN_Z, [("<<<<" + " " * 12, RED), (" " * 12 + ">>>>", BLUE)])
    b.label(15.5, "Columns")

    # 3. Same text in two colors
    b.stack(28, SIGN_Z, [("SAME TEXT", RED), ("SAME TEXT", BLUE)])
    b.label(29.5, "Same text")

    # 4. Widths of spaces and glyphs
    b.stack(42, SIGN_Z + 2, [(widths_text(SPACES), ORANGE)])
    b.label(43.5, "Widths: spaces")
    b.stack(58, SIGN_Z + 2, [(widths_text(GLYPHS), ORANGE)])
    b.label(59.5, "Widths: glyphs")

    # 5. ASCII art
    b.stack(76, SIGN_Z + 4, [("\n".join(sphere(40, 20, (-0.6, 0.6, 0.55))), ORANGE)])
    b.label(77.5, "ASCII art 40x20")

    # 6. Grid art: the same sphere on the character grid
    light = (-0.6, 0.6, 0.55)
    cells = sphere_cells(16, light)
    b.stack(96, SIGN_Z + 4, [(grid_text(cells), ORANGE)])
    b.label(97.5, f"Grid art {len(cells[0])}x16")

    # 7. Color grid: one sign per colored slice, in one spot, all with the same full line
    layers = slice_layers(cells, SLICE_COLORS)
    assert all(measured_cells(text) == len(cells[0]) for text, _ in layers)  # all measured full width
    b.stack(116, SIGN_Z + 4, layers)
    b.label(117.5, "Color grid")

    # 8. Ruler: 1-block blocks along and beside a small-font and a normal-font sign
    for x, text, label in ((146, "\n".join(["8" * 40] * 9), "Ruler: small"),
                           (170, "\n".join(["8888"] * 5), "Ruler: normal")):
        b.stack(x, SIGN_Z + 4, [(text, ORANGE)])
        for i in range(-8, 12):  # a row under the text, centered on the sign
            b.bp.add(ConcreteBlock1((x + i, 0, SIGN_Z - 1), "222222" if i % 2 else "EEEEEE", (1, 1, 1)))
        for j in range(12):      # a column on the left, from the ground up
            b.bp.add(ConcreteBlock1((x - 10, 0, SIGN_Z - 1 + j), "222222" if j % 2 else "EEEEEE", (1, 1, 1)))
        b.label(x + 1.5, label)
    return b


def animation_blueprint():
    b = Builder("Sign animation test")

    def switch_next_to_label(center_x):
        switch = Switch((round(center_x - 4) - 2, 0, 1), "222222")
        b.bp.add(switch)
        return switch

    # 1. Ball: background always on + one sign per frame, all in one spot
    background, frames = ball_frames()
    b.stack(0, SIGN_Z, [(background, ORANGE)])
    frame_signs = b.stack(0, SIGN_Z, [(text, ORANGE) for text in frames])
    b.label(1.5, "Ball (switch)")
    frame_loop(b, frame_signs, 3, switch_next_to_label(1.5), cells(-2), "Ball, 3 ticks")

    # 2. Speed: counters 0-9 at 1, 2, 4 and 8 ticks per frame, one switch for all
    speed_switch = switch_next_to_label(30)
    for i, ticks in enumerate((1, 2, 4, 8)):
        x = 21 + i * 6
        counter = b.stack(x, SIGN_Z, [(str(n), ORANGE) for n in range(10)])
        b.sign(MediumDigitalSign, (x - 1, 0, 3), f"{ticks} tick" + ("s" if ticks > 1 else ""))
        frame_loop(b, counter, ticks, speed_switch, cells(x - 1, 5), f"Speed, {ticks} ticks")
    b.label(30, "Speed (switch)")

    # 3. Video: a sphere with a turning light
    video = b.stack(56, SIGN_Z + 2, [(text, ORANGE) for text in video_frames()])
    b.label(57.5, "Video (switch)")
    frame_loop(b, video, 4, switch_next_to_label(57.5), cells(52), "Video, 4 ticks")

    # 4. Grid video: the same video on the character grid
    grid_video = b.stack(78, SIGN_Z + 2, [(text, ORANGE) for text in grid_video_frames()])
    b.label(79.5, "Grid vid (switch)")
    frame_loop(b, grid_video, 4, switch_next_to_label(79.5), cells(74), "Grid video, 4 ticks")
    return b


# ---------------------------------------------------------------------------
# Checks and saving
# ---------------------------------------------------------------------------

def check_inputs(b):
    """No sign has more than one input, and every frame has exactly one."""
    inputs = Counter()
    for part in b.bp.bodies[0].childs:
        for target in getattr(getattr(part, "controller", None), "controllers", None) or []:
            inputs[target.id] += 1
    crowded = [s.text for s in b.signs if inputs[s.controller.id] > 1]
    assert not crowded, f"signs with more than one input: {crowded[:3]}"
    return sum(1 for s in b.signs if inputs[s.controller.id] == 1)


def check_rotations(b):
    """Every part has a valid rotation: xaxis and zaxis along two different axes. A part with
    both along the same axis can make the game place the whole creation away from the lift."""
    bad = [(type(p).__name__, p.xaxis, p.zaxis) for p in b.bp.bodies[0].childs
           if abs(p.xaxis) == abs(p.zaxis) or {abs(p.xaxis), abs(p.zaxis)} - {1, 2, 3}]
    assert not bad, f"parts with an invalid rotation (xaxis, zaxis): {bad[:3]}"


def check_loops(b):
    """Simulates every loop: once started, exactly one frame is on at each tick, in order,
    frame_ticks ticks each; after the switch turns off, everything goes off."""
    if not b.loops:
        return
    switches = {switch.controller.id: switch for _, _, _, switch in b.loops}
    longest = max(len(stages) * d for _, stages, d, _ in b.loops)
    t_on, t_off = 20, 20 + 3 * longest + 7
    end = t_off + 2 * longest + 20
    sim = LogicSimulator(b.bp)
    for switch in switches.values():
        sim.set_input(switch, True, t_on)
        sim.set_input(switch, False, t_off)
    watch = [stage for _, stages, _, _ in b.loops for stage in stages]
    history = sim.run(until=end, watch=watch)

    def timeline(part):
        state, changes, value = [], iter(history[part.controller.id]), False
        change = next(changes, None)
        for t in range(end + 1):
            while change is not None and change[0] <= t:
                value = change[1]
                change = next(changes, None)
            state.append(value)
        return state

    for label, stages, d, _ in b.loops:
        n = len(stages)
        on = [timeline(stage) for stage in stages]
        first = next((t for t in range(end + 1) if on[0][t]), None)
        assert first is not None and first <= t_on + d + 3, f"{label}: doesn't start (first frame at {first})"
        for t in range(first, t_off + 1):
            active = [k for k in range(n) if on[k][t]]
            expected = (t - first) // d % n
            assert active == [expected], f"{label}: tick {t} shows frames {active}, expected [{expected}]"
        stop = t_off + (n + 1) * d + 3
        late = [t for t in range(stop, end + 1) if any(on[k][t] for k in range(n))]
        assert not late, f"{label}: still running at tick {late[0]} after the switch turned off"
        print(f"  {label}: {n} frames, loop of {n * d} ticks, checked over {t_off - first} ticks")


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
    only_layers, only_animation = "--layers" in FLAGS, "--animation" in FLAGS
    builders = []
    if not only_animation:
        builders.append(layers_blueprint())
    if not only_layers:
        builders.append(animation_blueprint())
    for b in builders:
        parts = len(b.bp.bodies[0].childs)
        driven = check_inputs(b)
        check_rotations(b)
        longest = max(len(s.text) for s in b.signs)
        print(f"{b.name}: {parts} parts, {len(b.signs)} signs ({driven} driven by logic), "
              f"longest text {longest} characters")
        check_loops(b)
        save(b.name, b.bp)


if __name__ == "__main__":
    main()
