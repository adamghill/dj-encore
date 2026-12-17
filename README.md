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

In a Django project, where the encoder is one part of a request (`just bench-django`: the
test client, middleware, the ORM on in-memory SQLite, output checked identical to stock's):

| Python 3.14, Django 6.1, median | stock | dj-encore |
|---|---:|---:|
| `JsonResponse` view, 25 rows of `.values()` | 0.39 ms | 0.29 ms (1.3x) |
| `JsonResponse` view, 1,000 rows | 8.7 ms | 5.1 ms (1.7x) |
| `JsonResponse` view, 10,000 rows (an export) | 83 ms | 51 ms (1.6x) |
| a template with `json_script`, 100 rows | 1.09 ms | 0.72 ms (1.5x) |
| `JSONField(encoder=DjangoJSONEncoder)`, `bulk_create` of 1,000 rows | 21.4 ms | 17.7 ms (1.2x) |
| `serializers.serialize("json")` (`dumpdata`), 1,000 rows | 22.0 ms | 19.1 ms (1.15x) |
| a one-row detail view, a one-row `save()` | | ~1.05x |

What it saves grows with the number of Django-typed values encoded: about 3.5 µs a row here,
so tens of microseconds on a 25-row page, milliseconds on a 1,000-row list, and nothing you'd
notice on a one-object response.

`just compare` runs the same payloads through json, simplejson, ujson, orjson and msgspec as
well; of those, only simplejson and ujson give stock's output, and only on some payloads.

## Why

Every `JsonResponse`, `json_script` and `serializers.serialize("json")` goes through
`DjangoJSONEncoder`, and so does every write to a `JSONField(encoder=DjangoJSONEncoder)`.
CPython's C encoder handles dicts, lists, strings and numbers, but each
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

That's all: `JsonResponse`, `json_script`, `serializers.serialize("json")`, a
`JSONField(encoder=DjangoJSONEncoder)` and anything else passing `cls=DjangoJSONEncoder`, or a
subclass of it, use the native encoder. Or call it directly:

```python
from dj_encore import dumps, DjangoJSONEncoder

dumps(obj)                              # json.dumps(obj, cls=DjangoJSONEncoder)
json.dumps(obj, cls=DjangoJSONEncoder)  # the class, without the patch
```

### django-ninja

Ninja's `NinjaJSONEncoder` subclasses `DjangoJSONEncoder`, so ninja needs no change either. It
overrides `default`, which keeps the whole-payload Rust encoder out (it can't know what ninja's
`default` would do), but ninja's `default` hands datetimes, `Decimal`s and UUIDs to
`super().default()`, and that is the Rust one. Encoding 1,000 rows with two datetimes, a
`Decimal` and a UUID took 2.40 ms instead of 4.67 ms (1.9x), with identical output. Encoding is
only part of a ninja request (Pydantic validates the response first), so the request as a whole
gains less.

### Django REST framework

DRF's `JSONRenderer` uses its own encoder, not `DjangoJSONEncoder`, so dj-encore doesn't change
it.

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
get Django's own `default`. At startup each type's output is checked against this Django's.
Django 6.2 writes datetimes and times with 1-999 µs differently (no `.000`); dj-encore knows
both and follows the installed Django. A type whose output still differs is left to Django,
with a warning.

A give-up costs the time already spent. Lists of similar rows give up on the first row, so this
is small, except for a payload without Django types whose only unsupported value is near its
end: that can take ~1.5x stock.

## Limitations and trade-offs

- **It only speeds up `DjangoJSONEncoder`.** DRF's renderer, plain `json.dumps` and `json.dump`
  to a stream are left alone.
- **The gain depends on how many datetimes, `Decimal`s, UUIDs, etc. a response holds.** On a
  one-object response or a short page it is tens of microseconds. It counts on lists, exports
  and bulk `JSONField` writes.
- **It's a compiled extension.** Wheels are built for CPython 3.11-3.14 on Linux (glibc), macOS
  and Windows. Elsewhere, including free-threaded 3.14t, pip builds it from source, which needs a
  Rust toolchain.
- **It depends on CPython's and Django's internals** (`AGENTS.md` lists them). A release that
  changes one is caught by the startup checks, which hand the affected type, or the whole
  payload, back to stock, with a warning. The output stays right, but the speed goes until
  dj-encore is updated.
- **It's pre-alpha.**

### Or switch to orjson or msgspec

They're faster on most payloads. msgspec is about 2.5x faster than dj-encore on rows with
datetimes and `Decimal`s; both are 2.5-3x faster on rows of plain JSON types and 5-9x on a small
dict. orjson is slower than dj-encore on rows full of Django's types (it calls back into Python
for `Decimal` and `timedelta`). But neither writes Django's output. Both use compact
separators, keep microseconds in datetimes where Django keeps milliseconds, and don't escape
non-ASCII. orjson writes `+00:00` where Django writes `Z` and can't encode a `Decimal` without a
`default`; msgspec writes some floats differently (`1e16` for `1e+16`). Switching means changing
each renderer, view or field that encodes, and every client, snapshot test, cache key or
signature that depends on the exact bytes.

Choose them if you need the speed and control both ends. Choose dj-encore if Django's output is
a contract you can't change, if what encodes is code you don't own (third-party apps, the admin,
`JSONField`), or if you want the gain from a line in `INSTALLED_APPS`.

## License

MIT.
