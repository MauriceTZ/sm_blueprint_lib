"""Animations with Digital Signs: one sign per frame, all in one spot, turned on one after
another by a loop of delays.

Seen in game: signs in the same spot draw all their texts, and a sign with a logic input shows
its text only while the input is on, following it every tick (up to 40 frames per second, with
nothing blank or doubled between frames). Each sign here gets exactly one input, like a Timer.

The loop: an OR gate (frame 0) takes the start pulse and the end of the loop, an AND gate with
`enable` lets the pulse go on to frame 1, and a Timer per frame passes it along. When `enable`
turns on, a pulse `frame_ticks` long starts; when it turns off, the animation stops at the end
of the loop (wait for that before turning it on again, or two frames will show at once).
Layers that repeat share their sign: an OR gate for the ones that are in the same frames takes
the Timers of all of them, so a held frame, a frame that comes back or a background that stays
costs no extra signs.
The logic is glitch-welded by default (doglitchweld): all of it in one block behind the signs,
except `enable` and its Switch, which stay within reach next to it. What touches nothing else
falls off, or jumps out of where it is, as soon as the lift is taken away, so all of it touches.
"""
import math
from dataclasses import dataclass, field
from typing import Sequence

from ..blueprint import Blueprint
from ..parts import LogicGate, Timer, Switch, SmallDigitalSign
from ..pos import *
from ..sign_grid import (FIGURE_SPACE, CELL_BLOCKS, is_grid_text, align_grid, grid_font)
from ..sign_pixels import PixelPicture, shared_layers
from ..utils import _old_connect

__all__ = ["SignAnimation", "sign_animation", "delay_timers"]

MAX_TIMER_TICKS = 60 * 40  # a Timer delays at most 59 s 39 ticks + 1 tick
MAX_CONNECTIONS = 250     # a logic gate takes up to 255 inputs, and any part up to 255 outputs


@dataclass
class SignAnimation:
    """What sign_animation() built."""
    frames: list                 # for each frame, its signs (one per layer, some also in other frames)
    stages: list                 # the part that turns each frame on, in order (2 frames of 1
                                 # tick in a loop take 4: both frames, twice)
    enable: LogicGate            # on: plays; off: stops at the end of the loop
    switch: Switch | None        # wired to `enable`, if one was made
    logic: list = field(default_factory=list)  # every logic part
    frame_ticks: int = 1
    loop_ticks: int = 0          # ticks per loop (0 if it doesn't loop)
    offset_blocks: float = 0.0   # where the pictures' center lands, right of the center of a sign at pos
    drivers: list = field(default_factory=list)  # for each frame, the parts that turn its signs on
    screen: list = field(default_factory=list)   # the blocks around the picture (sign_video)


def delay_timers(src, ticks: int, place) -> list:
    """Timers in a row that delay `src` by `ticks` ticks in total; `place()` gives each one's
    position. Returns the Timers (the last one is the delayed output); none for 0 ticks."""
    timers = []
    while ticks > 0:
        step = min(ticks, MAX_TIMER_TICKS)
        seconds, rest = divmod(step - 1, 40)
        timer = Timer(place(), "0000FF", (seconds, rest))
        _old_connect(timers[-1] if timers else src, timer)
        timers.append(timer)
        ticks -= step
    return timers


