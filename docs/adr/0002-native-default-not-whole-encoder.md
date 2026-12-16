# 0002. Phase 1: a native `DjangoJSONEncoder.default`, not a whole encoder

Status: Accepted · 2026-12-16 · not yet committed · relates to [0010](0010-full-encoder-deferred.md), [0011](0011-narrow-encoder-restart-on-stock.md)

## Context
The plan first described a full encoder replacing `DjangoJSONEncoder.encode`. Before building it,
we measured where stock's time goes (`docs/research/bench.py`): the C encoder handles the
structure quickly, and the cost is `default()` formatting Django's types. CPython's own
`datetime.isoformat()` is part of that cost, so Python can't win it back.

## Decision
- Patch `DjangoJSONEncoder.default` with a Rust function. CPython's C encoder still does
  everything else: structure, strings, floats, keys, `indent`, `sort_keys`, errors, recursion.
- The Rust `default` formats exact `datetime`, `date`, `time`, `timedelta`, `Decimal` and `UUID`
  itself ([0004](0004-exact-types-else-djangos-default.md)) and calls Django's own `default`
  for anything else.

## What we measured
Python 3.14.2, Django 6.1.4 (`just compare`, `just bench-micro`):

| Payload | stock | dj-encore |
|---|---:|---:|
| 10,000 rows, 2 aware datetimes + `Decimal` | 29.4 ms | 9.9 ms (3.0x) |
| 10,000 rows of UUID/date/time/timedelta | 30.1 ms | 10.5 ms (2.9x) |
| 3-key dict with a datetime | 2.47 µs | 1.50 µs (1.6x) |

The 9.9 ms splits into 5.4 ms for the C encoder on the structure, 1.4 ms for the `default` hook
itself, and 2.9 ms for native formatting. About 6.8 ms is the floor for this approach.

## Consequences
- Identity is easy to argue and test: only six types' formatting is ours. Most of the plan's
  "Output rules" (floats, escaping, keys, kwargs, recursion, per-version differences) stay
  CPython's and don't need to be matched.
- Subclasses that override `default` and call `super().default(o)` get the native one; a
  `default=` passed to `json.dumps` replaces it, as in stock.
- Payloads without Django types run at stock speed: `default` is never called.
