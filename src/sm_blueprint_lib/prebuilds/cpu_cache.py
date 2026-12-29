"""The timer memory of von_neumann_cpu() with a cache: large, and nearly as fast as the RAM while the CPU stays in a few
pages. It works as timer_ram_cached.py, with a page table and second chance, but joined to the bus of the CPU.

Timer memory. All the bits of a page, which is a few words, go round at once, each one in Timers of its own. So a turn
takes as many ticks as pages there are, not words, and a whole page is read or written in a tick.

Cache. A RAM with room for a few pages, its frames. The page table says which page is in each one, and all of its rows
are compared with the bus at once, as the words of a RAM are with an address: a word that is there comes only a tick
later than from the RAM. Storing a word changes it just there, and marks its frame as dirty.

Page faults. If the page isn't there the CPU waits, and meanwhile:
    1. The pointer looks for a frame, giving each one a second chance: if its page was used since the last time that it
       passed, it goes on to the next one. The first one that wasn't is for the new page.
    2. When a dirty page comes out of the Timers, the bits that are different in the cache change there. That goes for
       all of them, not just for the one that has to go, so the next faults find them clean.
    3. When the new page comes out, and its frame is clean, the bits that are different change in the cache.
    4. The page table changes, and the CPU asks for the same address again.
Steps 2 and 3 need the same thing, the bits that are different, and so does storing a word: they share the gates that
find them.

A row of the page table with all of its gates off is the number of its frame, as the gates that compare it are XNORs in
the bits that this number has on. So a CPU that was just placed has pages 0, 1, 2... in its cache, and that is right:
all of it is 0, as the Timers are.
"""
import math

from ..utils import connect
from .clock40hz import clock40hz
from .register import register

_BITS = 16
_MAX_PAGES = 2048  # in the Timers: each one delays 2400 ticks at most


