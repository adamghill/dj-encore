# 0005. Check each type against this Django at startup, instead of matching version numbers

Status: Accepted · 2026-12-16 · not yet committed (native Django 6.2 datetime rule: Deferred)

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
- On Django 6.2 as it stands, datetimes and times would fall back to stock speed (correct
  output, a warning) until the 6.2 rule is added to the engine and picked by the probe.
- A probe only catches what the probe values exercise; the matrix and Django's suite still
  have to run on each new release.
