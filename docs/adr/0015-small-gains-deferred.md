# 0015. Faster floats, strings and serializers: measured, not built

Status: Deferred · 2026-12-30 · relates to [0011](0011-narrow-encoder-restart-on-stock.md),
[0012](0012-stdlib-dumps-and-streams-later.md), [0014](0014-no-dumps-rows.md) · prototype and
scripts: `docs/research/small-gains/`

## Context
Four ways to make the narrow encoder faster were still open: 0012's proposed serializers' hook
(with the `ensure_ascii=False` path it needs), 0014's direct writes, and two that profiling
showed. Floats take as long as in stock, because both call `float.__repr__`, and strings are
scanned for escapes a byte at a time.

## What the prototype showed
Python 3.14.10, Django 6.1.4, Apple silicon.

| Change | per | stock | 0.1.0 | prototype |
|---|---|---:|---:|---:|
| Floats: `zmij`'s digits in CPython's layout | 2-decimal float | 152 ns | 158 ns | **38 ns** |
| | full-precision float | 303 ns | 309 ns | **50 ns** |
| Strings: scan 16 bytes at a time | 200 ASCII characters | 362 ns | 111-156 ns (two runs) | **89 ns** |
| Direct writes: no temporary `str` | UTC datetime | 1,076 ns | 59 ns | **43 ns** |
| Serializers' hook, `ensure_ascii=False` in Rust | 1,000 `Car`s, json | 19.4 ms | 17.4 ms | **7.1 ms** |

On `just bench`, 10,000 plain rows with a float each went from 2.41 to 1.56 ms, and 10,000 rows
with two datetimes and a `Decimal` from 3.52 to 3.21 ms.

**Correctness.** Output matched stock's for 3 million floats, every power of 2 and 10, and
100,000 random strings with both `ensure_ascii` values. The unit tests passed except 19 that
assert the narrow encoder doesn't take `ensure_ascii=False`. Not run: other Pythons, Django's
suite, the mutation check, and the serializers' partial output on errors.

**A problem.** With `ensure_ascii=False` the prototype builds UTF-8 and decodes it, which is
slower than stock on long non-ASCII strings: 754 against 496 ns for 200 accented characters,
1,005 against 526 ns for 200 Chinese ones.

## Decision
Build none of them now. The savings are per value, so they need a lot of data to matter
(scaled from the measurements above):

| Change | saves | 50 rows | 10,000 rows |
|---|---:|---:|---:|
| Already in 0.1.0 (2 datetimes + `Decimal`) | ~2.8 µs a row | ~140 µs | ~28 ms |
| Floats and strings (one float a row) | ~0.09 µs a row | ~4 µs | ~0.9 ms |
| Direct writes (2 datetimes a row) | ~0.03 µs a row | ~1.5 µs | ~0.3 ms |
| Serializers' hook | ~10 µs an object | ~0.5 ms | ~100 ms |

On an ordinary page, all but the last are lost next to one database query. The hook saves the
most, but mostly in `dumpdata` and exports, and it patches another Django internal. Floats would
add a crate, and make the layout of `float.__repr__` dj-encore's to match.

## Revisit if
- **Floats:** someone has a float-heavy response (coordinates, chart series, embeddings). Each
  float saves 0.12-0.26 µs, so 100,000 save 12-26 ms. Take the string scan and the direct writes
  in the same change.
- **The serializers' hook:** someone has slow exports or `dumpdata`. First make
  `ensure_ascii=False` at least as fast as stock on non-ASCII text.
