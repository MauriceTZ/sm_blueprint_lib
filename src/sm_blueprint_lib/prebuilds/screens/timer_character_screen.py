import os
from numpy import ndarray, array

from ...constants import TICKS_PER_SECOND

from ...prebuilds import timer_ram_multiclient

from ...utils import get_bits_required, connect
from ...blueprint import Blueprint
from ...parts import LogicGate
from ...parts import Timer
from ...pos import *
from .lcd_font import LCD_GLYPHS


def timer_character_screen(bp: Blueprint, ncols: int, nrows: int, do_preview: bool = False, monitor_ghosting: int = 1,
                           pos: Pos | Sequence = (0, 0, 0), charset: str | None = None):
    """A screen of ncols x nrows characters of 5x8 pixels (those of lcd_font.ttf). Each pixel is a Timer, which shows in
    its window the pulses that are going through it.

    How it works. A timer memory keeps the code of each character. It never stops going round, so at each tick the code
    of the next position comes out of it and goes through the character decoder, which gives its pixels. A chain of
    gates, one per position, says at the same time whose turn it is, and the Timers of that position take a pulse in the
    pixels that are on. They still show it when their turn comes again.

    Parts. A pixel takes 2, its Timer and the AND gate that lets just its own pulses in, and it can't be less: a Timer
    takes one connection, and two of them with the same input show the same, so each pixel needs a gate of its own. None
    of the 40 of the font can be left out, as no two of them are always the same. The rest is a gate per position and
    some 380 parts for the whole screen, half of them in the character decoder, with a gate per character.

    monitor_ghosting: how many pulses a pixel shows at once. The window of a Timer has about 10 bars, and each pulse
        lights one, so more pulses look more solid. But when a character changes, what was there goes on showing for
        that many turns. A turn takes as many ticks as positions, up to the next power of 2: 32 for 16x2.
    charset: the characters that it can show, e.g. string.printable; None for all. The rest are blanks. It leaves out
        the gates of the others, and the pixels that none of them uses: with ASCII, the top row, which is for accents.
    do_preview: opens a window with the characters of the font.

    To write a character: its code on char_input (bit 0 first) and, 2 ticks later, its position (0 is the top left one,
    row by row) on the address of the timer memory, along with the inputs that write the data, the address and the mode,
    and the second bit of the mode. client = timer_ram[3][0] has them: client[8][0][:, 2] is the address, and the other
    ones are client[7][1], client[8][1], client[9][1] and client[9][0][1, 2]. client[11] turns on when it's done, a turn
    later or less: the next one has to wait for it, as the PUTCHAR of parser_ai.py does. The code of a position can be
    read too, as in any timer_ram_multiclient.

    Returns (the gate of the turn of each position, screen, the start of a turn, char_input, the gates of the character
    decoder, timer_ram). screen is [column, row, x, y, (gate, Timer)], from the bottom right corner of the screen and of
    each character, with None where a pixel isn't used."""
    pos = check_pos(pos)
    num_chars = ncols * nrows
    codes = [code for code in LCD_GLYPHS if charset is None or chr(code) in charset]
    # The clock of the timer memory only counts up to powers of 2, so its Timers have to take as long
    turn = max(8, 1 << get_bits_required(num_chars))
    timer_ram = timer_ram_multiclient(bp, bit_length=8, num_address=turn, num_clients=1, pos=pos)
    loops, data = timer_ram[1], timer_ram[3][0][7][0]

    # The code goes to the timer memory, 2 ticks later
    char_input = array([LogicGate(pos + (x, 14, 0), "FF0000", 1) for x in range(8)], dtype=object)
    char_buffer = [LogicGate(pos + (x, 13, 0), "000000", 1) for x in range(8)]
    connect(char_input, char_buffer)
    connect(char_buffer, data[:, 3])

    # Character decoder. What goes round in the timer memory comes out of its last gate and, inverted, of another one
    # with the same inputs
    ones, zeros = loops[:, 2], [LogicGate(pos + (x, 2, 1), "FF0000", 4) for x in range(8)]
    connect(loops[:, 1], zeros)
    connect(data[:, 0], zeros)
    pixels = {}  # (x, y): the gate that says whether it is on in the character of this tick
    char_decoder = []
    for code in codes:
        char_decoder.append(g0 := LogicGate(
            pos + (len(char_decoder) % (5*8), 12-len(char_decoder)//(5*8), 0), "000000"))
        connect([ones[bit] if code >> bit & 1 else zeros[bit] for bit in range(8)], g0)
        for y, row in enumerate(reversed(LCD_GLYPHS[code])):
            for x in range(5):
                if row >> x & 1:
                    if (x, y) not in pixels:
                        pixels[x, y] = LogicGate(pos + (x + 5*y, 8, 1), "0000FF", 1)
                    connect(g0, pixels[x, y])

    # Turns. The clock is at 0 once per turn: the code of position 0 gets to the pixels 6 ticks later, and the rest
    # after it, one per tick
    turn_start = [LogicGate(pos + (5*8, 0, 1), "FF0000", 4),
                  Timer(pos + (5*8+1, 0, 1), "000000", (0, 4))]
    connect(timer_ram[0][:, 0], turn_start[0])
    connect(turn_start[0], turn_start[1])
    timer_write_enable = ndarray((ncols * nrows), dtype=object)
    timer_screen = ndarray((ncols, nrows, 5, 8, 2), dtype=object)
    before = turn_start[1]
    for y in reversed(range(nrows)):
        for x in reversed(range(ncols)):
            timer_write_enable[x + y * ncols] = turn_gate = LogicGate(pos + (11*x, 0, 2+9*y), "FF0000", 1)
            connect(before, turn_gate)
            before = turn_gate
            for (charx, chary), pixel in pixels.items():
                timer_screen[x, y, charx, chary, :] = (
                    LogicGate(pos + (2*charx+11*x, 1, chary+2+9*y), "000000"),
                    Timer(pos + (2*charx+11*x, 2, 1+chary+2+9*y), "000000",
                          divmod(int(turn * monitor_ghosting), TICKS_PER_SECOND), xaxis=-3, zaxis=-2)
                )
                connect((turn_gate, pixel), timer_screen[x, y, charx, chary, 0])
                connect(timer_screen[x, y, charx, chary, 0], timer_screen[x, y, charx, chary, 1])

    if do_preview:
        _preview(ncols, nrows)

    bp.add(char_input, char_buffer, zeros, char_decoder, list(pixels.values()), turn_start, timer_write_enable,
           [part for part in timer_screen.flat if part])
    return (timer_write_enable, timer_screen, turn_start, char_input, char_decoder, timer_ram)


def _preview(ncols, nrows):
    """Opens a window with the characters of the font: the arrows go to other ones. Needs pygame."""
    import pygame as pg
    pg.init()
    path_font = os.path.join(os.path.dirname(
        os.path.abspath(__file__)),  "lcd_font.ttf")
    timer_font = pg.font.Font(path_font, 100)
    printable_char_size = (max(timer_font.size(chr(n))[0] for n in range(255)),
                           max(timer_font.size(chr(n))[1] for n in range(255)))
    id_font = pg.font.Font(None, 25)
    pg.key.set_repeat(100)
    win_size = ((printable_char_size[0] + 1) * ncols,
                (printable_char_size[1] + 1) * nrows)
    window = pg.display.set_mode(win_size)
    pg.display.set_caption("test")
    clock = pg.time.Clock()
    running = True
    start_char = 32
    while running:
        window.fill((0, 0, 0))
        for n in range(nrows * ncols):
            id_chr = n+start_char
            surface_id = id_font.render(
                f"ID: {id_chr}", True, (255, 255, 255))
            try:
                surface = timer_font.render(
                    chr(id_chr), False, 0x3d8f9a, 0x1b1b21)
                a = printable_char_size[0] * (1/6)
                charx = printable_char_size[1] * (1/10)
                x0 = 0
                y0 = charx
                x1 = printable_char_size[0] - a
                y1 = printable_char_size[1] - charx*2
                surface = surface.convert()
                surface = pg.Surface.subsurface(surface, (x0, y0, x1, y1))
                surface = pg.transform.smoothscale(surface, (5, 8))
                surface = pg.transform.scale(surface, printable_char_size)
                window.blit(
                    surface,
                    ((printable_char_size[0]+1) * (n % ncols),
                        (printable_char_size[1]+1) * (n // ncols))
                )
            except Exception:
                pass
            window.blit(
                surface_id, ((printable_char_size[0]+1) * (n % ncols),
                             (printable_char_size[1]+1) * (n // ncols)))
        pg.display.flip()
        clock.tick(30)
        for event in pg.event.get():
            match event.type:
                case pg.QUIT:
                    running = False
                    break
                case pg.KEYDOWN:
                    if event.key == pg.K_RIGHT:
                        start_char += 1
                    elif event.key == pg.K_LEFT:
                        start_char -= 1
