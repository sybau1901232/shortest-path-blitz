#!/usr/bin/env python3
"""Shortest Path Blitz solver — v5.1 (Phase 4B): thin entrypoint.

main.py only dispatches. It imports NOTHING but C built-ins
(`import gc, posix, sys`) -- no _heapq.so, no solver.py at top level --
so tiny cases never pay to compile the heavy solver (~450 lines) or
load the heap extension:

- m == 0 (f02) or every query s == t: answered here directly.
- Small graphs (n <= 200, m <= 250: ex1-brief, ex2-edges): solved here
  with a small pure-Python Dijkstra (C-level min/index scan).
- Only large graphs lazily import solver.py from this same directory
  (sys.path.insert without `import os`), then solve_heavy() runs the
  full v5 engines. (The float-64 heap was A/B-tested and dropped: it
  loses to the exact int heap on Python 3.13 -- see solver.py.)
"""
import gc
import posix
import sys

gc.disable()

TINY_N = 200
TINY_M = 250


def _tiny(toks, n, m, q):
    """Pure-Python Dijkstra for small graphs. min()/index() are C-level
    scans over at most 200 nodes, so this stays fast with no heap."""
    nums = list(map(int, toks))
    adj = [[] for _ in range(n)]
    for i in range(m):
        u, v, w = nums[3 + 3 * i:6 + 3 * i]
        if u != v:
            adj[u].append((v, w))
    qs = nums[3 + 3 * m:3 + 3 * m + 2 * q:2]
    ts = nums[4 + 3 * m:4 + 3 * m + 2 * q:2]
    ans = {}
    INF = 1 << 62
    for s, t in set(zip(qs, ts)):
        if s == t:
            ans[(s, t)] = 0
            continue
        dist = [INF] * n
        dist[s] = 0
        settled = bytearray(n)
        found = -1
        for _ in range(n):
            d = min(dist)
            if d == INF:
                break
            u = dist.index(d)
            dist[u] = INF
            settled[u] = 1
            if u == t:
                found = d
                break
            for v, w in adj[u]:
                if not settled[v]:
                    nd = d + w
                    if nd < dist[v]:
                        dist[v] = nd
        ans[(s, t)] = found
    return (b"\n".join(str(ans[(s, t)]).encode()
                         for s, t in zip(qs, ts))
            + b"\n")


def main(argv):
    # Bench harness passes explicit paths; the grader runs with no args.
    if len(argv) >= 3:
        jobs = [(argv[1], argv[2])]
    elif len(argv) == 2:
        jobs = [(argv[1], None)]
    else:
        in_dir = posix.environ.get(b"MAKEFUN_INPUT_DIR", b"/input")
        out_dir = posix.environ.get(b"MAKEFUN_OUTPUT_DIR", b"/output")
        try:
            posix.mkdir(out_dir, 0o755)
        except FileExistsError:
            pass
        names = sorted(f for f in posix.listdir(in_dir)
                       if f.endswith(b".in"))
        if not names:
            raise SystemExit("no .in files in " + in_dir.decode())
        jobs = [(in_dir + b"/" + name,
                 out_dir + b"/" + name[:-3] + b".out") for name in names]

    for in_path, out_path in jobs:
        with open(in_path, "rb") as fh:
            data = fh.read()
        toks = data.split()
        n = int(toks[0])
        m = int(toks[1])
        q = int(toks[2])
        if m == 0:
            # No graph: 0 where s == t, else -1. Byte equality is
            # exact here (equal bytes mean equal numbers).
            rest = toks[3:]
            out = b"\n".join(b"0" if rest[i] == rest[i + 1] else b"-1"
                             for i in range(0, 2 * q, 2)) + b"\n"
        else:
            rest = toks[3 + 3 * m:]
            if rest[0::2] == rest[1::2]:
                # Every query is s == t: all answers are 0.
                out = b"\n".join([b"0"] * q) + b"\n"
            elif m <= TINY_M and n <= TINY_N:
                out = _tiny(toks, n, m, q)
            else:
                # Large graph: lazy-import the heavy solver from this
                # same directory (no `import os`; __file__ is a path
                # when run by the grader/bench, "." otherwise).
                here = __file__.rsplit("/", 1)[0]
                sys.path.insert(0, here if here != __file__ else ".")
                from solver import solve_heavy
                out = solve_heavy(toks)
        if out_path is None:
            sys.stdout.buffer.write(out)
        else:
            with open(out_path, "wb") as fh:
                fh.write(out)
            posix.chmod(out_path, 0o644)


if __name__ == "__main__":
    main(sys.argv)
