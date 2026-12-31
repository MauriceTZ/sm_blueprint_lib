"""Checks that the library works when it is installed with pip. Everything in this repository runs from its root, where
an import that only works here, or a package that pyproject.toml doesn't declare, goes unnoticed.

Run from the repository root:  python test_pip_install.py

It installs the library in a new environment, so it needs Internet, and uses it from another folder.
"""
import os
import pathlib
import subprocess
import sys
import tempfile
import venv

USE = """
import os
import sm_blueprint_lib as sm

folder = os.path.dirname(sm.__file__)
assert "site-packages" in folder, folder
assert os.path.exists(os.path.join(folder, "icon.png")), "icon.png is missing"
assert os.path.exists(os.path.join(folder, "prebuilds", "screens", "lcd_font.ttf")), "lcd_font.ttf is missing"

bp = sm.Blueprint()
gate, timer = sm.LogicGate((0, 0, 0), "FF0000", 0), sm.Timer((1, 0, 0), "00FF00", (1, 0))
block = sm.ConcreteBlock1((2, 0, 0), "FFFFFF", (1, 1, 1))
assert isinstance(block, sm.BaseBoundablePart), "the blocks come from another copy of the library"
sm.connect(gate, timer)
bp.add(gate, timer, block)
assert len(list(sm.load_blueprint_from_string(sm.dump_string_from_blueprint(bp)).all_parts())) == 3

try:
    sm.preview(bp)
except ImportError as error:
    assert "sm_blueprint_lib[preview]" in str(error), error
else:
    raise AssertionError("the preview opened without its packages")
print("ALL OK")
"""

if __name__ == "__main__":
    root = pathlib.Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory() as folder:
        folder = pathlib.Path(folder)
        venv.create(folder / "environment", with_pip=True)
        python = folder / "environment" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        environment = {name: value for name, value in os.environ.items() if name != "PYTHONPATH"}
        subprocess.run([python, "-m", "pip", "install", "--quiet", root], check=True, env=environment)
        subprocess.run([python, "-m", "pip", "list"], check=True, env=environment)
        sys.exit(subprocess.run([python, "-c", USE], cwd=folder, env=environment).returncode)
