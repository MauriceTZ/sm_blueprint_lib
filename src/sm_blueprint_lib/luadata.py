"""Encode and decode the "data" string of scripted parts in Scrap Mechanic blueprints
(e.g. the digital sign): base64 -> LZ4 block -> serialized Lua value.

Format of the serialized value (a bit stream, most significant bit first, numbers big-endian;
see github.com/Scrap-Mods/LuaObject):
    "LUA" + uint32 version (1) + value
    value = uint8 type + payload:
        1 nil      nothing
        2 boolean  1 bit
        3 number   float32
        4 string   uint32 byte length, align to the next byte, UTF-8 bytes
        5 table    uint32 item count, 1 bit "is array";
                   array: uint32 first index, then the values;
                   otherwise: key, value, key, value...
        6/7/8      int32 / int16 / int8
        9 json     like a string, holding JSON text
Strings are the only values aligned to a byte; everything else follows on bit by bit.
Userdata (vectors, colors...) is not supported.

Example:
    decode_lua_data("0ExVQQAAAAEFAAAAAgIFAPAAAHRleHQEAAAABWhlbGxvCgCwCHNlbGVjdGVkCAE")
    -> {'text': 'hello', 'selected': 1}
    encode_lua_data({"text": "hello", "selected": 1}) gives that same string back.
"""
import base64
import struct

__all__ = ["LuaJson", "decode_lua_data", "encode_lua_data"]

NIL, BOOLEAN, NUMBER, STRING, TABLE, INT32, INT16, INT8, JSON = range(1, 10)


class LuaJson(str):
    """A string stored with the json type (9) instead of the string type (4)."""


# ---------------------------------------------------------------------------
# LZ4 block format
# ---------------------------------------------------------------------------

def _lz4_decompress(src: bytes) -> bytes:
    out = bytearray()
    i = 0
    while i < len(src):
        token = src[i]
        i += 1
        length = token >> 4
        if length == 15:
            while True:
                extra = src[i]
                i += 1
                length += extra
                if extra != 255:
                    break
        out += src[i:i + length]
        i += length
        if i >= len(src):
            break  # the last sequence has literals only
        offset = src[i] | src[i + 1] << 8
        i += 2
        if not 0 < offset <= len(out):
            raise ValueError("corrupt LZ4 block")
        length = token & 15
        if length == 15:
            while True:
                extra = src[i]
                i += 1
                length += extra
                if extra != 255:
                    break
        for _ in range(length + 4):  # byte by byte: a match can overlap its own output
            out.append(out[-offset])
    return bytes(out)


