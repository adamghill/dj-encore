# Plan: a native DjangoJSONEncoder

Status: **phase 1 built** (a native `DjangoJSONEncoder.default`; results under "Phase 1:
measured"), **and the narrow encoder** ([ADR 0011](adr/0011-narrow-encoder-restart-on-stock.md):
whole payloads of builtins and Django's types in Rust, giving up before any user code runs).
The full encoder (phase 2, [ADR 0010](adr/0010-full-encoder-deferred.md)) is deferred. The
decisions are recorded as ADRs in [adr/](adr/README.md). Name: **dj-encore** (a nod to
*encoder*, and to Django Reinhardt's music), module `dj_encore`, settings `DJ_ENCORE`.

## Decisions (December 2026)

| Question | Decision |
|---|---|
| Patch scope | Global patch of `DjangoJSONEncoder.default` (phase 1; phase 2 would patch `encode`), with settings to turn parts off: `ENABLED` (nothing patched), `PATCH` (explicit API only), `NATIVE_TYPES` (types the engine formats; the rest go through `default()`). |
| Plain `json.dumps` (stdlib encoder) | Later, behind its own switch. |
| `json.dump` to streams | Later; left alone in v1. |
| Wheels | Per Python version (cp311-cp314), no abi3: the engine needs the string and datetime C API. |
| Free-threaded builds | Native, both paths (`gil_used = false`): the narrow encoder holds a critical section on each list and dict it reads ([ADR 0008](adr/0008-free-threaded-runs-native.md)). |

## Phases

**Phase 1 (build first): a native `DjangoJSONEncoder.default`.** CPython's C encoder keeps doing
everything it does today; only the formatting of Django's types moves to Rust. Measured
(10,000 rows, 2 aware datetimes each, 3.14, median ms):

| | ms |
|---|---:|
| stock `json.dumps(rows, cls=DjangoJSONEncoder)` | 25.2 |
| datetimes already strings: everything but the datetimes | 4.8 |
| `default=lambda o: X`: the C encoder's `default` hook itself | 6.5 |
| `default=str` (a C call per datetime, CPython's own `isoformat`) | 21.2 |
| `isoformat()` alone, 20,000 datetimes | 13.5 |
| Django's `default()` alone (isoformat, then trim to ms and `Z`) | 21.2 |

So the cost is formatting, and CPython's own `isoformat` is slow; the hook adds ~1.7 ms. A Rust
`default` that formats exact `datetime`, `date`, `time`, `timedelta`, `Decimal` and `UUID`
(the `NATIVE_TYPES` setting) and calls Django's own `default` for anything else should land
near 4.8 + 1.7 + ~1 ≈ **7-8 ms (~3.3x)**, for a fraction of the risk:

- Identity is easy to prove: only six exact types' formatting is ours. Floats, string escaping,
  dict keys, `indent`, separators, error messages, recursion depth and CPython-version
  differences stay CPython's (most of "Output rules" below doesn't apply).
- The patch target is `DjangoJSONEncoder.default`, not `encode`. Subclasses that override
  `default` and call `super().default(o)` get the native one; `default=` passed to `json.dumps`
  replaces it, exactly as in stock. `can_go_native` (iterencode overrides, `check_circular`,
  `indent` on 3.11/3.12) isn't needed: the C or pure-Python encoder calls `default` the same
  way in every case.
- Free-threaded builds are no longer a problem (nothing reads dicts or lists in place), so
  `FREE_THREADED` can go; per-version wheels stay (the datetime C API).
- Tests: the existing differential harness, corpus and Hypothesis strategies apply unchanged;
  `Stats` counts native `default` calls instead of native `encode` calls.

### Phase 1: measured

Python 3.14.2, Django 6.1.4, Apple silicon, `just compare` / `just bench-micro`. Output
identical to stock on every payload (checked before timing).

| Payload | stock | dj-encore | orjson + encore `default` (output differs) | msgspec (output differs) |
|---|---:|---:|---:|---:|
| 10,000 rows, 2 aware UTC datetimes + `Decimal` | 29.4 ms | 9.9 ms (3.0x) | 3.5 ms | 1.5 ms |
| 10,000 rows of UUID/date/time/timedelta | 30.1 ms | 10.5 ms (2.9x) | 1.9 ms | 1.0 ms |
| 3-key dict with a datetime | 2.47 µs | 1.50 µs (1.6x) | 0.21 µs | 0.10 µs |
| 10,000 rows, JSON types only | 4.71 ms | 4.71 ms | 0.93 ms | 1.06 ms |

Of the others, only ujson (`separators=(", ", ": ")`, `escape_forward_slashes=False`) and
simplejson match stock, and only where there's no `Decimal`: both encode it themselves as a
number (ujson `1.5`, simplejson `1.50`; stock `"1.50"`), never calling `default`. ujson with
dj-encore's `default` runs about as fast as dj-encore (9.7 vs 9.9 ms on the first payload,
11.8 vs 10.5 on the second): once `default` is native, CPython's C encoder is no handicap.

Where the 9.9 ms goes (`just bench-micro`):

| Part | ms |
|---|---:|
| C encoder, values already formatted | 5.4 |
| + the `default` hook itself (a `default` returning a constant) | +1.4 |
| + native formatting of 30,000 values (~65-75 ns each, ~28 of it the call) | +2.9 |

Per value, called directly: Django's `default` on an aware datetime 914 ns, native 72 ns (naive
69, date 52, `Decimal` 77, a fixed non-UTC offset 96: the `utcoffset()` call). Skipping
`utcoffset()` for the `timezone.utc` singleton saved ~25 ns per datetime; a two-digit table
another ~8. PyO3's call overhead is ~5 ns over a C builtin's, so a hand-written `PyMethodDef`
isn't worth it. The 7-8 ms estimate above was for 2 values per row; with 3 the floor is
~6.8 ms (structure + hook), so what's left in phase 1 is at most ~3 ms.

