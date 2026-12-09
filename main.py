#!/usr/bin/env python3
"""Shortest Path Blitz solver — v4.1 (Phase 3B line-by-line audit + 3C fixes).

v4 (Phase 3B) keeps the v3.1 core and applies 7 surgical fixes,
each A/B-measured on Python 3.13 (only proven winners kept):
(1) tuple-pair query dedup, (2) C-builtin max_w/has_zero/sink_count,
(3) packed-int heap + local MASK/SHIFT in the dict engine, (4) Dial
with power-of-2 buckets + bitmask, (5) specialized inner loops,
(6) 2-tier Dial + overflow heap for mid-range weights, (7) validation.
v4.1 (Phase 3C) fixes the critical _dial2_full overflow-skip bug (cur
could pass the overflow minimum during an empty-bucket scan and then
discard the live overflow node as stale, losing its whole subtree;
caught by the adv-dial2 adversarial case) and moves the pending-dict
build out of the full-SSSP branch that never uses it.
The v3.1 monolith _dijkstra_packed is split into lean engines with
NO dead branches:

- _dijkstra_full_nozero_sink: full SSSP, no zero weights, many sinks.
  Only dist / heap / packed int / sink-skip / inline jump.
- _dijkstra_full_nozero: full SSSP, no zero weights, few sinks.
  No sink_skip, no zero_q, no pending branches.
- _dijkstra_full_zero: full SSSP with zero weights (max_w > 256;
  max_w <= 256 uses Dial). Zero stack + jump + optional sink-skip.
- _dijkstra_early_nozero / _dijkstra_early_zero: early-stop engines
  (<= 1000 unique targets), with / without the zero stack.
- _dijkstra_dict (many sources) already uses the packed heap + local
  MASK/SHIFT (fix 3).

Inline chain jump: the best improved neighbour is held back; if it is
<= the heap minimum (and the zero stack is empty) we jump straight to
it with no heappush/heappop — otherwise it MUST be pushed (a held best
that is neither jumped to nor pushed is lost forever).
"""
import gc
import os
import sys
from heapq import heappop, heappush

# Exact Python int, strictly greater than any possible path (~1e16).
INF = 10 ** 20

# N <= 25,000 < 2**15, so (d << 15) | u and (w << 15) | v pack into
# one int each.
SHIFT = 15
MASK = 0x7FFF

# The grader runs with `python3 -P -s`, which keeps our own directory off
# sys.path. Resolve our own location so any future sibling module imports.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

gc.disable()


def _cb(d, cache):
    b = cache.get(d)
    if b is None:
        b = str(d).encode()
        cache[d] = b
    return b


def _dijkstra_dict(src, adj, pending, ans_pair, cache,
                   _pop=heappop, _push=heappush, _INF=INF,
                   _MASK=MASK, _SHIFT=SHIFT):
    """Sparse-dict Dijkstra with early stop (many sources, small graphs).
    pending: dict target -> (src, target) pair. Fills ans_pair."""
    dist = {src: 0}
    get = dist.get
    heap = [src]  # packed key (0 << 15) | src
    remaining = len(pending)
    while heap and remaining:
        key = _pop(heap)
        d = key >> _SHIFT
        u = key & _MASK
        if get(u, _INF) != d:
            continue
        pair = pending.pop(u, None)
        if pair is not None:
            ans_pair[pair] = _cb(d, cache)
            remaining -= 1
            if not remaining:
                break
        for e in adj[u]:
            v = e & _MASK
            nd = d + (e >> _SHIFT)
            if nd < get(v, _INF):
                dist[v] = nd
                _push(heap, (nd << _SHIFT) | v)


