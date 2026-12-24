"""Checks the Digital Signs and the Lua "data" encoding against data saved by the game.

Run from the repository root: python test_digital_signs.py
"""
import json
import random
from dataclasses import asdict

from src.sm_blueprint_lib import *
from src.sm_blueprint_lib.luadata import _lz4_compress, _lz4_decompress

# Blueprint saved by the game with one sign of each size
GAME_BLUEPRINT = """
{"bodies": [{"childs": [
 {"color": "DF7F01", "controller": {"active": true, "controllers": null,
  "data": "0ExVQQAAAAEFAAAAAgIFAPAAAHRleHQEAAAABWhlbGxvCgCwCHNlbGVjdGVkCAE",
  "id": 228659, "joints": null}, "pos": {"x": 3, "y": -4, "z": 2},
  "shapeId": "4908ecfb-ec05-42c5-a02a-7675ccc3eb19", "xaxis": -1, "zaxis": 2},
 {"color": "DF7F01", "controller": {"active": true, "controllers": null,
  "data": "0ExVQQAAAAEFAAAAAgIFAPEAAHRleHQEAAAACmhlbGxvBQAADwCwCHNlbGVjdGVkCAE",
  "id": 228660, "joints": null}, "pos": {"x": 4, "y": -4, "z": 4},
  "shapeId": "a96232ef-2778-4c23-8a11-7cbc5b1de8b0", "xaxis": -1, "zaxis": 2},
 {"color": "DF7F01", "controller": {"active": true, "controllers": null,
  "data": "0ExVQQAAAAEFAAAAAgIFAPYAAHRleHQEAAAAD2hlbGxvBQAAFACwCHNlbGVjdGVkCAE",
  "id": 228662, "joints": null}, "pos": {"x": 5, "y": -4, "z": 6},
  "shapeId": "46d85e5b-353c-4f06-8fd8-b9ddd3443245", "xaxis": -1, "zaxis": 2}
]}], "version": 4}
"""

# Medium sign where "hola\nmundo" was typed in the game's menu: the game saves a backslash
# and an n (two characters), not a newline
GAME_LINE_BREAK_DATA = "0ExVQQAAAAEFAAAAAgIFAPAGAHRleHQEAAAAC2hvbGFcbm11bmRvEACwCHNlbGVjdGVkCAE"


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def test_game_blueprint():
    original = json.loads(GAME_BLUEPRINT)
    bp = load_blueprint_from_string(GAME_BLUEPRINT)
    signs = bp.bodies[0].childs
    expected = [(SmallDigitalSign, "hello"), (MediumDigitalSign, "hellohello"),
                (LargeDigitalSign, "hellohellohello")]
    for sign, (cls, text) in zip(signs, expected):
        check(type(sign) is cls, f"{type(sign).__name__} should be {cls.__name__}")
        check(sign.text == text and sign.selected == 1, f"{cls.__name__}: {sign.text!r} {sign.selected}")
    # Saving it again gives back exactly the parts the game wrote (the library only adds
    # "joints": null to each part, and "joints" and "multiShapes" at the top level)
    saved = json.loads(dump_string_from_blueprint(bp))
    for child in saved["bodies"][0]["childs"]:
        check(child.pop("joints") is None, "a sign got joints")
    check(saved["bodies"] == original["bodies"], "parts changed on save")

    # The encoder reproduces the game's strings byte for byte
    for child in original["bodies"][0]["childs"]:
        data = child["controller"]["data"]
        check(encode_lua_data(decode_lua_data(data)) == data, f"re-encoding changed {data}")


