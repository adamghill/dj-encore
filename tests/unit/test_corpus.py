"""Named cases from docs/plan.md's output rules, each compared with stock."""

import builtins
import datetime as dt
import decimal
import enum
import sys
import uuid
import zoneinfo
from collections import OrderedDict

import pytest
from django.http import JsonResponse
from django.utils.functional import lazy

from dj_encore import stock
from helpers import assert_same_as_stock

UTC = dt.UTC
CHICAGO = dt.timezone(dt.timedelta(hours=-6))


class Color(enum.IntEnum):
    RED = 1


class Str(str):
    pass


class Dict(dict):
    pass


class FakeDatetime(dt.datetime):  # freezegun's shape: a subclass, formatted by Django's default
    def isoformat(self, *args, **kwargs):
        return "frozen"


class Fixed(dt.tzinfo):  # a Python tzinfo: its utcoffset() is user code, so Django's default
    def utcoffset(self, d):
        return dt.timedelta(hours=1)


class NoOffset(dt.tzinfo):
    def utcoffset(self, d):
        return None


class Money(decimal.Decimal):
    def __str__(self):
        return "$" + super().__str__()


class MyUUID(uuid.UUID):
    pass


NEW_YORK = zoneinfo.ZoneInfo("America/New_York")
lazy_str = lazy(lambda: "lazy é", str)()

VALUES = {
    "none": None,
    "bools": [True, False],
    "ints": [0, -1, 2**63, -(2**100), Color.RED],
    "floats": [0.0, -0.0, 1.5, 1e-05, 1e16, 1.2e17, 0.1 + 0.2, 5e-324, 1.7976931348623157e308],
    "nan": [float("nan"), float("inf"), float("-inf")],
    "strings": ["", "plain", 'quote " back \\ slash /', "é ü 中 😀", "\x00\x1f\x7f", "\ud800"],
    "str-subclass": Str("sub"),
    # One dict each: True and 1 are the same key
    "dict-keys": [{1: "int"}, {1.5: "float"}, {True: "bool"}, {None: "none"}, {2: 0, "s": 1}],
    "dict-subclass": Dict(a=1),
    "ordered": OrderedDict([("b", 1), ("a", 2)]),
    "tuple": (1, (2, 3)),
    "nested": {"a": [{"b": [None, {"c": []}]}], "d": {}},
    "datetimes": [
        dt.datetime(2026, 1, 2, 3, 4, 5),
        dt.datetime(2026, 1, 2, 3, 4, 5, 123456, tzinfo=UTC),
        dt.datetime(2026, 1, 2, 3, 4, 5, 999, tzinfo=CHICAGO),
        dt.datetime(1, 1, 1, tzinfo=dt.timezone(dt.timedelta(seconds=-61))),
    ],
    "zoneinfo": [
        dt.datetime(2026, 7, 1, 12, tzinfo=NEW_YORK),
        dt.datetime(2026, 11, 1, 1, 30, tzinfo=NEW_YORK),  # ambiguous: fold=0 is -04:00
        dt.datetime(2026, 11, 1, 1, 30, fold=1, tzinfo=NEW_YORK),  # fold=1 is -05:00
        dt.datetime(2026, 1, 1, tzinfo=zoneinfo.ZoneInfo("UTC")),
    ],
    "offsets": [
        dt.datetime(2026, 1, 1, tzinfo=dt.timezone(dt.timedelta(hours=-23, minutes=-59))),
        dt.datetime(2026, 1, 1, tzinfo=dt.timezone(dt.timedelta(seconds=1, microseconds=1))),
        dt.datetime(2026, 1, 1, tzinfo=dt.timezone(dt.timedelta(microseconds=-1))),
        dt.datetime.min,
        dt.datetime.max.replace(tzinfo=dt.UTC),
    ],
    "datetime-subclass": FakeDatetime(2026, 1, 2, 3, 4, 5),
    "python-tzinfo": [
        dt.datetime(2026, 1, 2, tzinfo=Fixed()),
        dt.datetime(2026, 1, 2, tzinfo=NoOffset()),
    ],
    "time-no-offset": dt.time(9, 5, tzinfo=NoOffset()),
    "date": [dt.date(2026, 12, 16), dt.date.min, dt.date.max],
    "times": [dt.time(9, 5), dt.time(9, 5, 1, 999)],
    "aware-time": dt.time(9, 5, tzinfo=UTC),  # stock raises ValueError
    "timedeltas": [
        dt.timedelta(0),
        dt.timedelta(days=-1, microseconds=5),
        dt.timedelta(hours=-1),
        dt.timedelta.max,
        dt.timedelta.min,
        dt.timedelta(days=1000, seconds=59, microseconds=10),
    ],
    "decimals": [
        decimal.Decimal("1.10"),
        decimal.Decimal("-0"),
        decimal.Decimal("NaN"),
        decimal.Decimal("-sNaN12"),
        decimal.Decimal("1E+999999"),
        decimal.Decimal("0.0000001"),
    ],
    "decimal-subclass": Money("1.5"),
    "uuid": [uuid.UUID("12345678-1234-5678-1234-567812345678"), uuid.UUID(int=0), uuid.uuid4()],
    "uuid-subclass": MyUUID(int=5),
    "lazy": lazy_str,
    "unknown-type": object(),  # stock raises TypeError
    "tuple-key": {(1, 2): "x"},  # stock raises TypeError (or skips with skipkeys)
}
if sys.version_info >= (3, 15):  # not a dict subclass, but stock writes it as an object
    VALUES["frozendict"] = builtins.frozendict(at=dt.datetime(2026, 1, 2, tzinfo=UTC))

