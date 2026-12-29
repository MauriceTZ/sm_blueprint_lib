# Writing programs for the CPU

This is the assembly language of `von_neumann_cpu`: each instruction, directive and name that it understands, and how to do the usual things with them.

- [A first program](#a-first-program)
- [What the CPU has](#what-the-cpu-has)
- [How to write a line](#how-to-write-a-line)
- [Instructions](#instructions)
- [Directives](#directives)
- [Reserved names](#reserved-names)
- [How to...](#how-to): [compare](#compare), [repeat](#repeat), [use variables and tables](#variables-and-tables), [write subroutines](#subroutines), [write numbers on the screen](#numbers-on-the-screen), [multiply, and other things that it can't do alone](#what-has-no-instruction)
- [The screen](#the-screen)
- [Decimal digits](#decimal-digits): from a number to its digits, and from digits to a number
- [The timer memory](#the-timer-memory)
- [Jumps between memories](#jumps-between-memories): how `JUMP` and `CALL` find their address, and programs that run from the RAM or the timer memory
- [Programs of parser_ai.py](#programs-of-parser_aipy)
- [When something goes wrong](#when-something-goes-wrong)
- [How each word is coded](#how-each-word-is-coded)

## A first program

```gas
# Writes a text on the screen
    SET r1, text            # where the text is
    SET r2, SCREEN          # where it goes: the first position of the screen
next:
    LOAD r3, r1             # the character that r1 points to
    SUB r3, 1, r4           # C turns on if r3 was 0, the end of the text
    JC end
    STORE r3, r2            # shows it
    ADD r1, 1, r1
    ADD r2, 1, r2
    JUMP next
end:
    HALT

.segment rom
text: .asciiz "Hello"
```

Save it as `program.asm` and, from the root of the repository, run:

```
python demo_cpu.py program.asm
```

It assembles the program, runs it in a simulation of the circuit, says what the screen shows and saves the blueprint "CPU program". In game, the button on the white gate of the panel starts it. `--help` shows the options: the sizes of the memories and of the screen, the cache...

```text
+----------------+
|Hello           |
|                |
+----------------+
```

## What the CPU has

**Registers.** `r0` to `r7`, with a number of 16 bits each: from 0 to 65535. `r0` is the pointer of the stack, so use the other seven for your numbers.

**C**, the carry. It is a single bit. Only `ADD` and `SUB` change it, and `JC` looks at it: this is how a program decides.

**Memory.** There are 65536 addresses, with a word of 16 bits in each one, and everything is there: the program, its data, the stack and the screen. The address says which device answers:

| name | addresses from | what is there | size |
|---|---|---|---|
| `ROM` | `0x0000` | the program and its data. `STORE` can't change them | up to 4096 words |
| `RAM` | `0x1000` | fast memory. The stack is at its start | 32 words, or `--ram` 8 to 128 |
| `SCREEN` | `0x2000` | an address per position of the screen. `LOAD` always gives 0 there | 16x2, or `--screen` |
| | `0x3000` | free, up to `0x6FFF`: [other devices](../README.md#cpu-with-its-program-in-memory) can go there | |
| `BCD` | `0x7000` | the [decimal digits](#decimal-digits) of a number, to write it on the screen or to read it from a text | 5 digits |
| `BIN` | `0x7008` | the number that has those digits | 1 word |
| `TRAM` | `0x8000` | timer memory: it can be much larger, but sometimes the CPU has to wait for it | 64 words, or `--tram` up to 16384 |

Past its end, a memory starts again: with 32 words of RAM, `RAM+32` is `RAM+0`.

**Start.** The button puts `r0` to 0 and goes to address 0. The rest keeps what it had, so the second time that a program runs, it finds what the first one left. Give a value to each register and each word of memory before you use it.

**Speed.** A second is 40 ticks, and most instructions take from 9 to 16: the CPU runs about 3 instructions per second.

## How to write a line

```
label: INSTRUCTION argument, argument    # comment
```

- A `label:` names the address of what comes next, on its line or on the ones below. Leave a space after the colon. Capital and small letters are different in a label.
- Instructions and registers can be in capital or small letters: `ADD R1, 5, R2` is `add r1, 5, r2`.
- What goes after a `#` is a comment. Commas and extra spaces are optional.

Where this guide says *value* or *address*, any of these will do:

| | examples | |
|---|---|---|
| a number | `500`, `0x1F4`, `0b101`, `-1` | from -32768 to 65535. A negative one is that plus 65536: `-1` is 65535 |
| a character | `'A'`, `' '`, `'\n'` | its code |
| a label | `text` | its address |
| a device | `SCREEN` | its first address |
| a sum of them | `SCREEN+16`, `text+2` | the assembler does it. There is no minus: write `text+-1` |
| a register | `r2` | what it has when the instruction runs |
| a number and a register | `SCREEN+r2` | the two joined, as explained below |

> **A number and a register are joined bit by bit, not added.** So the number has to end in 4 zeros in binary (16, 32, `0x100`, any device...), and the register has to fit in the zeros at its end. `RAM+16+r2` is right while `r2` goes from 0 to 15, but with 16 it is `RAM+16` again. If you aren't sure, add them before: `ADD r2, table, r4` and then `LOAD r1, r4`.

## Instructions

Watch the order: `ADD`, `SUB` and `MOVE` put the result in their **last** argument, and `SET`, `LOAD` and `POP` in the **first** one.

| instruction | what it does | ticks |
|---|---|---|
| **Numbers** | | |
| `SET r1, value` | `r1` = value | 9 |
| `MOVE value, r1` | the same, the other way round: `MOVE r1, r2` copies `r1` to `r2` | 9 |
| `ADD r1, value, r3` | `r3` = `r1` + value. C turns on if it goes over 65535, and off if not | 14 |
| `SUB r1, value, r3` | `r3` = `r1` - value. C turns on if it goes under 0, which is when `r1` is less than the value, and off if not | 14 |
| **Memory** | | |
| `LOAD r1, address` | `r1` = the word at that address | 15 |
| `STORE r1, address` | puts `r1` at that address | 15 |
| **Jumps** | | |
| `JUMP address` | goes on from there | 10 |
| `JC label` | goes on from there if C is on. If not, it goes on with the next instruction | 10 |
| `HALT` | stops. The button starts the program again | |
| **Stack and subroutines** | | |
| `PUSH value` | puts it on the stack: at `RAM+r0`, and `r0` goes up 1 | 12 |
| `POP r1` | takes the last one: `r0` goes down 1, and `r1` = what is at `RAM+r0` | 12 |
| `CALL address` | goes to a subroutine: puts the address of the next instruction on the stack, and goes there | 16 |
| `RET` | comes back from it: takes the address from the stack, and goes there | 21 |

What the table doesn't say:

- The first argument of `ADD` and `SUB`, and what `STORE` stores, have to be registers. The result can go to one of the arguments: `ADD r1, 1, r1`.
- When a result goes over 65535, 65536 is taken from it, and when it goes under 0, 65536 is added: 65535 + 1 is 0, and 0 - 1 is 65535, both with C on.
- `JC` only takes a label or a number, in the memory where it runs. `JUMP` goes anywhere: with a register it takes 16 ticks, and to another device, 25. How each jump finds its address is in [Jumps between memories](#jumps-between-memories).
- A number that doesn't fit in the word of its instruction takes one more word and 9 ticks more. That is from 32 on in `ADD`, `SUB` and `STORE`, from 256 on in `SET`, `MOVE` and `LOAD`, and from 2048 on in `PUSH` and `CALL`. So in a loop it is better to have `SCREEN` in a register than to write `STORE r3, SCREEN+r2`.
- `BIN` is slower than the rest of the memory: the CPU waits 27 ticks more to store a number there, and 48 to read it.
- `HALT` is a word with a 0, which is also what an empty memory has. The assembler puts one after the program, so the last `HALT` is optional.

## Directives

| directive | what it does |
|---|---|
| `.segment code` | what comes next is program. It starts like this |
| `.segment rom` | what comes next is data, and goes after the whole program |
| `.word 5, 0x10, label` | puts words there, one after another |
| `.asciiz "text"` | puts a word with the code of each character, and a 0 at the end. `\n`, `\"` and `\\` work as in Python |

You can change segments as many times as you want: each one goes on where it was. Data can also go in the middle of the program, if no instruction runs into it.

Only the ROM has something at the start. What has to be in the RAM or in the timer memory, the program has to put there.

## Reserved names

These can't be labels:

- `r0` to `r7`, the registers.
- `ROM`, `RAM`, `SCREEN`, `BCD`, `BIN` and `TRAM`, the devices. They have to be in capital letters: `ram` is free for you.
- Numbers, such as `5`.

The names of the instructions can be labels, but it's better if they aren't.

## How to...

In these examples `r4` is a register for whatever is only needed for a moment.

### Compare

`SUB` compares: C says if the first number was less than the second one. To go to `there`:

| if | write |
|---|---|
| `r1` < `r2` | `SUB r1, r2, r4` and `JC there` |
| `r1` > `r2` | `SUB r2, r1, r4` and `JC there` |
| `r1` = `r2` | `SUB r1, r2, r4`, `SUB r4, 1, r4` and `JC there` |
| `r1` ≠ `r2` | `SUB r1, r2, r4`, `ADD r4, -1, r4` and `JC there` |
| `r1` < 10 | `SUB r1, 10, r4` and `JC there` |
| `r1` ≥ 10 | `ADD r1, -10, r4` and `JC there` |
| `r1` = 0 | `SUB r1, 1, r4` and `JC there` |
| `r1` ≠ 0 | `ADD r1, -1, r4` and `JC there` |

Adding a negative number turns C on just when subtracting the positive one would leave it off. For the ones that aren't here, compare the opposite and jump over a `JUMP`. This goes to `there` if `r1` ≥ `r2`:

```gas
    SUB r1, r2, r4
    JC no
    JUMP there
no:
```

All the numbers count as positive: -1 is greater than 1, as it is 65535. To compare numbers with a sign, add `0x8000` to both of them first.

Between the `SUB` and its `JC` there can't be another `ADD` or `SUB`, as it would change C. The rest of the instructions leave it as it is.

### Repeat

Up to a number, with the register that counts going from 0 to 9:

```gas
    SET r1, 0
again:
    # ... what has to be done 10 times
    ADD r1, 1, r1
    SUB r1, 10, r4      # C while r1 is less than 10
    JC again
```

Down to 0, which is a little faster, with the register going from 9 to 0:

```gas
    SET r1, 9
again:
    # ... what has to be done 10 times
    ADD r1, -1, r1      # subtracts 1, and C stays on until r1 was 0
    JC again
```

### Variables and tables

The RAM has no names, so choose the addresses. The stack grows from `RAM+0` up, so put your variables at the other end:

```gas
    STORE r1, RAM+31    # the last word, with 32 of RAM
    LOAD r1, RAM+31
```

A table in the ROM, or anywhere, with its item number `r1`:

```gas
    ADD r1, squares, r4
    LOAD r2, r4         # r2 = squares[r1]
    HALT
.segment rom
squares: .word 0, 1, 4, 9, 16, 25
```

### Subroutines

A subroutine takes what it needs in registers and leaves its results in others. If it uses more, it can keep them on the stack and take them back at the end, in the opposite order:

```gas
    SET r1, 20
    CALL double
    HALT                # without it, the program would run into the subroutine

double:                 # r1 = r1 * 2. The rest stays the same
    PUSH r5
    MOVE r1, r5
    ADD r5, r5, r1
    POP r5
    RET
```

Each `PUSH` needs its `POP` before the `RET`, as `RET` takes the last thing on the stack as the address to come back to. A subroutine can call others, or itself. Each `CALL` and each `PUSH` takes a word of the RAM, and nothing warns you if they get to your variables or go past the end.

### Numbers on the screen

The screen shows characters, so a number has to be split in digits, and the CPU does that: after `STORE r1, BIN`, the character of its units is in `BCD+' '`, the one of its tens in `BCD+' '+1`, and so on up to `BCD+' '+4`, with blanks instead of the zeros on the left. This program writes the powers of 2 that are less than 100:

```gas
    SET r2, SCREEN
    SET r1, 1
next:
    CALL print_number
    ADD r2, 1, r2           # a space
    ADD r1, r1, r1          # the next one is twice as much
    SUB r1, 100, r4         # C while it is less than 100
    JC next
    HALT

print_number:               # writes r1 from the address in r2 on, and leaves r2 after it
                            # r3 and r4 change
    STORE r1, BIN
    SET r3, 4               # there are 5 digits, and the first one on the left is number 4
digit:
    LOAD r4, BCD+' '+r3
    STORE r4, r2
    SUB r4, '0', r4         # C if it was a blank...
    JC skip                 # ...and then the next one goes in its place
    ADD r2, 1, r2
skip:
    ADD r3, -1, r3          # C until r3 was 0
    JC digit
    RET
```

```text
+----------------+
|1 2 4 8 16 32 64|
|                |
+----------------+
```

Without the `SUB` and the `JC` after it, a number always takes 5 positions, with its units in the last one. That is for columns, or for writing a number over another one. There is more about `BIN` and `BCD` in [Decimal digits](#decimal-digits).

### What has no instruction

There is no multiplication, division, AND, OR or shift, but `ADD r1, r1, r1` is `r1` * 2, and it takes the highest bit of `r1` to C. That is a way of looking at the bits of a number one by one, and it is enough to multiply:

```gas
multiply:                   # r3 = r1 * r2. Changes r1 and r4
    SET r3, 0
    SET r4, 15              # 16 bits
bit:
    ADD r3, r3, r3          # what there is so far, twice
    ADD r1, r1, r1          # the highest bit of r1 goes to C
    JC one
    JUMP next
one:
    ADD r3, r2, r3
next:
    ADD r4, -1, r4          # C until r4 was 0
    JC bit
    RET
```

It takes about 35 seconds. With small numbers it is faster to add one of them as many times as the other one says. To divide, subtract and count:

```gas
divide:                     # r3 = r1 / r2, and what is left goes to r1. If r2 is 0, it never ends
    SET r3, 0
fits:
    SUB r1, r2, r1
    JC over
    ADD r3, 1, r3
    JUMP fits
over:
    ADD r1, r2, r1          # that was once too many
    RET
```

C also joins two registers in a number of 32 bits. This adds `r3`:`r4` to `r1`:`r2`, with the high half first:

```gas
    ADD r1, r3, r1
    ADD r2, r4, r2
    JC carry
    JUMP added
carry:
    ADD r1, 1, r1
added:
```

There are also no names for numbers, and no macros: write each number where it goes.

## The screen

`SCREEN` is the top left position, and they go row by row: in a 16x2 screen the second row starts at `SCREEN+16`. The codes are the ones of ASCII and Latin-1 (`sm.LCD_GLYPHS` has all of them). Only the 8 lowest bits count, and a code without a character, such as `\n`, shows a blank.

A character stays until there is another one in its place. To clear the screen, fill it with blanks:

```gas
    SET r1, SCREEN
    SET r2, ' '
clear:
    STORE r2, r1
    ADD r1, 1, r1
    SUB r1, SCREEN+32, r4   # C until the end of a 16x2 screen
    JC clear
```

## Decimal digits

`BIN` has a number, and `BCD` its 5 decimal digits, with an address for each one: `BCD` is the units, `BCD+1` the tens, and so on up to `BCD+4`. They are the same number written in two ways, so when something changes one of them, the other one changes too.

| to... | write |
|---|---|
| find the digits of `r1` | `STORE r1, BIN`, and then `LOAD r2, BCD`, `LOAD r2, BCD+1`... |
| find the number that some digits make | `STORE r2, BCD`, `STORE r3, BCD+1`... for the 5 of them, and then `LOAD r1, BIN` |
| read the character of a digit | `LOAD r2, BCD+'0'+1` |
| the same, but with a blank if it is a zero on the left | `LOAD r2, BCD+' '+1` |

In all of them, the number of the digit can be in a register: `LOAD r2, BCD+'0'+r3`.

A digit only takes the 4 lowest bits of what is stored there, so it can be a character: `7` and `'7'` are both a 7, and a blank is a 0. This takes to `r1` the number of a text with 5 characters:

```gas
    SET r2, text
    SET r3, 4               # the first character is digit number 4
digit:
    LOAD r4, r2
    STORE r4, BCD+r3
    ADD r2, 1, r2
    ADD r3, -1, r3          # C until r3 was 0
    JC digit
    LOAD r1, BIN            # 2026
    HALT
.segment rom
text: .asciiz " 2026"
```

- The digits are as fast as the RAM. It is `BIN` that takes longer: 27 ticks more to store a number, and 48 to read it.
- They stay there until something changes them, also when the program starts again.
- If the digits make a number over 65535, `BIN` is 65536 less, as when `ADD` goes over it.
- The stack can't be there, and a program can't run from there.
- `--no-bcd` leaves them out, which takes 337 parts fewer.

## The timer memory

`TRAM` works as the RAM, but its words go round in Timers, in pages of 8. The 4 pages that are being used are also in a RAM, the cache, and what is there takes just a tick more than from the RAM. For any other page the CPU waits until it comes by: half as many ticks as pages there are, on average, and some 25 more. That is about half a second with 64 words, a little over one with 512, and seven with 4096.

The program doesn't have to do anything special, but it is faster if the words that it uses at the same time are close to each other. A page starts at each multiple of 8.

`--cache 8x8` makes room for 8 pages, and `--cache none` leaves the cache out. That takes about 2400 parts fewer, but then the CPU waits for each word: half as many ticks as words there are, on average, and all of them at most.

The stack can't be in the timer memory.

## Jumps between memories

A program always starts in the ROM, and if all of it stays there you don't need this: `JUMP`, `JC` and `CALL` go to their label. But an instruction is a word like any other, so a program can copy a part of itself to the RAM or to the timer memory, and run it there. Then it matters how each one says where to go.

An address has two parts. Its 4 highest bits are the device, and the other 12 the position in it: `0x8025` is position `0x025` of `TRAM`. The CPU has the whole address of the next instruction, which is the yellow row of the panel, and adds 1 to it each time. So a program goes on in the memory where it is until a jump takes it to another one.

**`JUMP label` and `JC label` only have the position.** The device doesn't change, so they go to that position of the memory where they run. All the others have the whole address, and go to the same place from anywhere:

| with `label` at `0x0025` | words | where it goes | ticks |
|---|---|---|---|
| `JUMP label`, `JC label` | `F025`, `7025` | `0x0025` if it runs in the ROM, `0x1025` in the RAM and `0x8025` in the TRAM | 10 |
| `JUMP TRAM+label` | `B802 A005` | `0x8025` | 25 |
| `JUMP r1` | `A801` | the address in `r1` | 16 |
| `CALL label` | `9025` | `0x0025`: always to the ROM | 16 |
| `CALL TRAM+label` | `B802 9005` | `0x8025` | 25 |
| `CALL r1` | `9801` | the address in `r1` | 16 |
| `RET` | `3800` | the address on the stack | 21 |

`RAM+label` works as `TRAM+label`. There are two kinds of `JUMP`, and the assembler chooses one by the address: up to `0x0FFF`, as any label, the one in the first row, and from `0x1000` on, as `TRAM+label`, the one with two words.

So, in a copy that runs in the TRAM:

- `JUMP label` and `JC label` stay in the copy. Loops and comparisons work there as they were written.
- `CALL label` goes to the ROM. The copy can use the subroutines that are there. For one that is in the copy, write `CALL TRAM+label`.
- `RET` goes back to the memory that called, whichever it was. `CALL` puts the whole address on the stack, which is always in the RAM, so a subroutine doesn't have to know who uses it.
- `LOAD`, `STORE` and `SET` with a label use the one in the ROM, as `CALL`. For the data of the copy, write `TRAM+label`.
- To go on in the ROM, use a register: `SET r1, label` and `JUMP r1`. `JUMP label` would stay in the copy, and `JUMP ROM+label` is the same instruction.
- To go to another memory only if C is on, use `JC` to go to a `JUMP` that goes there.

Here `program` is copied to the timer memory and runs there, and `print` stays in the ROM for both:

```gas
    SET r1, program
copy:
    LOAD r3, r1
    ADD r1, TRAM, r2        # the same position, but in the timer memory
    STORE r3, r2
    ADD r1, 1, r1
    SUB r1, end, r4         # C while there is something left to copy
    JC copy                 # from the ROM to the ROM

    SET r2, SCREEN
    CALL TRAM+program       # from the ROM to the TRAM
    SET r1, done
    CALL print              # from the ROM to the ROM
    HALT

print:                      # writes the text at r1, from the address in r2 on
    LOAD r3, r1
    SUB r3, 1, r4
    JC printed
    STORE r3, r2
    ADD r1, 1, r1
    ADD r2, 1, r2
    JUMP print              # from the ROM to the ROM: it always runs there
printed:
    RET                     # to the TRAM twice, and then to the ROM

done: .asciiz "done"

program:                    # what is copied starts here
    SET r5, 1
again:
    SET r1, TRAM+text       # the text of the copy
    CALL print              # from the TRAM to the ROM
    ADD r5, -1, r5
    JC again                # from the TRAM to the TRAM
    RET                     # from the TRAM to the ROM
text: .asciiz "TRAM "
end:
```

```text
+----------------+
|TRAM TRAM done  |
|                |
+----------------+
```

**Where to copy.** Each word has to keep its position, so it goes to `TRAM` plus its address in the ROM. The position in a jump counts from the start of the device, not from the jump, so if the copy was somewhere else its jumps would still go to the old positions. What you copy can't be longer than the memory, but it can go past its end, as the memory starts again there: with 64 words, position 70 is word 6, also for the jumps. In a timer memory of more than 4096 words, `JUMP label` and `JC label` stay in the same 4096.

**What changes with each memory:**

| it runs in | |
|---|---|
| the ROM | It can't change itself |
| the RAM | It is as fast as in the ROM. The stack is there too, from `RAM+0` up, so the copy has to be out of its way, and of your variables |
| the TRAM | It is a tick slower than in the RAM, and it waits for each page that isn't in the cache. Without a cache, each instruction takes about a whole turn of the memory: the next word goes by while the CPU is still busy with the last one, and it has to wait for it to come around again. With 64 words that is 1.6 seconds, and with 512, almost 13 |
| the screen, the decimal digits, or where there is nothing | It reads 0, which is `HALT`, and stops |

## Programs of parser_ai.py

`assemble()` also takes the instructions of that CPU. Each one is another name:

| there | here |
|---|---|
| `ADDI r1, value, r3` | `ADD r1, value, r3` |
| `SUBI r1, value, r3` | `SUB r1, value, r3` |
| `PULL r1` | `POP r1` |
| `READROM r1, address` | `LOAD r1, address` |
| `READRAM r1, address`, `READRAMA r1, address` | `LOAD r1, RAM+address` |
| `WRITERAM r1, address`, `WRITERAMA r1, address` | `STORE r1, RAM+address` |
| `READTRAM r1, address` | `LOAD r1, TRAM+address` |
| `WRITETRAM r1, address` | `STORE r1, TRAM+address` |
| `PUTCHAR r1, position` | `STORE r1, SCREEN+position` |

Two things are different. The registers have 16 bits instead of 8, so 255 + 1 is 256 and not 0. And after an `ADD`, `JC` jumps if there was a carry, while there it jumped if there wasn't.

## When something goes wrong

The assembler says the line of each error. The ones that need an explanation:

| error | why |
|---|---|
| `5 should be a register` | the arguments are in another order. `MOVE r1, 5` is `SET r1, 5` or `MOVE 5, r1`, and a number has to be in a register to be stored |
| `a number that goes with a register has to be a multiple of 16` | in `LOAD r1, table+r2`, `table` isn't: [add them before](#how-to-write-a-line) |
| `'x' isn't a number, a register or a label` | there is no such label (capital letters count), or something that it doesn't understand, such as `5*2` or `text-1` |
| `there is no instruction loop:SET` | a space is missing after the colon |
| `JC only goes to a label or a number in its own device` | use `JC` to go to a `JUMP` |

If the program assembles but doesn't do what it should, look for these:

- The result is in another register: `ADD r3, r1, r2` changes `r2`, not `r3`.
- Something between the `SUB` and the `JC` changed C.
- The program ran into a subroutine, or into data, as there is no `HALT` or `JUMP` before it.
- It worked the first time but not the second one: something wasn't given a value at the start.
- A `PUSH` without its `POP`, so `RET` went to a wrong address.
- `r0` was used for something else.

To find out where it is, `python demo_cpu.py program.asm --list` shows the address of each line and its words. In game, the yellow row of the panel is the address of the next instruction, so after a `HALT` it has the one that follows it. The blue rows are `r0` to `r7`, from the top down, with the highest bit on the left. With `--spread`, the panel also shows the [three buses](../README.md#cpu-with-its-program-in-memory): each address that the program uses, and what each instruction reads and changes. But that is there just for a tick.

A program can also run in Python, without the game or the circuit, and instruction by instruction:

```python
import sm_blueprint_lib as sm

program = sm.assemble(open("program.asm").read())
cpu = sm.CpuEmulator(program, ram_words=32, tram_words=64, screen=(16, 2))
while cpu.step():
    print(f"{cpu.pc:04X}", cpu.registers, cpu.carry)
print(cpu.text())   # the screen. cpu.ram, cpu.tram and cpu.digits have what is in the other devices
print(cpu.ticks)    # how long it took
```

It starts with zeros everywhere and doesn't count what the CPU waits for the timer memory.

## How each word is coded

This is for programs that change other programs, and for reading the listing.

| bits 15 to 12 | instruction | bits 10 to 8 | bits 7 to 5 | number |
|---|---|---|---|---|
| `0` | `HALT` | | | |
| `1` | `SET`, `MOVE` | result | | bits 7 to 0 |
| `2` | `LOAD` | result | | bits 7 to 0 |
| `3` | `POP`, or `RET` with bit 11 on | result | | |
| `4` | `ADD` | result | first argument | bits 4 to 0 |
| `5` | `SUB` | result | first argument | bits 4 to 0 |
| `6` | `STORE` | | what it stores | bits 4 to 0 |
| `7` | `JC` | | | bits 11 to 0, of the address |
| `8` | `PUSH` | | | bits 10 to 0 |
| `9` | `CALL` | | | bits 10 to 0 |
| `A` | `JUMP` to a register or to another device | | | bits 10 to 0 |
| `B` | the word that goes before a number that doesn't fit | | | its bits 15 to 4, in bits 11 to 0 |
| `F` | `JUMP` to a label | | | bits 11 to 0, of the address |

In `1`, `2`, `4`, `5`, `6`, `8`, `9` and `A`, bit 11 says that there is a register instead of the number: the one in bits 2 to 0. After a word `B`, the instruction only has the last 4 bits of the number. `C`, `D` and `E` stop the CPU, as `HALT` does.

For example, `ADD r4, 5, r4` is `0x4485`. If you add 1 to that word, it adds 6: `CPU test`, of `demo_cpu.py`, does it.
