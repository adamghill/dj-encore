# 0025. Cheaper small calls

Status: Proposed · 2026-12-31 · [#13](https://github.com/adamghill/dj-encore/pull/13) · relates to [0011](0011-narrow-encoder-restart-on-stock.md)
· profile: [docs/research/cpu-profile/](../research/cpu-profile/README.md)

## Context
A 3-key dict takes 0.97 µs (stock 2.62). Most of it is outside dj-encore: building the encoder in
`json.dumps` is stock code. Two parts are dj-encore's:

- `"iterencode" not in self.__dict__` in `encode`: 64 ns, because it creates the instance's dict.
- Allocating and freeing the 1,024-byte buffer: 43 ns.

## Proposal
Check for an `iterencode` on the instance without creating its `__dict__`, and use a buffer on the
stack until the output outgrows it.

## Expected gain (estimated)
**~1.08x** on the 3-key dict, for both. Under 1.01x on a whole request, even a tiny one.

## Costs and risks
- The check must still catch an `iterencode` set on the instance, and must not run user code
  ([0011](0011-narrow-encoder-restart-on-stock.md)).
- A stack buffer adds a second kind of storage to the encoder. [0024](0024-write-into-the-result-str.md) changes the same code.
