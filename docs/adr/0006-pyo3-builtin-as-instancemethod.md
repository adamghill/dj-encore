# 0006. A PyO3 builtin, bound as a method with `PyInstanceMethod_New`

Status: Accepted · 2026-12-16 · not yet committed

## Context
`default` runs once per value, so the call itself matters. A builtin function set on a class
doesn't bind to the instance (it isn't a descriptor), and a Python wrapper method would add a
Python frame per value.

## Decision
- Wrap the Rust `default` with CPython's `PyInstanceMethod_New`: `self.default` then binds like
  a Python function's method, with no Python frame, and `DjangoJSONEncoder.default` is the
  builtin itself, so `DjangoJSONEncoder.default(enc, o)` works.
- Keep PyO3 rather than a hand-written `PyMethodDef`.

## What we measured
`just bench-micro`: a PyO3 no-op takes 28–31 ns per call from a comprehension, against 26 ns
for the builtin `isinstance`. A hand-written C function would save ~5 ns per value, ~0.15 ms on
the 10,000-row payload.