Below that floor is phase 2: the hook's ~70 ns per value (circular-reference marker, a Python
call, escaping the returned `str`) and the C encoder itself (5.4 ms vs orjson's ~0.9 ms on the
same structure).

**Phase 2 (optional, later): the full encoder** described below, from ~7-8 ms to the ≤ 3 ms
target. Only if a real workload shows the structure (not the formatting) matters; it carries the
whole "Output rules" and "Risks" list.

## The problem

`json.dumps(obj, cls=DjangoJSONEncoder)` is what every Django JSON response, `json_script` and
serializer runs, and every write to a `JSONField` given `encoder=DjangoJSONEncoder` (its
default encoder is plain `json`'s). CPython's C encoder (`_json.c`) handles dicts, lists, strings
and numbers, but every `datetime`, `date`, `time`, `timedelta`, `Decimal`, `UUID` and lazy string
goes through a Python call to `DjangoJSONEncoder.default()`.

Measured on 3.14.2, Django 6.1.4, 10,000 rows of `{id, name, model_id, price, created_at,
updated_at}` with two aware UTC datetimes per row (1.48 MB of output,
`docs/research/bench.py`, median of 25):

| Case | ms |
|---|---:|
| stock `json.dumps(rows, cls=DjangoJSONEncoder)` | 25.8 |
| `enc.default()` alone, on the 20,000 datetimes, Python loop | 18.5 |
| `datetime.isoformat()` alone, on the 20,000 datetimes | 13.7 |
| stock `json.dumps`, datetimes already strings | 5.4 |
| stock `json.dumps`, datetime keys removed | 3.1 |
| orjson 3.13, native datetimes (output differs) | 2.5 |
| msgspec 0.23, native datetimes (output differs) | 0.9 |
| orjson, datetimes already strings (output differs) | 0.8 |
| ujson 6.1 / simplejson 4.3 with `default=enc.default` (output identical) | 25.1 / 34.7 |

So 70% of the time is `default()` formatting datetimes, and it can't be won back in Python:
pre-formatting the datetimes costs the same as `default()` does (`isoformat()` alone is 13.7 ms).
A small payload (`{"id", "name", "at"}`) takes 2.4 µs stock, 0.2 µs of it constructing the
encoder.

**Target:** ≤ 3 ms on the benchmark above (≈ 8–10x), and never slower than stock on any case,
including the 3-key dict. The floor is set by building a Python `str` from the output (the
existing API returns `str`, not `bytes`) and by one `tzinfo.utcoffset()` call per aware
datetime, which stock also makes.

## What it is

A Rust (PyO3, maturin) encoder whose output is byte-for-byte what
`json.dumps(obj, cls=DjangoJSONEncoder, **kwargs)` returns on the running Python and Django,
with the same exceptions (type, message and, on 3.14, `__notes__`). It is a standalone library:
nothing in it knows about REST frameworks.

## Prior art: none is byte-identical

Each library was run in an isolated env on 3.14 against stock `json.dumps` on the same small
corpus (`docs/research/compat.py`), with its closest options set.

| Library | Identical? | Why not |
|---|---|---|
| orjson 3.13 | no | compact separators only (no `", "`/`": "`), never escapes non-ASCII, `1e-05` → `0.00001`, NaN → `null`, ints > 64 bits raise, returns `bytes`. Datetimes: microseconds or nothing (`OPT_OMIT_MICROSECONDS`), never milliseconds. |
| msgspec 0.23 | no | as orjson, plus `1e16`/`1.2e17` without `+`. Datetimes keep microseconds. |
| ssrjson 0.0.27 | no | compact only, no non-ASCII escaping, non-str keys and big ints raise, no datetimes. |
| python-rapidjson 1.26 | no | compact only, uppercase `é`, `\x7f` not escaped, int keys raise. Datetimes keep microseconds and `+00:00`. |
| ujson 6.1 | no, close | with `separators=(", ", ": ")`, `escape_forward_slashes=False`: `1e-05` → `1e-5`, `\x7f` not escaped. No datetimes: needs `default=`, so no faster than stock (25.1 ms). |
| simplejson 4.3 (C speedups) | close, slower | identical on the corpus with `allow_nan=True`, but different defaults (`use_decimal`, `namedtuple_as_object`, `for_json`, `bigint_as_string`), it doesn't take a stdlib `JSONEncoder` subclass, and datetimes still go through Python `default`: 34.7 ms. |

None can be configured into identity, and the two that come close don't touch the bottleneck.
Wrapping one (e.g. orjson for the structure, then rewriting its output) would mean re-parsing
and rewriting every float, string and separator: more work than encoding. Build new. Useful
pieces to borrow: a shortest round-trip float digit generator (`ryu` / `zmij` crates), and
orjson's technique for writing a `str` directly.

## Output rules to reproduce

Sources: `Lib/json/encoder.py` and `Modules/_json.c` on the 3.11, 3.12, 3.13 and 3.14 branches,
`Python/pystrtod.c`, Django's `django/core/serializers/json.py` on stable/5.2.x, 6.0.x, 6.1.x and
main. Behaviour below was checked by running 3.13.2 and 3.14.2 (`docs/research/edges.py`).

### Which code path stock takes

`JSONEncoder.encode(o)`: a `str` goes straight to `encode_basestring(_ascii)`. Anything else goes
to `iterencode(o, _one_shot=True)`, which uses the C encoder `c_make_encoder` except:

- **3.11 and 3.12: `indent` set → the pure-Python `_make_iterencode`.** 3.13+ passes indent to C.

The C encoder is what the native path copies. Where the Python path is used, the native path
falls back (below).

### kwargs

| kwarg | Stock | Native |
|---|---|---|
| `skipkeys` | skip keys of other types instead of raising | supported |
| `ensure_ascii` | see strings | supported, both values |
| `check_circular` | `False` → no markers; a cycle ends in `RecursionError` | **falls back** |
| `allow_nan` | `False` → `ValueError("Out of range float values are not JSON compliant: nan")` (`%R` of the float) | supported |
| `indent` | int → `' ' * n` (≤ 0 → `""`: newlines only), str used as is; `None` compact | supported on 3.13+ for `int` and `str`; **falls back** on 3.11/3.12 and for any other type |
| `separators` | `(item, key)`; default `(", ", ": ")`, or `(",", ": ")` with indent. C requires `str` (`"U"`) | supported for exact `str`; **falls back** otherwise |
| `sort_keys` | `PyMapping_Items` + `PyList_Sort` of `(key, value)` tuples, so mixed-type keys raise `TypeError: '<' not supported between instances of 'int' and 'str'` before key coercion | supported by calling the same two functions |
| `default` | sets `self.default` on the instance | supported: see `default` below |
| `cls` | the encoder class | see API |

"Falls back" here is always decided before any encoding starts: the whole call goes to stock.

### Types, in the order C checks them (`encoder_listencode_obj`)

| Check | Output | Notes |
|---|---|---|
| `is None` / `is True` / `is False` | `null` / `true` / `false` | identity, before the int check |
| `PyUnicode_Check` (str and subclasses) | the string's code points, escaped | subclass `__str__`/`__repr__` are ignored (`StrEnum`, `TextChoices`, `SafeString` encode their data) |
| `PyLong_Check` (int and subclasses) | `int.__repr__` | `IntEnum` → `1`, subclass `__repr__` ignored. Beyond i64/u64 the native path calls `PyLong_Type.tp_repr`, which raises `ValueError: Exceeds the limit (4300 digits) for integer string conversion...` like stock |
| `PyFloat_Check` (float and subclasses) | non-finite → `NaN`/`Infinity`/`-Infinity` (or the `allow_nan` error); else `float.__repr__` | subclass `__repr__` ignored |
| `PyList_Check \|\| PyTuple_Check` | `[...]` via `PySequence_Fast` | exact list/tuple read in place; a subclass is copied with `list(seq)`, so an overridden `__iter__` is honoured. Tuples are arrays |
| `PyDict_Check` | `{...}` | exact dict without `sort_keys`: `PyDict_Next` order. Subclass or `sort_keys`: `PyMapping_Items(dct)`, so an overridden `items()` is honoured, `OrderedDict.move_to_end` order is kept; items must be 2-tuples (`ValueError: items must return 2-tuples`) |
| anything else | circular check on `id(o)`, then `newobj = default(o)`, encode `newobj` | see `default` |

Empty containers: exact empty list/tuple → `[]`, empty dict → `{}`, with no indent newline.

### Strings

| | `ensure_ascii=True` (C `ascii_escape_unichar`) | `ensure_ascii=False` (C `escape_unicode`) |
|---|---|---|
| `"` `\` | `\"` `\\` | same |
| `\b \f \n \r \t` | short forms | same |
| other < 0x20 | `\u00XX` lowercase hex | same |
| 0x7f | `\u007f` (printable range is 0x20–0x7e) | raw |
| other BMP non-ASCII, incl. lone surrogates | `\uXXXX` lowercase | raw |
| > 0xFFFF | surrogate pair `😀` | raw |
| `/` | raw | raw |

With `ensure_ascii=False` a lone surrogate passes through into the returned `str` (it fails
later, at `.encode()`). The native path builds WTF-8 and decodes with `surrogatepass`, or writes
the `str` directly, so the returned `str` is the same.

### Floats

`float.__repr__` = `PyOS_double_to_string(x, 'r', 0, Py_DTSF_ADD_DOT_0)`: shortest round-trip
digits (Gay's mode 0), exponent form when `decpt <= -4 or decpt > 16`, exponent written
`%+.02d` (`1e-05`, `1e+16`, `1.2345678901234568e+17`), `.0` added to integers
(`1000000000000000.0`), `-0.0` kept. Digits from `ryu`/`zmij`; the layout is ours. Tested over
random bit patterns against `repr`.

### Dict keys (`encoder_encode_key_value`)

`str` (and subclasses) as is; `float` → float rule above (`NaN` key → `"NaN"`, or the
`allow_nan` error); `True`/`False`/`None` → `"true"`/`"false"`/`"null"` (checked before int);
`int` and subclasses → `int.__repr__` (`{IntEnum.A: 1}` → `{"1": 1}`); else skip with `skipkeys`,
or `TypeError: keys must be str, int, float, bool or None, not <tp_name>` (`tp_name`, so
`decimal.Decimal` for C types, plain `Foo` for Python classes). Keys are then escaped like
strings. Duplicate output keys (`{1: .., "1": ..}`) are emitted twice, as stock does.

### Circular references

Markers are the `id()` of every list, tuple, dict and object passed to `default` on the current
path. A repeat → `ValueError: Circular reference detected`. The native path keeps a stack of
pointers. Values the native path formats itself (datetimes etc.) give strings, which can't
recurse, so it skips marking them.

### Recursion depth

Stock wraps each container and each `default` result in `Py_EnterRecursiveCall(" while encoding
a JSON object")`. Measured first failing depth of `[[[...]]]`: 3.13.2 → 9,998 (`maximum
recursion depth exceeded while encoding a JSON object`, a C counter independent of
`sys.getrecursionlimit()`); 3.14.2 → 65,084 (`Stack overflow (used 8144 kB) while encoding a JSON
object`, the real C stack). The native path is iterative (no Rust recursion, so no Rust stack
overflow) and calls `Py_EnterRecursiveCall` at the same points. On 3.12/3.13 that gives the same
depth; 3.11 shares the counter with Python frames, so the depth is checked by a test and an offset
applied if needed. On 3.14 the depth depends on stack usage and the message on the stack size, so
neither can be matched exactly: listed under "Accepted differences".

### Python-version differences to copy

| Behaviour | 3.11 | 3.12 | 3.13 | 3.14 |
|---|---|---|---|---|
| C encoder with `indent` | no (Python path) | no | yes | yes |
| `__notes__` on errors | none | none | none | `when serializing list item 0`, `when serializing dict item 'a'` (`%T item %R`, so `repr(key)` and the qualified type name, e.g. `collections.OrderedDict`), `when serializing X object` (after `default`) |
| Exact dict, not sorted | items list | `PyDict_Next` | `PyDict_Next` | `PyDict_Next` |
| Dict subclass whose storage is empty but `items()` isn't | `{}` | `{}` | `{}` | `{}` on 3.14.2; the 3.14 branch now checks `PyDict_CheckExact` first (gh-110941) and calls `items()` |
| indent, every key skipped | Python path | Python path | `{\n  \n}` | `{}` |

Patch releases change these (the gh-110941 fix landed on the 3.14 branch after 3.14.2), so the
native path doesn't hard-code them by version number. At startup it **probes** stock with a fixed
set of inputs for each row above and picks the matching behaviour. A probe result it doesn't
know switches the native path off for the process (dj-fresco's `selfcheck.py` pattern).

### `DjangoJSONEncoder.default`

Checked with `isinstance`, in this order:

| Type | Django 5.2 – 6.1 | Django main (6.2a, #37108, June 2026) |
|---|---|---|
| `datetime` | `r = o.isoformat()`; if `o.microsecond`: `r = r[:23] + r[26:]` (truncate to ms); `+00:00` suffix → `Z` | `o.isoformat(sep="T", timespec="milliseconds" if o.microsecond // 1000 else "seconds")`, then `Z`: 1–999 µs now gives no fraction instead of `.000` |
| `date` | `o.isoformat()` | same |
| `time` | aware (`utcoffset() is not None`) → `ValueError("JSON can't represent timezone-aware times.")`; else `isoformat()`, `r[:12]` if `microsecond` | `timespec` as for datetime |
| `timedelta` | `duration_iso_string`: `[-]P{days}DT{HH}H{MM}M{SS}[.ffffff]S` on the absolute value | same |
| `Decimal`, `UUID`, `Promise` | `str(o)` | same |
| else | `JSONEncoder.default`: `TypeError: Object of type X is not JSON serializable` (`__class__.__name__`) | same |

The native path formats only **exact** types itself, from their fields: `datetime.datetime`
(with `tzinfo` `None`, exactly `datetime.timezone`, or exactly `zoneinfo.ZoneInfo`; the offset
comes from one `tzinfo.utcoffset(dt)` call, as `isoformat()` makes, then CPython's offset format:
`±HH:MM[:SS[.ffffff]]`), `date`, naive `time`, `timedelta`, `Decimal` (`PyObject_Str`, C), and
`UUID` (8-4-4-4-12 lowercase hex from its `int` slot). Everything else, including subclasses
(freezegun's `FakeDatetime`, pendulum), other tzinfos, aware times and `Promise` (always a
`__proxy__` subclass), goes to a Python call of `self.default(o)`, exactly as stock does. So a
subclass that overrides `isoformat()` or `__str__` still gets its own output.

Which Django rule to apply is picked by the startup probe (a datetime with 500 µs, one with
123,456 µs, a non-UTC offset with seconds, a time with 500 µs). If stock's output matches neither
rule, native formatting of those types is switched off and they go to Python `default`.
`TESTED_DJANGO` and `ALLOW_UNTESTED_DJANGO` work as in dj-fresco.

### When native formatting is off

Native formatting of Django's types needs `self.default` to be Django's: the bound method's
`__func__ is DjangoJSONEncoder.default`. Otherwise (a subclass overriding `default`, or
`json.dumps(default=fn, cls=DjangoJSONEncoder)`), the native path still encodes the structure but
calls `self.default(o)` for every non-JSON type, exactly as stock. A subclass overriding
`encode` already bypasses us; one overriding `iterencode` goes to stock for the whole call.

## API

```python
from dj_encore import dumps, DjangoJSONEncoder

dumps(obj, **kwargs)   # == json.dumps(obj, cls=django's DjangoJSONEncoder, **kwargs)
DjangoJSONEncoder      # subclass of Django's, with the native default(); usable as cls=
```

**Patching (phase 1: `default`; the rest of this paragraph describes phase 2).**
`AppConfig.ready()` replaces `DjangoJSONEncoder.encode` in
`django.core.serializers.json` with the native one (restored when `DJ_ENCORE["ENABLED"]` is
`False`). This one patch covers `JsonResponse`, `json_script`, the json serializers, a `JSONField`
(model or form) given `encoder=DjangoJSONEncoder`, and any user code or REST library passing
`cls=DjangoJSONEncoder` (Django REST framework's renderer doesn't: README), including subclasses that don't override `encode`/`iterencode`. It
doesn't swap `JsonResponse`'s default `encoder` argument: that would only cover one caller and
change `JsonResponse.__init__.__defaults__`. With the kill switch off, Django is unchanged; the
explicit `dumps()` and class stay available (an explicit opt-in).

Not patched in v1: `json.dump()` to a stream (Django's `json`/`jsonl` serializers use it). It
calls `iterencode()` without `_one_shot` and writes each chunk, so the number of `write()` calls
is observable. Plain `json.dumps` without `cls` (stdlib `JSONEncoder`) is out of scope too.

**Unsupported input** never gives partial output. Every fall-back case (table above) is decided
from the encoder's settings before encoding starts. Once started, there is no mid-call fall back:
whatever the native path doesn't handle itself it hands to the same Python call stock would make
(`default`, `items()`, `list(seq)`, `repr`, `PyList_Sort`), so user code runs the same number of
times, in the same order, and its exceptions propagate unchanged. Native errors are raised with
stock's type and message, and on 3.14 the same notes are added with `exc.add_note()`.

## Build

Copy dj-mint's setup: maturin, `python-source = "python"`, PyO3, `lto = "fat"`,
`codegen-units = 1`, the `release.yml` per-platform wheel jobs. One change: **per-version wheels
(cp311–cp314), not abi3.** The fast path needs `PyUnicode_KIND/DATA` (read strings without
creating and caching a UTF-8 copy on the `str`, which `sys.getsizeof` would show), the datetime C
API (`PyDateTime_GET_YEAR` etc.; abi3 would mean `getattr` per field) and `tp_name` for the key
error. That is 4x the wheels. Keep an abi3 build that passes the tests as the sdist/fallback
build, if the slower path is still faster than stock.

## Testing

As in `docs/conventions.md`, comparing with stock, never with hand-written strings:

- **Differential:** `assert_same_as_stock(obj, **kwargs)` runs `json.dumps(obj,
  cls=DjangoJSONEncoder, **kwargs)` with the patch and with `stock()`, compares the `str`
  exactly, and for errors the type, `str(exc)` and `__notes__`. A counter asserts the native path
  ran (or, for fall-back cases, that it didn't).
- **Hypothesis:** recursive strategy of None/bool/int (incl. > 64-bit, `IntEnum`)/float (all bit
  patterns, NaN, ±inf, -0.0)/str (full code-point range incl. lone surrogates)/list/tuple/dict
  (all key types)/subclasses of each, datetimes (all tzinfos incl. fixed offsets with seconds and
  microseconds, fold, years 1–9999), dates, times, timedeltas (`min`, `max`), Decimals (NaN,
  sNaN, exponents), UUIDs, lazy strings; crossed with every kwarg combination. Plus shared
  references (not cycles), cycles through lists, dicts and `default`.
- **Float exhaustive-ish:** 10^8 random bit patterns plus every power of 10 and 2 against
  `float.__repr__`, in a separate `just fuzz` run.
- **Corpus:** every row of the tables above as a named test, including the probe inputs; user
  code with side effects (a `default` that counts calls, a dict subclass whose `items()` mutates
  the dict, a list subclass with `__iter__`, a `tzinfo` that raises) to prove call counts and
  order match.
- **Mutation checks** (`ci/mutation_check.py`): each found bug pinned as a test, then put back to
  confirm the test fails. Seed mutations: `>= 0x7f` vs `> 0x7e`, `decpt > 15`, dropping the
  `PyDict_CheckExact` check, dropping a note, `r[:23]` off by one.
- **Django's suite** (`just test-django-suite`, all series before release): `serializers`,
  `model_fields`, `forms_tests`, `view_tests`, `httpwrappers`, `utils_tests`, `postgres_tests`,
  then the full run.
- **Both Pythons' behaviours:** the matrix runs 3.11–3.14, and the probe table has a test per
  version that asserts which variant was picked.
- **Benchmarks** (`just bench`): the 10,000-row case above, the 3-key dict, string-heavy
  non-ASCII payloads with both `ensure_ascii` values, `indent=2`, `sort_keys`, a deep tree; each
  checks equality first and fails if any case is slower than stock.

## Where it lives

| Option | For | Against |
|---|---|---|
| **New library, dj-encore (recommended)** | usable on its own by any Django project or REST library; small, one job; its own kill switch | a second Rust build and release pipeline |
| dj-mint | Rust build, wheels and CI already there | dj-mint is the ORM fast path; JSON users would install an ORM patch to get it; abi3 vs per-version wheels conflict |
| dj-fresco | also "format values like Django does" | pure Python today; adding Rust changes its build for everyone |

Decided: the repo `../dj-encore`, built like dj-mint. Later, dj-overdrive installs it as a runtime
dependency (one more `ready()` in `dj_overdrive.apps`), once the engine passes Django's suite.
A REST framework built on Django's encoder gets it for free through the patch when it is
installed, and can list it as an optional extra.

## Accepted differences (proposed)

- `DjangoJSONEncoder.default` is a builtin (an instancemethod around it), not a function, and
  `DjangoJSONEncoder.__dict__` has `encode` (the narrow encoder's entry point).
- Timing only: a call the narrow encoder gives up on also pays for the attempt (ADR 0011).
- Phase 2 only (not built): on 3.14, where `RecursionError` fires for very deep nesting (stock:
  ~65,000 levels with an 8 MB stack) and the kB figure in its message. The narrow encoder gives
  up past 128 levels, so stock raises its own.

## Risks and open questions

(Name, patch scope, stdlib `json.dumps`, streams and wheels are decided: see "Decisions".)

6. **Django 6.2** changes datetime/time output (#37108). Done: the engine has both rules and
   the probe picks the one this Django writes ([ADR 0005](adr/0005-startup-probe-per-type.md));
   the suite runs on Django's main branch in CI, weekly too, until 6.2 ships.
7. **Patch-release drift in CPython** (gh-110941, gh-142831, gh-148241 on the 3.14 branch): the
   probe guards the known ones; an unknown change in a patch release is only caught by the
   matrix. Run the suite on each new CPython patch release.
8. **Thread safety / free-threaded 3.14t:** stock 3.14t holds no lock (and segfaults when another
   thread changes a list it is encoding). Decided: the narrow encoder locks each list and dict
   (ADR 0008).