def _in_rows(parts, pos, width):
    """Puts logic in rows of `width` places, one over another. A place is 2 blocks tall: for a Timer, or for two gates.
    Each row rests on the one under it as long as no place in it has just one gate, but for the last one of all."""
    half = 0
    for part in parts:
        place = half // 2
        part.pos = pos + (place % width, 0, place // width * 2 + half % 2)
        half += 2 if isinstance(part, Timer) else 1


def _layers(frame, color):
    """A frame as [(text, color, (blocks right, blocks up) to move its sign)]: a text alone uses the default color."""
    if isinstance(frame, str):
        frame = [(frame, color)]
    return [(*layer, (0, 0))[:3] for layer in frame]


def sign_animation(bp: Blueprint, frames: Sequence, pos: Pos | Sequence = (0, 0, 0), frame_ticks: int = 4, *,
                   sign=SmallDigitalSign, color: str = "DF7F01", loop: bool = True, switch: bool = True,
                   doglitchweld: bool = True, align: bool = True, center: bool = True, dedupe: bool = True,
                   logic_pos: Pos | Sequence | None = None, logic_width: int = 8,
                   enable_pos: Pos | Sequence | None = None) -> SignAnimation:
    """Plays `frames` on Digital Signs, `frame_ticks` ticks each (40 ticks per second).

    frames: a text per frame, or for each frame a list of layers, one sign each: (text, color), or
        (text, color, (blocks right, blocks up)) to move its sign from pos. Also a PixelPicture per
        frame (sign_pixels.animation_to_pixels), which is centered on the center of a sign at pos;
        if all of them are, they share what they have in common (sign_pixels.shared_layers).
    color: the color of the texts given without one ("DF7F01", the signs' default, shows cyan).
    pos: position of the signs (all frames and layers in this one spot, default rotation).
    loop: start over after the last frame; else play once each time `enable` turns on.
    switch: also make a Switch wired to `enable`, on its left. Anything else can be wired to it
        too (connect(part, animation.enable)).
    doglitchweld: put the logic in one spot, as in midi_converter, with `enable` and the Switch
        apart on its left. If not, it goes in rows of `logic_width` Timers, and then of gates.
    align: if every text is grid text (sign_grid.GRID_CHARS and blanks), make all of them line
        up cell by cell (sign_grid.align_grid).
    center: then also move the signs (whole blocks, along x) and add leading blanks so that the
        pictures' center lands on the center of a sign at `pos` (within half a cell).
    dedupe: layers that repeat (same text, color and place) share their sign, through an OR gate
        for the ones that are in the same frames (this adds 1 tick before every frame shows, the
        same for all).
    logic_pos: where the logic goes, or its lowest left part if it is in rows (default: right
        behind the signs).
    enable_pos: where `enable` goes (default: on the left of the logic, or first in its rows).
    """
    pos = check_pos(pos)
    if not frames:
        raise ValueError("no frames")
    if frame_ticks < 1:
        raise ValueError(f"frame_ticks must be at least 1, got {frame_ticks}")
    if dedupe and all(isinstance(frame, PixelPicture) for frame in frames):
        frames = shared_layers(frames)
    layered = [_layers(frame.layers() if isinstance(frame, PixelPicture) else frame, color) for frame in frames]
    texts = [text for layers in layered for text, *_ in layers]

    offset_blocks = 0.0
    sign_pos = pos
    if align and texts and all(is_grid_text(t) for t in texts):
        texts, offset_cells = align_grid(texts)
        font = grid_font(texts[0], sign)
        offset_blocks = offset_cells * CELL_BLOCKS[font]
        if center and offset_blocks > 0:
            # Move the signs left by whole blocks, then push the pictures right by whole cells
            blocks = math.ceil(offset_blocks - 1e-9)
            cells = round((blocks - offset_blocks) / CELL_BLOCKS[font])
            texts = ["\n".join(FIGURE_SPACE * cells + line for line in t.split("\n")) for t in texts]
            if grid_font(texts[0], sign) != font:
                raise ValueError("centering changed the font size; make the pictures a bit wider or use center=False")
            offset_blocks += cells * CELL_BLOCKS[font] - blocks
            sign_pos = pos + (-blocks, 0, 0)
        it = iter(texts)
        layered = [[(next(it), *rest) for _, *rest in layers] for layers in layered]

    # Logic: behind the signs, in one spot, or in rows once it is made. A single frame only takes
    # enable, so there is nothing to weld
    if logic_pos is None:
        right = next((move[0] for layers in layered for *_, move in layers), 0)
        logic_pos = sign_pos + (right, 1, 0)
    logic_pos = check_pos(logic_pos)
    n, d = len(layered), frame_ticks
    weld = doglitchweld and (n > 1 or len(layered[0]) > MAX_CONNECTIONS)

    def place():
        return logic_pos

    logic = []

    def new(part):
        logic.append(part)
        return part

    apart = weld or enable_pos is not None  # or `enable` is the first one in the rows
    if enable_pos is None:
        enable_pos = logic_pos + (-1, 0, 0) if weld else logic_pos
    enable = new(LogicGate(check_pos(enable_pos), "FFFFFF", "or"))
    made_switch = Switch(enable.pos + (-1, 0, 0), "222222") if switch else None
    if made_switch:
        _old_connect(made_switch, enable)

    all_signs = []

    def make_signs(layers):
        made = [sign(sign_pos + (right, 0, up), layer_color, text) for text, layer_color, (right, up) in layers]
        all_signs.extend(made)
        return made

    def add_all():
        if not weld:
            # `enable` has a gate over it, the first one that is made after it
            first, rest = ([], logic[1:]) if apart else (logic[:2], logic[2:])
            _in_rows(first + sorted(rest, key=lambda part: isinstance(part, LogicGate)), logic_pos, logic_width)
        # Signs that look alike together: the game compresses a blueprint to place it, and finds more in common
        bp.add(sorted(all_signs, key=lambda sign: (sign.color, sign.text)))
        bp.add(logic + ([made_switch] if made_switch else []))

    if n == 1:
        # A single frame: on while enabled
        signs, drivers = make_signs(layered[0]), [enable]
        if len(signs) > MAX_CONNECTIONS:
            drivers = [new(LogicGate(place(), "FFFFFF", "or")) for _ in range(0, len(signs), MAX_CONNECTIONS)]
            _old_connect(enable, drivers)
        for i, driver in enumerate(drivers):
            _old_connect(driver, signs[i * MAX_CONNECTIONS:(i + 1) * MAX_CONNECTIONS])
        add_all()
        return SignAnimation([signs], [enable], enable, made_switch, logic, d, 0, offset_blocks, [drivers])

    twice = loop and n * d == 2
    if twice:
        # The loop would be the OR gate and the AND gate wired to each other, and the game removes
        # connections that go both ways: go through both frames twice, with the same signs
        layered = layered * 2
        n = 4

    # Start pulse, d ticks long, when enable turns on: enable AND NOT (enable d-1 ticks ago)
    nor = new(LogicGate(place(), "00FF00", "nor"))
    start = new(LogicGate(place(), "00FF00", "and"))
    late = [new(t) for t in delay_timers(enable, d - 1, place)]
    _old_connect(late[-1] if late else enable, nor)
    _old_connect(enable, start)
    _old_connect(nor, start)

    # Frame 0: an OR gate that takes the start pulse and the end of the loop
    head = new(LogicGate(place(), "FFFF00", "or"))
    _old_connect(start, head)
    stages = [head]
    # Frame 1: through an AND gate with enable, so the loop stops once it is off
    gate = new(LogicGate(place(), "FF0000", "and"))
    _old_connect(head, gate)
    _old_connect(enable, gate)
    timers = [new(t) for t in delay_timers(gate, d - 1, place)]
    stages.append(timers[-1] if timers else gate)
    # Frames 2..n-1: Timers
    for _ in range(2, n):
        stages.append([new(t) for t in delay_timers(stages[-1], d, place)][-1])
    # Back to frame 0: d ticks counting the OR gate's own tick
    if loop:
        back = [new(t) for t in delay_timers(stages[-1], d - 1, place)]
        _old_connect(back[-1] if back else stages[-1], head)

    where = {}  # for each distinct layer, the frames that have it
    for k, layers in enumerate(layered):
        for layer in dict.fromkeys(layers):
            where.setdefault(layer, []).append(k)
    repeat = (dedupe or twice) and any(len(ks) > 1 for ks in where.values())
    if repeat or max(map(len, layered)) > MAX_CONNECTIONS:
        # One sign per distinct layer. The ones that are in the same frames go together: an OR gate
        # of the stages of those frames shows them (or more gates, if they are too many for one)
        groups = {}
        for layer, ks in where.items():
            groups.setdefault(tuple(ks), []).append(layer)
        gates = [(ks[i:i + MAX_CONNECTIONS], layers[j:j + MAX_CONNECTIONS]) for ks, layers in groups.items()
                 for i in range(0, len(ks), MAX_CONNECTIONS) for j in range(0, len(layers), MAX_CONNECTIONS)]
        made, drivers = [{} for _ in range(n)], [[] for _ in range(n)]
        for ks, layers in gates:
            show = new(LogicGate(place(), "FFFFFF", "or"))
            shown = make_signs(layers)
            _old_connect(show, shown)
            for k in ks:
                _old_connect(stages[k], show)
                drivers[k].append(show)
                made[k].update(zip(layers, shown))
        signs = [[made[k][layer] for layer in layers] for k, layers in enumerate(layered)]
    else:
        signs = [make_signs(layers) for layers in layered]
        drivers = [[stage] for stage in stages]
        for stage, frame_signs in zip(stages, signs):
            _old_connect(stage, frame_signs)
    add_all()
    if twice:
        signs, drivers, n = signs[:2], drivers[:2], 2
    return SignAnimation(signs, stages, enable, made_switch, logic, d, n * d if loop else 0, offset_blocks, drivers)
