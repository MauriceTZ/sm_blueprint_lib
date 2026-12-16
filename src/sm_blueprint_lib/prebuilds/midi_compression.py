"""Pattern compression for midi_converter.

Songs repeat themselves (drum loops, choruses, riffs). Instead of one Timer per event tick,
every passage that repeats is stored once as its own Timer chain (a "pattern") and started
from each place where it plays, like the patterns of a tracker module.

Why this keeps the timing exact:
- A note latch is an XOR fed back into itself, so each pulse just flips it (addition mod 2).
  The final sound only depends on every (note, tick) toggle arriving exactly once, not on
  which chain sends it. Chains can therefore run in parallel and be combined freely.
- Every part adds a known delay, so a pattern that needs L ticks to "warm up" is simply
  started L ticks early (its `lead`).

Patterns are found with Re-Pair (grammar compression, same family as LZ/Zip) over the
sequence of "frames" (all toggles that share the same exact time), using the unrounded time
between frames. That way a bar that repeats in the music also repeats here, even if rounding
to 40 Hz would make its copies differ by one tick. Each pattern is rounded to whole ticks
once, so a played toggle can differ from the uncompressed schedule by about one tick.

This module only plans; midi_converter.build_midi_player() turns the plan into parts.
"""
import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field

# A Timer delays at most 59 s + 40 ticks, plus 1 tick of its own
MAX_TIMER_GAP = 59 * 40 + 40 + 1
# A Timer accepts a single input, so the callers of a pattern reach it through OR gates.
# The last of those ORs is the pattern's head: it fires the pattern's first tap itself (a gate
# delays 1 tick, the same as a Timer set to 0), then feeds the rest of the chain. One OR takes
# up to ENTRY_CAPACITY callers (the game allows 255 inputs per gate).
ENTRY_CAPACITY = 250


class CompressionError(Exception):
    pass


@dataclass
class Tap:
    """A Timer of a chain that does something when the pulse reaches it."""
    notes: list[tuple[int, int]] = field(default_factory=list)  # (channel, note) latches to toggle
    calls: list[int] = field(default_factory=list)              # patterns to start


@dataclass
class Pattern:
    # Times are relative to the pattern's zero (its first toggle); the head is the earliest tap
    taps: dict[int, Tap]
    events: list[tuple[int, int, int, int]]  # (tick, channel, note, frame index) it plays
    duration: float                     # exact length in game ticks (to place what follows)
    length: int                         # frames it covers
    warmup: int                         # ticks between the head firing and the pattern's zero
    error: tuple[float, float]          # min/max of (whole-tick offset - exact offset) of its toggles
    callers: int = 0
    # OR levels between the callers and the rest of the chain: 0 with a single caller (the
    # head is a Timer set to 0), 1 with up to ENTRY_CAPACITY callers (the head is that OR),
    # 2 with more (several ORs merged by the head OR)
    entry_depth: int = 1

    @property
    def lead(self) -> int:
        """How many ticks before its zero a caller's tap must fire to start this pattern."""
        # caller tap -> [first-level ORs] -> head (OR, or Timer set to 0) fires `warmup` ticks before zero
        return self.warmup + max(1, self.entry_depth)

    def entry_gates(self, capacity: int) -> int:
        if self.entry_depth == 2:
            return math.ceil(self.callers / capacity) + 1
        return self.entry_depth


@dataclass
class CompressionPlan:
    patterns: dict[int, Pattern]
    mains: list[dict[int, Tap]]   # one chain per stream, times in schedule ticks
    streams: list[list[int]]      # channels of each stream
    shift: int                    # the whole song plays this many ticks later than the schedule
    events: list[tuple[int, int, int]]  # what the circuit plays, in schedule ticks
    timer_count: int
    entry_count: int
    max_deviation: int            # worst difference, in ticks, against the uncompressed schedule
    entry_capacity: int           # callers per entry OR


# ---------------------------------------------------------------------------
# Grammar
# ---------------------------------------------------------------------------

