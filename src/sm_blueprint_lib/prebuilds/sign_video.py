"""A TV made of Digital Signs that plays a GIF or a video in small pixels (see sign_pixels.py): a frame
takes some signs for each color of its text, and a Timer. What stays the same for a while is in
signs that several frames share.

The text shows right on the surface of a black block, the screen. The bodies of the signs, glitch-welded in 3 spots
one over another, are inside the left side of the bezel, and blanks at the start of each line push the text over the
screen. That side is 3 blocks wide to fit them, and the bezel sticks out a block from the screen because the bodies
would show through a block that isn't deeper than they are. The logic is glitch-welded in there too (doglitchweld), all
but `enable`, the gate that makes it play: it hangs under that side, with its Switch on the front.

A part that is inside of a block doesn't hold to it, only to what touches one of its faces. Seen in game: with nothing
behind, the logic jumps out of the TV when the lift is taken away or takes it again. So the TV has a back, one more
layer of blocks, and all that is inside rests on it. And as `enable` alone wouldn't hold it up, it has two feet.

What a TV costs. Its text has to fit in the packet that places it (MAX_PACKET), and its signs slow the game down, all of
them, as each one runs its script all the time, even while it is off (SMOOTH_SIGNS). More frames, more colors and more
pixels take more of both, and fit_steady finds the sharpest TV that stays under the two limits.
"""
import math

from ..blocks import PlasticBlock
from ..blueprint import Blueprint
from ..constants import SHAPEID
from ..parts import Switch
from ..pos import *
from ..sign_grid import _BLACK
from ..sign_pixels import _EYE, _STEADY, PixelPicture, animation_to_pixels, shared_layers
from ..utils import MAX_PACKET, _mounted, _old_connect, dump_string_from_blueprint, packet_size
from .sign_animation import SignAnimation, sign_animation

__all__ = ["sign_video", "fit_steady", "SMOOTH_SIGNS"]

# The signs that a TV can have for the game to run well. The script of every sign looks at its wire, its color and its
# text in each step of the game's logic, 40 per second, whether it is on or off, seen or not, and nothing in a blueprint
# changes that: only how many there are counts. Measured with TVs 96 pixels wide, on a PC where the game draws 165
# frames per second without them: 1997 signs leave 98, 2462 leave 85, and 4957 leave 28, or 40 while they are all off.
# So each one takes about 3.8 us of a step, and 2000 of them, 8 ms. Steps longer than a frame show as stuttering
SMOOTH_SIGNS = 2000
_DIGITAL_SIGNS = SHAPEID.Small_Digital_Sign, SHAPEID.Medium_Digital_Sign, SHAPEID.Large_Digital_Sign
_MARGIN = 0.15  # blocks of black around the picture, at least
_MOST_STEADY = 0.25  # where fit_steady() gives up: too little of the picture is left


