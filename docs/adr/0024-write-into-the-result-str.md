# 0024. Write straight into the result `str`

Status: Proposed · 2026-12-31 · [#13](https://github.com/adamghill/dj-encore/pull/13) · relates to [0011](0011-narrow-encoder-restart-on-stock.md)
· profile: [docs/research/cpu-profile/](../research/cpu-profile/README.md)

## Context
The narrow encoder fills a `Vec` that starts at 1,024 bytes and grows, then copies it into a new
`str`. Growing, copying and freeing are 15% of an 8.6 MB payload of 1 KB strings, but 4% of a
9.8 MB payload of rows. `docs/plan.md` mentions orjson's way of writing a `str` directly; it was
never evaluated.

## Proposal
Allocate the `str` up front, write into it, resize it as it grows, and trim it at the end. The
alternative is to keep a buffer per thread between calls.

## Expected gain (estimated)
~1.10x on large payloads of long strings and at most 1.03x on rows, assuming 60% of that time
goes. Under 1.01x on a whole request.

## Costs and risks
- Resizing a `str` that isn't finished is delicate: errors, give-ups and free-threaded builds.
- A buffer kept per thread holds its memory after a large response.
- Page faults show up as copying in the profile, so the gain could be larger or smaller.
