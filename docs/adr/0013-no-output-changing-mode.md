# 0013. No minify mode: compact output is a stock option, per response

Status: Rejected (a dj-encore setting) · 2026-12-16 · relates to [0011](0011-narrow-encoder-restart-on-stock.md)

## Context
In an experimental REST prototype's export benchmark, its response is 2.70 MB against 2.28 MB for Rapid and
modern-rest (msgspec). The idea: a dj-encore setting that writes compact JSON (no space after
`,` and `:`), "identical to stock except whitespace".

## What we measured
The export-shaped 10,000-row payload, prototype narrow encoder
([0011](0011-narrow-encoder-restart-on-stock.md)):

| Separators | bytes | gzip -6 | stock | narrow |
|---|---:|---:|---:|---:|
| default `(", ", ": ")` | 2,561,280 | 187,047 | 29.5 ms | 4.18 ms |
| compact `(",", ":")` | 2,361,281 | 185,831 | 30.1 ms | 4.25 ms |

Compact output is 7.8% smaller uncompressed, 0.6% smaller gzipped, and no faster to encode.
Whitespace is about half of the gap to Rapid. The rest is the prototype's format: an extra
`model` key per row, and `é` escaped as `\u00e9` where msgspec writes UTF-8. msgspec's
microsecond datetimes partly offset that.

## Decision
No dj-encore setting that changes output. Compact JSON is already a stock option:
`JsonResponse(data, json_dumps_params={"separators": (",", ":")})`, or `separators=` to
`json.dumps`. The narrow encoder supports any ASCII separators with output identical to stock,
so a caller who opts in per response gets both. A library that wants it (a REST framework, as a
view option or setting) offers it there.

## Why not a global mode
A global mode changes every `DjangoJSONEncoder` caller, not only API responses:
- `JSONField` values written as text (SQLite, MySQL, `json` columns on Postgres);
- `json_script` output;
- cache keys and ETags computed from response bodies;
- tests that compare JSON strings.

That breaks the identity rule (`../dj-overdrive/docs/conventions.md`) for a saving gzip mostly
removes.

## Revisit if
`ensure_ascii=False` (UTF-8 instead of `\uXXXX`) is wanted for size: also a stock option, so
the same per-caller answer applies. The narrow encoder would need a non-ASCII output path
(`_json.c`'s `escape_unicode`, which leaves 0x7f and non-ASCII raw).
