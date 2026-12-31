# 0023. Cache escaped dict keys between rows

Status: Proposed · 2026-12-31 · [#13](https://github.com/adamghill/dj-encore/pull/13) · relates to [0008](0008-free-threaded-runs-native.md), [0011](0011-narrow-encoder-restart-on-stock.md), [0014](0014-no-dumps-rows.md)
· profile: [docs/research/cpu-profile/](../research/cpu-profile/README.md)

## Context
Rows repeat the same keys, usually the same `str` objects, and each is scanned and copied again.
Keys and their `": "` are 33% of int rows, 29% of export rows, 21% of rows with datetimes and a
`Decimal`, and 14% of the mixed rows: 9-13.5 ns a key.

## Proposal
Within one `encode` call, keep the last rows' keys already escaped, with quotes and separator, and
look them up by the key's address and position. A hit is one comparison and one copy.

[0014](0014-no-dumps-rows.md) rejected `dumps_rows`, which also escaped each key once, because it was a public function
callers had to adopt. This needs no API.

## Expected gain (estimated)
1.27x on export rows, 1.25x on int rows, 1.10-1.18x on the others, assuming ~3.5 ns a key.
~1.01x on a whole request for 1,000 rows.

## Costs and risks
- The cache must hold a reference to each key, or a freed key's address could be reused ([0008](0008-free-threaded-runs-native.md)).
- It must be bounded, and must not slow a single small dict (the 3-key case in `just bench`).
- Helps only when rows share key objects: `values()` rows do, parsed JSON may not.
- Overlaps [0021](0021-no-memcpy-for-tiny-copies.md): both together are ~1.4x on export rows, not the product.