def _repair(seq: list[int], first_rule_id: int) -> tuple[list[int], dict[int, list[int]]]:
    """Re-Pair: repeatedly replace the most frequent pair of neighbours with a new rule."""
    rules: dict[int, list[int]] = {}
    next_id = first_rule_id
    while True:
        counts = Counter()
        last_seen = {}
        for i, pair in enumerate(zip(seq, seq[1:])):
            # Overlapping occurrences (as in "a a a") can't all be replaced
            if last_seen.get(pair, -2) == i - 1:
                continue
            last_seen[pair] = i
            counts[pair] += 1
        if not counts:
            break
        pair, count = counts.most_common(1)[0]
        if count < 2:
            break
        out, i = [], 0
        while i < len(seq):
            if i + 1 < len(seq) and (seq[i], seq[i + 1]) == pair:
                out.append(next_id)
                i += 2
            else:
                out.append(seq[i])
                i += 1
        rules[next_id] = list(pair)
        seq = out
        next_id += 1
    return seq, rules


def _children_first(roots, rules) -> list[int]:
    """Rules reachable from `roots`, each one after every rule it uses (no recursion)."""
    order, state = [], {}
    for root in roots:
        if root not in rules or root in state:
            continue
        stack = [(root, False)]
        while stack:
            rule, expanded = stack.pop()
            if expanded:
                order.append(rule)
                continue
            if rule in state:
                continue
            state[rule] = True
            stack.append((rule, True))
            stack.extend((s, False) for s in rules[rule] if s in rules and s not in state)
    return order


def _simplify(seq: list[int], rules: dict[int, list[int]], max_depth: int):
    """Limit how deeply patterns call each other and drop patterns that don't save parts."""
    # 1) Depth limit: every level rounds to whole ticks again, which adds timing error.
    #    Bodies are fixed children first, so a child is never deeper than max_depth.
    depth = {}
    for rule in _children_first(list(rules), rules):
        body = rules[rule]
        while True:
            deepest = max((depth[s] for s in body if s in rules), default=0)
            if deepest < max_depth:
                break
            # Write the deepest sub-patterns out here; other users keep calling them
            body = [x for s in body for x in (rules[s] if s in rules and depth[s] == deepest else [s])]
        rules[rule] = body
        depth[rule] = deepest + 1

    # 2) A pattern costs its own taps plus one tap per call: keep it only if that is
    #    cheaper than writing its body out wherever it is used. Going children first, a
    #    dropped pattern makes its parent longer (and more worth keeping), so small Re-Pair
    #    pairs merge into bigger patterns. Counts are updated without rewriting bodies.
    TOP = -1
    occurrences = {TOP: Counter(seq), **{r: Counter(body) for r, body in rules.items()}}
    users = defaultdict(set)
    for parent, counts in occurrences.items():
        for child in counts:
            if child in rules:
                users[child].add(parent)
    length = {r: len(body) for r, body in rules.items()}
    uses = Counter()
    for counts in occurrences.values():
        uses.update({c: n for c, n in counts.items() if c in rules})
    dropped = set()
    for rule in _children_first(list(rules), rules):
        k, m = length[rule], uses[rule]
        if k * m > k + m + 1:
            continue
        dropped.add(rule)
        inner = occurrences[rule]
        for parent in users.pop(rule, ()):
            count = occurrences[parent].pop(rule)
            if parent != TOP:
                length[parent] += count * (k - 1)
            for child, n in inner.items():
                occurrences[parent][child] += count * n
                if child in rules:
                    users[child].add(parent)
                    uses[child] += count * n
        for child, n in inner.items():
            if child in rules:
                uses[child] -= n
                users[child].discard(rule)

    expanded = {}
    for rule in _children_first(list(dropped), {r: rules[r] for r in dropped}):
        expanded[rule] = [x for s in rules[rule] for x in expanded.get(s, [s])]
    seq = [x for s in seq for x in expanded.get(s, [s])]
    rules = {r: [x for s in body for x in expanded.get(s, [s])]
             for r, body in rules.items() if r not in dropped}
    return seq, rules


# ---------------------------------------------------------------------------
# Planning
# ---------------------------------------------------------------------------

def _frames(events, times, channels):
    """Group the events of some channels into frames: toggles that share the exact same time."""
    by_time = defaultdict(list)
    for (tick, chan, note), real in zip(events, times):
        if chan in channels:
            by_time[real].append((chan, note))
    frame_times = sorted(by_time)
    frames = []
    for i, real in enumerate(frame_times):
        gap = frame_times[i + 1] - real if i + 1 < len(frame_times) else 0.0
        # Rounded so float noise doesn't hide a repetition
        frames.append((tuple(sorted(by_time[real])), round(gap, 6)))
    return frame_times, frames