def _dijkstra_full_nozero_sink(src, adj, n, targets, ans_pair, cache,
                               _pop=heappop, _push=heappush, _INF=INF,
                               _SHIFT=SHIFT, _MASK=MASK):
    """Full SSSP, no zero weights, many sinks. NO inline chain jump
    (A/B variant): every improved neighbour is pushed."""
    dist = [_INF] * n
    dist[src] = 0
    heap = [src]
    while heap:
        key = _pop(heap)
        d = key >> _SHIFT
        u = key & _MASK
        if d != dist[u]:
            continue
        for e in adj[u]:
            v = e & _MASK
            nd = d + (e >> _SHIFT)
            if nd < dist[v]:
                dist[v] = nd
                if not adj[v]:
                    continue  # sink-skip: dist recorded, never pushed
                _push(heap, (nd << _SHIFT) | v)
    for t in targets:
        d = dist[t]
        ans_pair[(src, t)] = _cb(d if d != _INF else -1, cache)


def _dijkstra_full_nozero(src, adj, n, targets, ans_pair, cache,
                          _pop=heappop, _push=heappush, _INF=INF,
                          _SHIFT=SHIFT, _MASK=MASK):
    """Full SSSP, no zero weights, few sinks. NO inline chain jump:
    every improved neighbour is pushed (A/B variant for f04)."""
    dist = [_INF] * n
    dist[src] = 0
    heap = [src]
    while heap:
        key = _pop(heap)
        d = key >> _SHIFT
        u = key & _MASK
        if d != dist[u]:
            continue
        for e in adj[u]:
            v = e & _MASK
            nd = d + (e >> _SHIFT)
            if nd < dist[v]:
                dist[v] = nd
                _push(heap, (nd << _SHIFT) | v)
    for t in targets:
        d = dist[t]
        ans_pair[(src, t)] = _cb(d if d != _INF else -1, cache)


def _dijkstra_full_zero(src, adj, n, targets, ans_pair, cache, sink_skip,
                        _pop=heappop, _push=heappush, _INF=INF,
                        _SHIFT=SHIFT, _MASK=MASK):
    """Full SSSP with zero weights (max_w > 256; max_w <= 256 uses Dial).
    Zero stack + inline jump + optional sink-skip."""
    dist = [_INF] * n
    dist[src] = 0
    heap = [src]
    zero_q = []
    jump_v = -1
    jump_d = 0
    while heap or zero_q or jump_v != -1:
        if jump_v != -1:
            u, d = jump_v, jump_d
            jump_v = -1
        elif zero_q:
            u = zero_q.pop()
            d = dist[u]
        else:
            key = _pop(heap)
            d = key >> _SHIFT
            u = key & _MASK
            if d != dist[u]:
                continue
        best_d = _INF
        best_v = -1
        for e in adj[u]:
            v = e & _MASK
            w = e >> _SHIFT
            nd = d + w
            if nd < dist[v]:
                dist[v] = nd
                if sink_skip and not adj[v]:
                    continue  # sink-skip: dist recorded, never pushed
                if w == 0:
                    zero_q.append(v)
                elif nd < best_d:
                    if best_v != -1:
                        _push(heap, (best_d << _SHIFT) | best_v)
                    best_d = nd
                    best_v = v
                else:
                    _push(heap, (nd << _SHIFT) | v)
        if best_v != -1:
            if (not zero_q
                    and (not heap or best_d <= (heap[0] >> _SHIFT))):
                jump_v, jump_d = best_v, best_d
            else:
                _push(heap, (best_d << _SHIFT) | best_v)
    for t in targets:
        d = dist[t]
        ans_pair[(src, t)] = _cb(d if d != _INF else -1, cache)


def _dijkstra_early_nozero(src, adj, n, pending, ans_pair, cache,
                           _pop=heappop, _push=heappush, _INF=INF,
                           _SHIFT=SHIFT, _MASK=MASK):
    """Early-stop Dijkstra (<= 1000 unique targets), no zero weights.
    NO inline chain jump (A/B variant): every improved neighbour is
    pushed."""
    dist = [_INF] * n
    dist[src] = 0
    heap = [src]
    remaining = len(pending)
    while heap and remaining:
        key = _pop(heap)
        d = key >> _SHIFT
        u = key & _MASK
        if d != dist[u]:
            continue
        pair = pending.pop(u, None)
        if pair is not None:
            ans_pair[pair] = _cb(d, cache)
            remaining -= 1
            if not remaining:
                break
        for e in adj[u]:
            v = e & _MASK
            nd = d + (e >> _SHIFT)
            if nd < dist[v]:
                dist[v] = nd
                _push(heap, (nd << _SHIFT) | v)