def test_new_signs():
    small = SmallDigitalSign((0, 0, 0), "DF7F01", "hello")
    check(small.controller.data == "0ExVQQAAAAEFAAAAAgIFAPAAAHRleHQEAAAABWhlbGxvCgCwCHNlbGVjdGVkCAE",
          "a new sign should match the one saved by the game")
    check(small.controller.active is True, "signs are saved active")

    medium = MediumDigitalSign((0, 0, 0), "DF7F01", ("Hola ñandú", 3))
    check((medium.text, medium.selected) == ("Hola ñandú", 3), "tuple controller")
    medium.text = "otro texto"
    check((medium.text, medium.selected) == ("otro texto", 3), "changing the text keeps the style")

    empty = LargeDigitalSign((0, 0, 0), "DF7F01")
    check((empty.text, empty.selected) == ("", 1), "an empty sign has no text and style 1")

    # Text longer than the menu's limit is kept as is (the game shows it with a smaller font)
    for cls, limit in ((SmallDigitalSign, 6), (MediumDigitalSign, 11), (LargeDigitalSign, 18)):
        check(cls.MAX_TEXT_LENGTH == limit, f"{cls.__name__}.MAX_TEXT_LENGTH")
        long_text = "x" * (limit * 2 + 3)
        check(cls((0, 0, 0), "DF7F01", long_text).text == long_text, f"{cls.__name__} changed long text")
    for bad in (0, 9, 2.5):
        try:
            small.selected = bad
        except ValueError:
            pass
        else:
            raise AssertionError(f"selected accepted {bad}")

    # Round trip through a whole blueprint
    bp = Blueprint()
    bp.add([small, medium, empty])
    loaded = load_blueprint_from_string(dump_string_from_blueprint(bp))
    check([(s.text, s.selected) for s in loaded.bodies[0].childs]
          == [("hello", 1), ("otro texto", 3), ("", 1)], "blueprint round trip")


def test_line_breaks():
    # What the game saved re-encodes byte for byte, and a sign with backslash + n matches it
    check(decode_lua_data(GAME_LINE_BREAK_DATA) == {"text": "hola\\nmundo", "selected": 1},
          "game line break data")
    check(encode_lua_data(decode_lua_data(GAME_LINE_BREAK_DATA)) == GAME_LINE_BREAK_DATA,
          "re-encoding changed the game's line break data")
    two_chars = MediumDigitalSign((0, 0, 0), "DF7F01", "hola\\nmundo")
    check(two_chars.controller.data == GAME_LINE_BREAK_DATA, "backslash + n should match the game")
    check(len(two_chars.text) == 11, "backslash + n is two characters")

    # A real newline is kept as one character: the library doesn't convert either form
    one_char = MediumDigitalSign((0, 0, 0), "DF7F01", "hola\nmundo")
    check(one_char.text == "hola\nmundo" and len(one_char.text) == 10, "real newline changed")
    check(one_char.controller.data != GAME_LINE_BREAK_DATA, "the two forms should be stored differently")


def test_lua_values():
    values = [
        None, True, False, 0, -1, 127, 128, -32768, 40000, 2 ** 31 - 1, 0.5, -2.25, 1.0,
        "", "ñ" * 300, LuaJson('{"a": 1}'),
        {"nested": {"list": [1, "two", 3.5], "flag": True}, 7: "seven"},
    ]
    for value in values:
        back = decode_lua_data(encode_lua_data({"v": value}))["v"]
        if isinstance(value, dict):
            value = {"nested": {"list": {1: 1, 2: "two", 3: 3.5}, "flag": True}, 7: "seven"}
        check(back == value and type(back) is type(value) or (type(value) is float and value.is_integer()),
              f"{value!r} came back as {back!r}")
    check(isinstance(decode_lua_data(encode_lua_data(1.0)), int), "whole floats are stored as ints, like the game")


def smallest_lz4(data):
    """The size of the smallest LZ4 block, by trying every match with every length (without the extra bytes that 15
    literals in a row take)."""
    n = len(data)
    rest = [n - at for at in range(n + 1)]  # bytes for what is left from each place on
    for at in range(n - 1, -1, -1):
        rest[at] = rest[at + 1] + 1
        for start in range(at if at <= n - 12 else 0):
            size = 0
            while at + size < n - 5 and data[start + size] == data[at + size]:
                size += 1
                if size > 3:
                    rest[at] = min(rest[at], 3 + (size > 18) + rest[at + size])
    return rest[0] + 1