def _chain_timers(tap_times: list[int], input_time: int) -> int:
    """Timers needed for a chain whose input pulse arrives at input_time."""
    total, previous = 0, input_time
    for t in tap_times:
        total += max(1, math.ceil((t - previous) / MAX_TIMER_GAP))
        previous = t
    return total


def _entry_depth(callers: int, capacity: int) -> int:
    if callers <= 1:
        return 0
    if callers <= capacity:
        return 1
    if callers <= capacity * capacity:
        return 2
    raise CompressionError("pattern has too many callers")


def _grammar(schedule, channels, cache):
    """Frames of some channels and their Re-Pair grammar (cached: it is the slow part)."""
    key = tuple(channels)
    if key not in cache:
        frame_times, frames = _frames(schedule.events, schedule.event_times, set(channels))
        token_ids = {}
        seq = [token_ids.setdefault(f, len(token_ids)) for f in frames]
        tokens = list(token_ids)
        top, rules = _repair(seq, len(tokens))
        cache[key] = (frame_times, tokens, top, rules)
    return cache[key]


def _plan_streams(schedule, streams, max_depth, entry_capacity, cache):
    patterns: dict[int, Pattern] = {}
    stream_data = []
    for index, channels in enumerate(streams):
        frame_times, tokens, top, rules = _grammar(schedule, channels, cache)
        top, rules = _simplify(list(top), {r: list(b) for r, b in rules.items()}, max_depth)
        # Rule ids must be unique across streams; literal tokens stay below `offset`
        base = index * 10 ** 7
        offset = base + len(tokens)
        remap = {r: base + r for r in rules}
        top = [remap.get(sym, sym) for sym in top]
        rules = {remap[r]: [remap.get(sym, sym) for sym in body] for r, body in rules.items()}
        stream_data.append((frame_times, tokens, top, rules, offset))

    # Count callers of every rule (needed for their lead)
    callers = Counter()
    for _, _, top, rules, offset in stream_data:
        for body in [top, *rules.values()]:
            callers.update(s for s in body if s >= offset)

    def realize(rule, tokens, rules, offset):
        if rule in patterns:
            return patterns[rule]
        occupied = defaultdict(set)
        evs, taps = [], defaultdict(Tap)
        rel, length = 0.0, 0
        low, high = math.inf, -math.inf
        for sym in rules[rule]:
            if sym < offset:
                at = math.floor(rel + 0.5)
                notes, gap = tokens[sym]
                for key in notes:
                    t = at
                    while t in occupied[key]:  # re-attack inside the frame
                        t += 1
                    occupied[key].add(t)
                    evs.append((t, *key, length))
                    taps[t].notes.append(key)
                low, high = min(low, at - rel), max(high, at - rel)
                rel += gap
                length += 1
            else:
                sub = realize(sym, tokens, rules, offset)
                # Pick the whole tick that keeps the sub-pattern's rounding error centred
                at = math.floor(rel - (sub.error[0] + sub.error[1]) / 2 + 0.5)
                for extra in (0, 1, -1, 2, -2):
                    if not any(at + extra + t in occupied[(c, n)] for t, c, n, _ in sub.events):
                        break
                else:
                    raise CompressionError("pattern overlaps itself")
                at += extra
                for t, c, n, f in sub.events:
                    occupied[(c, n)].add(at + t)
                    evs.append((at + t, c, n, length + f))
                taps[at - sub.lead].calls.append(sym)
                low = min(low, at - rel + sub.error[0])
                high = max(high, at - rel + sub.error[1])
                rel += sub.duration
                length += sub.length
        warmup = max(0, -min(taps))
        pattern = Pattern(dict(taps), evs, rel, length, warmup, (low, high), callers[rule],
                          _entry_depth(callers[rule], entry_capacity))
        patterns[rule] = pattern
        return pattern

    mains, played = [], []
    for frame_times, tokens, top, rules, offset in stream_data:
        # Children first, so realize() never recurses deeply
        for rule in _children_first([s for s in top if s >= offset], rules):
            realize(rule, tokens, rules, offset)
        occupied = defaultdict(set)
        taps = defaultdict(Tap)
        position = 0
        for sym in top:
            start = math.floor(frame_times[position])
            if sym < offset:
                for key in tokens[sym][0]:
                    t = start
                    while t in occupied[key]:
                        t += 1
                    occupied[key].add(t)
                    played.append((t, *key))
                    taps[t].notes.append(key)
                position += 1
            else:
                pattern = realize(sym, tokens, rules, offset)
                # The plain schedule rounds times down, so aim half a tick early
                start = math.floor(frame_times[position] - 0.5 - (pattern.error[0] + pattern.error[1]) / 2 + 0.5)
                # Of the nearby starts that don't collide, take the one closest to the plain
                # schedule (each toggle rounded down from its exact time)
                best = None
                for extra in (0, 1, -1, 2, -2):
                    s = start + extra
                    if any(s + t in occupied[(c, n)] for t, c, n, _ in pattern.events):
                        continue
                    error = max(abs(s + t - math.floor(frame_times[position + f]))
                                for t, _, _, f in pattern.events)
                    if best is None or error < best[0]:
                        best = (error, s)
                if best is None:
                    raise CompressionError("could not place a pattern without overlapping toggles")
                start = best[1]
                for t, c, n, _ in pattern.events:
                    occupied[(c, n)].add(start + t)
                    played.append((start + t, c, n))
                taps[start - pattern.lead].calls.append(sym)
                position += pattern.length
        mains.append(dict(taps))

    shift = max(0, -min(t for taps in mains for t in taps))
    timer_count = sum(_chain_timers(sorted(taps), -1 - shift) for taps in mains)
    # When the head is an entry OR, the chain needs one Timer less
    timer_count += sum(_chain_timers(sorted(t + p.warmup for t in p.taps), -1) - (p.entry_depth > 0)
                       for p in patterns.values())
    entry_count = sum(p.entry_gates(entry_capacity) for p in patterns.values())

    # Compare with the uncompressed schedule. Toggles of the same note are interchangeable,
    # so pair them in time order.
    expected, actual = defaultdict(list), defaultdict(list)
    for t, c, n in schedule.events:
        expected[(c, n)].append(t)
    for t, c, n in played:
        actual[(c, n)].append(t)
    max_deviation = 0
    for key, ticks in expected.items():
        got = sorted(actual[key])
        if len(got) != len(ticks) or len(set(got)) != len(got):
            raise CompressionError(f"toggles of {key} were lost or collided")
        max_deviation = max([max_deviation] + [abs(a - b) for a, b in zip(got, ticks)])

    return CompressionPlan(patterns, mains, [list(s) for s in streams], shift, sorted(played),
                           timer_count, entry_count, max_deviation, entry_capacity)