KWARGS = {
    "default": {},
    "ensure_ascii-off": {"ensure_ascii": False},
    "sort_keys": {"sort_keys": True},
    "indent": {"indent": 2},
    "indent-str": {"indent": "\t"},
    "separators": {"separators": (",", ":")},
    "allow_nan-off": {"allow_nan": False},
    "skipkeys": {"skipkeys": True},
    "check_circular-off": {"check_circular": False},
}


# Values the Rust default formats: when the narrow encoder doesn't serve the call, the C
# encoder calls default for them, and it must format at least one in Rust
RUST_DEFAULT = {
    "datetimes",
    "zoneinfo",
    "offsets",
    "date",
    "times",
    "timedeltas",
    "decimals",
    "uuid",
    "frozendict",
}
# Values the narrow encoder gives up on: Python subclasses of containers (their items()/
# __iter__ can be user code), unsupported keys, and anything whose default() is user code
GIVES_UP = {
    "dict-subclass",
    "ordered",
    "frozendict",
    "datetime-subclass",
    "python-tzinfo",
    "time-no-offset",
    "aware-time",
    "decimal-subclass",
    "uuid-subclass",
    "lazy",
    "unknown-type",
    "tuple-key",
}
# Options the narrow encoder takes (ensure_ascii, no indent, no sort_keys, any ASCII separators)
NARROW_KWARGS = {"default", "separators", "allow_nan-off", "skipkeys", "check_circular-off"}


@pytest.mark.parametrize("name", VALUES.keys())
@pytest.mark.parametrize("kwargs_name", KWARGS.keys())
def test_value(name, kwargs_name):
    # Some combinations raise in stock (mixed keys with sort_keys, NaN without allow_nan):
    # the exception is compared like any other result
    kwargs = KWARGS[kwargs_name]
    nan_refused = name == "nan" and kwargs_name == "allow_nan-off"
    encoded = kwargs_name in NARROW_KWARGS and name not in GIVES_UP and not nan_refused
    rust_default = False if encoded else name in RUST_DEFAULT
    assert_same_as_stock(VALUES[name], encoded=encoded, rust_default=rust_default, **kwargs)


def test_circular_reference():
    value = []
    value.append(value)
    assert_same_as_stock(value)


def test_json_response():
    data = {"at": dt.datetime(2026, 1, 2, tzinfo=UTC), "price": decimal.Decimal("1.50")}
    got = JsonResponse(data).content
    with stock():
        want = JsonResponse(data).content
    assert got == want
