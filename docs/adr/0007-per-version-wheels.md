# 0007. Per-version wheels (cp311–cp314), not abi3

Status: Accepted · 2026-12-16 · not yet committed

## Context
The engine reads datetime fields with the datetime C API (`PyDateTime_GET_YEAR` and the rest)
and writes its results with `PyUnicode_New`/`PyUnicode_DATA`. The stable ABI has neither, so
abi3 would mean `getattr` for every field.

## Decision
Build one wheel per Python version and platform, as `release.yml` does.

## Consequences
- 4x the wheels of an abi3 build, and a new CPython minor needs a release.
- An abi3 fallback build stays possible if it can still beat stock.