def plan_compression(schedule, *, max_deviation: int = 2,
                     entry_capacity: int | None = None) -> CompressionPlan | None:
    """Find the cheapest pattern layout for a MidiSchedule.

    Tries one stream with every channel, one stream per channel and a mix (channels that
    compress well get their own stream), each with several limits on how deeply patterns
    may call each other. Only layouts whose toggles stay within max_deviation ticks of the
    uncompressed schedule are kept. Returns None if nothing beats the plain Timer chain.
    """
    if not schedule.events:
        return None
    if entry_capacity is None:
        entry_capacity = ENTRY_CAPACITY
    channels = schedule.channels
    cache = {}
    depths = (2, 3, 4, 6, 1000)

    def best_of(candidates):
        best = None
        for streams in candidates:
            for depth in depths:
                try:
                    plan = _plan_streams(schedule, streams, depth, entry_capacity, cache)
                except CompressionError:
                    continue
                if plan.max_deviation > max_deviation:
                    continue
                if best is None or plan.timer_count + plan.entry_count < best.timer_count + best.entry_count:
                    best = plan
        return best

    candidates = [[channels]]
    if len(channels) > 1:
        candidates.append([[c] for c in channels])
        # Mixed: channels that compress well alone get their own stream, the rest share one
        alone, rest = [], []
        for c in channels:
            single = best_of([[[c]]])
            frames = len({t for t, ch, _ in schedule.events if ch == c})
            (alone if single and single.timer_count < 0.8 * frames else rest).append(c)
        if alone and rest:
            candidates.append([[c] for c in alone] + [rest])
    best = best_of(candidates)

    linear_timers = _chain_timers(sorted({t for t, _, _ in schedule.events} | {0}), -1)
    if best is None or best.timer_count + best.entry_count >= linear_timers:
        return None
    return best
