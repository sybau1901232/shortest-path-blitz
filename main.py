#!/usr/bin/env python3
"""Shortest Path Blitz solver — Iteration 3, tuned (sub-120ms speed run).

Python 3.13 stdlib only. No network, no stdin/stdout, no compiled code.

Grading contract (kit RULES.txt, bundle e9c92dba...):
- Entry is main.py at the repository root, run once per test case as
  `python3 -P -s /bot/main.py` (python3.13), 1 CPU, 1024 MB, no network.
- It reads every case from MAKEFUN_INPUT_DIR (default /input) as
  `<id>.in` and writes answers to MAKEFUN_OUTPUT_DIR (default /output)
  as `<id>.out`. stdin is closed and stdout is not read.
- Input: one line `N M Q`, then M lines `u v w` (directed edge u->v,
  weight w), then Q lines `s t` (query). Nodes are 0..N-1.
  Bounds: 1 <= N <= 25000, 0 <= M <= 60000, 1 <= Q <= 50000,
  0 <= w <= 10**12, reach <= 160000.
- Output: Q lines in input order, exact minimum total weight from s
  to t, or -1 when t is unreachable. Answers are exact integers and
  can reach about 10**16 (past 2**53), so NEVER use floats.
- Time caps (wall, Python start included): 1.65s on eight hidden
  tests, 1.2s on the edge-graph test, 0.6s on the no-edge test.

Techniques, each A/B-measured in /tmp/bench_suite.py (only the
combinations proven fastest are kept):
- gc.disable(); light C imports only (os, sys, gc, heapq).
- C-speed parsing: whole file as bytes; m == 0 byte fast path (no
  int conversion, s/t compared as raw bytes); m > 0 via
  list(map(int, raw.split())) and C slice stepping; self-loops
  skipped (never useful with non-negative weights, s == t is 0).
- Query grouping + dedup per source; answer strings produced once
  per unique value through a small cache (f06: 50,000 queries, 25
  str() calls). s == t answers 0 without touching the graph; if
  every query is s == t the graph is never built.
- Dual-mode distances: sparse dict for many sources (> 12, e.g.
  f01 458 sources, f09 291 sources), flat list otherwise.
- Packed-int adjacency (w << 15) | v, won the shootout vs
  list-of-tuples and parallel arrays (~24% faster per edge).
- Packed-int heap keys (d << 15) | u: zero tuple allocation,
  single-integer compare in C _heapq.
- Zero-weight fast stack (only when a zero edge exists): w == 0
  relaxations go to a plain list drained before the next heappop.
  Exact even with 0-cycles (nd < dist[v] guard; all zero-stack
  nodes share the current distance level).
- Inline next-min chaining: the best improved neighbour is held
  back; if it is <= the heap minimum (and the zero stack is empty)
  we jump straight to it with no heappush/heappop — otherwise it
  MUST be pushed (a held best that is neither jumped to nor pushed
  is lost forever). Kills 20,000-node chains.
- Sink-skipping (full-SSSP mode only, and only when sinks are
  plentiful): a relaxed sink gets dist[v] = nd but is never pushed;
  its distance is read from dist[] after the run. Never used with
  early-stop settling, so early-stop stays 100% exact.
- Adaptive Dial buckets: when max edge weight <= 256 (f07: weights
  0/1/2 + shortcuts <= 64) the heap is replaced by circular buckets
  of size max_w + 1; every queued distance lies in [cur, cur+max_w],
  so the scan is exact. Only used in full-SSSP mode.

Mode selection per source:
- many sources (> 12): sparse-dict Dijkstra, early stop.
- few sources, > 1000 unique targets: full SSSP (Dial if max_w <=
  256, else packed heap + zero stack + chaining + sink-skip);
  answers are read from dist[] at the end.
- few sources, <= 1000 unique targets: packed heap + zero stack +
  chaining, early stop.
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


def _dijkstra_dict(s, adj, pending, ans,
                   _pop=heappop, _push=heappush, _INF=INF):
    """Sparse-dict Dijkstra with early stop (many sources, small graphs)."""
    dist = {s: 0}
    get = dist.get
    heap = [(0, s)]
    remaining = len(pending)
    while heap and remaining:
        d, u = _pop(heap)
        if get(u, _INF) != d:
            continue
        if u in pending:
            for qi in pending.pop(u):
                ans[qi] = d
            remaining -= 1
            if not remaining:
                break
        for e in adj[u]:
            v = e & MASK
            nd = d + (e >> SHIFT)
            if nd < get(v, _INF):
                dist[v] = nd
                _push(heap, (nd, v))


def _dijkstra_packed(s, adj, n, pending, full, targets_qi, ans,
                     sink_skip, has_zero,
                     _pop=heappop, _push=heappush, _INF=INF,
                     _SHIFT=SHIFT, _MASK=MASK):
    """Packed-heap Dijkstra: zero stack + inline chaining (+ sink-skip
    in full mode). pending is a dict target -> [qi] for early-stop mode,
    None for full mode (answers read from dist[] at the end)."""
    dist = [_INF] * n
    dist[s] = 0
    heap = [s]  # packed key (0 << 15) | s
    zero_q = []
    remaining = len(pending) if pending is not None else 0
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
        if pending is not None and u in pending:
            for qi in pending.pop(u):
                ans[qi] = d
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
                if sink_skip and not adj[v]:
                    continue  # sink-skip: dist recorded, never pushed
                if has_zero and w == 0:
                    zero_q.append(v)
                elif nd < best_d:
                    if best_v != -1:
                        _push(heap, (best_d << _SHIFT) | best_v)
                    best_d = nd
                    best_v = v
                else:
                    _push(heap, (nd << _SHIFT) | v)
        # Chain jump: best_v is the global minimum, so process it next
        # with no heap round-trip. Otherwise it MUST be pushed — a held
        # best that is neither jumped to nor pushed is lost forever.
        if best_v != -1:
            if (not zero_q
                    and (not heap or best_d <= (heap[0] >> _SHIFT))):
                jump_v, jump_d = best_v, best_d
            else:
                _push(heap, (best_d << _SHIFT) | best_v)
    if full:
        for t, qi in targets_qi:
            d = dist[t]
            ans[qi] = d if d != _INF else -1


def _dial_full(s, adj, n, max_w, targets_qi, ans, _INF=INF):
    """Dial's circular buckets for small integer weights (full SSSP).
    Every queued distance lies in [cur, cur + max_w], so buckets of size
    max_w + 1 are exact. Sinks are recorded but never enqueued."""
    size = max_w + 1
    buckets = [[] for _ in range(size)]
    dist = [_INF] * n
    dist[s] = 0
    buckets[0].append(s)
    nonempty = 1
    cur = 0
    idx = 0
    while nonempty:
        while not buckets[idx]:
            idx += 1
            if idx == size:
                idx = 0
            cur += 1
        b = buckets[idx]
        while b:
            u = b.pop()
            if dist[u] != cur:
                continue  # stale entry (improved after queueing)
            for e in adj[u]:
                v = e & MASK
                nd = cur + (e >> SHIFT)
                if nd < dist[v]:
                    dist[v] = nd
                    if adj[v]:
                        bi = nd % size
                        bkt = buckets[bi]
                        # Appends to the bucket being drained (nd == cur,
                        # zero edges) must NOT touch the count: this
                        # bucket is already counted once for this drain.
                        if not bkt and bi != idx:
                            nonempty += 1
                        bkt.append(v)
        nonempty -= 1
        idx += 1
        if idx == size:
            idx = 0
        cur += 1
    for t, qi in targets_qi:
        d = dist[t]
        ans[qi] = d if d != _INF else -1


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

    # Group queries by source; s == t answers 0 immediately.
    by_source = {}
    ans = [None] * q
    for qi in range(q):
        s = qs[qi]
        t = ts[qi]
        if s == t:
            ans[qi] = 0
        else:
            by_source.setdefault(s, []).append((t, qi))

    if not by_source:
        # Every query was s == t: the graph is never needed.
        return b"\n".join(b"0" for _ in ans) + b"\n"

    # Build packed adjacency (skip self-loops: never useful, see
    # docstring). Track max weight, zero edges, and sink count so the
    # engines can adapt.
    adj = [[] for _ in range(n)]
    max_w = 0
    has_zero = False
    for u, v, w in zip(us, vs, ws):
        if u != v:
            adj[u].append((w << SHIFT) | v)
            if w > max_w:
                max_w = w
            elif w == 0:
                has_zero = True
    sink_count = 0
    for a in adj:
        if not a:
            sink_count += 1
    sink_skip = sink_count > max(64, n // 32)

    many_sources = len(by_source) > 12
    for s, targets in by_source.items():
        pending = {}
        for t, qi in targets:
            pending.setdefault(t, []).append(qi)
        if many_sources:
            _dijkstra_dict(s, adj, pending, ans)
        elif len(pending) > 1000:
            # Full SSSP: Dial for tiny weights, else packed heap.
            if max_w <= 256:
                _dial_full(s, adj, n, max_w, targets, ans)
            else:
                _dijkstra_packed(s, adj, n, None, True, targets, ans,
                                 sink_skip, has_zero)
        else:
            _dijkstra_packed(s, adj, n, pending, False, None, ans,
                             False, has_zero)

    # Answers are ints now; convert to bytes once per unique value.
    cache = {}
    out = []
    for d in ans:
        if d is None:
            d = -1
        b = cache.get(d)
        if b is None:
            b = str(d).encode()
            cache[d] = b
        out.append(b)
    return b"\n".join(out) + b"\n"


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
