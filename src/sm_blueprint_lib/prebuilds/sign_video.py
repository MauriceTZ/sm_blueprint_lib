"""A TV made of Digital Signs that plays a GIF or a video in small pixels with different fills (see
sign_pixels.py): a frame takes up to 6 signs for each color of its text, and a Timer. What stays the
same for a while is in signs that several frames share.

The text shows right on the surface of a black block, the screen. The bodies of the signs, glitch-welded in 3 spots
one over another, are inside the left side of the bezel, and blanks at the start of each line push the text over the
screen. That side is 3 blocks wide to fit them, and the bezel sticks out a block from the screen because the bodies
would show through a block that isn't deeper than they are. The logic is glitch-welded in there too (doglitchweld), all
but `enable`, the gate that makes it play: it hangs under that side, with its Switch on the front.
"""
import math

from ..blocks import PlasticBlock
from ..blueprint import Blueprint
from ..parts import Switch
from ..pos import *
from ..sign_grid import _BLACK
from ..sign_pixels import _EYE, _STEADY, PixelPicture, animation_to_pixels, shared_layers
from ..utils import _mounted, _old_connect
from .sign_animation import SignAnimation, sign_animation

__all__ = ["sign_video"]

_MARGIN = 0.15  # blocks of black around the picture, at least


def sign_video(bp: Blueprint, source, cols: int = 64, rows: int | None = None, pos: Pos | Sequence = (0, 0, 0), *,
               frame_ticks: int | None = None, start: float = 0.0, duration: float | None = None,
               max_frames: int | None = None, colors=None, gamma: float = _EYE, black: float = _BLACK,
               dither: bool = True, invert: bool = False, steady: float = _STEADY, backdrop: str = "000000",
               bezel: str = "1B262D", loop: bool = True, switch: bool = True,
               doglitchweld: bool = True) -> SignAnimation:
    """A TV that plays a GIF or a video. With 64 cols it is 12 blocks wide.

    source: a GIF, WebP or APNG (a path or a PIL image, needs Pillow), a video (a path, needs PyAV: pip install av), a
        list of pictures, one per frame, or frames already made with animation_to_pixels.
    cols, rows: size of the picture in pixels of 0.108 x 0.100 blocks. rows keeps its proportions when left out.
    pos: the picture is centered on the center of a Small sign at pos, or half a block to the right or up.
    frame_ticks, start, duration, max_frames: as in animation_to_grid: ticks per frame (40 per second; None: at its own
        speed) and the part to use.
    colors, gamma, black, dither, invert: as in image_to_pixels. By default, white and dark gray; with
        colors=["FFFFFF"], only white, shadows are worse, but it takes 60% of the text.
    steady: how much error is worth not drawing a part of the picture again, 0-1 (see animation_to_pixels). More makes a
        smaller blueprint: check with packet_size(bp) that the game can place it.
    backdrop, bezel: the colors of the screen and of what goes around it.
    loop: start over after the last frame; else play once each time `enable` turns on.
    switch: also make a Switch on the front of `enable`, wired to it. Anything else can drive it too.
    doglitchweld: if not, the logic goes in rows behind the TV.
    Returns the SignAnimation, with the blocks of the TV in `screen`."""
    if isinstance(source, (list, tuple)) and source and all(isinstance(frame, PixelPicture) for frame in source):
        frames, frame_ticks = source, frame_ticks or 4
    else:
        frames, frame_ticks = animation_to_pixels(source, cols, rows, frame_ticks=frame_ticks, start=start,
                                                  duration=duration, max_frames=max_frames, colors=colors, gamma=gamma,
                                                  black=black, dither=dither, invert=invert, steady=steady)
    pos = check_pos(pos)
    width, height = (max(frame.blocks[k] for frame in frames) for k in (0, 1))
    wide, tall = math.ceil(width + 2 * _MARGIN), max(2, math.ceil(height + 2 * _MARGIN))
    x, y, z = pos.x + 1 - (wide - 1) // 2, pos.y, pos.z + 1 - tall // 2  # the lower left corner of the screen
    # From the front: the bezel fills y - 2 and y - 1, and the screen, the signs and the logic, y - 1
    left, bottom = x - 3, z - 1
    screen = [PlasticBlock((x, y - 1, z), backdrop, (wide, 1, tall)),
              PlasticBlock((left, y - 2, bottom), bezel, (3, 2, tall + 2)),
              PlasticBlock((x + wide, y - 2, bottom), bezel, (1, 2, tall + 2)),
              PlasticBlock((x, y - 2, bottom), bezel, (wide, 2, 1)),
              PlasticBlock((x, y - 2, z + tall), bezel, (wide, 2, 1))]
    # The signs take 4 blocks of height between their 3 spots: as much as the smallest bezel
    signs = Pos(left, y, z + tall // 2 - 1)
    offset = wide / 2 + 1.5, z + tall / 2 - (signs.z + 1)
    animation = sign_animation(bp, shared_layers(frames, offset), signs, frame_ticks, loop=loop, switch=False,
                               doglitchweld=doglitchweld, enable_pos=(x - 2, y, bottom - 1),
                               logic_pos=(x - 2, y, signs.z) if doglitchweld else (left, y + 1, bottom),
                               logic_width=wide + 4)
    if switch:
        animation.switch = _mounted(Switch, animation.enable, "222222")
        _old_connect(animation.switch, animation.enable)
        bp.add(animation.switch)
    bp.add(screen)
    animation.screen = screen
    return animation
