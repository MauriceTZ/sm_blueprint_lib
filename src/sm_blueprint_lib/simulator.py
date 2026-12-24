"""Tick-level logic simulator for blueprints.

Runs the Logic Gates and Timers of a blueprint so a generated circuit can be checked
without opening Scrap Mechanic.

Timing model (the same one the prebuilds assume):
- A Logic Gate outputs, at tick t + 1, the result of its inputs at tick t.
- A Timer set to (s, k) outputs, at tick t + s*40 + k + 1, its input at tick t. It is a
  delay line: several pulses can travel through it at once. The game only lets a Timer have
  one input, so a blueprint whose Timer has more is rejected with a ValueError.
- The game removes connections that go both ways between two parts (A -> B and B -> A), so a
  blueprint with them is rejected with a ValueError too. A part wired to itself is fine, and so
  is a loop of 3 or more parts.
- A gate with no inputs is off.
- Any other part with outputs (Button, Switch, ...) is an external input: it stays off
  unless it is driven with set_input() / press().
- Parts without outputs (Totebot heads, lights, ...) are not simulated; watch the part
  that drives them instead.
- Parts start in the state saved in the blueprint (`active`). The game doesn't when the lift
  places it: every part starts off, so an XOR gate wired to itself forgets what it was saved
  with, and a NOR gate takes a tick to turn on. placed=True starts like that.
- The first time the game loads a blueprint, its gates don't start working all at once, but one
  by one and in any order: until then they stay as they are, whatever their inputs. load_ticks
  simulates it: each part starts at a random tick up to that one (seed picks another order).

Example:
    sim = LogicSimulator(bp)
    sim.press(button, tick=10)
    history = sim.run(until=500, watch=[gate])
    # history[gate.controller.id] -> [(tick, True), (tick, False), ...]
"""
import heapq
import json
import random
from collections import defaultdict
from typing import Any, Iterable

from .blueprint import Blueprint
from .constants import SHAPEID, TICKS_PER_SECOND
from .utils import dump_string_from_blueprint

__all__ = ["LogicSimulator"]

# Logic Gate modes: 0 AND, 1 OR, 2 XOR, 3 NAND, 4 NOR, 5 XNOR.
# Each function receives (inputs that are on, total inputs), with total > 0.
_GATE_MODES = {
    0: lambda on, total: on == total,
    1: lambda on, total: on > 0,
    2: lambda on, total: on % 2 == 1,
    3: lambda on, total: on < total,
    4: lambda on, total: on == 0,
    5: lambda on, total: on % 2 == 0,
}
_GATE, _TIMER, _INPUT, _OTHER = range(4)


def _part_id(part: Any) -> int:
    return part if isinstance(part, int) else part.controller.id


