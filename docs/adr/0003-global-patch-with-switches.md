# 0003. A global patch, with settings to turn parts off

Status: Accepted · 2026-12-16 · not yet committed

## Context
Django encodes through `cls=DjangoJSONEncoder` in many places (`JsonResponse`, `JSONField`,
`json_script`, admin), and so do REST libraries and user code. An opt-in class would reach
only the callers that change their code.

## Decision
- `AppConfig.ready()` patches `DjangoJSONEncoder.default`
  ([0002](0002-native-default-not-whole-encoder.md)) and `.encode`
  ([0011](0011-narrow-encoder-restart-on-stock.md)) in place, so every caller and every subclass that
  doesn't override `default` gets it. `uninstall()` puts Django's function back.
- `DJ_ENCORE` settings: `ENABLED` (False: nothing patched), `PATCH` (False: only the explicit
  `dj_encore.dumps()` and `dj_encore.DjangoJSONEncoder`), `NATIVE_TYPES` (types formatted in
  Rust; the rest go to Django's `default`), `NATIVE_ENCODE` (the narrow encoder).
- `NATIVE_TYPES` is pushed to the engine as a bitmask in `ready()` and on `setting_changed`,
  not read per call: `default` runs once per value.

## Consequences
- `DjangoJSONEncoder.default` is a different object (a builtin, not a function), and
  `DjangoJSONEncoder.__dict__` has an `encode`: accepted differences (`docs/plan.md`).
- Adding the app is the only setup, as for every dj-overdrive library.
