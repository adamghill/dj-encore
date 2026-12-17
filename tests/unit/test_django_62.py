"""Django 6.2's datetime and time rule (#37108), tested on any Django.

Django 6.2 writes 1-999 µs with no fraction, where 5.2-6.1 write `.000`. The startup probe reads
which rule this Django's `default` follows and the engine formats to it. Both `default`s are
copied here, so each rule is checked against its own Django whichever one is installed; the
matrix's Django-main session checks the real one.
"""

import contextlib
import datetime as dt
import decimal
import functools
import json
import uuid

import pytest
from django.core.serializers.json import DjangoJSONEncoder
from django.utils.duration import duration_iso_string
from django.utils.functional import Promise
from django.utils.timezone import is_aware
from hypothesis import given
from hypothesis import strategies as st

from dj_encore import _encore, conf, encoder, selfcheck


def django_61_default(self, o):
    """DjangoJSONEncoder.default, Django 5.2-6.1."""
    if isinstance(o, dt.datetime):
        r = o.isoformat()
        if o.microsecond:
            r = r[:23] + r[26:]
        if r.endswith("+00:00"):
            r = r.removesuffix("+00:00") + "Z"
        return r
    elif isinstance(o, dt.date):
        return o.isoformat()
    elif isinstance(o, dt.time):
        if is_aware(o):
            raise ValueError("JSON can't represent timezone-aware times.")
        r = o.isoformat()
        if o.microsecond:
            r = r[:12]
        return r
    elif isinstance(o, dt.timedelta):
        return duration_iso_string(o)
    elif isinstance(o, (decimal.Decimal, uuid.UUID, Promise)):
        return str(o)
    return json.JSONEncoder.default(self, o)


def django_62_default(self, o):
    """DjangoJSONEncoder.default on Django main (6.2a), django/django@ea9742c6d0 (#37108)."""
    if isinstance(o, dt.datetime):
        r = o.isoformat(
            sep="T",
            timespec="milliseconds" if o.microsecond // 1000 else "seconds",
        )
        if r.endswith("+00:00"):
            r = r.removesuffix("+00:00") + "Z"
        return r
    elif isinstance(o, dt.date):
        return o.isoformat()
    elif isinstance(o, dt.time):
        if is_aware(o):
            raise ValueError("JSON can't represent timezone-aware times.")
        return o.isoformat(timespec="milliseconds" if o.microsecond // 1000 else "seconds")
    elif isinstance(o, dt.timedelta):
        return duration_iso_string(o)
    elif isinstance(o, (decimal.Decimal, uuid.UUID, Promise)):
        return str(o)
    return json.JSONEncoder.default(self, o)


DJANGOS = pytest.mark.parametrize(
    ("django_default", "rule"),
    [(django_61_default, 0), (django_62_default, conf.SUB_MS_NO_FRACTION)],
    ids=["django-6.1", "django-6.2"],
)

offsets = st.integers(min_value=-86399, max_value=86399).map(
    lambda s: dt.timezone(dt.timedelta(seconds=s))
)
# Values the engine formats itself, so the copied default is the only reference
datetimes = st.datetimes(
    timezones=st.none() | st.just(dt.UTC) | offsets | st.timezones(), allow_imaginary=False
)
# Sub-millisecond microseconds are where the rules differ: draw them often
micros = st.integers(0, 999) | st.integers(0, 999_999)
naive_values = st.one_of(
    st.builds(lambda d, us: d.replace(microsecond=us), datetimes, micros),
    st.builds(lambda t, us: t.replace(microsecond=us), st.times(), micros),
)


@contextlib.contextmanager
def engine_rule(rule):
    """The engine set to `rule`; afterwards, back to this Django's."""
    _encore.set_native_types(sum(conf.TYPE_BITS.values()) | rule)
    try:
        yield
    finally:
        encoder.set_native_types(conf.ALL_NATIVE_TYPES)


@DJANGOS
def test_probe_reads_the_rule(django_default, rule):
    assert selfcheck.rules(django_default) == rule


@DJANGOS
def test_every_type_passes_the_probe(django_default, rule, recwarn):
    with engine_rule(0):  # restores the mask check() leaves
        assert selfcheck.check(conf.ALL_NATIVE_TYPES, django_default) == conf.ALL_NATIVE_TYPES
    assert not [w for w in recwarn if issubclass(w.category, RuntimeWarning)]


def test_this_djangos_rule_is_on():
    """The rule the process runs with is the one the installed Django's default follows."""
    assert selfcheck.rules(encoder.STOCK_DEFAULT) in (0, conf.SUB_MS_NO_FRACTION)
    enc = DjangoJSONEncoder()
    value = dt.datetime(2026, 1, 2, 3, 4, 5, 500)
    assert enc.default(value) == encoder.STOCK_DEFAULT(enc, value)


@DJANGOS
@given(value=naive_values)
def test_fuzz_native_default(django_default, rule, value):
    enc = DjangoJSONEncoder()
    with engine_rule(rule):
        assert _encore.default(enc, value) == django_default(enc, value)


@DJANGOS
@given(value=st.lists(naive_values, max_size=5))
def test_fuzz_narrow_encoder(django_default, rule, value):
    enc = DjangoJSONEncoder()
    with engine_rule(rule):
        got = _encore.encode(value, enc.default, True, ", ", ": ")
    assert got == json.dumps(value, default=functools.partial(django_default, enc))


@DJANGOS
@pytest.mark.parametrize("micro", [0, 1, 500, 999, 1000, 1001, 999_999])
def test_boundaries(django_default, rule, micro):
    enc = DjangoJSONEncoder()
    values = (
        dt.datetime(2026, 1, 2, 3, 4, 5, micro),
        dt.datetime(2026, 1, 2, 3, 4, 5, micro, tzinfo=dt.UTC),
        dt.datetime(2026, 1, 2, 3, 4, 5, micro, tzinfo=dt.timezone(dt.timedelta(hours=-6))),
        dt.time(3, 4, 5, micro),
    )
    with engine_rule(rule):
        assert [_encore.default(enc, v) for v in values] == [django_default(enc, v) for v in values]


@DJANGOS
def test_set_native_types_applies_the_rule(django_default, rule, monkeypatch):
    """What the app runs at startup, on a Django whose default is `django_default`."""
    monkeypatch.setattr(encoder, "STOCK_DEFAULT", django_default)
    enc = DjangoJSONEncoder()
    values = [dt.datetime(2026, 1, 2, 3, 4, 5, 500, tzinfo=dt.UTC), dt.time(3, 4, 5, 500)]
    with engine_rule(0):  # restored with the real STOCK_DEFAULT once monkeypatch undoes it
        encoder.set_native_types(conf.ALL_NATIVE_TYPES)
        assert [_encore.default(enc, v) for v in values] == [django_default(enc, v) for v in values]
