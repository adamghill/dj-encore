# 0008. Free-threaded builds run the native path

Status: Accepted · 2026-12-16 · not yet committed · replaces the scaffold's "free-threaded runs stock"; narrow encoder with critical sections added the same day

## Context
The scaffold sent free-threaded builds (3.13t, 3.14t) to stock, because the planned full encoder
would read dicts and lists in place, which without the GIL needs CPython's critical-section API.

## Decision
The module is `gil_used = false`, and free-threaded builds use the native `default`:

- It reads only immutable objects: datetime fields, a `UUID`'s `int`, `str(Decimal)`.
- Its shared state is set once (`init`, a `PyOnceLock`) or atomic (the `NATIVE_TYPES` mask, the
  test counters).
- It reads no containers. Stock's C encoder still walks them, exactly as in stock.

The narrow encoder ([0011](0011-narrow-encoder-restart-on-stock.md)) runs there too (decided
2026-12-16, replacing a first version that kept it off on free-threaded builds). It reads lists
and dicts in place, so it holds each one's per-object lock (a critical section, PyO3's
`with_critical_section`) while reading it, as CPython's own `json` module does from 3.15. On
GIL builds that call compiles to nothing, so there is one code path for every build. A nested
critical section can release an outer one while it waits, so the loops also hold a reference
to each item they read and re-check the container's size before each read; a change of size
gives up.

Measured (scratch copy, 3.14.10t, 10k rows): locks cost ~2% (4.59 → 4.68 ms; stock 30.7 ms);
GIL builds unchanged. With 4 threads replacing items while 4 encode: without the locks the
narrow encoder segfaults within a second; with them, none in any run.

Alternatives: copy each list before reading it (an allocation per container, costlier than an
uncontended lock); keep the narrow encoder off on free-threaded builds (~2.4x slower there,
and no safer: see below).

## Consequences
- Free-threaded projects get the narrow encoder's ~6.5x, not phase 1's ~3x.
- The locks make the narrow encoder safe against concurrent changes, not the whole call: when
  a container changes size it gives up, and stock runs. **CPython 3.14t's own C encoder has no
  locks and segfaults under the same test** (plain `json.dumps`, no Django), so a payload
  shared with writer threads is unsafe there with or without dj-encore.
- Tests: `tests/unit/test_threads.py` (same-size changes only, so give-ups don't hand the race
  to stock; it crashes an unlocked build); `just matrix` runs 3.14t.