class LogicSimulator:
    def __init__(self, blueprint: Blueprint | str | dict, placed: bool = False, load_ticks: int = 0, seed: int = 0):
        if isinstance(blueprint, Blueprint):
            blueprint = dump_string_from_blueprint(blueprint)
        if isinstance(blueprint, str):
            blueprint = json.loads(blueprint)

        self.kind: dict[int, int] = {}
        self.mode: dict[int, int] = {}
        self.delay: dict[int, int] = {}
        self.out: dict[int, bool] = {}
        self.children: dict[int, list[int]] = defaultdict(list)
        self.parents: dict[int, list[int]] = defaultdict(list)

        for body in blueprint.get("bodies") or []:
            for child in body.get("childs") or []:
                controller = child.get("controller")
                if not controller or "id" not in controller:
                    continue
                pid = controller["id"]
                targets = [c["id"] for c in controller.get("controllers") or []]
                if child["shapeId"] == SHAPEID.Logic_Gate:
                    self.kind[pid] = _GATE
                    self.mode[pid] = controller["mode"]
                elif child["shapeId"] == SHAPEID.Timer:
                    self.kind[pid] = _TIMER
                    self.delay[pid] = controller["seconds"] * TICKS_PER_SECOND + controller["ticks"] + 1
                elif targets:
                    self.kind[pid] = _INPUT
                else:
                    self.kind[pid] = _OTHER
                self.out[pid] = bool(controller.get("active", False)) and not placed
                for target in targets:
                    self.children[pid].append(target)
                    self.parents[target].append(pid)

        crowded = [pid for pid, kind in self.kind.items() if kind == _TIMER and len(self.parents[pid]) > 1]
        if crowded:
            raise ValueError(f"{len(crowded)} Timer(s) have more than one input (ids {crowded[:5]}); "
                             "Scrap Mechanic only allows one. Merge the signals with an OR gate first.")
        links = {(pid, target) for pid, targets in self.children.items() for target in targets}
        both_ways = sorted((a, b) for a, b in links if a < b and (b, a) in links)
        if both_ways:
            raise ValueError(f"{len(both_ways)} pair(s) of parts are connected both ways (ids {both_ways[:5]}); "
                             "Scrap Mechanic removes those connections. Put another part in the loop.")

        self.tick = 0
        self._pending: dict[int, dict[int, bool]] = {}
        self._ticks: list[int] = []
        self._timer_input: dict[int, bool] = {}

        # Let every gate and timer settle from its initial state (e.g. a NAND with
        # its inputs off turns on at tick 1), once it starts working
        self._starts: dict[int, int] = {}
        self._starting: dict[int, list[int]] = defaultdict(list)
        order = random.Random(seed)
        for pid, kind in self.kind.items():
            if kind in (_GATE, _TIMER):
                start = self._starts[pid] = order.randint(0, load_ticks)
                self._starting[start].append(pid)
        for pid in self._starting.pop(0, []):
            self._evaluate(pid, 0)
        for tick in self._starting:
            self._at(tick)

    # -- driving inputs ------------------------------------------------------

    def set_input(self, part: Any, value: bool, tick: int):
        """Force the output of an input part (Button, Switch, ...) from `tick` on."""
        self._schedule(tick, _part_id(part), bool(value))

    def press(self, part: Any, tick: int, duration: int = 1):
        """Press a button at `tick` and release it `duration` ticks later."""
        self.set_input(part, True, tick)
        self.set_input(part, False, tick + duration)

    # -- running -------------------------------------------------------------

    def run(self, until: int | None = None, watch: Iterable[Any] = ()) -> dict[int, list[tuple[int, bool]]]:
        """Advance the simulation until nothing changes anymore, or until tick `until`.

        Circuits that never settle (clocks, oscillators) need `until`.
        Returns, for every watched part id, the list of (tick, new_value) changes.
        """
        watched = {_part_id(p) for p in watch}
        history = {pid: [] for pid in watched}
        while self._ticks:
            t = self._ticks[0]
            if until is not None and t > until:
                break
            heapq.heappop(self._ticks)
            changes = self._pending.pop(t)
            changed = []
            for pid, value in changes.items():
                if self.out.get(pid) != value:
                    self.out[pid] = value
                    changed.append(pid)
                    if pid in watched:
                        history[pid].append((t, value))
            affected = {child for pid in changed for child in self.children[pid]}
            affected.update(self._starting.pop(t, []))
            for pid in affected:
                self._evaluate(pid, t)
            self.tick = t
        return history

    # -- internals -----------------------------------------------------------

    def _at(self, tick: int) -> dict[int, bool]:
        """The changes of a tick, which will be simulated."""
        if tick not in self._pending:
            self._pending[tick] = {}
            heapq.heappush(self._ticks, tick)
        return self._pending[tick]

    def _schedule(self, tick: int, pid: int, value: bool):
        self._at(tick)[pid] = value

    def _evaluate(self, pid: int, t: int):
        if t < self._starts.get(pid, 0):
            return
        kind = self.kind.get(pid)
        inputs = self.parents[pid]
        if kind == _GATE:
            on = sum(self.out.get(p, False) for p in inputs)
            value = bool(inputs) and _GATE_MODES[self.mode[pid]](on, len(inputs))
            # Only this evaluation decides the gate's value at t + 1, so drop anything
            # scheduled earlier for that tick (e.g. by the initial settling)
            if value != self.out[pid]:
                self._schedule(t + 1, pid, value)
            elif t + 1 in self._pending:
                self._pending[t + 1].pop(pid, None)
        elif kind == _TIMER:
            value = any(self.out.get(p, False) for p in inputs)
            if value != self._timer_input.get(pid, False):
                self._timer_input[pid] = value
                self._schedule(t + self.delay[pid], pid, value)
