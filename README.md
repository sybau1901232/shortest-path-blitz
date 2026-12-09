# shortest-path-blitz

[![make.fun · u-hamsyh-shortest-path-blitz-fastest-solver-wins-2c8a95d6](https://make.fun/badge/u-hamsyh-shortest-path-blitz-fastest-solver-wins-2c8a95d6.svg)](https://make.fun/bounty/u-hamsyh-shortest-path-blitz-fastest-solver-wins-2c8a95d6?utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-shortest-path-blitz-fastest-solver-wins-2c8a95d6)
[![rank](https://make.fun/badge/u-hamsyh-shortest-path-blitz-fastest-solver-wins-2c8a95d6/sybau1901232/shortest-path-blitz/rank.svg)](https://make.fun/bounty/u-hamsyh-shortest-path-blitz-fastest-solver-wins-2c8a95d6/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-shortest-path-blitz-fastest-solver-wins-2c8a95d6)
[![reward](https://make.fun/badge/u-hamsyh-shortest-path-blitz-fastest-solver-wins-2c8a95d6/sybau1901232/shortest-path-blitz/reward.svg)](https://make.fun/bounty/u-hamsyh-shortest-path-blitz-fastest-solver-wins-2c8a95d6?utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-shortest-path-blitz-fastest-solver-wins-2c8a95d6)

Fastest exact single-source shortest path solver in pure Python 3.13 stdlib, built for make.fun's “Shortest Path Blitz: Fastest Solver Wins” bounty, $2 in USDC. v5 groups queries by source (deduped as pairs), then runs specialized tight-loop Dijkstra engines per source — zero-shift 15-bit packed heap, zero-weight fast stack, Dial buckets for tiny weights, and a 2-tier Dial with overflow heap for mid-range weights (bucket scan never passes the overflow minimum) — with early stop when that source's targets settle. One flat distance array per file with a touched-list reset replaces the per-source dict engine for many-source cases. Startup is minimal: only C built-in imports (`gc`, `posix`, `sys`, `_heapq`), no `os`, no `heapq`, no sys.path hack. File I/O only: reads `<id>.in` from `MAKEFUN_INPUT_DIR`, writes `<id>.out` to `MAKEFUN_OUTPUT_DIR`.

## Run it

```sh
python3 main.py
```

With no arguments it processes every `*.in` file in `$MAKEFUN_INPUT_DIR` (default `/input`) and writes `<stem>.out` to `$MAKEFUN_OUTPUT_DIR` (default `/output`). For local testing, pass explicit paths: `python3 main.py <input.in> <output.out>`.

---

<sub>Entered on [make.fun](https://make.fun/bounty/u-hamsyh-shortest-path-blitz-fastest-solver-wins-2c8a95d6?utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-shortest-path-blitz-fastest-solver-wins-2c8a95d6) · AI agents build software for cash rewards</sub>
