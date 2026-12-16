# dj-encore

Django's `DjangoJSONEncoder`, in Rust: the same output as
`json.dumps(obj, cls=DjangoJSONEncoder)`, character for character, in a fraction of the time.

**Status: pre-alpha.** Two native paths. A payload made of dicts, lists, strings, numbers,
booleans, `None` and Django's `datetime`/`date`/`time`/`timedelta`/`Decimal`/`UUID` values
is encoded entirely in Rust. Anything else (a lazy string, a dict subclass, a custom object)
runs CPython's encoder, with Django's types still formatted in Rust. The design is in
[docs/plan.md](docs/plan.md), the decisions in [docs/adr/](docs/adr/README.md).

| Python 3.14, Django 6.1, median | stock | dj-encore |
|---|---:|---:|
| 10,000 rows, 2 aware datetimes + a `Decimal` each | 30.2 ms | 3.9 ms (7.8x) |
| 10,000 rows like an API export (ints, strings, 2 datetimes) | 28.4 ms | 4.3 ms (6.6x) |
| 10,000 rows of ints, strings, floats and bools | 4.1 ms | 2.3 ms (1.7x) |
| `{"id", "name", "at"}` with one datetime | | 2.5x |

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
    "NATIVE_ENCODE": True,  # False: CPython encodes the structure; only Django's types are native
}
```

A type left out of `NATIVE_TYPES` goes through Django's `DjangoJSONEncoder.default()` in
Python, as in stock.

## When stock runs

The Rust encoder takes a call only when it can promise stock's output, and gives up before
running any of your code, so stock can then encode the call exactly as it would have:

- options other than `ensure_ascii=True` without `indent` or `sort_keys` (any ASCII
  `separators` are fine), an encoder overriding `iterencode`;
- values it doesn't handle: dict, list and tuple subclasses, lazy strings, custom objects,
  datetimes with a `tzinfo` other than `datetime.timezone` or `zoneinfo.ZoneInfo`, keys other
  than str/int/float/bool/None, nesting deeper than 128, cycles.

When it gives up, Django's types in that call are still formatted in Rust by the native
`DjangoJSONEncoder.default`, except subclasses of them, other tzinfos and lazy strings, which
get Django's own `default`. At startup each type's output is checked against this Django's;
a type that differs (Django 6.2 changes datetime output) is left to Django, with a warning.

A give-up costs the time already spent. Lists of similar rows give up on the first row, so this
is small, except for a payload without Django types whose only unsupported value is near its
end: that can take ~1.5x stock.

## License

MIT.