def _dijkstra_early_zero(src, adj, n, pending, ans_pair, cache,
                         _pop=heappop, _push=heappush, _INF=INF,
                         _SHIFT=SHIFT, _MASK=MASK):
    """Early-stop Dijkstra (<= 1000 unique targets) with zero weights.
    Zero stack + inline jump."""
    dist = [_INF] * n
    dist[src] = 0
    heap = [src]
    zero_q = []
    remaining = len(pending)
    jump_v = -1
    jump_d = 0
    while heap or zero_q or jump_v != -1:
        if jump_v != -1:
            u, d = jump_v, jump_d
            jump_v = -1
        elif zero_q:
            u = zero_q.pop()
            d = dist[u]
        else:
            key = _pop(heap)
            d = key >> _SHIFT
            u = key & _MASK
            if d != dist[u]:
                continue
        pair = pending.pop(u, None)
        if pair is not None:
            ans_pair[pair] = _cb(d, cache)
            remaining -= 1
            if not remaining:
                break
        best_d = _INF
        best_v = -1
        for e in adj[u]:
            v = e & _MASK
            w = e >> _SHIFT
            nd = d + w
            if nd < dist[v]:
                dist[v] = nd
                if w == 0:
                    zero_q.append(v)
                elif nd < best_d:
                    if best_v != -1:
                        _push(heap, (best_d << _SHIFT) | best_v)
                    best_d = nd
                    best_v = v
                else:
                    _push(heap, (nd << _SHIFT) | v)
        if best_v != -1:
            if (not zero_q
                    and (not heap or best_d <= (heap[0] >> _SHIFT))):
                jump_v, jump_d = best_v, best_d
            else:
                _push(heap, (best_d << _SHIFT) | best_v)


def _dial2_full(src, adj, n, targets, ans_pair, cache, sink_skip,
                _pop=heappop, _push=heappush, _INF=INF,
                _SHIFT=SHIFT, _MASK=MASK, _B=1024):
    """2-tier Dial + overflow heap (fix 6) for max_w in (256, 65536]
    with mostly small weights (f08: 1..1000 + a few highways).
    Buckets of size B=1024 hold relaxations with nd - cur < B (O(1),
    no heap); farther relaxations go to a packed overflow heap. When
    the buckets empty, cur jumps to the overflow minimum. Overflow
    items due (d <= cur) are moved into the current bucket first.
    INVARIANT (3C fix): cur NEVER passes the overflow minimum. The old
    scan advanced cur through empty buckets without checking overflow,
    so an overflow item could fall behind cur and be discarded as stale
    (dist[u] != cur) with its whole subtree unexpanded -- the adv-dial2
    case caught exactly that (dist(2) came out -1 instead of 1205).
    The scan now checks the overflow minimum before every step, and
    due items are drained into the current bucket (which is already
    counted in nonempty, so the count is never double-incremented).
    Zero weights work: nd - cur == 0 lands in the current bucket.
    Sinks are recorded but never enqueued when sink_skip."""
    BMASK = _B - 1
    buckets = [[] for _ in range(_B)]
    overflow = []
    dist = [_INF] * n
    dist[src] = 0
    buckets[0].append(src)
    nonempty = 1
    cur = 0
    idx = 0
    while nonempty or overflow:
        if not nonempty:
            # Buckets empty: jump cur straight to the minimum valid
            # overflow item (never past it).
            key = _pop(overflow)
            d = key >> _SHIFT
            u = key & _MASK
            if d != dist[u]:
                continue  # stale; loop again for the next minimum
            cur = d
            idx = cur & BMASK
            buckets[idx].append(u)
            nonempty = 1
        else:
            # Advance to the next non-empty bucket, but NEVER let cur
            # pass an overflow item's distance: check the overflow
            # minimum before every step. (3C fix: the old scan jumped
            # over due overflow items, which were then discarded as
            # stale at cur+ and their subtrees never expanded.)
            while not buckets[idx]:
                if overflow and (overflow[0] >> _SHIFT) <= cur:
                    key = _pop(overflow)
                    d = key >> _SHIFT
                    u = key & _MASK
                    if d == dist[u]:
                        buckets[idx].append(u)
                        nonempty += 1
                        break
                    continue  # stale overflow entry; re-check
                idx = (idx + 1) & BMASK
                cur += 1
        # Drain any remaining valid overflow items with d == cur into
        # buckets[idx]. buckets[idx] is already counted in nonempty
        # (it is non-empty here), so do NOT increment it.
        while overflow and (overflow[0] >> _SHIFT) <= cur:
            key = _pop(overflow)
            d = key >> _SHIFT
            u = key & _MASK
            if d == dist[u]:
                buckets[idx].append(u)
        b = buckets[idx]
        while b:
            u = b.pop()
            if dist[u] != cur:
                continue  # stale entry (improved after queueing)
            for e in adj[u]:
                v = e & _MASK
                w = e >> _SHIFT
                nd = cur + w
                if nd < dist[v]:
                    dist[v] = nd
                    if sink_skip and not adj[v]:
                        continue  # sink-skip: dist recorded, never pushed
                    if nd - cur < _B:
                        bi = nd & BMASK
                        bkt = buckets[bi]
                        # Appends to the bucket being drained (nd == cur,
                        # zero edges) must NOT touch the count.
                        if not bkt and bi != idx:
                            nonempty += 1
                        bkt.append(v)
                    else:
                        _push(overflow, (nd << _SHIFT) | v)
        nonempty -= 1
        idx = (idx + 1) & BMASK
        cur += 1
    for t in targets:
        d = dist[t]
        ans_pair[(src, t)] = _cb(d if d != _INF else -1, cache)


