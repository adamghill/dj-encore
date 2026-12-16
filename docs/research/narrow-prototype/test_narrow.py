"""PROTOTYPE: values inside the narrow encoder's accepted set; it must serve them, identically."""

import datetime as dt
import json

from django.core.serializers.json import DjangoJSONEncoder
from hypothesis import given
from hypothesis import strategies as st

from dj_encore import _encore, stock
from dj_encore.encoder import Stats

leaves = st.one_of(
    st.none(),
    st.booleans(),
    st.integers(),
    st.integers(min_value=-(2**70), max_value=2**70),
    st.floats(),
    st.floats(allow_nan=False, allow_infinity=False).map(lambda f: f * 1e300),
    st.text(),
    st.text(st.characters(codec="ascii")),
    st.text(st.characters(min_codepoint=0xD800, max_codepoint=0xDFFF)),
    st.datetimes(timezones=st.none() | st.just(dt.UTC) | st.timezones()),
    st.dates(),
    st.times(),
    st.timedeltas(),
    st.decimals(),
    st.uuids(),
)
values = st.recursive(
    leaves,
    lambda c: st.lists(c, max_size=6) | st.tuples(c, c) | st.dictionaries(st.text(), c, max_size=6),
    max_leaves=40,
)


separators = st.sampled_from([None, (",", ":"), (", ", ": "), (",", ": "), (" , ", " :\t")])


@given(values, separators)
def test_narrow_serves_and_matches(value, seps):
    Stats.reset()
    got = json.dumps(value, cls=DjangoJSONEncoder, separators=seps)
    native, gave_up = Stats.get()
    with stock():
        want = json.dumps(value, cls=DjangoJSONEncoder, separators=seps)
    assert got == want
    assert gave_up == 0, "narrow encoder gave up on an accepted value"
    assert native >= 1


def test_gives_up_on_cycles_and_depth():
    deep = []
    for _ in range(200):
        deep = [deep]
    assert _encore.encode_narrow(deep, True, ", ", ": ") is None
    cyc = []
    cyc.append(cyc)
    assert _encore.encode_narrow(cyc, True, ", ", ": ") is None