def _lz4_length(n: int) -> bytes:
    """Extra length bytes after a nibble of 15."""
    n -= 15
    return b"\xff" * (n // 255) + bytes([n % 255])


def _match_cost(size):
    """Bytes that a match takes: a byte with lengths, 2 for how far back it is, and more for the longer ones."""
    return 3 if size < 19 else 4 + (size - 19) // 255


def _lz4_compress(src: bytes) -> bytes:
    """As small an LZ4 block as there can be, within 0.3%: the texts of signs take most of some blueprints, and the game
    doesn't place one that is too big (see demo_sign_video.py). It respects the rules of a block: the last 5 bytes are
    literals, and the last match starts at least 12 bytes before the end.

    A literal costs a byte, and a match 3, or 4 if it is longer than 18. For each number of bytes spent, one after
    another, it finds how far they can get. Only the furthest place matters, as whatever repeats from an earlier one also
    does from there on. From it, it is best to copy as much as possible, or 18 to save a byte."""
    end, last_start = len(src) - 5, len(src) - 12
    at = spent = 0
    taken = [None]  # for each number of bytes, the match that gets there, (start, length, offset), or None: a literal
    offers = {}     # for some of the next ones, how far they get and that match
    match_end = offset = 0  # the last match found: from any place before its end, the rest of it is a match too
    while at <= last_start or offers:
        if at <= last_start:
            length = max(match_end - at, 3)
            while at + length < end:
                found = src.rfind(src[at:at + length + 1], max(0, at - 0xFFFF), at + length)
                if found < 0:
                    break
                length += 1
                while at + length < end and src[found + length] == src[at + length]:
                    length += 1
                match_end, offset = at + length, at - found
            if match_end - at > 3:
                for size in {min(length, 18), length}:
                    cost = spent + _match_cost(size)
                    offers[cost] = max(offers.get(cost, (0,)), (at + size, (at, size, offset)))
        spent += 1
        furthest, match = offers.pop(spent, (0, None))
        taken.append(match if furthest > at + 1 else None)
        at = max(at + 1, furthest)
    matches = []
    while spent > 0:
        match = taken[spent]
        if match:
            matches.append(match)
        spent -= _match_cost(match[1]) if match else 1
    out, done = bytearray(), 0
    for start, size, offset in matches[::-1] + [(len(src), 0, 0)]:  # the last sequence has literals only
        literals = src[done:start]
        out.append(min(len(literals), 15) << 4 | min(max(size - 4, 0), 15))
        if len(literals) >= 15:
            out += _lz4_length(len(literals))
        out += literals
        if size:
            out += struct.pack("<H", offset)
        if size >= 19:
            out += _lz4_length(size - 4)
        done = start + size
    return bytes(out)


# ---------------------------------------------------------------------------
# Bit stream (most significant bit first)
# ---------------------------------------------------------------------------

class _BitReader:
    def __init__(self, data: bytes):
        self.data, self.bit = data, 0

    def bits(self, count: int) -> int:
        value = 0
        for _ in range(count):
            byte = self.data[self.bit >> 3]
            value = value << 1 | (byte >> (7 - (self.bit & 7)) & 1)
            self.bit += 1
        return value

    def align(self):
        self.bit = (self.bit + 7) & ~7

    def raw(self, count: int) -> bytes:
        """`count` bytes, from the start of a byte (align() first)."""
        start = self.bit >> 3
        if start + count > len(self.data):
            raise IndexError("the data ends in the middle of a string")
        self.bit += 8 * count
        return bytes(self.data[start:start + count])


class _BitWriter:
    def __init__(self):
        self.value, self.size = 0, 0  # the bits so far, as one number, and how many

    def bits(self, value: int, count: int):
        self.value = self.value << count | value & ((1 << count) - 1)
        self.size += count

    def align(self):
        self.bits(0, -self.size % 8)

    def raw(self, data: bytes):
        self.bits(int.from_bytes(data, "big"), 8 * len(data))

    def getvalue(self) -> bytes:
        self.align()
        return self.value.to_bytes(self.size // 8, "big")


# ---------------------------------------------------------------------------
# Lua values
# ---------------------------------------------------------------------------

def _read_value(reader: _BitReader):
    kind = reader.bits(8)
    if kind == NIL:
        return None
    if kind == BOOLEAN:
        return bool(reader.bits(1))
    if kind == NUMBER:
        return struct.unpack(">f", reader.bits(32).to_bytes(4, "big"))[0]
    if kind in (STRING, JSON):
        size = reader.bits(32)
        reader.align()
        text = reader.raw(size).decode("utf-8")
        return LuaJson(text) if kind == JSON else text
    if kind == TABLE:
        count = reader.bits(32)
        if reader.bits(1):  # array
            reader.bits(32)  # first index
            return [_read_value(reader) for _ in range(count)]
        table = {}
        for _ in range(count):
            key = _read_value(reader)
            table[key] = _read_value(reader)
        return table
    if kind in (INT32, INT16, INT8):
        size = {INT32: 32, INT16: 16, INT8: 8}[kind]
        value = reader.bits(size)
        return value - (1 << size) if value >> (size - 1) else value
    raise ValueError(f"unsupported Lua data type {kind} (userdata such as vectors is not supported)")


def _write_value(writer: _BitWriter, value):
    if value is None:
        writer.bits(NIL, 8)
    elif isinstance(value, bool):
        writer.bits(BOOLEAN, 8)
        writer.bits(int(value), 1)
    elif isinstance(value, (int, float)):
        # Lua has a single number type: the game stores whole numbers in the smallest integer
        # type that fits (1.0 becomes an int8) and anything else as a 32-bit float
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        if isinstance(value, int):
            for kind, size in ((INT8, 8), (INT16, 16), (INT32, 32)):
                if -(1 << (size - 1)) <= value < 1 << (size - 1):
                    writer.bits(kind, 8)
                    writer.bits(value & ((1 << size) - 1), size)
                    return
        writer.bits(NUMBER, 8)
        writer.bits(int.from_bytes(struct.pack(">f", value), "big"), 32)
    elif isinstance(value, str):
        data = value.encode("utf-8")
        writer.bits(JSON if isinstance(value, LuaJson) else STRING, 8)
        writer.bits(len(data), 32)
        writer.align()
        writer.raw(data)
    elif isinstance(value, (list, tuple)):
        # Lua arrays start at 1; written as a table with integer keys
        _write_value(writer, {i + 1: item for i, item in enumerate(value)})
    elif isinstance(value, dict):
        writer.bits(TABLE, 8)
        writer.bits(len(value), 32)
        writer.bits(0, 1)  # not an array: key/value pairs
        for key, item in value.items():
            _write_value(writer, key)
            _write_value(writer, item)
    else:
        raise TypeError(f"can't store {type(value).__name__} as Lua data")


def decode_lua_data(text: str):
    """Python value (dict, list, str, int, float, bool or None) of a blueprint "data" string."""
    raw = base64.b64decode(text + "=" * (-len(text) % 4))
    reader = _BitReader(_lz4_decompress(raw))
    if reader.raw(3) != b"LUA":
        raise ValueError("not Lua data (missing 'LUA' header)")
    version = reader.bits(32)
    if version != 1:
        raise ValueError(f"unknown Lua data version {version}")
    return _read_value(reader)


def encode_lua_data(value) -> str:
    """Blueprint "data" string for a Python value. Dict order is kept; base64 without padding,
    as the game writes it."""
    writer = _BitWriter()
    writer.raw(b"LUA")
    writer.bits(1, 32)
    _write_value(writer, value)
    return base64.b64encode(_lz4_compress(writer.getvalue())).decode("ascii").rstrip("=")
