# 0020. Escape non-ASCII text in bulk

Status: Proposed · 2026-12-31 · [#13](https://github.com/adamghill/dj-encore/pull/13) · relates to [0011](0011-narrow-encoder-restart-on-stock.md), [0015](0015-small-gains-deferred.md)
· profile: [docs/research/cpu-profile/](../research/cpu-profile/README.md)

## Context
**dj-encore is slower than stock on some non-ASCII text**, which breaks "never slower than stock"
(`AGENTS.md`). `just bench` misses it: its only non-ASCII case is an emoji mix, which is faster.

| Text, 200 characters | against stock |
|---|---:|
| ASCII | 3.35x |
| French prose | 0.98-1.16x (three runs) |
| Chinese | 1.21x |
| Cyrillic | 0.94-0.99x (three runs) |
| English with curly quotes | 0.94x |
| dense accents | **0.69x** |
| all `é` | **0.55-0.67x** (three runs) |

About 97% of the dense-accents case is escaping. Each escaped character is a call to `escape_char`
with its own capacity check, and each short run between two escapes is a `memcpy`.

## Proposal
Reserve the space for a string once, and write the 6-byte escapes straight into it, in one loop.
Add accented, Cyrillic and curly-quote cases to `tests/bench/bench.py`, so `just bench` fails
until this is fixed.

## Expected gain (estimated)
**At least 1.35x** on dense accents, which only matches stock. 2x may be possible, but that's a
guess. Nothing on ASCII.

## Costs and risks
- More unsafe Rust.
- Reserving for the worst case is 6 bytes a character (12 above U+FFFF), so long strings need a
  cap or a counting pass.
- [0015](0015-small-gains-deferred.md)'s string scan doesn't fix this: it speeds up only the text before the first escape. The two
  change the same function, so build them with each other in mind.
