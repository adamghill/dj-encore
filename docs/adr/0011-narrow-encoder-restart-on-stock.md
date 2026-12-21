# 0011. A narrow encoder for exact builtins, restarting on stock before any user code runs

Status: Accepted (built) · 2026-12-16 · not yet committed · relates to [0010](0010-full-encoder-deferred.md) · prototype: [docs/research/narrow-prototype/](../research/narrow-prototype/README.md)

## Built (2026-12-16)
Accepted with the invariant change below. What was built beyond the prototype:

- Accepted beyond exact builtins: str, int and float subclasses (`TextChoices`, `IntEnum`,
  `SafeString`, read as `_json.c` reads them) and int/float/bool/None dict keys (C coercion).
  Container subclasses (`OrderedDict`, `ErrorDict`) still give up.
- Options are checked by identity only (`ensure_ascii is True`, `sort_keys is False`,
  `allow_nan` a bool), so an odd option value's `__bool__` never runs twice. Also checked:
  no `iterencode` override on the class or the instance, and `json.encoder`'s
  `encode_basestring_ascii` and `c_make_encoder` not replaced.
- `DJ_ENCORE["ENCODE_PAYLOAD"]` turns it off (the native `default` stays). Free-threaded builds
  use it, with a critical section on each list and dict
  ([0008](0008-free-threaded-runs-native.md)).
- Tests: `tests/unit/test_narrow.py` (the accepted set fuzzed with every separator form; user
  code call counts against stock for `default=`, Python tzinfos, list and dict subclasses, lazy
  strings and option `__bool__`; options and replaced functions; give-ups that raise). Every
  fuzz test runs with the narrow encoder and without it. `ci/mutation_check.py` puts back 14
  bugs; all are caught.

`just bench` (3.14.2, output identical to stock):

| Case | stock | native default only | dj-encore |
|---|---:|---:|---:|
| 10,000 rows, 2 datetimes + `Decimal` | 30.2 ms | 10.3 ms | **3.9 ms (7.8x)** |
| 10,000 export rows | 28.4 ms | 11.0 ms | **4.3 ms (6.6x)** |
| 10,000 plain rows (floats) | 4.1 ms | 4.0 ms | **2.3 ms (1.7x)** |
| 3-key dict | | | **2.5x** |
| give-up at row 1 | 28.6 ms | 11.3 ms | 11.4 ms |
| give-up at the last row | 28.7 ms | 11.1 ms | 15.8 ms |
| give-up at the last row, no Django types | 4.2 ms | 4.0 ms | **6.6 ms (0.64x)** |

The last row is the one exception to "never slower than stock", accepted by the user as a
documented exception (2026-12-16) rather than adding mitigation 2. `KNOWN_SLOWER` in
`tests/bench/bench.py` names it; the gate fails on any other case.

## Context
The full encoder ([0010](0010-full-encoder-deferred.md)) is costly because it must match stock
on every input. Most of that cost is for inputs Django payloads rarely contain: container
subclasses, non-default kwargs, cycles, deep nesting, odd keys. Typical payloads are exact
dicts and lists of str, int, float, bool, None and the six Django types.

An experimental REST prototype measured phase 1 end to end: its 10,000-car export went from 61.1 to 44.1 ms
in-process (−28%). That's still behind Rapid, modern-rest and Bolt (27–34 ms), and what's left
is mostly CPython's encoder.

## Proposal
A Rust `encode` that handles only that common case and gives up on anything else:

- **Accepted input:** exact `dict` with exact `str` keys, exact `list`/`tuple`, exact `str`,
  `int`, `float`, `bool`, `None`, and the six types phase 1 formats
  ([0004](0004-exact-types-else-djangos-default.md)).
- **Accepted encoder:** `ensure_ascii`, `allow_nan`, any ASCII `separators` (stock writes
  them as given, so compact `(",", ":")` costs nothing extra), no `indent` or `sort_keys`, and
  no `iterencode` override. Django's types only when
  `self.default` is dj-encore's.
- **Floats and big ints:** CPython's own `tp_repr` through the C API, not a reimplementation.
- **Anything else** (a subclass, a non-str key, a Python tzinfo, a lazy string, an unknown type,
  nesting past 128 levels, a cycle, a C repr that fails): throw away the partial output and run
  the whole call on stock.

The restart rule makes this safe: **give up before any user code has run.** Reading exact
builtins and calling CPython's C tzinfos run no Python code, so a discarded attempt can't be
observed. stock then runs from the start: the same calls, in the same order, with the same
exceptions. The encoder never raises: every error case is a give-up, so error messages,
3.14's `__notes__` and recursion limits stay stock's.

## What the prototype showed
The prototype has ~210 lines of Rust in `narrow.rs`, ~35 more in `lib.rs` and ~30 of Python.

**Correctness:** the 281 existing differential tests passed unchanged on the first build. A
Hypothesis test on the accepted set (all code points including lone surrogates, every float,
ints to 2^70 and beyond i64, nested dicts and lists, the six Django types, ZoneInfo zones)
passed the thorough profile on Python 3.11, 3.13 and 3.14. It asserts the narrow encoder served
every value without giving up. The only escaping rule to match is `_json.c`'s
`ascii_escape_unicode`, and it is the same on every supported version.

**Speed** (3.14.2, median; output identical to stock in every row):