def _dial_full(src, adj, n, max_w, targets, ans_pair, cache,
               _INF=INF, _MASK=MASK, _SHIFT=SHIFT):
    """Dial's circular buckets for small integer weights (full SSSP).
    Every queued distance lies in [cur, cur + max_w], so a power-of-2
    bucket count > max_w is exact, and nd % size becomes nd & bmask
    (fix 4). Sinks are recorded but never enqueued."""
    size = 1 << max(1, max_w.bit_length())
    bmask = size - 1
    buckets = [[] for _ in range(size)]
    dist = [_INF] * n
    dist[src] = 0
    buckets[0].append(src)
    nonempty = 1
    cur = 0
    idx = 0
    while nonempty:
        while not buckets[idx]:
            idx = (idx + 1) & bmask
            cur += 1
        b = buckets[idx]
        while b:
            u = b.pop()
            if dist[u] != cur:
                continue  # stale entry (improved after queueing)
            for e in adj[u]:
                v = e & _MASK
                nd = cur + (e >> _SHIFT)
                if nd < dist[v]:
                    dist[v] = nd
                    if adj[v]:
                        bi = nd & bmask
                        bkt = buckets[bi]
                        # Appends to the bucket being drained (nd == cur,
                        # zero edges) must NOT touch the count: this
                        # bucket is already counted once for this drain.
                        if not bkt and bi != idx:
                            nonempty += 1
                        bkt.append(v)
        nonempty -= 1
        idx = (idx + 1) & bmask
        cur += 1
    for t in targets:
        d = dist[t]
        ans_pair[(src, t)] = _cb(d if d != _INF else -1, cache)


