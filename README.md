# sm_blueprint_lib

[![PyPI version](https://img.shields.io/pypi/v/sm_blueprint_lib.svg)](https://pypi.org/project/sm_blueprint_lib/)
[![Python versions](https://img.shields.io/pypi/pyversions/sm_blueprint_lib.svg)](https://pypi.org/project/sm_blueprint_lib/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

A powerful Python library for creating and manipulating **Scrap Mechanic** blueprints programmatically. This library provides a comprehensive API for building complex logic circuits, mechanical systems, and interactive creations.

## ✨ Features

- **Complete Part Library**: Access to all Scrap Mechanic parts including logic gates, sensors, controllers, industrial components, and decorative items
- **Intuitive Connections**: Easy-to-use connection system for 1-to-1, 1-to-many, many-to-1, and many-to-many wiring
- **Blueprint Management**: Load, save, and manage blueprint files directly from your Scrap Mechanic installation
- **Pre-built Components**: Ready-to-use circuits like RAM, ROM, counters, adders, and more
- **Type Safety**: Full type hints and dataclass-based architecture for better development experience
- **Flexible Positioning**: Support for absolute positioning, rotation, and grid-based layouts

## 🚀 Quick Start

### Installation

```bash
pip install sm_blueprint_lib
```

It needs Python 3.12 or newer.

### Basic Usage

```python
import sm_blueprint_lib as sm
import numpy as np

# Create a new blueprint
bp = sm.Blueprint()

# Add logic gates with different configurations
and_gate = sm.LogicGate(pos=(0, 0, 0), color="ff0000", controller="and")
or_gate = sm.LogicGate(pos=(2, 0, 0), color=sm.PAINT_COLOR.Blue, controller="or")
timer = sm.Timer(pos=(4, 0, 0), color="00ff00", delay=(1, 0))  # 1 second delay

# Connect components
sm.connect(and_gate, or_gate)
sm.connect(or_gate, timer)

# Add to blueprint
bp.add(and_gate, or_gate, timer)

# Save to file
sm.save_blueprint("my_creation", bp)
```

## 📚 Documentation

### Core Concepts

#### Blueprint
The main container for your creations:

```python
bp = sm.Blueprint()
# Add parts to the blueprint
bp.add(part1, part2, array_of_parts)
```

#### Positioning
Use the `Pos` class for 3D positioning:

```python
# Multiple ways to specify position
pos1 = sm.Pos(0, 1, 2)
pos2 = (0, 1, 2)  # Tuple automatically converts
pos3 = {"x": 0, "y": 1, "z": 2}  # Dict also works
```

#### Colors
Multiple color formats supported:

```python
# Hex string
color1 = "ff0000"

# RGB tuple
color2 = (255, 0, 0)

# Paint gun colors
color3 = sm.PAINT_COLOR.Red
color4 = sm.PAINT_COLOR.Barberry
```

### Available Parts

#### Logic Components
```python
# Logic gates with different modes
and_gate = sm.LogicGate(pos=(0, 0, 0), controller="and")
or_gate = sm.LogicGate(pos=(1, 0, 0), controller=1)  # 0=and, 1=or, 2=xor, 3=nand, 4=nor, 5=xnor
xor_gate = sm.LogicGate(pos=(2, 0, 0), controller=sm.LogicGateController(mode="xor"))

# Timers and sensors
timer = sm.Timer(pos=(0, 1, 0), delay=(2, 5))  # 2 seconds, 5 ticks
sensor = sm.Sensor(pos=(1, 1, 0))
button = sm.Button(pos=(2, 1, 0))
```

#### Digital Signs
```python
# Small, Medium and Large: their menus take 6, 11 and 18 characters
sign = sm.SmallDigitalSign(pos=(0, 2, 0), color="DF7F01", controller="hello")
big = sm.LargeDigitalSign(pos=(0, 3, 0), color="DF7F01", controller=("Hola mundo", 3))  # (text, style 1-8)
sign.text = "bye"  # read or change the text and the style at any time
sign.selected = 2

# Text is stored exactly as given. Longer text is allowed: the game shows it with a smaller font,
# and from about twice the limit it goes past the sign's edges.
# Line breaks: "hola\\nmundo" (backslash + n) is what the game saves when you type \n in the menu;
# a real newline, "hola\nmundo", also works but the menu only shows its first line.
# Characters: ASCII, Latin-1, Latin Extended-A, Greek, Cyrillic, punctuation such as – “ ” … and
# symbols such as € ™ ½ show; arrows, math operators, box drawing, blocks, shapes, CJK and emoji
# show as a box (details in the docstring of the text property).
two_lines = sm.MediumDigitalSign(pos=(0, 5, 0), color="DF7F01", controller="hola\\nmundo")

# With no logic input a sign always shows its text; with one, only while the input is on
switch = sm.Switch(pos=(0, 7, 0), color="222222")
sm.connect(switch, two_lines)

# The state lives in controller.data as a serialized Lua value; these two read and write any such "data"
sm.decode_lua_data(sign.controller.data)  # {'text': 'bye', 'selected': 2}
sm.encode_lua_data({"text": "bye", "selected": 2})
```
`python test_digital_signs.py` checks them against data saved by the game. `python demo_digital_signs.py` builds test blueprints to check them in game, and with `--inspect "name"` it prints what the game saved in the signs of a blueprint.

#### Animated Digital Signs
Signs in the same spot draw all their texts, a text with line breaks reaches far outside its sign, and a sign with a logic input follows it every tick. `sign_animation` uses that to play frames: one sign per frame, all in one spot, turned on one after another by a loop of Timers (up to 40 frames per second). Each frame can also be several signs of different colors.
```python
bp = sm.Blueprint()
frames = ["0", "1", "2", "3"]
anim = sm.sign_animation(bp, frames, pos=(0, 0, 0), frame_ticks=4)  # 4 ticks = 10 frames per second
# anim.switch turns it on and off; anything else can drive it too: sm.connect(button, anim.enable)

# Frames with layers: one sign per (text, color); layers shouldn't draw on the same cells
F = sm.FIGURE_SPACE
sm.sign_animation(bp, [[("88" + F * 2, "D02525"), (F * 2 + "88", "0A3EE2")],
                       [(F * 2 + "88", "D02525"), ("88" + F * 2, "0A3EE2")]], pos=(0, 0, 6))
```
The logic is glitch-welded in one spot behind the signs, with `enable` and its switch within reach on the left; pass `doglitchweld=False` to put it in rows, one part per place.

For pictures, `sign_grid` has a character grid: the digits, `+ = ~ ^ < > ¬ ± × ÷ $ ¢ £ ¤ ¥` and the figure space `sm.FIGURE_SPACE` (U+2007) all have the same width in game, so text made only of them lines up exactly (`sm.GRID_RAMP` has 13 levels, from blank to the densest of them; a brightness gets the character whose ink is nearest, measured from the font in `sm.GRID_INK`, so pictures keep their brightness). A cell is 2.48 times as tall as it is wide: 0.242 x 0.600 blocks in the small font and 0.388 x 0.963 in the normal one. `sm.GRID_DOT`, a solid rectangle exactly as wide as two cells, can be mixed with them.
```python
text = sm.image_to_grid("picture.png", cols=40)               # needs Pillow
layers = sm.image_to_color_layers("picture.png", cols=40, colors=6)
frames, ticks = sm.animation_to_grid("clip.gif", cols=40)     # frames and their speed
sm.sign_animation(bp, frames, pos=(0, 0, 12), frame_ticks=ticks)
```
`animation_to_grid` also reads videos (MP4, WebM, MOV...; needs PyAV: `pip install av`), since many "GIFs" online are really short videos in a loop. It samples the animation every `frame_ticks` ticks, so it plays at its real speed whatever its frame rate (a 30 fps video gives 2 ticks per frame, 20 per second; pass `frame_ticks=1` for 40); `start`, `duration` and `max_frames` take part of it. What repeats shares its signs: a held frame, one that comes back, or just a layer of color that several frames have in common.
Black is left blank, since the text is bright on the sign's dark screen: cells darker than `black` (0-1, 0.1 by default) get a blank. Under 0.113 a cell is blank anyway, as that is closer to nothing than to `~`, the lightest character; raise `black` to blank more. In color pictures, the colors are picked by hue from the cells that get drawn (brightness picks the character), so a black background takes none of them, and colors that look the same are merged; black in a given list of colors is dropped.
The game centers a text on its widest line but measures it *without its blanks*, so a picture with blanks lands right of its sign's center. With grid text, `sign_animation` lines all frames and layers up cell by cell (`sm.align_grid`) and moves the signs so the picture is centered on `pos` (`center=False` to keep them in place); `sm.with_full_line` centers a picture on its own sign with one fully drawn line instead. `python test_sign_animation.py` simulates the loops and checks the grid; `python demo_sign_animation.py` builds the in-game tests these rules came from.

#### Videos in small pixels
**[Convert a video or a GIF in your browser](https://mauricetz.github.io/sm_blueprint_lib/video)**, without installing anything: the page runs this same code, shows how it will look and gives you the blueprint's folder.

`sign_video` builds a TV that plays a GIF or a video in small pixels: up to 16 of them in the place of a cell of the character grid. Each one is made of blanks with a few combining marks over them, which take no width and cover the pixel between them.
```python
tv = sm.sign_video(bp, "clip.mp4", cols=64, colors=32, pos=None)  # a GIF, a video (needs PyAV) or a list of pictures
# tv.switch turns it on and off; anything else can drive it too: sm.connect(button, tv.enable)
```
With `pos=None` the TV stands on the ground, on two feet (`feet=False` leaves them out). The text shows right on the surface of a black screen, with the signs and the logic, glitch-welded, inside its bezel. They hold to the back of the TV, a layer of blocks behind everything: a part doesn't hold to the block that it is inside of, only to what touches one of its faces, and the ones that hold to nothing jump out as soon as the lift is taken away. A line of text is as tall as 6 pixels, and a sign draws two of every 6 rows if they are solid, or one if they have fills. So a frame takes 3 signs for each color of text, or 6, whatever its size, and a Timer:

| `colors` | signs per frame | |
|---|---|---|
| a number | up to 3 each, or 6 with fills | color, picked from the video. Solid pixels have up to that many in each group of frames that share signs, and fills, in the whole video |
| `None` (default) | 12 | grays, with white text and a dark gray for the shadows (`sm.GRAYS`) |
| `["FFFFFF"]` | 6 | grays with white text only: fewer signs, but the shadows are worse |
| a list | up to 3 each, or 6 with fills | the given ones |

What is dark can be drawn in two ways, and `solid` chooses one:
- **Solid pixels** (`solid=True`), of 0.090 x 0.100 blocks, all of them full, and what is dark takes a dark color. They have no gaps, and the picture looks the closest to the video. It's what `colors=32` does. For grays, it picks 8 of them.
- **Fills** (`solid=False`), of 0.108 x 0.100 blocks: what is dark is a thinner pixel of a brighter color. There are 13 of them (`sm.PIXEL_FILLS`), from a thin line to a nearly solid square. Few colors are enough, but from close you can see the gaps. It's what grays do, as they take half of the signs this way. The darkest one looks 17% as bright as white, so darker tones are a pattern of that one and blank pixels, and so are the ones between two grays (`dither=False` takes the nearest one instead, better for flat drawings).

A lower `gamma` than 2.2 makes a dark video lighter.

How large a video can be depends on its text and on its signs. To place a blueprint, the game sends its JSON in one packet, compressed with LZ4, and drops it if that takes more than 512 KB: the lift stays empty, and only the console of the game started with `-dev` says why (`Sending packet is too large: 725637, limit: 524288`). `sm.packet_size(bp)` gives that same number for any blueprint without opening the game, and `sm.MAX_PACKET` is the limit.

The signs slow the game down. Each one runs its script in every step of the game's logic, 40 per second, even while it is off or out of sight, and nothing in a blueprint avoids that, so what counts is how many there are. This is what TVs 96 pixels wide left on a PC where the game draws 165 frames per second without them:

| signs | frames per second |
|---|---|
| 1997 | 98 |
| 2462 | 85 |
| 4957 | 28 (40 while it is off) |

`sm.SMOOTH_SIGNS`, 2000, is a good limit. With many more, the picture also stutters, as each step takes longer than a frame.

So `sign_video` uses as few signs as it can. What barely changes in 2, 4, 8... frames in a row is drawn once, in signs that are on for all of them; each pixel chooses its frames on its own, so what moves doesn't bring along what is around it. And each group of frames only has the signs that make it better by more than a price, `steady` (0-1, 0.03 by default), with its own colors. More of it makes a smaller blueprint with fewer signs, but there are fewer colors and what barely moves stays still. `fit_steady` looks for the least `steady` with which a video stays under both limits:
```python
def build(steady):
    bp = sm.Blueprint()
    return bp, sm.sign_video(bp, "clip.mp4", cols=140, colors=64, pos=None, steady=steady)
bp, tv, size, signs, steady = sm.fit_steady(build, signs=sm.SMOOTH_SIGNS)  # without signs, as many as it takes
# size is over sm.MAX_PACKET, or signs over its limit, if not even the most steady that it tries is enough
```
For a video of 5 s, 70 frames in which nearly everything moves, it was:

| pixels | colors | `steady` | signs | KB |
|---|---|---|---|---|
| 96x87 | 32 | 0.030 | 1881 | 324 |
| 140x126 | 32 | 0.044 | 1789 | 481 |
| 200x180 | 32 | 0.105 | 1111 | 488 |
| 200x216 | 2 grays, with fills | 0.074 | 520 | 508 |
| 300x270 | 32 | 0.206 | 896 | 508 |

From 0.1 on it gets rough, with loose pixels of other colors, and 0.25 is the most that it tries. 64 colors take about the same as 32, as each group of frames only keeps the ones that it needs. If a video still looks too rough, or doesn't fit, use fewer `cols`, more `frame_ticks` or a shorter `duration`, or give it more signs.

`animation_to_pixels` and `image_to_pixels` make the frames only, `sm.PixelPicture`s with the fill of each pixel, that `sign_animation` also takes; `picture.layers()` gives the signs to place by hand, and `sm.shared_layers(pictures)` those of a video. `python test_sign_video.py` checks that every pixel falls in its place and simulates the logic; `python demo_sign_video.py` builds a test card and a test video, or your own one, with `fit_steady`: `python demo_sign_video.py clip.mp4 --cols 96` (`--help` shows its options).

#### Character screen of Timers
`timer_character_screen` draws the 5x8 characters of `lcd_font.ttf` with Timers, since a Timer shows in its window the pulses that are going through it. A timer memory has the code of each character and never stops going round: at each tick the code of one position goes through the character decoder, and the Timers of that position take a pulse in the pixels that are on. They still show it when their next turn comes.
```python
screen = sm.timer_character_screen(bp, ncols=16, nrows=2, monitor_ghosting=3)
char_input, memory = screen[3], screen[5][3][0]
# To write a character: its code (8 bits, bit 0 first) and, 2 ticks later, the rest
sm.connect(code_bits, char_input)
sm.connect(position_bits, memory[8][0][:, 2])  # 0 = top left, row by row
sm.connect(write, [memory[7][1], memory[8][1], memory[9][1], memory[9][0][1, 2]])
sm.connect(memory[11], done)  # it turns on when it's written: wait for it before the next one
```
`monitor_ghosting` is how many pulses a pixel shows at once. The window of a Timer has about 10 bars and each pulse lights one, so more pulses look more solid, but a character that changes takes that many turns to go away. A turn takes as many ticks as positions, up to the next power of 2.

It takes fewer parts than the screen of signs. A pixel is a Timer and the gate before it, and it can't be less: a Timer takes one connection, and two Timers with the same input show the same, so each pixel needs a gate of its own. A sign doesn't show anything once its input is off, so it needs one more gate to remember it. The rest is shared by the whole screen, but for a gate per position, and `charset` leaves out the characters that you don't need and the pixels that no other one uses:

| 16x2 characters | all 189 | ASCII |
|---|---|---|
| `timer_character_screen` | 2970 parts | 2550 parts |
| `sign_character_screen`, without the module, the cursor and the switches | 4169 parts | 3622 parts |

`python test_timer_character_screen.py` simulates writes and checks every pixel; `python demo_timer_screen.py` builds one with a switch that writes all the characters.

#### Character screen of Digital Signs
`sign_character_screen` builds a working screen that looks like an LCD 1602A module out of glitch-welded signs: the 5x8 characters of `lcd_font.ttf` (`sm.LCD_GLYPHS`, the HD44780U A02 set) drawn as a dot matrix with a blank pixel between characters. Each sign draws one pixel (or a few) as solid rectangles placed by blanks and line breaks, so all the texts line up, and an XOR memory cell of 2 gates drives it. Writes go through a shared character decoder, like in `timer_character_screen`.
```python
screen = sm.sign_character_screen(bp, ncols=16, nrows=2, pos=(0, 0, 5), module="blue", pixels="tiny")
# To write from your own circuit: connect each bit to the second gate of its pair (the lower one in game)
sm.connect(code_bit_0, screen.char_input[0, 1])    # the character's code: 8 bits, bit 0 first
sm.connect(index_bit_0, screen.index_input[0, 1])  # its position: 0 = top left, row by row
sm.connect(write_signal, screen.write)             # a rising edge writes it
sm.connect(cursor_signal, screen.cursor)           # shows a cursor at that position while it's on
```
`module` picks the look: `"blue"` (white letters, the default), `"green"` (black letters) or `None` (a plain block behind the text). The board, bezel, mounting holes and pins take 19 parts, or 16 with tiny pixels, which go without the holes. The pins are the gates of the inputs, labeled D7-D0 (code), E (write), CUR (cursor) and A4-A0 (position), with a switch on the front of each one, on its lower gate, and a button on that of E; `switches=False` leaves those out, not the gates, for you to connect your own circuit (a bit with nothing connected is a 0). The screen starts blank; the first time the game loads a blueprint, its gates don't start working all at once, so wait a few seconds before writing. Keep the code and the position for 7 ticks from `write`; it takes a write every 7 ticks, or every 6 if they change 1 tick after `write` turns on.

`pixels` sets their size, and with it the size of the screen, with the same number of signs and gates for all the characters or for ASCII:

| pixels | size of each one | 16x2 module | what draws it |
|---|---|---|---|
| `"large"` (default) | 0.48 x 0.6 blocks | 67x32 | a solid rectangle; a row of pixels is a line of text |
| `"tiny"` | 0.063 x 0.067 blocks | 17x9 | the round dot of `.`, `⸳` (U+2E33) or `·`, the same one at three heights; 9 rows per line, so a character takes a line |

Rows get closer than lines with signs at three heights, a block apart, and an empty line above or below the dot, which moves it half a line. Tiny pixels need a `module` and a sign each, so a short `charset` doesn't save as much: A-Z and 0-9, or just digits, take as many as ASCII.

The cursor is a line right under the character at the position on `index_input`, whether it's being written or not. It shows while `cursor` is on, so a clock makes it blink. It goes on the blank row between lines of text, because in this font the letters stand on the last of their 8 rows (the first one is for accents), so it never covers a character. It takes a sign and a gate per position; `cursor=False` leaves it out.

The bodies of the signs and the logic, glitch-welded as `midi_converter` does with `doglitchweld`, are hidden inside the bezel, and the letters show right on the surface of the window; `doglitchweld=False` puts the logic in a box behind the screen, one gate per block.

- `color` sets the color of the letters: one for all, a list with one per row, or a list per row with one per position, e.g. `color=[sm.PAINT_COLOR.Red, sm.PAINT_COLOR.Yellow]`. It takes no extra parts, and it stays with the position whatever is written there.
- `backlight` is the type of block of the window (`sm.PlasticBlock` by default, the smoothest one), and `dot` the characters that draw a large pixel. The font has no full block, so the default is a few narrow letters under combining marks, which take no width and overlap: they cover 90% of a rectangle a bit narrower than two digits, which leaves a thin gap between pixels.
- `charset` limits the characters it can show, to use fewer parts. For 16x2 characters with large pixels, with the cursor (32 of the signs and 33 of the gates):

| charset | signs per character | signs | gates |
|---|---|---|---|
| all 189 (default) | 40 + 1 | 1312 | 2921 |
| ASCII | 35 + 1 | 1152 | 2534 |
| A-Z and 0-9 | 27 + 1 | 896 | 1956 |
| digits | 10 + 1 | 352 | 792 |

Those are the fewest signs that can show any of those characters anywhere, and the cursor. `python test_sign_character_screen.py` simulates writes and checks the layout; `python demo_sign_lcd.py` builds a 16x2 screen with tiny pixels to try in game (`--pixels large` for large ones, and `--help` for the rest of its options).

#### Decimal digits of a number (BCD)
`binary_to_bcd` finds the decimal digits of a binary number, with 4 bits each, and `bcd_to_binary` the number that some digits make:
```python
to_digits = sm.binary_to_bcd(bp, 16)            # numbers of 16 bits have 5 digits
sm.connect(number_bits, to_digits.number)       # 16 gates or switches, bit 0 first
sm.connect(button, to_digits.start)             # when it turns on, the conversion starts
sm.connect(to_digits.digits[0], units_display)  # 4 gates per digit, the units first. They stay until the next time
sm.connect(to_digits.done, something_else)      # on for a tick, when the digits are there

to_number = sm.bcd_to_binary(bp, 16, pos=(0, 20, 0))
sm.connect(digit_bits, to_number.digits)        # [digit][bit], also the units first
sm.connect(button, to_number.start)             # and to_number.number has the result
```
| 16 bits | ticks | parts | with `hold=False` |
|---|---|---|---|
| `binary_to_bcd` | 37 | 177 | 35 ticks and 135 parts |
| `bcd_to_binary` | 52 | 173 | 52 ticks and 139 parts |

Both of them are the double dabble algorithm. To find the digits, they start at 0, and for each bit of the number, from the highest one on, all of them are doubled at once, with the bit added to the units. That takes 2 ticks. To find the number, the digits are halved, and the bits come out of the units, in 3 ticks each. The logic of a digit is 12 gates, or 14 on the way back, and it needs no memory, as the digits are pulses that go round those gates.

`hold=False` leaves out the gates that keep the result, which is then there just while `done` is on. `precreated_inputs` takes what is to be converted from gates that you already have. They go up to 128 bits. `python demo_bcd.py` builds both of them with switches, a button and signs that show the digits, and `python test_bcd.py` tries them in a simulation. `von_neumann_cpu` has them too.

#### CPU with its program in memory
`von_neumann_cpu` builds a 16 bit CPU that reads its instructions from memory. `parser_ai.py` makes a thread of gates for each line of a program; here there is one for each type of instruction, and a longer program just takes one more gate per word. The program, the RAM, the timer memory and the screen share the same addresses, and the highest bits of each address choose the device:

| address | device | |
|---|---|---|
| `0x0000` | `ROM` | the program, from address 0 on, and its data |
| `0x1000` | `RAM` | 8 to 128 words, with 48 gates each. The stack is here, and `r0` is its pointer |
| `0x2000` | `SCREEN` | a `sign_character_screen`: storing a code in an address shows that character in its position |
| `0x3000` to `0x6000` | | free, for other devices |
| `0x7000` | `BCD`, `BIN` | the 5 decimal digits of a number, and that number at `0x7008`: storing one of them changes the other |
| `0x8000` | `TRAM` | timer memory: 64 to 16384 words, with a cache for the ones in use |

```python
cpu = sm.von_neumann_cpu(bp, """
    SET r1, text        # the address of the text, which is in the memory like the program
    SET r2, SCREEN      # and the one of the screen
next:
    LOAD r3, r1
    SUB r3, 1, r4       # C turns on if it goes under 0, so if that was the 0 at the end of the text
    JC end
    STORE r3, r2
    ADD r1, 1, r1
    ADD r2, 1, r2
    JUMP next
end:
    HALT
.segment rom
text: .asciiz "Hello"
""", ram_words=32, tram_words=64, screen=(16, 2))
```
It starts with the button on the white gate of the panel, or with anything connected to `cpu.start`: a pulse of one tick is enough, and another one starts it again. The panel shows the bus (purple), the address of the next instruction (yellow) and the registers `r0` to `r7` (blue), with the highest bit on the left. The rest of the logic is glitch-welded behind it; `doglitchweld=False` puts it on the ground, a part per block, with signs that say what each group of gates does and what the panel shows (`labels=False` leaves them out). With the sizes of the example it takes 10100 parts, or 5800 without the screen.

There are three buses, and with `doglitchweld=False` the panel shows all of them:
- **The bus**, in purple. Everything crosses it: words, registers and addresses, each one in its own tick.
- **The address bus** (`cpu.address`), in cyan. It repeats what was on the bus a tick before, but only if it was an address. The devices listen to it to know if it is for them.
- **The control bus** (`cpu.control`), on the right side. It is not one more step: they are the gates that the thread of each instruction turns on to use a part. Beside each register and the PC, the green one (`OUT`) puts it on the bus and the red one (`IN`) takes what is there. Those of the memory are `READ` and `WRITE`. The rest are `PC + 1`, `r0 + 1`, `r0 - 1`, `ADDER`, which puts the result on the bus, and `SUB`.

That panel also has the IR, in white: the 12 lower bits of the word of the instruction that runs.

| instruction | what it does | ticks |
|---|---|---|
| `MOVE r1, r2` | `r2` = `r1` | 9 |
| `SET r1, value` | `r1` = value | 9 |
| `LOAD r1, address` and `STORE r1, address` | read a word from any device, or store it | 15 |
| `ADD r1, r2, r3` and `SUB r1, r2, r3` | `r3` = `r1` + `r2`, or `r1` - `r2`. C turns on if it goes over 65535 or under 0, and off if not | 14 |
| `PUSH r1` and `POP r1` | to the stack, and from it | 12 |
| `CALL address` and `RET` | go to a subroutine, and come back | 16 and 21 |
| `JUMP label` and `JC label` | go there, always or if C is on. `JUMP` also takes a register, and then it is 16 | 10 |
| `HALT` | stop | |

An address or a value can be a number, a label, a register, or a number and a register (`SCREEN+r2`), if the number ends in 4 zeros in binary. A number that doesn't fit in the instruction takes another word and 9 ticks more: from 32 on in `ADD`, `SUB` and `STORE`, 256 in `SET` and `LOAD`, and 2048 in `PUSH` and `CALL`. The names of `parser_ai.py` also work (`READROM`, `WRITERAM`, `READTRAM`, `PUTCHAR`...), and mean `LOAD` or `STORE` with the start of a device added. [Writing programs for the CPU](docs/cpu_assembler.md) is the guide for all of it: the syntax, the directives, how to compare, repeat or write subroutines, and how `JUMP` and `CALL` work between memories.

The timer memory has a cache: a RAM in front of it that keeps the pages in use, 4 of 8 words each (`cache=(4, 8)`). It works as `timer_ram_cached`: a page table says which page is in each place of the cache, and second chance chooses the one that goes when another one is needed. A word that is there takes just a tick more than from the RAM, so programs can also run from the timer memory. The CPU waits for a page that isn't there for half as many ticks as pages the timer memory has, on average, and some 25 more. `tram_words` can be 8 to 2048 pages, and all the sizes take about the same parts. A CPU that was just placed has pages 0 to 3 there, so in its page table a row with all its gates off is the page with that same number.

`cache=None` leaves it out, and `tram_words` can then be 8 to 512. It takes about 2400 parts fewer, but the CPU waits for each word: in a timer memory of 256, eight small programs with their data in it took 241 to 267 ticks per instruction, and 15 to 21 with the cache. From the RAM, they take 12 to 13.

`BIN` and `BCD` are for writing numbers on the screen: after `STORE r1, BIN`, `LOAD r2, BCD+'0'` gives the character of its units, `BCD+'0'+1` that of its tens, and so on. The other way round, a program can store the digits of a number and read it in `BIN`. `bcd=False` leaves them out, with 337 parts fewer.

`sm.CpuEmulator(sm.assemble(source))` runs a program without the game: `run()` it and look at its `registers`, its `ram` or its `text()`, what the screen shows.

To add a device, `select_device` gives two gates that turn on when the CPU reads or stores in 4096 addresses of your choice:
```python
# 8 switches that the program reads with LOAD r1, 0x3000
reads, _ = sm.select_device(bp, cpu, 0x3000, pos=(20, 0, 0))
ands = [sm.LogicGate((20 + bit, 3, 0), "000000", "and") for bit in range(8)]
sm.connect(reads, ands)
sm.connect(switches, ands)
sm.connect(ands, cpu.bus)

# A register that keeps what it stores with STORE r1, 0x4000: kept[:, 0] are its outputs
_, writes = sm.select_device(bp, cpu, 0x4000, pos=(30, 0, 0))
kept, write = sm.register(bp, 16, pos=(30, 6, 0), OE=False)
late = [sm.Timer((30 + bit, 3, 0), "000000", (0, 1)) for bit in range(16)]  # the word comes 2 ticks before `writes`
sm.connect(cpu.late_bus, late)
sm.connect(late, kept[:, -1])
sm.connect(writes, write)

bp.add(ands, late)
```
`python demo_cpu.py` builds the program of `parser_ai.py` and another one that tries each part of the CPU, or your own one: `python demo_cpu.py program.asm` (`--help` shows its options, such as `--tram 512`). `python test_cpu.py` runs those and random programs in a simulation of the circuit, and compares them with the emulator.

#### Industrial Components
```python
# Engines and wheels
engine = sm.ElectricEngine(pos=(0, 0, 0))
wheel = sm.Wheel(pos=(1, 0, 0))

# Pistons and bearings
piston = sm.Piston(pos=(2, 0, 0))
bearing = sm.Bearing(pos=(3, 0, 0))

# Controllers
controller = sm.Controller(pos=(4, 0, 0))
```

#### Decorative Parts
```python
# Blocks and shapes
block = sm.Block(pos=(0, 0, 0), shape="cube")
pipe = sm.Pipe(pos=(1, 0, 0))
light = sm.Light(pos=(2, 0, 0))
```

### Connection Patterns

#### 1-to-1 Connections
Simple direct connections between two components:

```python
sm.connect(gate1, gate2)
```
![1-to-1 and loop connection](1to1andloop.png)

#### 1-to-Many Connections
Connect one output to multiple inputs (fan-out pattern):

```python
# Connect one output to multiple inputs
sm.connect(source_gate, [gate1, gate2, gate3])
```
![Row to row and 1-to-many connections](rowtorowand1tomany.png)

#### Many-to-1 Connections
Connect multiple outputs to one input (fan-in pattern):

```python
# Connect multiple outputs to one input
sm.connect([gate1, gate2, gate3], target_gate)
```

#### Many-to-Many Connections
Two modes for connecting arrays of components:

```python
# Parallel connection (row-to-row) - each gate connects to corresponding gate
sm.connect(row_a, row_b)  # parallel=True by default

# Cross connection (everything to everything) - each gate connects to all gates
sm.connect(row_a, row_b, parallel=False)
```

![Many-to-1 and many-to-many connections](manytooneandmanytomany.png)

#### Chained Connections
Create loops and chains by chaining connections:

```python
# Chain multiple connections
gate1.connect(gate2).connect(gate3).connect(gate1)  # Creates a loop
```

### Advanced Features

#### Pre-built Circuits
Use ready-made complex components:

```python
# RAM memory
ram_inputs, ram_outputs = sm.ram(bp, bit_length=8, num_address=16)

# ROM memory  
rom_outputs = sm.rom(bp, page_size=(4, 4), data=[1, 0, 1, 1, 0, 1, 0, 0])

# Counter
counter_outputs, counter_count = sm.counter(bp, bit_length=4)

# Adder
adder_outputs = sm.simple_adder_subtractor(bp, bit_length=8)
```

### MIDI file converter
**[Convert a MIDI file in your browser](https://mauricetz.github.io/sm_blueprint_lib/midi)**, without installing anything: the page runs this same code and gives you the blueprint's folder.

To convert them from Python please take a look at `test_midi_converter.py` for more information.
[You can check some files that I converted while making this part of the library if interested... click here](https://steamcommunity.com/sharedfiles/filedetails/?id=3684436665)

Some useful options of `midi_converter()`:
- `compress=True`: every repeated passage is stored once as its own Timer chain (like the patterns of a tracker module), which saves parts. Each note then plays at most `compress_max_error` ticks (default 2) away from the uncompressed version.
- `dosustain=True`: follows the sustain pedal.
- `doglitchweld=True` stacks every part in one spot; `False` spreads the notes out so you can watch them play.
- `channels=[0, 1, 9]` converts only those MIDI channels, from 0 to 15 (percussion is 9).
- `skip_unmapped_percussion=True` leaves out the percussion notes that have no Totebot equivalent yet, instead of raising `KeyError`. They can be added to `sm.PERCUSSION_TABLE`.

`python test_midi_simulation.py` checks the converter without opening the game: it simulates the generated circuit with `LogicSimulator` and compares every note with the MIDI file. `python benchmark_midi_compression.py` compares the part count of every file in `demo_MIDIs` with zip and its LZ77 floor.

### The converters' site
[mauricetz.github.io/sm_blueprint_lib](https://mauricetz.github.io/sm_blueprint_lib) has a page for each converter, [/midi](https://mauricetz.github.io/sm_blueprint_lib/midi) and [/video](https://mauricetz.github.io/sm_blueprint_lib/video), and a menu to choose one. They run this library in the browser with [Pyodide](https://pyodide.org), so the files aren't uploaded anywhere. The one of videos keeps a TV under 512 KB and 2000 signs, as `fit_steady` does, and both limits can be changed there. The site is in `web/`: `python web/build.py --serve` opens it on your computer, and GitHub publishes it with each change in `main` (`.github/workflows/site.yml`). `python test_web.py` checks it.


#### Grid Layouts
Create organized layouts using NumPy:

```python
import numpy as np

# Create a 10x10 matrix of logic gates
matrix = np.ndarray((10, 10), dtype=sm.LogicGate)
for x in range(10):
    for z in range(10):
        matrix[x, z] = sm.LogicGate(
            pos=(x, 0, z), 
            color="ffffff", 
            controller="and",
            xaxis=1, zaxis=2  # Custom rotation
        )

bp.add(matrix)
```

#### Blueprint Management
```python
# Load existing blueprint
bp = sm.load_blueprint("path/to/blueprint.json")

# Load from string
bp = sm.load_blueprint_from_blueprint(json_string)

# Export to string
json_data = sm.dump_string_from_blueprint(bp)

# Find blueprints in game folder
blueprint_list = sm.list_blueprints()
my_bp = sm.find_blueprint("My Creation")

# Get blueprint path
bp_path = sm.get_blueprint_path("My Creation")
```

## 🎯 Examples

### Logic Circuit with Multiple Gates

```python
import sm_blueprint_lib as sm

bp = sm.Blueprint()

# Create a simple logic circuit
input_a = sm.Button(pos=(0, 0, 0))
input_b = sm.Button(pos=(0, 0, 2))

# Logic gates
and_gate = sm.LogicGate(pos=(2, 0, 1), controller="and")
or_gate = sm.LogicGate(pos=(4, 0, 1), controller="or")
xor_gate = sm.LogicGate(pos=(6, 0, 1), controller="xor")

# Output indicators
and_light = sm.Light(pos=(2, 1, 1))
or_light = sm.Light(pos=(4, 1, 1))
xor_light = sm.Light(pos=(6, 1, 1))

# Connect everything
sm.connect(input_a, [and_gate, or_gate, xor_gate])
sm.connect(input_b, [and_gate, or_gate, xor_gate])
sm.connect(and_gate, and_light)
sm.connect(or_gate, or_light)
sm.connect(xor_gate, xor_light)

bp.add(input_a, input_b, and_gate, or_gate, xor_gate, and_light, or_light, xor_light)
sm.save_blueprint("logic_demo", bp)
```

### Timed Circuit Loop

```python
# Create a timed loop using timers and logic gates
bp = sm.Blueprint()

loop = [
    sm.Timer(pos=(0, 0, 0), delay=(1, 0)),  # 1 second timer
    sm.LogicGate(pos=(2, 0, 0), controller="not"),
    sm.Light(pos=(4, 0, 0))
]

# Create a loop
loop[0].connect(loop[1]).connect(loop[2]).connect(loop[0])

bp.add(loop)
sm.save_blueprint("timed_loop", bp)
```

## 🛠️ Development

### Building from Source

```bash
git clone https://github.com/MauriceTZ/sm_blueprint_lib.git
cd sm_blueprint_lib
pip install -e .
```

### Dependencies

- **numpy**: Array operations and mathematical functions
- **pyglm**: OpenGL mathematics library
- **mido**: Reading MIDI files

`python test_pip_install.py` installs the library in a new environment and checks that it works from there.

### 3D preview

It isn't part of the installed library for now, but it is still in `src/sm_blueprint_lib/preview`. From the root of this repository, it opens a window with a blueprint:

```python
from src.sm_blueprint_lib.preview import preview

preview(bp)
```

Its packages are in `src/sm_blueprint_lib/preview/requirements.txt`. They need Python 3.12: imgui is compiled while it is installed, and it doesn't compile with newer versions. On Windows that takes the [Microsoft C++ Build Tools](https://visualstudio.microsoft.com/visual-cpp-build-tools/).

## 🤝 Contributing

Contributions are welcome! Please feel free to submit a Pull Request. For major changes, please open an issue first to discuss what you would like to change.

## 📄 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

## 🔗 Links

- [GitHub Repository](https://github.com/MauriceTZ/sm_blueprint_lib)
- [PyPI Package](https://pypi.org/project/sm_blueprint_lib/)
- [Issue Tracker](https://github.com/MauriceTZ/sm_blueprint_lib/issues)

## 🎮 Scrap Mechanic

This library is designed to work with **Scrap Mechanic**, a creative sandbox game by Axolot Games. To use the generated blueprints:

1. Install Scrap Mechanic from Steam
2. The library will automatically detect your installation
3. Generated blueprints will appear in your in-game blueprint list

---

*Made with ❤️ by the Scrap Mechanic modding community*
