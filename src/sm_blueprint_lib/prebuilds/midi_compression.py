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
sequence of "frames" (toggles that happen together). Repeats are matched in one of three ways,
and the cheapest result is kept:
- exact times (before rounding to 40 Hz, so rounding jitter doesn't hide a repeat);
- on a grid of beat subdivisions, for quantized files;
- with a tolerance of up to 1 tick, for hand-played files whose notes come a little early or
  late every time (and may not follow the file's own beat at all).
A pattern's internal timing is the average of every place it plays, so the copies of a
hand-played passage don't drift apart, and each copy starts at its own real time. A played
toggle can still differ from the uncompressed schedule by a tick or two (max_deviation).

This module only plans; midi_converter.build_midi_player() turns the plan into parts.
"""
import math
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass, field

import numpy as np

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
    settings: list = field(default_factory=list)  # (max_depth, match) used by each stream


# ---------------------------------------------------------------------------
# Grammar
# ---------------------------------------------------------------------------

def _repair(seq: list[int], first_rule_id: int) -> tuple[list[int], dict[int, list[int]]]:
    """Re-Pair: repeatedly replace the most frequent pair of neighbours with a new rule.

    Each round counts every pair at once with numpy. Overlapping copies of the same pair
    (as in "a a a") can't all be replaced, so inside a run of equal pairs only every other
    one counts. Ties go to the pair that appears first.
    """
    rules: dict[int, list[int]] = {}
    next_id = first_rule_id
    s = np.asarray(seq, dtype=np.int64)
    while len(s) >= 2:
        codes = (s[:-1] << 32) | s[1:]
        index = np.arange(len(codes))
        run_start = np.maximum.accumulate(np.where(np.r_[True, codes[1:] != codes[:-1]], index, 0))
        counted = (index - run_start) % 2 == 0
        counted_codes = codes[counted]
        unique, first, counts = np.unique(counted_codes, return_index=True, return_counts=True)
        best = counts.max()
        if best < 2:
            break
        ties = np.flatnonzero(counts == best)
        code = unique[ties[np.argmin(first[ties])]]
        # Counted occurrences never overlap, so all of them are replaced
        at = np.flatnonzero(counted & (codes == code))
        s[at] = next_id
        s = np.delete(s, at + 1)
        rules[next_id] = [int(code >> 32), int(code & 0xFFFFFFFF)]
        next_id += 1
    return s.tolist(), rules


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

def _cluster_gaps(gaps: list[float], bandwidth: float) -> list[float]:
    """Replace every gap with the mean of its cluster. Clusters are the peaks of the gaps'
    distribution (1-D mean shift), so a duration that a player stretches or shortens by a
    fraction of a tick still lands in the same cluster every time."""
    weight = Counter(gaps)
    values = sorted(weight)
    weighted = [u * weight[u] for u in values]
    weights = [weight[u] for u in values]
    mode_of = {}
    for v in values:
        m = v
        for _ in range(100):
            # Values within `bandwidth` of m: found by bisection, then the edges are checked
            # with the same test as a full scan would use
            lo = bisect_left(values, m - bandwidth)
            while lo > 0 and abs(values[lo - 1] - m) <= bandwidth:
                lo -= 1
            while lo < len(values) and abs(values[lo] - m) > bandwidth:
                lo += 1
            hi = bisect_right(values, m + bandwidth)
            while hi < len(values) and abs(values[hi] - m) <= bandwidth:
                hi += 1
            while hi > lo and abs(values[hi - 1] - m) > bandwidth:
                hi -= 1
            new = sum(weighted[lo:hi]) / sum(weights[lo:hi])
            if abs(new - m) < 1e-9:
                break
            m = new
        mode_of[v] = m
    # Values whose climbs end on the same peak form one cluster
    peaks = []
    for m in sorted(set(mode_of.values())):
        if peaks and m - peaks[-1][-1] < bandwidth / 2:
            peaks[-1].append(m)
        else:
            peaks.append([m])
    peak_of = {m: i for i, group in enumerate(peaks) for m in group}
    members = defaultdict(list)
    for v in values:
        members[peak_of[mode_of[v]]].extend([v] * weight[v])
    mean = {i: sum(vs) / len(vs) for i, vs in members.items()}
    return [mean[peak_of[mode_of[g]]] for g in gaps]


def _frames(schedule, channels, match=None):
    """Group the events of some channels into frames, each described as a token:
    (toggled notes, time until the next frame).

    `match` decides when two passages count as the same:
    - None: toggles must happen at exactly the same relative times.
    - ("grid", n): toggles first move to the nearest 1/n of a beat. Quantized MIDI files whose
      repeats only differ after rounding to 40 Hz become identical.
    - ("tolerance", t): for hand-played MIDI files whose timing doesn't follow their own beat.
      Toggles less than t game ticks after a frame's first toggle join it (strummed chords),
      and gaps are clustered around their most common lengths.

    Returns (frame times, tokens, actual ticks, played times): frame times are in game ticks
    (where the frame was grouped); actual ticks maps each frame's (channel, note) to the ticks
    the plain schedule plays them at; played times is each frame's average exact time.
    """
    kind, amount = match or (None, None)
    selected = []
    for (tick, chan, note), real, beat in zip(schedule.events, schedule.event_times,
                                              schedule.event_beats or schedule.event_times):
        if chan in channels:
            at = schedule.beat_to_tick(round(beat * amount) / amount) if kind == "grid" else real
            selected.append((at, chan, note, tick, real))
    selected.sort()
    groups = []  # [grouping time, [(channel, note, plain tick, exact time), ...]]
    for at, chan, note, tick, real in selected:
        if groups and (at == groups[-1][0] or (kind == "tolerance" and at - groups[-1][0] < amount)):
            groups[-1][1].append((chan, note, tick, real))
        else:
            groups.append([at, [(chan, note, tick, real)]])
    frame_times = [start for start, _ in groups]
    gaps = [b - a for a, b in zip(frame_times, frame_times[1:])] + [0.0]
    if kind == "tolerance":
        gaps = _cluster_gaps(gaps, amount)
    frames, actual, played = [], [], []
    for (_, members), gap in zip(groups, gaps):
        # Rounded so float noise doesn't hide a repetition
        frames.append((tuple(sorted((c, n) for c, n, _, _ in members)), round(gap, 6)))
        ticks = defaultdict(list)
        for c, n, t, _ in members:
            ticks[(c, n)].append(t)
        actual.append(ticks)
        played.append(sum(real for *_, real in members) / len(members))
    return frame_times, frames, actual, played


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


def _grammar(schedule, channels, match, cache):
    """Frames of some channels and their Re-Pair grammar (cached: it is the slow part)."""
    key = (tuple(channels), match)
    if key not in cache:
        _, frames, actual, played = _frames(schedule, set(channels), match)
        token_ids = {}
        seq = [token_ids.setdefault(f, len(token_ids)) for f in frames]
        tokens = list(token_ids)
        top, rules = _repair(seq, len(tokens))
        cache[key] = (played, actual, tokens, top, rules)
    return cache[key]


def _plan_streams(schedule, streams, settings, entry_capacity, cache):
    """Plan the given streams; settings has one (max_depth, match) per stream."""
    patterns: dict[int, Pattern] = {}
    stream_data = []
    for index, (channels, (max_depth, match)) in enumerate(zip(streams, settings)):
        played, actual, tokens, top, rules = _grammar(schedule, channels, match, cache)
        top, rules = _simplify(list(top), {r: list(b) for r, b in rules.items()}, max_depth)
        # Rule ids must be unique across streams; literal tokens stay below `offset`
        base = index * 10 ** 7
        offset = base + len(tokens)
        remap = {r: base + r for r in rules}
        top = [remap.get(sym, sym) for sym in top]
        rules = {remap[r]: [remap.get(sym, sym) for sym in body] for r, body in rules.items()}
        stream_data.append((played, actual, tokens, top, rules, offset))

    # Count callers of every rule (needed for their lead)
    callers = Counter()
    for _, _, _, top, rules, offset in stream_data:
        for body in [top, *rules.values()]:
            callers.update(s for s in body if s >= offset)

    def average_offsets(top, rules, offset, played):
        """When each symbol of each pattern starts, relative to the pattern's start: the
        average over every place the pattern plays. Taking it from the real performance (not
        from the token gaps) keeps hand-played repeats from drifting apart."""
        length = {}
        for rule in _children_first(list(rules), rules):
            length[rule] = sum(length[s] if s >= offset else 1 for s in rules[rule])
        sums = {rule: [0.0] * len(body) for rule, body in rules.items()}
        count = Counter()
        stack, position = [], 0
        for sym in top:
            if sym >= offset:
                stack.append((sym, position))
            position += length[sym] if sym >= offset else 1
        while stack:
            rule, start = stack.pop()
            count[rule] += 1
            position = start
            for k, sym in enumerate(rules[rule]):
                sums[rule][k] += played[position] - played[start]
                if sym >= offset:
                    stack.append((sym, position))
                position += length[sym] if sym >= offset else 1
        return {rule: [x / count[rule] for x in sums[rule]] for rule in rules if count[rule]}

    def realize(rule, tokens, rules, offset, offsets):
        if rule in patterns:
            return patterns[rule]
        occupied = defaultdict(set)
        evs, taps = [], defaultdict(Tap)
        length = 0
        low, high = math.inf, -math.inf
        for sym, rel in zip(rules[rule], offsets[rule]):
            if sym < offset:
                at = math.floor(rel + 0.5)
                for key in tokens[sym][0]:
                    t = at
                    while t in occupied[key]:  # re-attack inside the frame
                        t += 1
                    occupied[key].add(t)
                    evs.append((t, *key, length))
                    taps[t].notes.append(key)
                low, high = min(low, at - rel), max(high, at - rel)
                length += 1
            else:
                sub = realize(sym, tokens, rules, offset, offsets)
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
                length += sub.length
        warmup = max(0, -min(taps))
        pattern = Pattern(dict(taps), evs, length, warmup, (low, high), callers[rule],
                          _entry_depth(callers[rule], entry_capacity))
        patterns[rule] = pattern
        return pattern

    mains, played_events = [], []
    for played, actual, tokens, top, rules, offset in stream_data:
        offsets = average_offsets(top, rules, offset, played)
        # Children first, so realize() never recurses deeply
        for rule in _children_first([s for s in top if s >= offset], rules):
            realize(rule, tokens, rules, offset, offsets)
        occupied = defaultdict(set)
        taps = defaultdict(Tap)
        position = 0
        for sym in top:
            if sym < offset:
                nth = Counter()
                for key in tokens[sym][0]:
                    # Written out here, so it can play exactly where the plain chain plays it
                    t = sorted(actual[position][key])[nth[key]]
                    nth[key] += 1
                    while t in occupied[key]:
                        t += 1
                    occupied[key].add(t)
                    played_events.append((t, *key))
                    taps[t].notes.append(key)
                position += 1
            else:
                pattern = realize(sym, tokens, rules, offset, offsets)
                # The plain schedule rounds times down, so aim half a tick early
                start = math.floor(played[position] - 0.5 - (pattern.error[0] + pattern.error[1]) / 2 + 0.5)
                # Of the nearby starts that don't collide, take the one closest to the plain
                # schedule. A toggle placed at s + t is |s + t - a| ticks away from its plain
                # tick a: with a single candidate a, only the smallest and largest t - a matter.
                single_low = single_high = None
                several = []
                for t, c, n, f in pattern.events:
                    plain = actual[position + f][(c, n)]
                    if len(plain) == 1:
                        d = t - plain[0]
                        single_low = d if single_low is None else min(single_low, d)
                        single_high = d if single_high is None else max(single_high, d)
                    else:
                        several.append([t - a for a in plain])
                best = None
                for extra in (0, 1, -1, 2, -2):
                    s = start + extra
                    if any(s + t in occupied[(c, n)] for t, c, n, _ in pattern.events):
                        continue
                    error = max(abs(s + single_low), abs(s + single_high)) if single_low is not None else 0
                    for ds in several:
                        error = max(error, min(abs(s + d) for d in ds))
                    if best is None or error < best[0]:
                        best = (error, s)
                if best is None:
                    raise CompressionError("could not place a pattern without overlapping toggles")
                start = best[1]
                for t, c, n, _ in pattern.events:
                    occupied[(c, n)].add(start + t)
                    played_events.append((start + t, c, n))
                taps[start - pattern.lead].calls.append(sym)
                position += pattern.length
        if taps:  # a stream without toggles needs no chain
            mains.append(dict(taps))

    shift = max(0, -min((t for taps in mains for t in taps), default=0))
    timer_count = sum(_chain_timers(sorted(taps), -1 - shift) for taps in mains)
    # When the head is an entry OR, the chain needs one Timer less
    timer_count += sum(_chain_timers(sorted(t + p.warmup for t in p.taps), -1) - (p.entry_depth > 0)
                       for p in patterns.values())
    entry_count = sum(p.entry_gates(entry_capacity) for p in patterns.values())

    # Compare with the uncompressed schedule. Toggles of the same note are interchangeable,
    # so pair them in time order.
    if "expected" not in cache:  # plain ticks of every note, grouped by channel (same for every plan)
        by_channel = defaultdict(lambda: defaultdict(list))
        for t, c, n in schedule.events:
            by_channel[c][(c, n)].append(t)
        cache["expected"] = by_channel
    expected, actual = {}, defaultdict(list)
    for c in {c for stream in streams for c in stream}:
        expected.update(cache["expected"].get(c, {}))
    for t, c, n in played_events:
        actual[(c, n)].append(t)
    max_deviation = 0
    for key, ticks in expected.items():
        got = sorted(actual[key])
        if len(got) != len(ticks) or len(set(got)) != len(got):
            raise CompressionError(f"toggles of {key} were lost or collided")
        max_deviation = max([max_deviation] + [abs(a - b) for a, b in zip(got, ticks)])

    return CompressionPlan(patterns, mains, [list(s) for s in streams], shift, sorted(played_events),
                           timer_count, entry_count, max_deviation, entry_capacity, list(settings))


def plan_compression(schedule, *, max_deviation: int = 2,
                     entry_capacity: int | None = None) -> CompressionPlan | None:
    """Find the cheapest pattern layout for a MidiSchedule.

    Tries one stream with every channel, one stream per channel and a mix (channels that
    compress well get their own stream), each with several limits on how deeply patterns
    may call each other, and with repeats matched on exact times or on a beat grid (for
    hand-played MIDI files). Only layouts whose toggles stay within max_deviation ticks of the
    uncompressed schedule are kept. Returns None if nothing beats the plain Timer chain.
    """
    if not schedule.events:
        return None
    if entry_capacity is None:
        entry_capacity = ENTRY_CAPACITY
    # Channels can exist without any toggle (e.g. only a stray note_off): leave them out
    channels = sorted({c for _, c, _ in schedule.events})
    cache = {}
    # How deeply patterns may call each other, and how repeats are matched: exact times; a
    # tolerance (in game ticks) for hand-played files; or a grid of 16th notes, 32nd notes or
    # 16th-note triplets
    matches = [None, ("tolerance", 0.5), ("tolerance", 0.75), ("tolerance", 1.0)]
    if schedule.event_beats:
        matches += [("grid", 4), ("grid", 8), ("grid", 12)]
    all_settings = [(depth, match) for depth in (2, 3, 4, 6, 1000) for match in matches]

    def cost(plan):
        return plan.timer_count + plan.entry_count

    def try_plan(streams, settings):
        try:
            plan = _plan_streams(schedule, streams, settings, entry_capacity, cache)
        except CompressionError:
            return None
        return plan if plan.max_deviation <= max_deviation else None

    def best_single(stream):
        """Cheapest settings for one stream on its own: (plan, settings) or (None, None)."""
        best = (None, None)
        for setting in all_settings:
            plan = try_plan([stream], [setting])
            if plan and (best[0] is None or cost(plan) < cost(best[0])):
                best = (plan, setting)
        return best

    candidates = [best_single(channels)[0]]
    if len(channels) > 1:
        # Every channel alone, each with its own best settings
        singles = {c: best_single([c]) for c in channels}
        if all(setting for _, setting in singles.values()):
            candidates.append(try_plan([[c] for c in channels], [singles[c][1] for c in channels]))
        # Mixed: channels that compress well alone get their own stream, the rest share one
        alone, rest = [], []
        for c in channels:
            plan = singles[c][0]
            frames = len({t for t, ch, _ in schedule.events if ch == c})
            (alone if plan and cost(plan) < 0.8 * frames else rest).append(c)
        if alone and rest:
            rest_setting = best_single(rest)[1]
            if rest_setting:
                candidates.append(try_plan([[c] for c in alone] + [rest],
                                           [singles[c][1] for c in alone] + [rest_setting]))
    candidates = [plan for plan in candidates if plan]
    best = min(candidates, key=cost, default=None)

    linear_timers = _chain_timers(sorted({t for t, _, _ in schedule.events} | {0}), -1)
    if best is None or cost(best) >= linear_timers:
        return None
    return best
