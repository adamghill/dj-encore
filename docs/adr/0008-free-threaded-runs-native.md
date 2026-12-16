# 0008. Free-threaded builds run the native path

Status: Accepted · 2026-12-16 · not yet committed · replaces the scaffold's "free-threaded runs stock"

## Context
The scaffold sent free-threaded builds (3.13t, 3.14t) to stock, because the planned full encoder
would read dicts and lists in place, which without the GIL needs CPython's critical-section API.

## Decision
The module is `gil_used = false`, and free-threaded builds use the native `default`:

- It reads only immutable objects: datetime fields, a `UUID`'s `int`, `str(Decimal)`.
- Its shared state is set once (`init`, a `PyOnceLock`) or atomic (the `NATIVE_TYPES` mask, the
  test counters).
- It reads no containers. Stock's C encoder still walks them, exactly as in stock.

## Consequences
- Free-threaded projects get the same ~3x as everyone else.
- A full encoder ([0010](0010-full-encoder-deferred.md)) would read containers and has to revisit
  this: critical sections, or stock on free-threaded builds.
