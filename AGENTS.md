# AGENTS.md

dj-encore is Django's `DjangoJSONEncoder` in Rust (PyO3, maturin), patched into
`DjangoJSONEncoder.encode` and `.default` by `AppConfig.ready()`. **The rule: the same `str` as
`json.dumps(obj, cls=DjangoJSONEncoder, **kwargs)`, or the same exception (type, message, and
`__notes__` on 3.14), on the running Python and Django.** The design, the output rules and the
measurements are in `docs/plan.md`, and the decisions in `docs/adr/` (index: `docs/adr/README.md`);
read both before changing the engine. A new decision, or a rejected or deferred idea, gets an ADR.

Conventions: `../django-lib-conventions/docs/conventions.md`, plus dj-overdrive's layer (`../dj-overdrive/docs/conventions.md`), which is stricter. dj-overdrive doesn't install dj-encore yet.

## Status

Two native paths, both built:

- **The narrow encoder** (`src/narrow.rs`, ADR 0011): `encode` runs the whole call in Rust when
  the payload is made of exact dicts/lists/tuples, str/int/float (and their subclasses), bools,
  None, int/float/bool/None keys and the six Django types, with `ensure_ascii`, no `indent` or
  `sort_keys`, and any ASCII separators. Otherwise it gives up and stock's `encode` runs.
- **The native `default`** (ADR 0002): whatever stock's C encoder encodes, `default` formats
  exact datetime/date/time/timedelta/Decimal/UUID and calls Django's own `default`
  (`encoder.STOCK_DEFAULT`) for anything else.

The full encoder (ADR 0010) is deferred: most of the plan's "Output rules" don't apply.

## Commands

```bash
just sync       # .venv with the dev group, and the Rust extension built into it (re-run after src/ changes)
just test       # corpus, fuzz and patching tests, all against stock (~1s)
just fuzz       # HYPOTHESIS_PROFILE=thorough
just matrix     # the CI matrix (python x django, plus free-threaded 3.14t) via nox + uv
just bench      # stock vs default-only vs dj-encore; output checked identical first; fails if slower than stock
just bench-django  # end to end in Django: JsonResponse views (test client, SQLite), JSONField writes, json_script, serialize
just compare    # also json, simplejson, ujson, orjson, msgspec (the `bench` group); `just compare rows`
just bench-micro   # where the time goes: ns per default call, the 10,000-row payload in parts
just test-django-main   # the unit tests on Django's main branch (nox; CI runs it weekly)
just test-django-suite [modules]   # Django's suite with dj_encore installed (ci/djencore_sqlite.py)
just lint       # ruff check + format --check; `just fmt` fixes
just type       # ty on python/
just rust       # cargo fmt --check + clippy
just check      # lint + type + rust + test: run before you commit
```

## Layout

