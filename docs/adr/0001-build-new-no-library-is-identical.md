# 0001. Build a new encoder: no existing JSON library can give stock's output

Status: Accepted · 2026-12-16 · not yet committed

## Context
Every `JsonResponse`, `JSONField` write and `json_script` runs
`json.dumps(obj, cls=DjangoJSONEncoder)`. On a 10,000-row list with two datetimes and a
`Decimal` per row, that takes ~29 ms, and ~70% of it is `DjangoJSONEncoder.default()` formatting
values in Python. The dj-overdrive rule is that code mustn't be able to tell the library is
installed (`../dj-overdrive/docs/conventions.md`), so a faster encoder has to return the same `str`
and raise the same exceptions.

## What we measured
Each library was run against stock on a small corpus (`docs/research/compat.py`), with its
closest options:

- **orjson, msgspec, ssrjson, python-rapidjson**: compact separators only, non-ASCII not
  escaped, different float forms (`1e-05`), NaN or big ints handled differently, `bytes`
  instead of `str`. Datetimes keep microseconds (Django truncates to milliseconds).
- **ujson**: closest, with `separators=(", ", ": ")` and `escape_forward_slashes=False`, but
  `1e-05` → `1e-5`, `\x7f` not escaped, and `Decimal` written as a number (`1.5`, stock `"1.50"`).
- **simplejson**: identical on the corpus with `allow_nan=True`, but `Decimal` is a number
  (`1.50`), its defaults differ, and with Django's `default` it's slower than stock.

`just compare` keeps these measurements current.

## Decision
Build a new library, dj-encore (Rust, PyO3), whose output is stock's, byte for byte. Don't wrap
another library and rewrite its output: re-parsing every float, string and separator is more
work than encoding.

## Consequences
- A second Rust build and release pipeline in the dj-overdrive family (dj-mint's is the template).
- The speed ceiling is lower than orjson's or msgspec's: they're free to choose their output.
