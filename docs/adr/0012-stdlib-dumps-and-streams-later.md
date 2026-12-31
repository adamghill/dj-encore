# 0012. Plain `json.dumps` and `json.dump` to streams: not patched

Status: Deferred · 2026-12-16 · researched 2026-12-21; the serializers' hook was prototyped and
Deferred on 2026-12-30 ([0015](0015-small-gains-deferred.md)) · relates to [0011](0011-narrow-encoder-restart-on-stock.md),
[0013](0013-no-output-changing-mode.md) · scripts: `docs/research/stdlib.py`,
`docs/research/stdlib_serialize.py`

## Context
Two more callers could go native: plain `json.dumps` without `cls` (the stdlib
`JSONEncoder`), and `json.dump` to a stream. Django's `json`/`jsonl` serializers use
`json.dump`, which calls `iterencode()` and writes each chunk.

## Decision
Leave both alone for now (the user's call: "later").

## Consequences
- Plain `json.dumps` has no `default` for Django types, so phase 1 has nothing to speed up
  there. It would only matter with a full or narrow encoder ([0010](0010-full-encoder-deferred.md),
  [0011](0011-narrow-encoder-restart-on-stock.md)).
- `json.dump` with `cls=DjangoJSONEncoder` already gets the native `default`: it calls the same
  method. Only patching the stream path itself is deferred, because the number of `write()`
  calls can be observed.

## Research (2026-12-21)
Python 3.14.10, Django 6.1.4. Every variant's output was checked identical to stock's before
it was timed.

### `json.dump` never uses CPython's C encoder
`json.dump` calls `iterencode(o)` with `_one_shot=False`, and `JSONEncoder.iterencode` uses
`c_make_encoder` only when `_one_shot` is true. So stock `json.dump` runs the pure-Python
`_make_iterencode` generator and calls `fp.write()` once per chunk: 26 writes per 6-key row,
33 per serialized model instance. That is why it is slow, and why the Rust `default` gains
little there today: the Python generator, not `default`, is most of the time.

`json.dump` to `io.StringIO` (`stdlib.py`, part A; ms):

| Case | writes | stock | dj-encore today | one write, dj-encore | one write, C only |
|---|---:|---:|---:|---:|---:|
| 10,000 rows, 2 datetimes + `Decimal` | 260,001 | 63.8 | 43.2 | **4.0** (narrow) | 28.7 |
| 10,000 plain rows | 180,001 | 17.9 | 17.7 | **2.5** (narrow) | 3.9 |
| 10,000 rows, `ensure_ascii=False` | 260,001 | 64.0 | 44.9 | 10.6 (C + Rust `default`) | 29.6 |
| serializer shape, 1,000 dumps | 33,000 | 10.4 | 8.7 | 2.4 (C + Rust `default`) | 3.8 |

"One write" is `fp.write(json.dumps(...))`: the narrow encoder when the options allow it, else
the C encoder.

### Django's serializers: the case worth doing
`serializers.serialize("json"|"jsonl")` calls `json.dump(obj, stream, cls=DjangoJSONEncoder,
ensure_ascii=False, separators=(",", ": "), **options)` once per model instance. End to end,
1,000 rows of `tests/benchapp`'s `Car` (`stdlib_serialize.py`, a prototype
`DjangoJSONEncoder.iterencode` that returns one chunk; ms):

| `serializers.serialize` | stock | dj-encore today | one chunk | vs stock |
|---|---:|---:|---:|---:|
| json | 21.5 | 18.9 | 8.5 | 2.5x |
| json, `indent=2` | 23.1 | 20.3 | 9.1 | 2.5x |
| jsonl | 21.4 | 19.1 | 8.5 | 2.5x |
| json, `ensure_ascii=True` (narrow encoder) | 20.9 | 18.2 | 6.1 | 3.4x |

The serializers' `ensure_ascii=False` keeps the narrow encoder out, so the first three rows use
the C encoder. With an `ensure_ascii=False` path in the narrow encoder (0013 already names it:
`_json.c`'s `escape_unicode`; the rules are in plan.md's "Output rules"), they should land near
the last row's 3.4x. That is an estimate, not a measurement.

What differs from stock when a whole dump is one chunk:

- **Exceptions match.** Type, message and 3.14 `__notes__` were identical for an
  unserializable value, a circular reference, NaN with `allow_nan=False`, a tuple key and a
  `default` that raises.
