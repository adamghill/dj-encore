# 0004. Native formatting for exact types only; everything else gets Django's `default`, called once

Status: Accepted · 2026-12-16 · not yet committed

## Context
Django's `default` checks with `isinstance`, so it also formats subclasses (freezegun's
`FakeDatetime`, a `Decimal` subclass overriding `__str__`), and `isoformat()` calls the
datetime's `tzinfo.utcoffset()`, which can be user code. Formatting those natively means guessing
what user code would have done.

## Decision
- Rust formats a value only if its type is exactly `datetime`, `date`, `time`, `timedelta`,
  `Decimal` or `UUID`, and, for datetimes, if its `tzinfo` is `None`, exactly
  `datetime.timezone` or exactly `zoneinfo.ZoneInfo`. Both are CPython's C code.
- Aware datetimes get one `utcoffset()` call, as `isoformat()` makes. The exception is the
  `datetime.timezone.utc` singleton, which Django's database backends attach: its `utcoffset()`
  returns a constant and runs no Python code, so skipping it can't be observed (~25 ns saved
  per datetime).
- Times with any `tzinfo` (stock raises for aware times), subclasses, other tzinfos, lazy
  strings, unknown types and switched-off types go to Django's `default(self, o)`: one call,
  same arguments, so user code runs as in stock and its exceptions propagate unchanged.
- Edge values whose stock formatting raises or is unusual (an offset outside ±24 h, a
  `timedelta` whose negation overflows, a `UUID` whose `int` isn't a valid u128) go to Django's
  `default` too.

## Consequences
- Tests assert, per corpus value, whether the native path ran (`Stats`, a counter in Rust).
- A project whose datetimes use another tzinfo (e.g. a pytz zone) gets stock speed for them.
