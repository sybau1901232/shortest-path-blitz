#!/usr/bin/env python3
"""Shortest Path Blitz solver — v5.1 (Phase 4B): heavy solver.

Imported lazily by the thin main.py entrypoint, only for large graphs
(m > 250 or n > 200). Everything from v5 is kept: zero-shift 15-bit
packed Dijkstra, touched-list reset, Dial 128 / 2-tier Dial, sink-skip
and the specialised zero / no-zero engines (see main.py for the list).

Phase 4B addition — EXACT FLOAT-64 HEAP, TESTED AND DROPPED:
a float heap key float(nd + v) is exact ONLY when
(n-1)*max_w < 2**38 (every shifted key < 2**53), but A/B on Python
3.13 showed it LOSES: f06 +4.9%/+5.8%, f09 +4.9%/+9.9%,
bnd7 +5.4%, bnd8 +9.1% net over two sessions (identical-code p1
control: -0.5%). The int()/float() conversions per heap op cost more
than any comparison saving -- CPython small-int compares are already
fast. The float variants were removed; the exact int heap stands.
"""
import gc
from _heapq import heappop, heappush

# Exact Python int, strictly greater than any possible path (~1e16),
# stored SHIFTED left by 15 (see breakthrough 2).
SHIFT = 15
MASK = 0x7FFF  # N <= 25,000 < 2**15, so node ids fit in 15 bits
INF = (10 ** 20) << SHIFT

gc.disable()


def _early_nozero(src, adj, dist, touched, pending, ans,
                  _pop=heappop, _push=heappush, _INF=INF,
                  _MASK=MASK, _SHIFT=SHIFT):
    """Early-stop Dijkstra, no zero weights. Flat dist + touched-list
    reset; zero-shift packed heap (d = key - u, nd = d + (e - v))."""
    heap = [src]
    remaining = len(pending)
    while heap and remaining:
        key = _pop(heap)
        u = key & _MASK
        d = key - u
        if d != dist[u]:
            continue
        pair = pending.pop(u, None)
        if pair is not None:
            ans[pair] = str(d >> _SHIFT).encode()
            remaining -= 1
            if not remaining:
                break
        for e in adj[u]:
            v = e & _MASK
            nd = d + (e - v)
            if nd < dist[v]:
                if dist[v] == _INF:
                    touched.append(v)
                dist[v] = nd
                _push(heap, nd + v)


def _early_zero(src, adj, dist, touched, pending, ans,
                _pop=heappop, _push=heappush, _INF=INF,
                _MASK=MASK, _SHIFT=SHIFT):
    """Early-stop Dijkstra with zero weights: zero stack + inline
    chain jump (the best improved neighbour is held back; if it is
    <= the heap minimum and the zero stack is empty we jump straight
    to it, otherwise it MUST be pushed -- a held best that is neither
    jumped to nor pushed is lost forever)."""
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
            u = key & _MASK
            d = key - u
            if d != dist[u]:
                continue
        pair = pending.pop(u, None)
        if pair is not None:
            ans[pair] = str(d >> _SHIFT).encode()
            remaining -= 1
            if not remaining:
                break
        best_d = _INF
        best_v = -1
        for e in adj[u]:
            v = e & _MASK
            w = e - v
            nd = d + w
            if nd < dist[v]:
                if dist[v] == _INF:
                    touched.append(v)
                dist[v] = nd
                if w == 0:
                    zero_q.append(v)
                elif nd < best_d:
                    if best_v != -1:
                        _push(heap, best_d + best_v)
                    best_d = nd
                    best_v = v
                else:
                    _push(heap, nd + v)
        if best_v != -1:
            if not zero_q and (not heap or best_d <= (heap[0] & -32768)):
                jump_v, jump_d = best_v, best_d
            else:
                _push(heap, best_d + best_v)


def _full_nozero(src, adj, targets, ans, dist, touched, sink_skip,
                 _pop=heappop, _push=heappush, _INF=INF,
                 _MASK=MASK, _SHIFT=SHIFT):
    """Full SSSP, no zero weights. sink_skip: record sink distances
    but never push sinks (they have no outgoing edges to expand)."""
    heap = [src]
    while heap:
        key = _pop(heap)
        u = key & _MASK
        d = key - u
        if d != dist[u]:
            continue
        for e in adj[u]:
            v = e & _MASK
            nd = d + (e - v)
            if nd < dist[v]:
                if dist[v] == _INF:
                    touched.append(v)
                dist[v] = nd
                if sink_skip and not adj[v]:
                    continue
                _push(heap, nd + v)
    for t in targets:
        d = dist[t]
        ans[(src, t)] = b"-1" if d == _INF else str(d >> _SHIFT).encode()


