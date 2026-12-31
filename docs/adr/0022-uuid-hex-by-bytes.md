# 0022. Format UUIDs a byte at a time

Status: Proposed · 2026-12-31 · [#13](https://github.com/adamghill/dj-encore/pull/13) · relates to [0015](0015-small-gains-deferred.md)
· profile: [docs/research/cpu-profile/](../research/cpu-profile/README.md)

## Context
`uuid()` in `src/lib.rs` shifts a `u128` once for each of the 32 hex digits. That loop is ~47 ns a
UUID: 27% of rows with two UUIDs, and 9% of rows with one among other types.

## Proposal
Take the value's 16 bytes and write two digits at a time from a 256-entry table, as `PAIRS` does
for decimal digits.

## Expected gain (estimated)
**1.29x** on rows with two UUIDs and 1.08x on the mixed rows, assuming ~8 ns a UUID. ~1.01x on a
whole request for 1,000 rows.

## Costs and risks
Few: one function, the same output, no invariant touched. Reading the UUID's `int` (another 11.5%)
stays. It's separate from [0015](0015-small-gains-deferred.md)'s direct writes, which remove the temporary `str`.
