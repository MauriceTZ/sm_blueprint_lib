"""Checks sign_animation() and sign_grid by simulating the loops and measuring the texts.

Run from the repository root: python test_sign_animation.py
"""
import builtins
import math
from collections import Counter

from src.sm_blueprint_lib import *
from test_sign_character_screen import cells_of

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
            on = timelines(bp, anim.switch, anim.drivers, t_on, t_off, end)
            label = f"n={n} d={d}"
            check(len(anim.frames) == len(anim.drivers) == n, f"{label}: {len(anim.frames)} frames")
            first = next((t for t in range(end + 1) if on[0][t]), None)
            check(first is not None and first <= t_on + d + 4, f"{label}: starts at {first}")
            if first is None:
                continue
            bad = [t for t in range(first, t_off + 1) if [k for k in range(n) if on[k][t]] != [(t - first) // d % n]]
            check(not bad, f"{label}: wrong frames at ticks {bad[:5]}")
            late = [t for t in range(t_off + (n + 1) * d + 4, end + 1) if any(on[k][t] for k in range(n))]
            check(not late, f"{label}: still running at tick {late[:1]} after the switch turned off")
            check(anim.loop_ticks == loop, f"{label}: loop_ticks {anim.loop_ticks}")


def test_both_ways():
    # The game removes connections that go both ways between two parts, so the simulator refuses
    # them; a part wired to itself and a loop of 3 are fine
    for loop, refused in ((1, False), (2, True), (3, False)):
        bp = Blueprint()
        gates = [LogicGate((k, 0, 0), "000000", "xor") for k in range(loop)]
        for k, gate in enumerate(gates):
            connect(gate, gates[(k + 1) % loop])
        bp.add(gates)
        try:
            LogicSimulator(bp)
            check(not refused, f"a loop of {loop} was accepted")
        except ValueError:
            check(refused, f"a loop of {loop} was refused")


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
    LogicSimulator(bp)  # refuses Timers with more than one input


def test_layout():
    F = FIGURE_SPACE
    for frames, moved in ((list("abcab"), False), ([F * 6 + "88", F * 7 + "8"], True)):  # moved to center it
        for weld in (True, False):
            for switch in (True, False):
                bp = Blueprint()
                anim = sign_animation(bp, frames, (4, 2, 6), frame_ticks=3, doglitchweld=weld, switch=switch)
                label = f"{len(frames)} frames, weld={weld}, switch={switch}"
                sign = anim.frames[0][0]
                check((sign.pos.x != 4) == moved, f"{label}: signs at {sign.pos}")
                rest = [p for p in anim.logic if p is not anim.enable]
                spots = {(p.pos.x, p.pos.y, p.pos.z) for p in rest}
                check(len(spots) == (1 if weld else len(rest)), f"{label}: {len(rest)} parts in {len(spots)} spots")
                reach = [anim.enable] + ([anim.switch] if switch else [])
                pile = set().union(*(cells_of(p) for p in rest))
                groups = [cells_of(sign)] + [cells_of(p) for p in reach] + ([pile] if weld else [cells_of(p) for p in rest])
                filled = Counter(cell for group in groups for cell in group)
                check(max(filled.values()) == 1, f"{label}: parts overlap")
                if not weld:
                    continue
                check(not any((x, j, z) in filled for p in reach for x, y, z in cells_of(p) for j in range(y - 9, y)),
                      f"{label}: enable or its Switch has something in front")
                seen, todo = set(), [next(iter(filled))]
                while todo:
                    x, y, z = cell = todo.pop()
                    if cell in filled and cell not in seen:
                        seen.add(cell)
                        todo += [(x + 1, y, z), (x - 1, y, z), (x, y + 1, z), (x, y - 1, z), (x, y, z + 1), (x, y, z - 1)]
                check(len(seen) == len(filled), f"{label}: not in one piece")
    bp = Blueprint()
    anim = sign_animation(bp, "ab", logic_pos=(20, 3, 1))
    check([p.pos for p in (anim.logic[1], anim.enable, anim.switch)] == [Pos(20, 3, 1), Pos(19, 3, 1), Pos(18, 3, 1)],
          "logic_pos")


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

    # Animated picture with uneven frame times: 100, 300 and 100 ms -> sampled every 4 ticks
    frames = []
    for k in range(3):
        f = Image.new("RGB", (60, 30), "black")
        ImageDraw.Draw(f).rectangle((k * 20, 0, k * 20 + 19, 29), fill="white")
        frames.append(f)
    import io
    buf = io.BytesIO()
    frames[0].save(buf, format="GIF", save_all=True, append_images=frames[1:], duration=[100, 300, 100], loop=0)
    buf.seek(0)
    texts, ticks = animation_to_grid(Image.open(buf), 12)
    lit = [t.split("\n")[0].index(GRID_RAMP[-1]) for t in texts]  # where the white square starts
    check(ticks == 4 and lit == [0, 4, 4, 4, 8], f"animated picture: {ticks} ticks, square at {lit}")


def test_ramp():
    # Each character stands for its ink: at its own ink a value gets that character, and in
    # between, the nearer one
    check(all(brightness_to_grid([[GRID_INK[c]]]) == c for c in GRID_RAMP[1:]), "each character at its own ink")
    for a, b in zip(GRID_RAMP[1:], GRID_RAMP[2:]):
        low, high = GRID_INK[a], GRID_INK[b]
        got = brightness_to_grid([[low + (high - low) * 0.4, low + (high - low) * 0.6]])
        check(got == a + b, f"between {a} and {b}: {got!r}")
    check(brightness_to_grid([[0.0, 0.11, 0.12, 1.0]]) == FIGURE_SPACE * 2 + "~8", "blank up to halfway to ~")
    check(len(GRID_RAMP) == 13 and GRID_RAMP[0] == FIGURE_SPACE and is_grid_text(GRID_RAMP), "13 grid levels")
    inks = [GRID_INK[c] for c in GRID_RAMP[1:]]
    check(inks == sorted(inks) and len(set(inks)) == len(inks), "the ramp goes from least to most ink")
    # The order of grid characters doesn't matter; it's relative to the densest one
    check(brightness_to_grid([[0.5, 1.0]], "8~" + FIGURE_SPACE) == "~8", "ramp order")
    check(brightness_to_grid([[1.0, 0.58]], FIGURE_SPACE + "~÷") == "÷~", "relative to the densest character")
    # Characters of unknown ink: spread evenly, in the order given
    check(brightness_to_grid([[0, 0.3, 0.5, 0.75, 1]], " .:#@") == " .:#@", "unknown ink: even spacing")


def test_black():
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        print("  (Pillow not installed: black not checked)")
        return
    # Gray: very dim (0.08) is blank, closer to nothing than to "~"; dim (0.15) is "~" unless
    # black is above it
    img = Image.new("L", (60, 10), 20)
    ImageDraw.Draw(img).rectangle((20, 0, 39, 9), fill=38)
    ImageDraw.Draw(img).rectangle((40, 0, 59, 9), fill=200)
    grid = image_to_grid(img, 6, 1)
    check(grid[:4] == FIGURE_SPACE * 2 + "~~" and not grid[4].isspace(), f"dim grays: {grid!r}")
    check(image_to_grid(img, 6, 1, black=0.2)[:4] == FIGURE_SPACE * 4, "black=0.2 leaves 0.15 blank")

    # Color: red | dim tinted area | white, on black. 20 cells: red 0-4, dim 5-14, white 15-19
    img = Image.new("RGB", (120, 60))
    draw = ImageDraw.Draw(img)
    draw.rectangle((0, 0, 29, 59), fill=(230, 40, 30))
    draw.rectangle((30, 0, 89, 59), fill=(24, 14, 18))
    draw.rectangle((90, 0, 119, 59), fill=(240, 240, 240))

    def owners(layers):
        """For each cell of the first row, the color of the layer that draws it (or None)."""
        return [next((color for text, color in layers if not text.split("\n")[0][c].isspace()), None)
                for c in range(20)]

    for colors in (6, 2):
        layers = image_to_color_layers(img, 20, colors=colors)
        names = [color for _, color in layers]
        red = next((c for c in names if c != "FFFFFF"), "")
        check(len(names) == 2 and "FFFFFF" in names and red[:2] == "FF" and max(int(red[2:4], 16), int(red[4:], 16)) < 80,
              f"colors={colors}: black takes no color, got {names}")
        check(owners(layers) == [red] * 5 + [None] * 10 + ["FFFFFF"] * 5, f"colors={colors}: cells {owners(layers)}")
    # A dim area (0.18) is drawn, in its own color, unless black is above it
    draw.rectangle((30, 0, 89, 59), fill=(45, 26, 34))
    names = [color for _, color in image_to_color_layers(img, 20, colors=6)]
    check(len(names) == 3, f"the dim area is drawn in its own color: {names}")
    names = [color for _, color in image_to_color_layers(img, 20, colors=6, black=0.2)]
    check(len(names) == 2, f"black=0.2 leaves the dim area blank: {names}")
    # Black in a given list is dropped: red then goes to white, not to a black layer
    layers = image_to_color_layers(img, 20, colors=["000000", "FFFFFF"])
    check([c for _, c in layers] == ["FFFFFF"] and owners(layers)[:5] == ["FFFFFF"] * 5, "black dropped from a list")
    # Two reds that look the same make one color
    draw.rectangle((30, 0, 89, 59), fill=(230, 60, 50))
    check(len(image_to_color_layers(img, 20, colors=6)) == 2, "look-alike reds merged")
    # An all-black picture has no layers, and a frame without layers still plays (as nothing)
    check(image_to_color_layers(Image.new("RGB", (120, 60)), 20) == [], "an all-black picture has no layers")
    bp = Blueprint()
    layers = image_to_color_layers(img, 20)
    anim = sign_animation(bp, [layers, [], layers], frame_ticks=2)
    check(anim.frames[1] == [] and anim.frames[0] is anim.frames[2], "frame without layers")
    LogicSimulator(bp)


def test_video():
    try:
        import av
        from PIL import Image, ImageDraw
    except ImportError:
        print("  (PyAV or Pillow not installed: videos not checked)")
        return
    import os, tempfile
    path = os.path.join(tempfile.mkdtemp(), "clip.mp4")
    # 1 s at 30 fps: a white square moving right, 2 px per frame
    with av.open(path, "w") as out:
        stream = out.add_stream("mpeg4", rate=30)
        ctx = stream.codec_context
        ctx.width, ctx.height, ctx.pix_fmt = 64, 32, "yuv420p"
        for k in range(30):
            img = Image.new("RGB", (64, 32), "black")
            ImageDraw.Draw(img).rectangle((k * 2, 8, k * 2 + 11, 23), fill="white")
            for packet in stream.encode(av.VideoFrame.from_image(img)):
                out.mux(packet)
        for packet in stream.encode():
            out.mux(packet)
    texts, ticks = animation_to_grid(path, 32)
    check(ticks == 2 and len(texts) == 20, f"30 fps video: {ticks} ticks, {len(texts)} frames (expected 2 and 20)")
    # Frame k is the video at k * 2 ticks = k / 20 s, i.e. video frame 1.5 * k: the square moves 3 px
    middle = len(texts[0].split("\n")) // 2
    starts = [next(i for i, c in enumerate(t.split("\n")[middle]) if not c.isspace()) for t in texts]
    check(starts[0] <= 1 and starts == sorted(starts) and starts[-1] >= 13, f"square position per frame {starts}")
    texts, ticks = animation_to_grid(path, 32, frame_ticks=1, start=0.5, duration=0.25)
    check(ticks == 1 and len(texts) == 10, f"part of a video at 1 tick: {ticks} ticks, {len(texts)} frames")


def test_dedupe():
    bp = Blueprint()
    anim = sign_animation(bp, ["a", "b", "a", "a", "c"], frame_ticks=2)
    signs = {builtins.id(s) for frame in anim.frames for s in frame}
    check(len(signs) == 3, f"repeated frames share signs: {len(signs)} signs for 3 distinct frames")
    check(anim.frames[0] is anim.frames[2] is anim.frames[3], "frames 0, 2 and 3 show the same signs")
    unique = list({builtins.id(p): p for p in anim.drivers}.values())
    on = timelines(bp, anim.switch, unique, 10, 200, 260)
    first = next(t for t in range(len(on[0])) if any(s[t] for s in on))
    bad = []
    for t in range(first, 200):
        shown = [p for p, s in zip(unique, on) if s[t]]
        if shown != [anim.drivers[(t - first) // 2 % 5]]:
            bad.append(t)
    check(not bad, f"deduped frames: wrong frame shown at ticks {bad[:5]}")
    inputs = Counter()
    for part in bp.bodies[0].childs:
        for target in getattr(getattr(part, "controller", None), "controllers", None) or []:
            inputs[target.id] += 1
    check(all(inputs[s.controller.id] == 1 for frame in anim.frames for s in frame), "one input per sign")
    # More than 250 repeats: a second copy of the signs, so no gate gets too many inputs
    bp = Blueprint()
    anim = sign_animation(bp, ["x"] * 300 + ["y"], frame_ticks=1)
    copies = {builtins.id(anim.frames[k][0]) for k in range(300)}
    check(len(copies) == 2, f"300 repeats use {len(copies)} copies of the sign")
    LogicSimulator(bp)

if __name__ == "__main__":
    for test in (test_loops, test_both_ways, test_long_frames, test_play_once, test_single_frame, test_parts, test_layout, test_align,
                 test_center, test_full_line, test_ramp, test_pictures, test_black, test_video, test_dedupe):
        before = len(failures)
        test()
        print(f"{test.__name__}: {'OK' if len(failures) == before else 'FAILED'}")
    print("ALL OK" if not failures else "\n".join(["FAILURES:"] + failures))
