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

    for cls, limit in ((SmallDigitalSign, 6), (MediumDigitalSign, 11), (LargeDigitalSign, 18)):
        cls((0, 0, 0), "DF7F01", "x" * limit)
        try:
            cls((0, 0, 0), "DF7F01", "x" * (limit + 1))
        except ValueError:
            pass
        else:
            raise AssertionError(f"{cls.__name__} accepted {limit + 1} characters")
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


def test_lz4():
    rng = random.Random(1)
    for _ in range(2000):
        size = rng.choice([0, 1, 5, 12, 13, 20, 64, 300, 5000])
        alphabet = rng.choice([b"a", b"ab", b"abc d", bytes(range(256))])
        data = bytes(rng.choice(alphabet) for _ in range(size))
        check(_lz4_decompress(_lz4_compress(data)) == data, f"LZ4 round trip failed for {data[:20]!r}...")


if __name__ == "__main__":
    for test in (test_game_blueprint, test_new_signs, test_lua_values, test_lz4):
        test()
        print(f"{test.__name__}: OK")
    print("ALL OK")