def _full_zero(src, adj, targets, ans, dist, touched, sink_skip,
               _pop=heappop, _push=heappush, _INF=INF,
               _MASK=MASK, _SHIFT=SHIFT):
    """Full SSSP with zero weights: zero stack + inline chain jump
    (see _early_zero) + optional sink-skip."""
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
            u = key & _MASK
            d = key - u
            if d != dist[u]:
                continue
        best_d = _INF
        best_v = -1
        for e in adj[u]:
            v = e & _MASK
            w = e - v
            nd = d + w
            if nd < dist[v]:
                if dist[v] == _INF:
                    touched.append(v)
                dist[v] = nd
                if sink_skip and not adj[v]:
                    continue
                if w == 0:
                    zero_q.append(v)
                elif nd < best_d:
                    if best_v != -1:
                        _push(heap, best_d + best_v)
                    best_d = nd
                    best_v = v
                else:
                    _push(heap, nd + v)
        if best_v != -1:
            if not zero_q and (not heap or best_d <= (heap[0] & -32768)):
                jump_v, jump_d = best_v, best_d
            else:
                _push(heap, best_d + best_v)
    for t in targets:
        d = dist[t]
        ans[(src, t)] = b"-1" if d == _INF else str(d >> _SHIFT).encode()


def _dial_full(src, adj, n, max_w, targets, ans,
               _INF=INF >> SHIFT, _MASK=MASK, _SHIFT=SHIFT):
    """Dial's circular buckets for small integer weights (full SSSP).
    Every queued distance lies in [cur, cur + max_w], so a power-of-2
    bucket count > max_w is exact, and nd % size becomes nd & bmask.
    Sinks are recorded but never enqueued. Own unshifted dist: the
    bucket index needs the plain distance, so this engine does not
    share the shifted dist array. A/B (v5): still beats the heap by
    ~37% net on f07 (weights 0..64) after zero-shift -- kept."""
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
        ans[(src, t)] = b"-1" if d == _INF else str(d).encode()


def _dial2_full(src, adj, n, targets, ans, sink_skip,
                _pop=heappop, _push=heappush, _INF=INF >> SHIFT,
                _MASK=MASK, _SHIFT=SHIFT, _B=1024):
    """2-tier Dial + overflow heap for max_w in (256, 65536] with
    mostly small weights (f05/f08). Buckets of size B=1024 hold
    relaxations with nd - cur < B (O(1), no heap); farther ones go
    to a packed overflow heap. When the buckets empty, cur jumps to
    the overflow minimum. INVARIANT (3C fix): cur NEVER passes the
    overflow minimum -- the scan checks it before every step, and
    due items drain into the current bucket (already counted in
    nonempty, so the count is never double-incremented). Zero weights
    work: nd - cur == 0 lands in the current bucket. A/B (v5): still
    beats the heap by ~31% net on f05 and ~9% on f08 -- kept."""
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
            # minimum before every step. (3C fix.)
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
        ans[(src, t)] = b"-1" if d == _INF else str(d).encode()


def solve_heavy(toks) -> bytes:
    """Heavy solver for large graphs only (m > 250 or n > 200, and at
    least one query with s != t). main.py has already split the input
    into byte tokens and handled the trivial / tiny shapes, so toks is
    non-empty here and m > 0."""
    n = int(toks[0])
    m = int(toks[1])
    q = int(toks[2])

    nums = list(map(int, toks))
    edge_end = 3 + 3 * m
    us = nums[3:edge_end:3]
    vs = nums[4:edge_end:3]
    ws = nums[5:edge_end:3]
    qs = nums[edge_end:edge_end + 2 * q:2]
    ts = nums[edge_end + 1:edge_end + 2 * q:2]

    # Dedup queries as C-built tuple pairs (f06: 50,000 -> 25).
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
    # max_w / has_zero / sink_count are C builtins.
    adj = [[] for _ in range(n)]
    for u, v, w in zip(us, vs, ws):
        if u != v:
            adj[u].append((w << SHIFT) | v)
    max_w = max(ws)
    has_zero = min(ws) == 0
    sink_skip = adj.count([]) > max(64, n // 32)

    # ONE flat dist array per file; each source records the nodes it
    # first touches, and only those entries are reset afterwards.
    dist = [INF] * n
    many_sources = len(by_source) > 12
    for s, targets in by_source.items():
        if not adj[s]:
            # Source with no outgoing edge: every target unreachable.
            for t in targets:
                ans_pair[(s, t)] = b"-1"
            continue
        dist[s] = 0
        touched = [s]
        if len(targets) > 1000 and not many_sources:
            # Full SSSP (most nodes are targets anyway): Dial for tiny
            # weights, 2-tier Dial for mid-range max_w (f05/f08 class),
            # else specialized heap.
            if max_w <= 256:
                _dial_full(s, adj, n, max_w, targets, ans_pair)
            elif max_w <= 65536:
                _dial2_full(s, adj, n, targets, ans_pair, sink_skip)
            elif has_zero:
                _full_zero(s, adj, targets, ans_pair, dist, touched,
                           sink_skip)
            else:
                _full_nozero(s, adj, targets, ans_pair, dist, touched,
                             sink_skip)
        else:
            # Early stop (many sources, or few targets): settle only
            # the asked targets.
            pending = {t: (s, t) for t in targets}
            if has_zero:
                _early_zero(s, adj, dist, touched, pending, ans_pair)
            else:
                _early_nozero(s, adj, dist, touched, pending, ans_pair)
            # Whatever is left in pending was never settled: unreachable.
            for pair in pending.values():
                ans_pair[pair] = b"-1"
        for x in touched:
            dist[x] = INF

    return (b"\n".join(map(ans_pair.__getitem__, zip(qs, ts))) + b"\n")
