"""What the Python half of both converters has in common. They run the library's own code in the browser, with Pyodide.

worker.js imports midi.py or video.py and calls their functions, the ones with @answer. They get and give plain values,
and read and write files where they are told, so test_web.py runs them with normal Python too.
build.py puts these files next to the library's folder.
"""
import contextlib
import functools
import io
import json
import os
import sys
import traceback
import types
import uuid
import zipfile
from collections import Counter

# The library's own __init__ files import everything. With these empty packages in their place, only what a converter
# uses is imported, so its page starts sooner and needs fewer packages.
for name in ("sm_blueprint_lib", "sm_blueprint_lib.prebuilds"):
    package = types.ModuleType(name)
    package.__path__ = [os.path.join(os.path.dirname(os.path.abspath(__file__)), *name.split("."))]
    sys.modules[name] = package
# The parts keep their size in a vec3 for the preview, and nobody reads it here
sys.modules["glm"] = types.ModuleType("glm")
sys.modules["glm"].vec3 = lambda *size: size

try:
    from screen import tell  # from worker.js: shows a text on the screen of the page while a function works
except ImportError:
    def tell(text):
        pass

SITE = "https://mauricetz.github.io/sm_blueprint_lib"


class Problem(Exception):
    """Something that the person can understand and solve."""


def answer(function):
    """Makes `function` answer with JSON: what it returns, what was printed and, if it fails, why."""
    @functools.wraps(function)
    def answered(*args):
        log, result = io.StringIO(), {}
        with contextlib.redirect_stdout(log):
            try:
                result = function(*args)
            except Problem as problem:
                result = {"problem": str(problem)}
            except MemoryError:
                result = {"problem": "It needs more memory than your browser has. "
                                     "Try with something shorter or smaller."}
            except Exception:
                result = {"problem": "The converter failed with this file, and it shouldn't.", "bug": True}
                traceback.print_exc(file=log)
        return json.dumps({**result, "log": log.getvalue()})
    return answered


def parts_of(blueprint):
    """How many parts of each kind a blueprint has."""
    return Counter(type(part).__name__ for part in blueprint.all_parts())


def packer(description, kind=""):
    """The function pack() of a converter: `description` is the one of its blueprints."""
    @answer
    def pack(blueprint, name, icon, output):
        """Leave in `output` a .zip with the blueprint's folder, as the game keeps them. icon: a PNG file.

        The same name always gets the same folder. The game only finds new folders when it starts, but it reads the
        blueprint every time it places it, so one that is converted again replaces the one before without starting the
        game again."""
        folder = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{SITE}/{kind}{name}"))
        about = {"description": description, "localId": folder, "name": name, "type": "Blueprint", "version": 0}
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as file:
            file.write(blueprint, f"{folder}/blueprint.json")
            file.write(icon, f"{folder}/icon.png")
            file.writestr(f"{folder}/description.json", json.dumps(about, indent=4))
        return {"folder": folder}
    return pack
