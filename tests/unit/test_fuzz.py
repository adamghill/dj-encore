"""Random values, every kwarg combination: dj_encore's output must be stock's."""

import datetime as dt
import decimal

import pytest
from django.test import override_settings
from hypothesis import given
from hypothesis import strategies as st

from helpers import assert_same_as_stock

offsets = st.integers(min_value=-86399, max_value=86399).map(
    lambda s: dt.timezone(dt.timedelta(seconds=s))
)
leaves = st.one_of(
    st.none(),
    st.booleans(),
    st.integers(),
    st.floats(),
    st.text(),
    st.datetimes(
        timezones=st.none() | st.just(dt.UTC) | offsets | st.timezones(), allow_imaginary=False
    ),
    st.dates(),
    st.times(),
    st.times(timezones=offsets),  # aware: stock raises
    st.timedeltas(),
    st.decimals(),
    st.uuids(),
)
keys = st.one_of(st.text(), st.integers(), st.floats(), st.booleans(), st.none())
values = st.recursive(
    leaves,
    lambda children: (
        st.lists(children, max_size=5)
        | st.tuples(children, children)
        | st.dictionaries(keys, children, max_size=5)
    ),
    max_leaves=30,
)
kwargs = st.fixed_dictionaries(
    {},
    optional={
        "ensure_ascii": st.booleans(),
        "sort_keys": st.booleans(),
        "indent": st.none() | st.integers(0, 4) | st.sampled_from(["", "\t", "  "]),
        "separators": st.none() | st.sampled_from([(",", ":"), (", ", ": "), (",", ": ")]),
        "allow_nan": st.booleans(),
        "skipkeys": st.booleans(),
    },
)


# Every fuzz test runs twice: with the narrow encoder, and with only the Rust default
# (ENCODE_PAYLOAD off), so both paths are fuzzed
both_paths = pytest.mark.parametrize(
    "narrow", [True, False], ids=["narrow-encoder", "default-only"]
)


def mode(narrow):
    return override_settings(DJ_ENCORE={"ENCODE_PAYLOAD": narrow})


@both_paths
@given(value=values, options=kwargs)
def test_fuzz_same_as_stock(narrow, value, options):
    with mode(narrow):
        assert_same_as_stock(value, **options)


@both_paths
@given(value=st.datetimes(timezones=st.timezones()), fold=st.booleans())
def test_fuzz_zoneinfo_datetimes(narrow, value, fold):
    with mode(narrow):
        assert_same_as_stock(value.replace(fold=int(fold)), encoded=narrow, rust_default=not narrow)


@both_paths
@given(value=st.timedeltas() | st.times() | st.dates() | st.uuids())
def test_fuzz_leaves(narrow, value):
    with mode(narrow):
        assert_same_as_stock(value, encoded=narrow, rust_default=not narrow)


@both_paths
@given(value=st.decimals(allow_nan=True, allow_infinity=True))
def test_fuzz_decimals(narrow, value):
    with mode(narrow):
        assert_same_as_stock([value, decimal.Decimal(str(value))], encoded=narrow)
