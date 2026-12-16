# 0012. Plain `json.dumps` and `json.dump` to streams: not patched

Status: Deferred · 2026-12-16

## Context
Two more callers could go native: plain `json.dumps` without `cls` (the stdlib
`JSONEncoder`), and `json.dump` to a stream. Django's `json`/`jsonl` serializers use
`json.dump`, which calls `iterencode()` and writes each chunk.

## Decision
Leave both alone for now (the user's call: "later").

## Consequences
- Plain `json.dumps` has no `default` for Django types, so phase 1 has nothing to speed up
  there. It would only matter with a full or narrow encoder ([0010](0010-full-encoder-deferred.md),
  [0011](0011-narrow-encoder-restart-on-stock.md)).
- `json.dump` with `cls=DjangoJSONEncoder` already gets the native `default`: it calls the same
  method. Only patching the stream path itself is deferred, because the number of `write()`
  calls can be observed.