| Payload | stock | phase 1 | narrow | orjson + encore `default` (output differs) |
|---|---:|---:|---:|---:|
| export-shaped, 10k rows (10 keys, 2 UTC datetimes, 2.56 MB) | 29.4 ms | 12.2 ms | **4.1 ms** | 3.3 ms |
| plan's 10k rows (`Decimal`, 2 datetimes) | 29.7 ms | 10.2 ms | **3.3 ms** | 3.5 ms |
| 10k plain rows (floats, no Django types) | 4.0 ms | 4.0 ms | **2.1 ms** | 0.7 ms |
| 3-key dict with a datetime | 2.45 µs | 1.50 µs | **0.78 µs** | 0.20 µs |
| give-up at the first row | 29.6 ms | 12.1 ms | 12.1 ms | |
| give-up at the last row (export-shaped) | 29.5 ms | 12.2 ms | 16.1 ms | |
| give-up at the last row, **no Django types** | 3.9 ms | 3.9 ms | **5.9 ms (1.5x slower)** | |

**In an experimental REST prototype's framework harness** (in-process, SQLite, Python 3.14,
Django 6.0; dj-encore's prototype built into a scratch copy of it; rows checked against
djrest2's, response bytes the same size as phase 1's):

| Case | REST prototype | + phase 1 | + narrow | django-rapid | django-modern-rest | django-bolt |
|---|---:|---:|---:|---:|---:|---:|
| export (10k cars) | 62.4 ms | 43.8 ms | **36.0 ms** | 26.9 ms | 28.9 ms | 33.7 ms |
| page (50 cars) | 1,192 µs | 1,105 µs | **1,047 µs** | 969 µs | 989 µs | 1,208 µs |
| nested | 2,449 µs | 2,355 µs | **2,173 µs** | 1,661 µs | 1,745 µs | 2,363 µs |
| detail, hello | | | −1.5–2% | | | |
| create, update, invalid | | | +1–2% (noise) | | | |

The prototype's export now runs close to Bolt (36.0 against 33.7 ms). What's left between it
and Rapid is the prototype's own work and its larger response: djrest2's format is 2.70 MB against
their 2.28 MB. Python call counts show the narrow encoder served every case but `invalid`
(one call fewer each). `invalid` encodes `{"errors": form.errors}`, and `ErrorDict` is a dict
subclass, so it gave up as designed (one call more). That's a small response, so the wasted
attempt is a fraction of a microsecond.

Floats are the slow part: CPython's `float.__repr__` allocates a string per float (2.1 ms
against orjson's 0.7 ms). Django payloads use `Decimal` for money, so this matters less.

**Error responses** (`{"errors": form.errors}`): `ErrorDict` is a dict subclass whose
`items()` is dict's, so reading it runs no Python code and could be accepted. Its values are
`ErrorList`s, though, and stock encodes those by running Django's Python code:
`UserList` iteration, `ErrorList.__getitem__`, `ValidationError.__iter__` (`message % params`,
`str()` of a lazy translation). Supporting them means running that code mid-encode, after which
giving up isn't allowed, or reimplementing Django's message formatting and translation. A
give-up costs 0.4 µs on a 9.4 µs encode of a three-field error response (~0.1% of the
request), so error responses stay with stock.

The rule for adding Django-specific types: accept a type only if stock encodes it without
running Python code (`TextChoices`, `IntEnum`, `SafeString`, `OrderedDict`), and only if it is
common in large payloads, where a give-up costs something.

## What it changes
- One `AGENTS.md` invariant ("no fall back part way") becomes "no fall back after user code
  has run" (accepted by the user, 2026-12-16).
- Most of [0010](0010-full-encoder-deferred.md)'s list goes away: kwargs, subclasses, key
  coercion, `__notes__`, recursion messages and float digits all stay stock's. What's left to
  match is `ensure_ascii` escaping, the two default separators and int digits.
- The patch grows from `default` to `encode` as well; the "accepted differences" gain
  `DjangoJSONEncoder.__dict__` having `encode`.

## Risks and costs
- **A late give-up is slower than stock** when the payload has no Django types for phase 1 to
  win back: 1.5x in the worst case measured. That breaks "never slower than stock" for those
  payloads. Mitigations, cheapest first:
  1. *Give up less often* (by the rule under "Error responses"). Stock handles these without
     user code: str, int and float subclasses
     (`TextChoices`, `IntEnum`, `SafeString`: stock reads their data or calls the base
     `tp_repr`), non-str keys (int, float, bool, None: C coercion), and exact `OrderedDict`
     (C `items()`). Supporting them leaves lazy strings, custom objects, Python tzinfos (pytz)
     and other container subclasses as the give-ups.
  2. *Stop trying where it keeps failing*: e.g. skip the narrow encoder for a while after
     repeated give-ups. Only timing changes, never output.
  3. *A pre-scan*: costs a traversal on every call. Last resort.
- **Free-threaded builds:** the encoder reads dicts and lists in place. Built: a critical section
  on each ([0008](0008-free-threaded-runs-native.md)).
- **Concurrent mutation:** with the GIL, no Python code runs during the attempt, so containers
  can't change under it. That holds only while nothing in the accepted set calls back into
  Python, so every new accepted type needs the same check. Built as defence in depth: the
  loops hold a reference to each item and re-check sizes, giving up on a change.
- **ZoneInfo without its C module** (rare builds) runs pure-Python stdlib code. It's
  deterministic, but a give-up would run it twice.
- **Maintenance:** a new CPython version can change `ascii_escape_unicode`, the float/int repr
  or dict iteration. The differential fuzz catches those, as it does for phase 1.

## Next
- Count how often real payloads give up (a counter in a development server); error responses
  (`ErrorDict`, `ErrorList`) are one known source.
- Mitigation 2 only if real payloads hit the late-give-up case (the exception is accepted).