def sign_video(bp: Blueprint, source, cols: int = 64, rows: int | None = None,
               pos: Pos | Sequence | None = (0, 0, 0), *, frame_ticks: int | None = None, start: float = 0.0,
               duration: float | None = None, max_frames: int | None = None, colors=None, gamma: float = _EYE,
               black: float = _BLACK, dither: bool = True, invert: bool = False, solid: bool | None = None,
               steady: float = _STEADY, backdrop: str = "000000", bezel: str = "1B262D", loop: bool = True,
               switch: bool = True, feet: bool = True, doglitchweld: bool = True) -> SignAnimation:
    """A TV that plays a GIF or a video. With 64 cols it is 12 blocks wide, or 11 if its pixels are solid.

    source: a GIF, WebP or APNG (a path or a PIL image, needs Pillow), a video (a path, needs PyAV: pip install av), a
        list of pictures, one per frame, or frames already made with animation_to_pixels.
    cols, rows: size of the picture in pixels of 0.108 x 0.100 blocks, or 0.090 x 0.100 if they are solid. rows keeps
        its proportions when left out.
    pos: the picture is centered on the center of a Small sign at pos, or half a block to the right or up. None: the TV
        stands on the ground, z = 0, from x = 0 on.
    frame_ticks, start, duration, max_frames: as in animation_to_grid: ticks per frame (40 per second; None: at its own
        speed) and the part to use.
    colors, gamma, black, dither, invert, solid: as in image_to_pixels. By default, white and dark gray; with
        colors=["FFFFFF"], only white, it has fewer signs, but the shadows are worse. colors=32 is in color.
    steady: how much better a sign has to make the picture to be there, 0-1 (see animation_to_pixels). More makes a
        smaller blueprint with fewer signs: the game doesn't place it if packet_size(bp) is over MAX_PACKET, and it
        slows down with more signs than SMOOTH_SIGNS. fit_steady finds the least one for both.
    backdrop, bezel: the colors of the screen and of what goes around it.
    loop: start over after the last frame; else play once each time `enable` turns on.
    switch: also make a Switch on the front of `enable`, wired to it. Anything else can drive it too.
    feet: also make two feet under it, so that it stands on its own without the lift.
    doglitchweld: if not, the logic goes in rows behind the TV.
    Returns the SignAnimation, with the blocks of the TV in `screen`."""
    if isinstance(source, (list, tuple)) and source and all(isinstance(frame, PixelPicture) for frame in source):
        frames, frame_ticks = source, frame_ticks or 4
    else:
        frames, frame_ticks = animation_to_pixels(source, cols, rows, frame_ticks=frame_ticks, start=start,
                                                  duration=duration, max_frames=max_frames, colors=colors, gamma=gamma,
                                                  black=black, dither=dither, invert=invert, solid=solid,
                                                  steady=steady)
    width, height = (max(frame.blocks[k] for frame in frames) for k in (0, 1))
    wide, tall = math.ceil(width + 2 * _MARGIN), max(2, math.ceil(height + 2 * _MARGIN))
    # On the ground is `enable`, which hangs under the bezel
    pos = check_pos((2 + (wide - 1) // 2, 0, 1 + tall // 2) if pos is None else pos)
    x, y, z = pos.x + 1 - (wide - 1) // 2, pos.y, pos.z + 1 - tall // 2  # the lower left corner of the screen
    # From the front: the bezel fills y - 2 and y - 1; the screen, the signs and the logic, y - 1; and the back, y
    left, bottom = x - 3, z - 1
    screen = [PlasticBlock((x, y - 1, z), backdrop, (wide, 1, tall)),
              PlasticBlock((left, y - 2, bottom), bezel, (3, 2, tall + 2)),
              PlasticBlock((x + wide, y - 2, bottom), bezel, (1, 2, tall + 2)),
              PlasticBlock((x, y - 2, bottom), bezel, (wide, 2, 1)),
              PlasticBlock((x, y - 2, z + tall), bezel, (wide, 2, 1)),
              PlasticBlock((left, y, bottom), bezel, (wide + 4, 1, tall + 2))]
    if feet:
        # At both ends, as high as `enable`. They stick out more the taller it is
        out = tall // 10
        screen += [PlasticBlock((end, y - 2 - out, bottom - 1), bezel, (1, 3 + 2 * out, 1)) for end in (left, x + wide)]
    # The signs take 4 blocks of height between their 3 spots: as much as the smallest bezel
    signs = Pos(left, y, z + tall // 2 - 1)
    offset = wide / 2 + 1.5, z + tall / 2 - (signs.z + 1)
    animation = sign_animation(bp, shared_layers(frames, offset), signs, frame_ticks, loop=loop, switch=False,
                               doglitchweld=doglitchweld, enable_pos=(x - 2, y, bottom - 1),
                               logic_pos=(x - 2, y, signs.z) if doglitchweld else (left, y + 2, bottom),
                               logic_width=wide + 4)
    if switch:
        animation.switch = _mounted(Switch, animation.enable, "222222")
        _old_connect(animation.switch, animation.enable)
        bp.add(animation.switch)
    bp.add(screen)
    animation.screen = screen
    return animation


def fit_steady(build, steady: float | None = None, limit: int = MAX_PACKET, signs: int | None = None,
               report=None) -> tuple:
    """The sharpest TV that the game can place: the one with the least `steady` that takes up to `limit` bytes of its
    packet (see packet_size) and has up to `signs` signs, or close to it.

    build: makes the TV with a `steady`: build(steady) returns (its Blueprint or its JSON, whatever else is needed).
    steady: use just this one, whatever it takes.
    signs: the most signs that the blueprint can have, as all of them slow the game down: SMOOTH_SIGNS is a good number.
        None: as many as it takes.
    report: report(steady, size, signs) is called after each try that isn't the last one.
    Returns (the two things that build returned, the size of the packet, its number of signs, steady). One of the two
    numbers is over its limit if not even the most that it tries, 0.25, makes it fit."""
    tried, last = {}, steady is not None
    steady = _STEADY if steady is None else steady
    while True:
        blueprint, rest = build(steady)
        text = blueprint if isinstance(blueprint, str) else dump_string_from_blueprint(blueprint)
        size, count = packet_size(text), sum(map(text.count, _DIGITAL_SIGNS))
        # How much it takes of the limit that it is closest to, or that it goes over the most
        tried[steady] = taken = max(size / limit, count / signs if signs else 0)
        fits = min((value for value in tried if tried[value] <= 1), default=1)
        if last or taken > 1 and steady >= _MOST_STEADY or taken <= 1 and (len(tried) == 1 or taken > 0.93):
            return blueprint, rest, size, count, steady
        # On logarithms it falls in a line, more or less: past the last two if none fits yet, or a usual one after the
        # first try
        a, b = (sorted(value for value in tried if value <= fits) * 2)[-2:]
        slope = min(math.log(tried[b] / tried[a]) / math.log(b / a), -0.2) if a < b else -0.8
        wanted = b * (0.97 / tried[b]) ** (1 / slope)
        if fits < 1:
            # Between the last one that takes too much and the first one that fits. It falls faster and faster, so a bit
            # from that line to a straight one
            wanted = (2 * wanted + a + (b - a) * (tried[a] - 0.97) / (tried[a] - tried[b])) / 3
        else:
            wanted = max(wanted, b * 1.1 ** len(tried))  # if it hardly falls, in longer and longer steps
        wanted = min(math.ceil(1000 * wanted) / 1000, _MOST_STEADY)
        if fits < 1 and (len(tried) >= 7 or wanted in tried):  # enough: the best one so far
            if fits == steady:
                return blueprint, rest, size, count, steady
            wanted, last = fits, True
        if report:
            report(steady, size, count)
        steady = wanted