class CachedTram:
    """The timer memory of a CPU and its cache. `c` is what makes the gates of the CPU, and `lines` those of its bus.

    cache: the 16 gates that hold each word of each frame, as [frame][word].
    table: the page table. A row of gates per frame: the number of its page, with the bits of the number of the frame
        inverted.
    used, dirty: a gate per frame, on if its page was used since the pointer passed, and if it has something to save.
    pointer: the gates with the number of the frame where the last search ended.
    timers: the 16 Timers of each word of a page. What comes out of them at a tick is the page that `clock` counted 3
        ticks before."""

    def __init__(self, c, start, words, frames, page_words, bus, late_bus, lines, read, write):
        if frames not in (2, 4, 8) or page_words not in (2, 4, 8):
            raise ValueError(f"cache must be 2, 4 or 8 pages of 2, 4 or 8 words, got {(frames, page_words)}")
        pages = words // page_words
        if words != pages * page_words or pages & pages - 1 or not 8 <= pages <= _MAX_PAGES:
            raise ValueError(f"with a cache of pages of {page_words} words, tram_words must be a power of 2 from "
                             f"{8 * page_words} to {_MAX_PAGES * page_words}, got {words}. Without it, from 8 to 512")
        self.c, self.lines = c, lines
        inside, page_bits, frame_bits = (int(math.log2(count)) for count in (page_words, pages, frames))

        # ---- What the CPU asks for. The ticks count from T, when the address is on the bus -------------------------
        address, keep, address_out = c.build("TRAM ADDRESS", "memory", "keeps it, to ask for it again\nwhen its page "
                                             "has come", register, inside + page_bits)
        connect(late_bus[:len(address)], address[:, 3])
        connect(address[:, 0], bus[:len(address)])
        data, keep_data, data_out = c.build("TRAM DATA", "memory", "keeps the word to store until its\npage has come",
                                            register, _BITS)
        connect(late_bus, data[:, 3])
        connect(write, keep_data)                                                           # 1

        c.group("PAGE TABLE", "memory", "the page in each frame, compared\nwith the one that is needed", page_bits)
        self.clock = clock = c.build("TRAM CLOCK", "memory", "counts the page that comes out of\nthe Timers",
                                     clock40hz, page_bits)[:, 0]
        self.table, other, not_out = [], [], []
        for n in range(frames):
            modes = ["xnor" if n >> bit & 1 else "xor" for bit in range(page_bits)]
            row = c.row("xor", count=page_bits, color="0000FF")
            connect(row, row)
            self.table.append(row)
            other.append([c.gate(mode, *pair) for mode, *pair in zip(modes, row, bus[inside:])])                # 1
            not_out.append([c.gate(mode, *pair) for mode, *pair in zip(modes, row, clock)])
        new_not_out = [c.gate("xor", *pair) for pair in zip(clock, address[inside:, 1])]

        c.group("CACHE ACCESS", "memory", "chooses the word that is needed, if\nits page is in the cache")
        asked, idle = c.gate("or", read, write), c.gate("nor", read, write)                 # 1
        keep.controller.mode = 0  # an AND
        connect([asked, lines[15, 1]], keep)                                                # 2
        self.hits = [c.gate("nor", other[n], idle, lines[15, 0]) for n in range(frames)]    # 2
        in_frame = [c.gate("or", hit) for hit in self.hits]                                 # 3
        in_word = [c.gate("or", c.gate("and", [lines[bit, w >> bit & 1] for bit in range(inside)]))
                   for w in range(page_words)]                                              # 3
        self.missing = c.gate("nor", self.hits), c.after(keep, 1)                           # 3: both are on
        self.stores = c.gate("or", c.after(write, 1))                                       # 2
        connect(self.stores, data_out)                                                      # 3
        change = c.gate("or", data_out)                                                     # 4
        change_frame = [c.after(gate, 2) for gate in in_frame]                              # 5
        change_word = [c.gate("and", c.after(gate, 1), change) for gate in in_word]         # 5

        # ---- Page faults. The ticks count from X, when a page comes out of the Timers ------------------------------
        c.group("PAGE FAULT", "memory", "waits for the page, saves the dirty\nones and changes the table")
        fault = c.gate("and", self.missing)                                                 # T + 4
        self.busy = busy = c.gate("xor", fault)                                             # T + 5
        connect(busy, busy)
        not_busy = c.gate("nor", busy)
        # It doesn't come from not_busy because, while the parts are loading, in any order, that would turn it on, and
        # the same page could get to two frames
        self.scanning = scanning = c.after(busy, 2)
        connect(scanning, in_word)
        self.dirty = dirty = [c.gate("xor") for _ in range(frames)]
        connect(dirty, dirty)
        clean = [c.gate("nor", gate) for gate in dirty]
        stored = c.after(data_out, 2)                                                       # T + 5
        for n in range(frames):
            connect(c.gate("and", change_frame[n], clean[n], stored), dirty[n])             # T + 6
        save = [c.gate("nor", not_out[n], not_busy, clean[n]) for n in range(frames)]       # -1
        self.load = load = [c.gate("nor", new_not_out, not_busy, dirty[n]) for n in range(frames)]              # -1
        connect(save, dirty)
        connect(save, in_frame)                                                             # 0
        connect(load, in_frame)
        saving = c.after(c.gate("or", save), 2)                                             # 2
        loading = c.gate("or", load)                                                        # 0
        connect(loading, change)                                                            # 1
        loaded = c.gate("and", loading, scanning)                                           # 1
        connect(loaded, busy)
        # Until X + 6 other pages may be on their way to the Timers, and they go by the bus too. So the address is on it
        # at X + 7, to change the table, and at X + 10, when it has changed, to ask for it again
        first, second = c.after(loaded, 3), c.after(loaded, 6)                              # 4 and 7
        connect([first, second], address_out)                                               # 5 and 8
        renew = c.after(second, 1)                                                          # 8
        for n in range(frames):
            connect(c.row("and", other[n], c.after(load[n], 9), renew, count=page_bits), self.table[n])         # 9
        again = c.after(renew, 1)                                                           # 9
        connect(again, [read, bus[15]])                                                     # 10: the new T
        self.again = c.gate("or", again)                                                    # T

        c.group("SECOND CHANCE", "memory", "chooses the frame for it: the next\none unused since it last looked")
        self.used = used = [c.gate("xor") for _ in range(frames)]
        connect(used, used)
        for n in range(frames):
            connect(c.gate("and", self.hits[n], keep, c.gate("nor", used[n])), used[n])     # T + 3
        was_used = [c.gate("or", gate) for gate in used]
        self.pointer = pointer = c.row("xor", count=frame_bits)
        connect(pointer, pointer)
        points = [(c.gate("nor", bit), c.gate("or", bit)) for bit in pointer]
        moves = c.gate("or")
        look = c.gate("or", fault, moves)                                                   # T + 5, 8, 11...
        for n in range(frames):
            here = [points[bit][n >> bit & 1] for bit in range(frame_bits)]
            goes_on = c.gate("and", look, was_used[n], here)                                # T + 6, 9, 12...
            connect(goes_on, [moves, used[n]])
            connect(goes_on, [pointer[bit] for bit in range(frame_bits) if (n + 1) % (1 << bit) == 0])  # adds 1
            connect([was_used[n], *(points[bit][~n >> bit & 1] for bit in range(frame_bits))], load[n])

        # ---- Timers ------------------------------------------------------------------------------------------------
        c.group(f"TRAM {start:#06x}", "memory", "all the bits of a page go round at\nonce, in Timers of their own",
                _BITS)
        self.timers, differ, seen = [], [], c.after(scanning, 1)
        for _ in range(page_words):
            back = c.row("xor")                                                             # 4
            out = [c.after(gate, pages - 4) for gate in back]                               # 0
            connect([c.after(timer, 3) for timer in out], back)                             # 3
            differ.append(c.row("xor", c.row("and", out, seen), data[:, 0]))                # 2, and T + 5
            connect(c.row("and", differ[-1], saving), back)                                 # 3
            self.timers.append(out)

        # ---- Cache -------------------------------------------------------------------------------------------------
        c.group("CACHE", "memory", "the pages in use: 3 gates per bit\nand a row per word, as the RAM", 3 * _BITS)
        self.cache = []
        for n in range(frames):
            self.cache.append([])
            for w in range(page_words):
                cell = c.row("xor", color="0000FF")
                connect(cell, cell)
                self.cache[n].append(cell)
                out = c.row("and", cell, in_frame[n], in_word[w])                           # T + 4, and 1
                connect(out, bus)                                                           # T + 5
                connect(out, differ[w])
                connect(c.row("and", differ[w], change_frame[n], change_word[w]), cell)     # T + 6, and 3

    def answer(self, token, stores):
        """The gates that turn on 2 ticks before the word is on the bus, for a thread that asks for them with `token`, a
        tick after the address was there. If its page isn't in the cache, that is when it has come. `stores`: whether
        the thread has a word to store, which is then stored again."""
        c = self.c
        late = c.gate("or", token)                                                          # 2
        waiting = c.gate("xor", c.gate("and", self.missing, c.after(late, 1)))              # 5
        connect(waiting, waiting)
        again = c.gate("and", waiting, self.again)                                          # 1, of the new T
        connect(again, late)
        connect(c.after(again, 1), waiting)
        if stores:
            connect(again, self.stores)
        return [c.gate("and", token, self.lines[15, 0]), *(c.gate("and", hit, late) for hit in self.hits)]      # 2, 3

    def stop(self, held, end):
        """For when the CPU starts again: no page comes while `held` is on, and `end`, a pulse at the end of it, makes
        it forget the one that it was waiting for."""
        connect(held, self.load)
        connect(end, self.again)
        connect(self.c.gate("and", self.scanning, end), self.busy)
