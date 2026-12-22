"""Checks sign_animation() and sign_grid by simulating the loops and measuring the texts.

Run from the repository root: python test_sign_animation.py
"""
import math
from collections import Counter

from src.sm_blueprint_lib import *

failures = []


def check(condition, message):
    if not condition:
        failures.append(message)


def timelines(bp, switch, parts, t_on, t_off, end):
    """Simulates the blueprint with the switch on from t_on to t_off; on/off of each part per tick."""
    sim = LogicSimulator(bp)
    sim.set_input(switch, True, t_on)
    if t_off is not None:
        sim.set_input(switch, False, t_off)
    history = sim.run(until=end, watch=parts)
    out = []
    for part in parts:
        state, value, changes = [], False, iter(history[part.controller.id])
        change = next(changes, None)
        for t in range(end + 1):
            while change is not None and change[0] <= t:
                value = change[1]
                change = next(changes, None)
            state.append(value)
        out.append(state)
    return out


def test_loops():
    for n in (2, 3, 10):
        for d in (1, 2, 3, 7, 41):
            bp = Blueprint()
            anim = sign_animation(bp, [str(k) for k in range(n)], frame_ticks=d)
            loop = n * d
            t_on, t_off = 10, 10 + 3 * loop + 5
            end = t_off + 3 * loop + 20
            on = timelines(bp, anim.switch, anim.stages, t_on, t_off, end)
            label = f"n={n} d={d}"
            first = next((t for t in range(end + 1) if on[0][t]), None)
            check(first is not None and first <= t_on + d + 4, f"{label}: starts at {first}")
            if first is None:
                continue
            bad = [t for t in range(first, t_off + 1) if [k for k in range(n) if on[k][t]] != [(t - first) // d % n]]
            check(not bad, f"{label}: wrong frames at ticks {bad[:5]}")
            late = [t for t in range(t_off + (n + 1) * d + 4, end + 1) if any(on[k][t] for k in range(n))]
            check(not late, f"{label}: still running at tick {late[:1]} after the switch turned off")
            check(anim.loop_ticks == loop, f"{label}: loop_ticks {anim.loop_ticks}")


def test_long_frames():
    # Frames longer than one Timer (60 s) use several Timers in a row
    bp = Blueprint()
    d = 2401
    anim = sign_animation(bp, ["A", "B"], frame_ticks=d)
    t_off = 10 + 2 * 2 * d
    on = timelines(bp, anim.switch, anim.stages, 10, t_off, t_off + 4 * d)
    first = next(t for t in range(len(on[0])) if on[0][t])
    runs = [sum(1 for t in range(first, first + 2 * d) if on[k][t]) for k in range(2)]
    check(runs == [d, d], f"2401-tick frames: on for {runs} ticks in the first loop")
    timers = [p for p in anim.logic if isinstance(p, Timer)]
    check(max(p.controller.seconds for p in timers) <= 59, "a Timer longer than 59 s")


def test_play_once():
    bp = Blueprint()
    anim = sign_animation(bp, ["a", "b", "c"], frame_ticks=2, loop=False)
    on = timelines(bp, anim.switch, anim.stages, 10, None, 200)
    counts = [sum(1 for t in range(len(s)) if s[t] and (t == 0 or not s[t - 1])) for s in on]
    durations = [sum(s) for s in on]
    check(counts == [1, 1, 1] and durations == [2, 2, 2], f"play once: {counts} times, {durations} ticks")


def test_single_frame():
    bp = Blueprint()
    anim = sign_animation(bp, ["only"])
    on = timelines(bp, anim.switch, anim.stages, 10, 30, 60)
    check(on[0][15] and not on[0][40], "a single frame is on while enabled")


def test_parts():
    bp = Blueprint()
    frames = [[("~~8", "FF0000"), ("8~~", "00FF00")], [("88", "FF0000"), ("8", "0000FF")]]
    anim = sign_animation(bp, frames, pos=(5, 0, 3), frame_ticks=3)
    inputs = Counter()
    for part in bp.bodies[0].childs:
        for target in getattr(getattr(part, "controller", None), "controllers", None) or []:
            inputs[target.id] += 1
    signs = [s for frame in anim.frames for s in frame]
    check(len(signs) == 4 and all(inputs[s.controller.id] == 1 for s in signs), "every sign has exactly one input")
    check(len({(s.pos.x, s.pos.y, s.pos.z) for s in signs}) == 1, "all signs are in one spot")
    check(all(abs(p.xaxis) != abs(p.zaxis) for p in bp.bodies[0].childs), "valid rotations")
    cells = Counter((p.pos.x, p.pos.y, p.pos.z) for p in anim.logic)
    check(max(cells.values()) == 1, "logic parts don't share a cell")
    LogicSimulator(bp)  # refuses Timers with more than one input


def start_cells(text):
    """Where each line's content starts, in cells from the sign's center, as the game draws it:
    the block's left edge is at -measured / 2, then the line with its blanks."""
    left = -measured_cells(text) / 2
    return [left + grid_cells(line[:len(line) - len(line.lstrip())]) for line in text.split("\n")]


def test_align():
    # Layers with different measured widths and line counts
    texts = ["8888\n~~", FIGURE_SPACE * 3 + "8", "88  88\n\n~"]
    aligned, offset = align_grid(texts)
    check(len({t.count("\n") for t in aligned}) == 1, "aligned texts have the same number of lines")
    check(len({full_cells(t) for t in aligned}) <= 2, "aligned texts have about the same full width")
    # Column 0 of every text must land in the same place: compare where the first line starts,
    # minus the blanks the original had at its start
    zero = [start_cells(a)[0] - grid_cells(t.replace(" ", FIGURE_SPACE).split("\n")[0][:len(t) - len(t.lstrip())])
            for t, a in zip(texts, aligned)]
    check(max(zero) - min(zero) < 0.03, f"column 0 lands at {zero}")
    width = max(full_cells(t.replace(" ", FIGURE_SPACE)) for t in texts)
    check(abs((zero[0] + width / 2) - offset) < 0.03, f"offset {offset} vs picture center {zero[0] + width / 2}")
    try:
        align_grid(["abc"])
        check(False, "align_grid accepted letters")
    except ValueError:
        pass


def test_center():
    # A picture with blanks: 20 cells wide, widest line has 8 drawn cells -> 6 cells off center
    picture = "\n".join([FIGURE_SPACE * 6 + "8" * 8 + FIGURE_SPACE * 6, "8" + FIGURE_SPACE * 18 + "8"])
    for center in (False, True):
        bp = Blueprint()
        anim = sign_animation(bp, [picture, picture], pos=(10, 0, 0), center=center)
        sign = anim.frames[0][0]
        if not center:
            check(sign.pos.x == 10 and abs(anim.offset_blocks - 6 * CELL_BLOCKS["small"]) < 1e-9,
                  f"uncentered: x {sign.pos.x}, offset {anim.offset_blocks}")
        else:
            check(abs(anim.offset_blocks) <= CELL_BLOCKS["small"] / 2 + 1e-9,
                  f"centered: offset {anim.offset_blocks:.3f} blocks, sign moved to x {sign.pos.x}")
            # Where the picture's center really lands, from the text the sign got
            text = sign.text
            left = -measured_cells(text) / 2 + grid_cells(text.split("\n")[1][:len(text.split("\n")[1]) - len(text.split("\n")[1].lstrip())])
            center_blocks = (sign.pos.x + 1.5) - 11.5 + (left + 10) * CELL_BLOCKS["small"]
            check(abs(center_blocks) <= CELL_BLOCKS["small"] / 2 + 1e-9, f"picture center {center_blocks:.3f} blocks from target")


def test_full_line():
    text = FIGURE_SPACE * 3 + "88" + FIGURE_SPACE * 3
    lined = with_full_line(text)
    check(measured_cells(lined) == 8 and center_offset_cells(lined) == 0, "with_full_line gives the full width")
    check(center_offset_cells(text) == 3, "center offset of a picture with blanks")


def test_pictures():
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        print("  (Pillow not installed: pictures not checked)")
        return
    img = Image.new("RGB", (200, 100), "black")
    draw = ImageDraw.Draw(img)
    draw.rectangle((0, 0, 99, 99), fill=(255, 255, 255))
    grid = image_to_grid(img, 20)
    rows = grid.split("\n")
    check(len(rows) == round(20 * 100 / 200 / CELL_ASPECT) and all(len(r) == 20 for r in rows), f"grid size {len(rows)} rows")
    check(set(grid) <= set(GRID_RAMP + "\n"), "only ramp characters")
    check(rows[0][0] == GRID_RAMP[-1] and rows[0][-1] == FIGURE_SPACE, "white is dense, black is blank")
    check(image_to_grid(img, 20, invert=True).split("\n")[0][0] == FIGURE_SPACE, "invert")

    # Color layers: red left half, blue right half
    img = Image.new("RGB", (200, 100), (255, 0, 0))
    ImageDraw.Draw(img).rectangle((100, 0, 199, 99), fill=(0, 0, 255))
    layers = image_to_color_layers(img, 20, colors=["FF0000", "0000FF", "00FF00"])
    check([c for _, c in layers] == ["FF0000", "0000FF"], f"layers {[c for _, c in layers]}")
    grids = [t.split("\n") for t, _ in layers]
    owners = [[sum(1 for g in grids if not g[r][c].isspace()) for c in range(20)] for r in range(len(grids[0]))]
    check(all(o == 1 for row in owners for o in row), "every drawn cell is in exactly one layer")
    check(all(not grids[0][0][c].isspace() for c in range(10)) and all(grids[0][0][c].isspace() for c in range(10, 20)),
          "red cells go to the red layer")

    # Animated picture: 3 frames of 100 ms -> 4 ticks
    frames = []
    for k in range(3):
        f = Image.new("RGB", (60, 30), "black")
        ImageDraw.Draw(f).rectangle((k * 20, 0, k * 20 + 19, 29), fill="white")
        frames.append(f)
    import io
    buf = io.BytesIO()
    frames[0].save(buf, format="GIF", save_all=True, append_images=frames[1:], duration=100, loop=0)
    buf.seek(0)
    texts, ticks = animated_image_to_grid(Image.open(buf), 12)
    check(len(texts) == 3 and ticks == 4, f"animated picture: {len(texts)} frames, {ticks} ticks")
    check(texts[0].split("\n")[0][0] == GRID_RAMP[-1] and texts[2].split("\n")[0][0] == FIGURE_SPACE, "frames follow the picture")


if __name__ == "__main__":
    for test in (test_loops, test_long_frames, test_play_once, test_single_frame, test_parts, test_align,
                 test_center, test_full_line, test_pictures):
        before = len(failures)
        test()
        print(f"{test.__name__}: {'OK' if len(failures) == before else 'FAILED'}")
    print("ALL OK" if not failures else "\n".join(["FAILURES:"] + failures))
