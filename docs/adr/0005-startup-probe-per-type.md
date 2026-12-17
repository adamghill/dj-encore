# 0005. Check each type against this Django at startup, instead of matching version numbers

Status: Accepted · 2026-12-16 · not yet committed (the Django 6.2 rule: added 2026-12-17)

## Context
Django 6.2 changes datetime and time output (#37108: `timespec` instead of truncating with
`r[:23] + r[26:]`, so 1–999 µs gives no fraction instead of `.000`). CPython patch releases have
changed JSON behaviour before (gh-110941). Rules keyed on version numbers miss changes nobody
noticed.

## Decision
`selfcheck.py` runs at import and whenever `NATIVE_TYPES` is applied. For each type it compares
the engine's output with Django's own `default` on fixed probe values (milliseconds and
sub-millisecond microseconds, UTC, ZoneInfo, an offset with seconds and microseconds, years 1
and 9999, `timedelta.max`, Decimal signalling NaN). A type whose probes differ goes to Django's
`default` for the rest of the process, with a `RuntimeWarning`.

## Consequences
- Where Django's output changes between releases, the engine knows both rules and the probe
  reads which one this Django follows, from its output, not its version: `selfcheck.rules()`
  formats a datetime with 500 µs and sets `SUB_MS_NO_FRACTION` when Django writes no fraction
  (6.2, #37108). Output it doesn't recognise keeps the 5.2-6.1 rule, and the per-type probes
  then send what differs to Django. `tests/unit/test_django_62.py` checks both rules against
  copies of both Djangos' `default` on any Django; `nox -s django_main` (CI's `django-main`
  job, also weekly) runs the suite on Django's main branch.
- A change nobody taught the engine still falls back to stock speed (correct output, a
  warning) until the engine learns it.
- A probe only catches what the probe values exercise; the matrix and Django's suite still
  have to run on each new release.
