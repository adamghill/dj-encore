# 0018. `sort_keys=True` in the narrow encoder

Status: Proposed · 2026-12-31 · [#13](https://github.com/adamghill/dj-encore/pull/13) · relates to [0010](0010-full-encoder-deferred.md), [0011](0011-narrow-encoder-restart-on-stock.md)
· profile: [docs/research/cpu-profile/](../research/cpu-profile/README.md)

## Context
`sort_keys=True` sends the whole call to stock's C encoder: 88% of the time is outside Rust.
1,000 rows take 1.28 ms (stock 3.46), against ~0.35 ms unsorted in Rust. [0010](0010-full-encoder-deferred.md) defers `sort_keys`
as part of the full encoder; adding it alone wasn't considered.

## Proposal
Take `sort_keys is True` when every key is an exact `str`, and give up on any other key.

## Expected gain (estimated)
**~2.5x**, assuming the sort adds ~0.15 ms per 1,000 rows. Django's `forms.JSONField.has_changed`
does two sorted dumps: ~1.3x, or 2 µs a call.

## Costs and risks
- Widens the narrow encoder towards [0010](0010-full-encoder-deferred.md). The order must match Python's `str` comparison.
- Needs a sorted list of items per dict, with references held on free-threaded builds.

## Before building
Find a real use with payloads large enough to matter.