def test_lz4():
    rng = random.Random(1)
    for _ in range(2000):
        size = rng.choice([0, 1, 5, 12, 13, 20, 64, 300, 5000])
        alphabet = rng.choice([b"a", b"ab", b"abc d", bytes(range(256))])
        data = bytes(rng.choice(alphabet) for _ in range(size))
        check(_lz4_decompress(_lz4_compress(data)) == data, f"LZ4 round trip failed for {data[:20]!r}...")
    # As small as it can be, or a couple of bytes more
    more = []
    for _ in range(100):
        alphabet = rng.choice([b"ab", b"abcd"])
        data = bytes(rng.choice(alphabet) for _ in range(rng.choice([13, 20, 30, 60])))
        more.append(len(_lz4_compress(data)) - smallest_lz4(data))
    check(max(more) <= 3 and sum(more) < 80, f"LZ4 blocks {sum(more)} bytes over the smallest ones, {max(more)} in one")
    words = [bytes(rng.randrange(256) for _ in range(rng.randrange(3, 12))) for _ in range(4)]  # like the texts of pictures
    data = b"".join(rng.choice(words) for _ in range(150))
    check(len(_lz4_compress(data)) <= smallest_lz4(data) + 1, f"{len(_lz4_compress(data))} bytes, not {smallest_lz4(data)}")
    # A piece that repeats within reach (65535 bytes back) and out of it, after a long run
    piece = bytes(rng.randrange(256) for _ in range(600))
    for gap, expected in ((64000, 600), (66000, 1200)):
        data = piece + bytes(gap) + piece + b"12345"
        block = _lz4_compress(data)
        check(_lz4_decompress(block) == data and expected < len(block) < expected + gap // 255 + 30, f"{gap} bytes apart: {len(block)}")


def test_packet_size():
    """The same sizes as the LZ4 library (lz4.org) gives, and 13 bytes more, as in the console of the game."""
    rng = random.Random(4)
    some = lambda letters, count: "".join(rng.choice(letters) for _ in range(count))
    words, piece = [some("abcdefgh", rng.randrange(2, 14)) for _ in range(300)], some("0123456789", 900)
    letters = "abcdefghijklmnopqrstuvwxyz"
    for name, expected, text in (
            ("words", 61971, "".join(rng.choice(words) for _ in range(20000))),
            ("digits", 85623, some("0123456789", 90000)),
            ("runs", 27417, "".join(some("ab", 1) * rng.randrange(1, 3000) + some("abcd", rng.randrange(400)) for _ in range(200))),
            ("a piece that repeats within reach", 67938, piece + some(letters, 64000) + piece + some("xyz", 5000)),
            ("a piece that repeats out of it", 70237, piece + some(letters, 65000) + piece + some("xyz", 5000)),
            ("a single run", 1200, "a" * 300000)):
        check(packet_size(text) == expected, f"{name}: {packet_size(text)} bytes, not {expected}")
    for text in ("", "a", "abcabcabcabc", "a" * 13):
        check(packet_size(text) in range(14, 15 + len(text)), f"{text!r}: {packet_size(text)} bytes")
    bp = Blueprint()
    bp.add([LogicGate((x, 0, 0), "000000") for x in range(2000)])
    text = dump_string_from_blueprint(bp)
    check(packet_size(bp) == packet_size(text) < len(text) / 5, f"a blueprint: {packet_size(bp)} bytes of {len(text)}")


if __name__ == "__main__":
    for test in (test_game_blueprint, test_new_signs, test_line_breaks, test_lua_values, test_lz4, test_packet_size):
        test()
        print(f"{test.__name__}: OK")
    print("ALL OK")
