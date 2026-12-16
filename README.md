# dj-encore

Django's `DjangoJSONEncoder`, in Rust: the same output as
`json.dumps(obj, cls=DjangoJSONEncoder)`, character for character, in a fraction of the time.

**Status: phase 1, pre-alpha.** `DjangoJSONEncoder.default` is native: exact `datetime`, `date`,
`time`, `timedelta`, `Decimal` and `UUID` values are formatted in Rust; CPython's own C encoder
still encodes the structure. The design and the measurements are in [docs/plan.md](docs/plan.md).

| Python 3.14, Django 6.1, median | stock | dj-encore |
|---|---:|---:|
| 10,000 rows, 2 aware datetimes + a `Decimal` each | 29.4 ms | 9.9 ms (3.0x) |
| 10,000 rows of `UUID`/`date`/`time`/`timedelta` | 30.1 ms | 10.5 ms (2.9x) |
| `{"id", "name", "at"}` with one datetime | 2.47 µs | 1.50 µs (1.6x) |
| 10,000 rows of JSON types only | 4.71 ms | 4.71 ms (no `default` calls) |

`just compare` runs the same payloads through json, simplejson, ujson, orjson and msgspec as
well; of those, only simplejson and ujson give stock's output, and only on some payloads.

## Why

Every Django JSON response, `JSONField` write and `json_script` goes through
`DjangoJSONEncoder`. CPython's C encoder handles dicts, lists, strings and numbers, but each
`datetime`, `date`, `time`, `timedelta`, `Decimal`, `UUID` and lazy string is a Python call to
`DjangoJSONEncoder.default()`. On a 10,000-row list with two datetimes per row that is 70% of
the time (18.5 of 25.8 ms), and it can't be won back in Python. orjson and msgspec are fast but
their output differs (separators, datetime precision, float formatting, non-ASCII escaping).

## Install

```bash
pip install dj-encore
```

```python
INSTALLED_APPS = [..., "dj_encore"]
```

That's all: `JsonResponse`, `JSONField`, `json_script` and anything passing
`cls=DjangoJSONEncoder` (REST libraries included) use the native encoder. Or call it directly:

```python
from dj_encore import dumps, DjangoJSONEncoder

dumps(obj)                              # json.dumps(obj, cls=DjangoJSONEncoder)
json.dumps(obj, cls=DjangoJSONEncoder)  # the class, without the patch
```

## Settings

```python
DJ_ENCORE = {
    "ENABLED": True,  # False: nothing is patched, Django is unchanged
    "PATCH": True,  # False: only dumps() and cls=dj_encore.DjangoJSONEncoder are native
    "NATIVE_TYPES": ["datetime", "date", "time", "timedelta", "decimal", "uuid"],
}
```

A type left out of `NATIVE_TYPES` goes through Django's `DjangoJSONEncoder.default()` in
Python, as in stock.

## When Django's own `default` runs

The patch replaces `DjangoJSONEncoder.default`, and the native one hands these values to
Django's, unchanged: subclasses of the six types (freezegun's `FakeDatetime`, a `Decimal`
subclass), datetimes whose `tzinfo` isn't `datetime.timezone` or `zoneinfo.ZoneInfo`, times
with any `tzinfo`, lazy strings, and anything else Django's `default` would reject. At startup
each type's output is checked against this Django's own `default`; a type that differs (Django
6.2 changes datetime output) is left to Django, with a warning.

A subclass overriding `default` and calling `super().default(o)` gets the native one; a
`default=` passed to `json.dumps` replaces it, as in stock.

## License

MIT.
