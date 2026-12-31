# 0021. No `memcpy` calls for tiny copies

Status: Proposed · 2026-12-31 · [#13](https://github.com/adamghill/dj-encore/pull/13) · relates to [0011](0011-narrow-encoder-restart-on-stock.md)
· profile: [docs/research/cpu-profile/](../research/cpu-profile/README.md)

## Context
The narrow encoder appends many pieces of a few bytes: separators, quotes, short keys, digits.
Each is a capacity check and usually a call to libc's `memcpy`. Together those are 27% of 10,000
rows with datetimes and a `Decimal`, 35% of the export rows, and 40% of rows of ints.

## Proposal
Keep some spare capacity in the buffer, and write short pieces with fixed-size stores. Longer
pieces still use `memcpy`.

## Expected gain (estimated)
1.31x on int rows, 1.21x on export rows, 1.10-1.13x on the others, assuming 70% of the `memcpy`
time and 40% of the capacity checks go. ~1.02x on a whole request for 1,000 rows.

## Costs and risks
- More unsafe Rust, with a rule every write must follow (enough spare capacity).
- Overlaps [0023](0023-cache-escaped-keys.md): both together are ~1.4x on export rows, not the product.

## Before building
Profile Linux. This was measured on macOS only, whose `memcpy` copies the last few bytes one at a
time; the gain may be smaller elsewhere.
