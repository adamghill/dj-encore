# AGENTS.md

dj-encore is Django's `DjangoJSONEncoder` in Rust (PyO3, maturin), patched into
`DjangoJSONEncoder.default` by `AppConfig.ready()`. **The rule: the same `str` as
`json.dumps(obj, cls=DjangoJSONEncoder, **kwargs)`, or the same exception (type, message, and
`__notes__` on 3.14), on the running Python and Django.** The design, the output rules and the
measurements are in `docs/plan.md`, and the decisions in `docs/adr/` (index: `docs/adr/README.md`);
read both before changing the engine. A new decision, or a rejected or deferred idea, gets an ADR.

The shared dj-presto rules (`../dj-presto/docs/conventions.md`) apply. dj-presto doesn't install
dj-encore yet.

## Status

Phase 1 built (docs/plan.md, "Phases"): `DjangoJSONEncoder.default` is native. CPython's C
encoder still encodes the structure and calls `default` for each value it doesn't know; the Rust
`default` formats exact datetime/date/time/timedelta/Decimal/UUID and calls Django's own
`default` (`encoder.STOCK_DEFAULT`) for anything else. Most of the plan's "Output rules" are for
phase 2 (the full encoder, optional) and don't apply yet.

## Commands

```bash
just sync       # .venv with the dev group, and the Rust extension built into it (re-run after src/ changes)
just test       # corpus, fuzz and patching tests, all against stock (~1s)
just fuzz       # HYPOTHESIS_PROFILE=thorough
just matrix     # the CI matrix (python x django) via nox + uv
just bench      # stock vs dj-encore; output checked identical first
just compare    # also json, simplejson, ujson, orjson, msgspec (the `bench` group); `just compare rows`
just bench-micro   # where the time goes: ns per default call, the 10,000-row payload in parts
just test-django-suite [modules]   # Django's suite with dj_encore installed (ci/djencore_sqlite.py)
just lint       # ruff check + format --check; `just fmt` fixes
just type       # ty on python/
just rust       # cargo fmt --check + clippy
just check      # lint + type + rust + test: run before you commit
```

## Layout

- `src/lib.rs`: the engine. `default(encoder, o)`; `init` (Django's `default` and the types
  compared by pointer), `set_native_types` (a bitmask), `stats`/`reset_stats` (counters for
  tests), `as_method` (wraps the builtin in an instancemethod so `self.default` binds with no
  Python frame), `noop` (PyO3's call overhead, for `bench-micro`).
- `python/dj_encore/encoder.py`: `STOCK_DEFAULT`, the native `default` method,
  `set_native_types`, `Stats`, the explicit `DjangoJSONEncoder` and `dumps`.
- `python/dj_encore/selfcheck.py`: the startup probe. A type whose native output differs from
  this Django's `default` stays with Django's, with a `RuntimeWarning`.
- `python/dj_encore/patching.py`: `install`/`uninstall`/`stock()`. Uninstalled, Django's class
  has its own `default` back.
- `python/dj_encore/conf.py`: `DJ_ENCORE` (`ENABLED`, `PATCH`, `NATIVE_TYPES`), `TYPE_BITS`.
  `apps.py` applies `NATIVE_TYPES` in `ready()` and on `setting_changed`.
- `tests/unit/helpers.py`: `assert_same_as_stock(obj, native=, **kwargs)`; `native=True` means
  the engine formatted at least one value itself.
- `tests/bench/`: `bench.py` (stock vs dj-encore), `compare.py` (other libraries), `micro.py`.

## Invariants

- **Same call, same arguments, for everything not formatted natively.** The native `default`
  either formats the value itself or calls Django's `default(self, o)` once, so user code
  (tzinfos, `__str__`, subclasses) runs as in stock and its exceptions propagate unchanged.
- **Native formatting only for exact types.** Subclasses, a `tzinfo` other than exactly
  `datetime.timezone` or `zoneinfo.ZoneInfo`, and times with any `tzinfo` go to Django's
  `default`. One `utcoffset()` call per aware datetime, as `isoformat()` makes, except the
  `datetime.timezone.utc` singleton: its `utcoffset()` is C code returning a constant.
- **Never slower than stock**, including the 3-key dict (`just bench`).
- **Per-version wheels (cp311-cp314), no abi3**: the engine uses the datetime C API and
  `PyUnicode_New`/`PyUnicode_DATA`. The module is `gil_used = false`: its only shared state is
  set once (`init`) or atomic (the mask, the counters).

## Internals this depends on

Re-audit for each Django release and each CPython minor (and patch: see docs/plan.md, "Risks"):

- Django: `DjangoJSONEncoder.default` (its type order and formats; 6.2 changes datetime/time
  output, #37108, which `selfcheck.py` catches), `duration_iso_string`, `JsonResponse`/
  `JSONField`/`json_script` encoding through `cls=DjangoJSONEncoder`.
- CPython: `datetime.isoformat()`'s layout and offset format (`±HH:MM[:SS[.ffffff]]`),
  `timezone.utcoffset()` being pure, `str(Decimal)`, `str(UUID)` from its `int` slot, the C
  encoder calling `self.default` once per unknown value, `PyInstanceMethod_New`.
