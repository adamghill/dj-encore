# 0014. No `dumps_rows`: encoding row tuples without building dicts

Status: Rejected · 2026-12-20 · [#3](https://github.com/adamghill/dj-encore/pull/3) · relates to [0011](0011-narrow-encoder-restart-on-stock.md)

## Context
`dumps(list(qs.values()))` builds a dict per row only to encode it. A `dumps_rows(keys, rows)`
taking `values_list()` tuples skips the dicts and escapes each key once.

## What the prototype showed
A scratch build on the narrow encoder: output identical to stock in 4,000 fuzzed cases. Encoding
alone was about 1.4x faster (10,000 rows: 4.3 → 3.1 ms). Query included, against `values()` plus
`dumps`, dj-mint installed in both, 7 columns with 2 datetimes and a `Decimal` (Python 3.14,
Django 6.1):

| rows | Postgres | SQLite |
|---|---:|---:|
| 25 | 1.05-1.09x | 1.01-1.04x |
| 1,000 | 1.0-1.4x (noisy) | 1.02-1.05x |
| 10,000 | 1.13-1.29x | 1.04-1.05x |

## Decision
Don't add it. Encoding is already a small part of the request; fetching rows and converting
database values to Python is most of the rest, and that is dj-mint's to speed up. A few percent on
a page-sized response doesn't pay for a public function that callers must rewrite views to use.

## Consequences
- Revisit if fetching gets much cheaper, or for exports of 10,000 rows or more.
- Found on the way, and not built: `format_type()` makes a temporary `str` for each date, time,
  timedelta and UUID, which the narrow encoder then copies. Writing them straight to the output
  made encoding about 9% faster with no API change, and passed the unit tests.