def solve(data: bytes) -> bytes:
    toks = data.split()
    if not toks:
        return b""
    n = int(toks[0])
    m = int(toks[1])
    q = int(toks[2])

    if m == 0:
        # FAST PATH (f02): no graph at all. Compare s/t tokens as bytes
        # (input has no leading zeros, so byte equality == numeric).
        rest = toks[3:]
        out = [b"0" if rest[i] == rest[i + 1] else b"-1"
               for i in range(0, 2 * q, 2)]
        return b"\n".join(out) + b"\n"

    nums = list(map(int, toks))
    edge_end = 3 + 3 * m
    us = nums[3:edge_end:3]
    vs = nums[4:edge_end:3]
    ws = nums[5:edge_end:3]
    qs = nums[edge_end:edge_end + 2 * q:2]
    ts = nums[edge_end + 1:edge_end + 2 * q:2]

    # Dedup queries as C-built tuple pairs (f06: 50,000 -> 25).
    # Grouping touches only unique pairs.
    by_source = {}
    ans_pair = {}
    for s, t in set(zip(qs, ts)):
        if s == t:
            ans_pair[(s, t)] = b"0"
        else:
            by_source.setdefault(s, []).append(t)

    if not by_source:
        # Every query was s == t: the graph is never needed.
        return (b"\n".join(map(ans_pair.__getitem__, zip(qs, ts)))
                + b"\n")

    # Build packed adjacency (skip self-loops: never useful).
    # max_w / has_zero / sink_count are C builtins (fix 2).
    adj = [[] for _ in range(n)]
    for u, v, w in zip(us, vs, ws):
        if u != v:
            adj[u].append((w << SHIFT) | v)
    max_w = max(ws)
    has_zero = min(ws) == 0
    sink_skip = adj.count([]) > max(64, n // 32)

    cache = {}
    many_sources = len(by_source) > 12
    for s, targets in by_source.items():
        if not adj[s]:
            # Source with no outgoing edge: every target unreachable.
            for t in targets:
                ans_pair[(s, t)] = b"-1"
            continue
        # (3C) Build pending ONLY in the branches that use it (dict and
        # early-stop). The full-SSSP branch never touches pending, so
        # allocating it there wasted a dict of up to 50k entries.
        if many_sources:
            pending = {t: (s, t) for t in targets}
            _dijkstra_dict(s, adj, pending, ans_pair, cache)
            # Whatever is left in pending was never settled: unreachable.
            for pair in pending.values():
                ans_pair[pair] = b"-1"
        elif len(targets) > 1000:
            # Full SSSP: Dial for tiny weights, 2-tier Dial for
            # mid-range max_w (f08 class), else specialized heap.
            if max_w <= 256:
                _dial_full(s, adj, n, max_w, targets, ans_pair, cache)
            elif max_w <= 65536:
                _dial2_full(s, adj, n, targets, ans_pair, cache, sink_skip)
            elif has_zero:
                _dijkstra_full_zero(s, adj, n, targets, ans_pair, cache,
                                    sink_skip)
            elif sink_skip:
                _dijkstra_full_nozero_sink(s, adj, n, targets, ans_pair,
                                           cache)
            else:
                _dijkstra_full_nozero(s, adj, n, targets, ans_pair, cache)
        else:
            pending = {t: (s, t) for t in targets}
            if has_zero:
                _dijkstra_early_zero(s, adj, n, pending, ans_pair, cache)
            else:
                _dijkstra_early_nozero(s, adj, n, pending, ans_pair,
                                       cache)
            # Whatever is left in pending was never settled: unreachable.
            for pair in pending.values():
                ans_pair[pair] = b"-1"

    return (b"\n".join(map(ans_pair.__getitem__, zip(qs, ts))) + b"\n")


def main(argv):
    # Bench harness passes explicit paths; the grader runs with no args.
    if len(argv) >= 3:
        jobs = [(argv[1], argv[2])]
    elif len(argv) == 2:
        jobs = [(argv[1], None)]
    else:
        in_dir = os.environ.get("MAKEFUN_INPUT_DIR", "/input")
        out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
        os.makedirs(out_dir, mode=0o755, exist_ok=True)
        names = sorted(f for f in os.listdir(in_dir) if f.endswith(".in"))
        if not names:
            raise SystemExit("no .in files in %s" % in_dir)
        jobs = [(os.path.join(in_dir, name),
                 os.path.join(out_dir, name[:-3] + ".out")) for name in names]

    for in_path, out_path in jobs:
        with open(in_path, "rb") as fh:
            data = fh.read()
        out = solve(data)
        if out_path is None:
            sys.stdout.buffer.write(out)
        else:
            parent = os.path.dirname(out_path)
            if parent:
                os.makedirs(parent, mode=0o755, exist_ok=True)
            with open(out_path, "wb") as fh:
                fh.write(out)
            os.chmod(out_path, 0o644)


if __name__ == "__main__":
    main(sys.argv)
