# 0019. `indent=` in the narrow encoder

Status: Proposed · 2026-12-31 · [#13](https://github.com/adamghill/dj-encore/pull/13) · relates to [0010](0010-full-encoder-deferred.md), [0011](0011-narrow-encoder-restart-on-stock.md), [0012](0012-stdlib-dumps-and-streams-later.md)
· profile: [docs/research/cpu-profile/](../research/cpu-profile/README.md)

## Context
`indent` sends the whole call to stock: 85% of the time is outside Rust. 1,000 rows with
`indent=2` take 0.98 ms (stock 3.11), against ~0.35 ms without it. [0010](0010-full-encoder-deferred.md) defers `indent` as part of
the full encoder; adding it alone wasn't considered.

## Proposal
Take an exact `int` or ASCII `str` `indent` in Rust, and give up on anything else.

## Expected gain (estimated)
**~2.3-2.5x**, assuming the extra whitespace adds 10-20%.

## Costs and risks
- Another layout to match: empty containers, and the item separator `indent` changes. Stock's code
  for it differs by Python version, so every version needs the fuzz tests.
- Mostly debug output. Django's serializers and `dumpdata --indent` use `json.dump`, so they gain
  nothing without the serializers' hook ([0012](0012-stdlib-dumps-and-streams-later.md)).

## Before building
Find a real use. If [0018](0018-sort-keys-in-rust.md) is built, consider both together, since they widen the same checks.
