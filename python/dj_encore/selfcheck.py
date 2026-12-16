"""Startup probe: the engine's output against Django's `default` on fixed inputs.

Django 6.2 changes datetime/time output (#37108); a CPython or Django release could change
others. A type whose probe differs is formatted by Django's own `default` for the rest of the
process, with a warning.
"""

import datetime as dt
import decimal
import uuid
import warnings
import zoneinfo

from django.core.serializers.json import DjangoJSONEncoder

from dj_encore import _encore
from dj_encore.conf import TYPE_BITS


def probes() -> dict[str, list]:
    utc = dt.UTC
    try:
        chicago = zoneinfo.ZoneInfo("America/Chicago")
    except zoneinfo.ZoneInfoNotFoundError:  # no tz database (Windows without tzdata)
        chicago = dt.timezone(dt.timedelta(hours=-6))
    odd = dt.timezone(dt.timedelta(hours=5, minutes=30, seconds=15, microseconds=7))
    return {
        "datetime": [
            dt.datetime(2026, 1, 2, 3, 4, 5),
            dt.datetime(2026, 1, 2, 3, 4, 5, 500, tzinfo=utc),
            dt.datetime(2026, 1, 2, 3, 4, 5, 123456, tzinfo=chicago),
            dt.datetime(1, 1, 1, 0, 0, 0, 999999, tzinfo=odd),
        ],
        "date": [dt.date(1, 1, 1), dt.date(9999, 12, 31)],
        "time": [dt.time(9, 5), dt.time(9, 5, 1, 500), dt.time(23, 59, 59, 123456)],
        "timedelta": [dt.timedelta(0), dt.timedelta(days=-1, microseconds=5), dt.timedelta.max],
        "decimal": [decimal.Decimal("1.10"), decimal.Decimal("-1E+5"), decimal.Decimal("sNaN")],
        "uuid": [uuid.UUID(int=0), uuid.UUID("12345678-9abc-def0-1234-56789abcdef0")],
    }


def check(types, stock_default) -> frozenset:
    """The subset of `types` whose probes match Django's `default` (`stock_default`) exactly.
    Leaves the engine's mask set to the last type probed: the caller sets it."""
    encoder = DjangoJSONEncoder()
    ok = set()
    for name, values in probes().items():
        if name not in types:
            continue
        _encore.set_native_types(TYPE_BITS[name])
        got = [_encore.default(encoder, v) for v in values]
        want = [stock_default(encoder, v) for v in values]
        if got == want:
            ok.add(name)
        else:
            warnings.warn(
                f"dj_encore: native {name} output differs from this Django's; using Django's "
                f"own DjangoJSONEncoder.default for {name} values",
                RuntimeWarning,
                stacklevel=2,
            )
    return frozenset(ok)
