"""Startup probes: the engine's output against Django's `default`, and the narrow encoder's
against the json module's, on fixed inputs.

Where Django's output has changed between releases, the engine knows both rules and `rules()`
reads which one this Django's `default` follows: Django 6.2 writes 1-999 µs with no fraction
(#37108). A CPython or Django release could change something else; a type whose probe still
differs is formatted by Django's own `default` for the rest of the process, with a warning.
"""

import datetime as dt
import decimal
import inspect
import json
import uuid
import warnings
import zoneinfo

from django.core.serializers.json import DjangoJSONEncoder

from dj_encore import _encore
from dj_encore.conf import SUB_MS_NO_FRACTION, TYPE_BITS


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


def rules(stock_default) -> int:
    """The engine's rule bits for this Django's `default` (`stock_default`): which of the
    formats that changed between Django releases it writes."""
    value = stock_default(DjangoJSONEncoder(), dt.datetime(2026, 1, 2, 3, 4, 5, 500))
    # Anything but the two known outputs keeps 5.2-6.1's rule; check() then finds what differs
    return SUB_MS_NO_FRACTION if value == "2026-01-02T03:04:05" else 0


def check(types, stock_default) -> frozenset:
    """The subset of `types` whose probes match Django's `default` (`stock_default`) exactly,
    with the engine following `rules(stock_default)`. Leaves the engine's mask set to the last
    type probed: the caller sets it."""
    encoder = DjangoJSONEncoder()
    rule_bits = rules(stock_default)
    ok = set()
    for name, values in probes().items():
        if name not in types:
            continue
        _encore.set_native_types(TYPE_BITS[name] | rule_bits)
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


# The options JSONEncoder takes, as the narrow encoder knows them (encoder.encode checks each).
# A Python release adding one would change output in a way the narrow encoder can't see.
KNOWN_ENCODER_PARAMS = (
    "self",
    "skipkeys",
    "ensure_ascii",
    "check_circular",
    "allow_nan",
    "sort_keys",
    "indent",
    "separators",
    "default",
)


def encoder_probe() -> dict:
    """One value covering the narrow encoder's rules: escapes, floats, ints, keys, Django types."""
    return {
        "s": 'q " b \\ n \n t \t z \x00 d \x7f é ü 中 😀 \ud800 /',
        "ints": [0, -1, 2**63, -(2**100), True, False, None],
        "floats": [1.5, -0.0, 1e-05, 1e16, 1.2e17, 0.1 + 0.2, float("nan"), float("-inf")],
        2: "int key",
        1.5: "float key",
        True: "bool key",
        None: "none key",
        "nested": [[], {}, ({"a": (1,)},)],
        "at": dt.datetime(2026, 1, 2, 3, 4, 5, 6000, tzinfo=dt.UTC),
        "price": decimal.Decimal("1.10"),
        "id": uuid.UUID(int=255),
    }


def check_encoder(encoder_class, stock_encode, encoder_init=None) -> bool:
    """Whether the narrow encoder may run: JSONEncoder takes the options it knows, and its output
    equals stock's on the probe. Otherwise warn; the native default still runs."""
    init = encoder_init or json.JSONEncoder.__init__
    params = tuple(inspect.signature(init).parameters)
    problem = None
    if params != KNOWN_ENCODER_PARAMS:
        problem = f"JSONEncoder takes options it doesn't know: {params}"
    else:
        value = encoder_probe()
        for kwargs in ({}, {"separators": (",", ":")}):
            enc = encoder_class(**kwargs)
            got = _encore.encode(
                value, enc.default, enc.allow_nan, enc.item_separator, enc.key_separator
            )
            if got != stock_encode(enc, value):
                problem = f"its output differs from this Python's json module ({kwargs})"
                break
    if problem:
        warnings.warn(
            f"dj_encore: the narrow encoder is off: {problem}. Django's types are still "
            "formatted natively.",
            RuntimeWarning,
            stacklevel=2,
        )
        return False
    return True