- `src/narrow.rs`: the narrow encoder (`Encoder::value`), `_json.c`'s escaping and key rules.
- `src/lib.rs`: the engine. `encode(o, default, allow_nan, item_sep, key_sep)`, `default(encoder, o)`; `init` (Django's `default` and the types
  compared by pointer), `set_native_types` (a bitmask), `stats`/`reset_stats` (counters for
  tests), `as_method` (wraps the builtin in an instancemethod so `self.default` binds with no
  Python frame), `noop` (PyO3's call overhead, for `bench-micro`).
- `python/dj_encore/encoder.py`: `encode` (the option checks, then `_encore.encode`, else
  `STOCK_ENCODE`), `STOCK_DEFAULT`, the native `default` method, `set_native_types`,
  `set_native_encode`, `Stats` (four counters), the explicit `DjangoJSONEncoder` and `dumps`.
- `python/dj_encore/selfcheck.py`: the startup probe. `rules()` reads which of Django's
  changed formats this Django writes (6.2's sub-millisecond rule); a type whose native output
  still differs from this Django's `default` stays with Django's, with a `RuntimeWarning`.
- `python/dj_encore/patching.py`: `install`/`uninstall`/`stock()`. Uninstalled, Django's class
  has its own `default` back and no `encode` of its own.
- `python/dj_encore/conf.py`: `DJ_ENCORE` (`ENABLED`, `PATCH`, `NATIVE_TYPES`,
  `NATIVE_ENCODE`), `TYPE_BITS`. `apps.py` applies the last two in `ready()` and on
  `setting_changed`.
- `tests/unit/helpers.py`: `assert_same_as_stock(obj, encoded=, native=, **kwargs)`: the narrow
  encoder served the call; the native `default` formatted at least one value.
- `tests/unit/test_django_62.py`: both Djangos' datetime/time rules, against copies of both
  `default`s, on any Django.
- `tests/unit/test_narrow.py`: the accepted set (fuzzed), user-code call counts against stock,
  options and replaced `json.encoder` functions, give-ups that raise.
- `tests/bench/`: `bench.py` (stock vs dj-encore), `compare.py` (other libraries), `micro.py`,
  `django_bench.py` (whole requests and writes; its app is `tests/benchapp/`).

## Invariants

- **The narrow encoder gives up before any user code has run** (ADR 0011). Nothing it reads or
  calls runs Python code: exact containers in place, str/int/float subclasses through their
  data or `PyLong_Type`/`PyFloat_Type.tp_repr` (as `_json.c`), CPython's C tzinfos, options
  checked by identity (never `__bool__`). So a discarded attempt is unobservable and stock then
  runs every call it would have. Adding a type means proving that again; `test_narrow.py`
  counts user-code calls against stock. It never raises: every error case is a give-up.
- **Same call, same arguments, for everything not formatted natively.** The native `default`
  either formats the value itself or calls Django's `default(self, o)` once, so user code
  (tzinfos, `__str__`, subclasses) runs as in stock and its exceptions propagate unchanged.
- **Native formatting only for exact types.** Subclasses, a `tzinfo` other than exactly
  `datetime.timezone` or `zoneinfo.ZoneInfo`, and times with any `tzinfo` go to Django's
  `default`. One `utcoffset()` call per aware datetime, as `isoformat()` makes, except the
  `datetime.timezone.utc` singleton: its `utcoffset()` is C code returning a constant.
- **Never slower than stock**, including the 3-key dict (`just bench` fails otherwise: below 0.95x of stock, twice in a row), with one
  exception, accepted by the user (2026-12-16): a payload with no Django types that the narrow
  encoder gives up on at its end pays for the attempt too (~1.5x stock; `KNOWN_SLOWER` in
  `tests/bench/bench.py`). Don't add another without the same sign-off.
- **Per-version wheels (cp311-cp314), no abi3**: the engine uses the datetime C API and
  `PyUnicode_New`/`PyUnicode_DATA`. The module is `gil_used = false`: its only shared state is
  set once (`init`) or atomic (the mask, the counters). The narrow encoder runs on free-threaded
  builds too: it holds a critical section on each list and dict it reads (`narrow.rs`,
  `sequence`/`dict`; nothing on GIL builds), plus item references and size re-checks. Keep all
  three in any new container code (ADR 0008; `tests/unit/test_threads.py`).

## Internals this depends on

Re-audit for each Django release and each CPython minor (and patch: see docs/plan.md, "Risks"):

- Django: `DjangoJSONEncoder.default` (its type order and formats; 6.2 writes 1-999 µs with
  no fraction, #37108: the engine's `SUB_MS_NO_FRACTION` rule, picked by `selfcheck.rules()`), `duration_iso_string`, `JsonResponse`/
  `JSONField`/`json_script` encoding through `cls=DjangoJSONEncoder`.
- CPython, for the narrow encoder: `_json.c`'s `ascii_escape_unicode`, `encoder_encode_float`,
  `encoder_encode_key_value` (key coercion order), `encoder_listencode_obj`'s type order, exact
  dicts encoded in `PyDict_Next` order, `JSONEncoder.encode`/`iterencode` looking up
  `encode_basestring_ascii` and `c_make_encoder` at call time.
- CPython: `datetime.isoformat()`'s layout and offset format (`±HH:MM[:SS[.ffffff]]`),
  `timezone.utcoffset()` being pure, `str(Decimal)`, `str(UUID)` from its `int` slot, the C
  encoder calling `self.default` once per unknown value, `PyInstanceMethod_New`.