- **What was written before the exception does not.** Stock has already written the chunks
  before the bad value (`{"a": 1, "b": [1, 2, `); one chunk writes nothing. Through the C
  encoder this can't be repaired: user code (`default`, tzinfos) has already run.
- **Writes.** One per dump instead of ~33. A stream that counts or flushes writes sees it.
- **Memory.** The dump is built whole before it is written. Per model instance that is a few
  hundred bytes; for one `json.dump` of a large list it is the whole output (1.6 MB for 10,000
  rows). This rules out a general `json.dump` patch; the hook proposed below buffers one model
  instance at a time.

### Where to patch the stream path
- **Not `DjangoJSONEncoder.iterencode`.** It is the streaming API: code that passes
  `encoder.iterencode(data)` to a `StreamingHttpResponse` relies on it yielding as it goes, for
  bounded memory and an early first byte. One chunk would buffer the whole response. It would
  also cover every `json.dump(..., cls=DjangoJSONEncoder)`, large ones included.
- **Django's json and jsonl `Serializer.end_object`**, where each dump is one model instance:
  try the narrow encoder and write its output once; if it gives up, call `json.dump` as stock
  does. The narrow encoder gives up before any user code runs, and every error case is a
  give-up, so stock then writes its own partial output and raises its own exception. Output,
  exceptions and partial writes all match stock; only the number of writes differs, and one
  instance's JSON is held in memory before it is written. Two ways to hook it: replace
  `end_object` (copies Django's ~10 lines of separator logic, a new Django internal for
  `AGENTS.md`'s list and the startup probe), or give the two serializer modules a `json`
  stand-in whose `dump` tries the narrow encoder first (no copied code, but it swaps a module
  global).
- **It needs** the narrow encoder's `ensure_ascii=False` path, since that is what the
  serializers pass; without it this hook gains nothing over today. Each instance is its own
  attempt, so a model whose values make the narrow encoder give up pays for a short attempt per
  instance.
- **Without the Rust work**, `end_object` could write `json.dumps(...)` (C encoder + Rust
  `default`) for the measured 2.5x now, at the cost of the partial-write difference on errors.
  Not proposed: dj-encore's contract is stock's behaviour, not only stock's return value.

### Plain `json.dumps`: deferred
A patched `json.JSONEncoder.encode` with the same checks as dj-encore's `encode`, plus stock's
`str` shortcut (`stdlib.py`, part B; µs):

| Case | stock | narrow | speedup |
|---|---:|---:|---:|
| 10,000 plain rows (floats) | 3,913 | 2,483 | 1.58x |
| 10,000 string rows | 4,699 | 2,018 | 2.33x |
| 10,000 string rows, compact | 4,641 | 2,036 | 2.28x |
| 3-key dict | 1.02 | 0.47 | 2.15x |
| `signing`-sized dict, compact | 1.55 | 0.92 | 1.69x |
| a short string | 0.21 | 0.24 | 0.87x (one more Python frame; avoidable) |
| 1,000 non-ASCII strings | 596 | 557 | 1.07x |
| give-up at row 1 (`OrderedDict`) | 4,695 | 4,716 | 1.00x |
| give-up at the last row | 4,809 | 6,895 | **0.70x** |

Why it stays deferred:

- **Scope.** It patches the standard library for the whole process: every library, and every
  `JSONEncoder` subclass that doesn't override `encode`. dj-encore is a `DjangoJSONEncoder`
  (plan.md: "nothing in it knows about REST frameworks"); this would make it a stdlib
  accelerator, with a kill switch and startup probe for code it doesn't know.
- **Who gains.** Django's own plain callers (`signing`, the messages cookie, the admin log, the
  test client) encode small values: well under a microsecond saved per call. The large payloads
  that gain 1.6-2.3x are mostly API responses, which already go through `DjangoJSONEncoder`
  (`JsonResponse`) or a framework's own subclass.
- **Who loses.** A payload with a dict subclass or a custom object near its end pays for the
  attempt and then for stock (0.70x), the cost 0011 accepted for `DjangoJSONEncoder` only.
  Other libraries' payloads (`default=` callers) would hit it more often.
- **If wanted later**, as an opt-in setting rather than part of `PATCH`.

## Proposed next steps
1. The narrow encoder's `ensure_ascii=False` path (also wanted by 0013's per-caller answer).
2. The `end_object` hook for the json and jsonl serializers, with tests that compare the stream
   (output, and partial writes on error) with stock's.
3. Plain `json.dumps`: nothing, until someone asks for an opt-in.
