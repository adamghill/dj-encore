"""The narrow encoder (docs/adr/0011): what it serves, and that giving up is unobservable.

Its rule: give up before any user code runs. Every test that hands it user code counts the
calls, with dj_encore and on stock, and requires the same count.
"""

import datetime as dt
import enum
import json
import json.encoder
import uuid

import pytest
from django.core.serializers.json import DjangoJSONEncoder
from django.test import override_settings
from django.utils.functional import lazy
from django.utils.safestring import mark_safe
from hypothesis import given
from hypothesis import strategies as st

import dj_encore
from dj_encore import encoder, selfcheck
from helpers import assert_same_as_stock, outcome

UTC = dt.UTC

# --- What it serves -------------------------------------------------------------------------


class Status(enum.StrEnum):
    ACTIVE = "active"


class Level(enum.IntEnum):
    HIGH = 3


class Ratio(float):
    def __repr__(self):  # never called: stock uses float.__repr__
        return "ratio"


class Shout(str):
    def __str__(self):  # never called: stock reads the str's data
        return "SHOUT"


leaves = st.one_of(
    st.none(),
    st.booleans(),
    st.integers(),
    st.integers(min_value=-(2**200), max_value=2**200),
    st.floats(),
    st.floats(allow_nan=False, allow_infinity=False).map(lambda f: f * 1e300),
    st.text(),
    st.text(st.characters(codec="ascii")),
    st.text(st.characters(min_codepoint=0xD800, max_codepoint=0xDFFF)),
    st.text().map(Shout),
    st.floats().map(Ratio),
    st.sampled_from([Status.ACTIVE, Level.HIGH, mark_safe("<b>safe</b>")]),
    st.datetimes(timezones=st.none() | st.just(UTC) | st.timezones()),
    st.dates(),
    st.times(),
    st.timedeltas(),
    st.decimals(),
    st.uuids(),
)
keys = st.one_of(
    st.text(),
    st.integers(),
    st.floats(),
    st.booleans(),
    st.none(),
    st.sampled_from([Status.ACTIVE, Level.HIGH]),
)
values = st.recursive(
    leaves,
    lambda c: st.lists(c, max_size=6) | st.tuples(c, c) | st.dictionaries(keys, c, max_size=6),
    max_leaves=40,
)
separators = st.sampled_from([None, (",", ":"), (", ", ": "), (",", ": "), (" , ", " :\t")])


@given(values, separators)
def test_fuzz_serves_the_accepted_set(value, seps):
    assert_same_as_stock(value, encoded=True, rust_default=False, separators=seps)


@given(values)
def test_fuzz_allow_nan_off(value):
    # Non-finite floats (values or keys) give up, and stock raises; everything else is served
    assert_same_as_stock(value, allow_nan=False)


@pytest.mark.parametrize(
    "value",
    [
        "a top-level str é",
        Shout("sub"),
        Status.ACTIVE,
        Level.HIGH,
        {Level.HIGH: 1, 1.5: 2, True: 3, None: 4, Status.ACTIVE: 5},
        {1: "a", "1": "b"},  # duplicate output keys, as stock writes them
        [2**64, -(2**100), 2**63 - 1, -(2**63)],
        [Ratio(1.5), float("inf"), float("-inf"), float("nan"), -0.0, 1e-05, 1e16],
    ],
    ids=["str", "str-subclass", "str-enum", "int-enum", "keys", "dup-keys", "big-ints", "floats"],
)
def test_serves(value):
    assert_same_as_stock(value, encoded=True)


# --- Giving up is unobservable --------------------------------------------------------------


class Counter:
    def __init__(self):
        self.calls = 0

    def hit(self, result=None):
        self.calls += 1
        return result


def same_calls(make_value, **kwargs):
    """Encode make_value(counter) with dj_encore and on stock: same outcome, same call count,
    and the narrow encoder didn't serve it."""
    counts = []
    results = []
    for patched in (True, False):
        counter = Counter()
        value = make_value(counter)
        if patched:
            encoder.Stats.reset()
            results.append(outcome(lambda v=value: json.dumps(v, cls=DjangoJSONEncoder, **kwargs)))
            assert encoder.Stats.get().encoded == 0
        else:
            with dj_encore.stock():
                results.append(
                    outcome(lambda v=value: json.dumps(v, cls=DjangoJSONEncoder, **kwargs))
                )
        counts.append(counter.calls)
    assert results[0] == results[1]
    assert counts[0] == counts[1], f"user code ran {counts[0]} times, stock {counts[1]}"
    return counts[0]


def rows_then(last):
    """Rows the narrow encoder accepts, then `last`: it gives up at the end."""
    return [{"id": i, "at": dt.datetime(2026, 1, 1, tzinfo=UTC)} for i in range(50)] + [last]


class Thing:
    pass


def test_default_kwarg_is_called_as_in_stock():
    def make(c):
        return rows_then(Thing())

    counter = Counter()
    calls = same_calls(make, default=lambda o: counter.hit(str(type(o).__name__)))
    assert calls == 0
    # default= replaces Django's default, so the 50 datetimes reach it too: 51 calls per run,
    # with dj_encore (all after giving up, in stock's encode) and on stock
    assert counter.calls == 2 * 51


def test_python_tzinfo_runs_once():
    class Tz(dt.tzinfo):
        def __init__(self, c):
            self.c = c

        def utcoffset(self, d):
            return self.c.hit(dt.timedelta(hours=1))

    assert same_calls(lambda c: rows_then(dt.datetime(2026, 1, 1, tzinfo=Tz(c)))) == 1


def test_list_subclass_iter_runs_once():
    class Rows(list):
        def __init__(self, c, items):
            super().__init__(items)
            self.c = c

        def __iter__(self):
            self.c.hit()
            return super().__iter__()

    assert same_calls(lambda c: rows_then(Rows(c, [1, 2]))) == 1


def test_dict_subclass_items_runs_once():
    class Row(dict):
        def __init__(self, c, **kw):
            super().__init__(**kw)
            self.c = c

        def items(self):
            self.c.hit()
            return super().items()

    assert same_calls(lambda c: rows_then(Row(c, a=1))) == 1


def test_lazy_string_runs_once():
    def make(c):
        return rows_then(lazy(lambda: c.hit("lazy"), str)())

    assert same_calls(make) == 1


def test_option_bool_runs_as_in_stock():
    class Truthy:
        def __init__(self, c):
            self.c = c

        def __bool__(self):
            self.c.hit()
            return False

    counter = Counter()
    for patched in (True, False):
        enc = DjangoJSONEncoder(sort_keys=Truthy(counter))
        if patched:
            enc.encode([1])
        else:
            with dj_encore.stock():
                enc.encode([1])
    assert counter.calls == 2  # once each: identity checks don't call __bool__


def test_subclass_overrides_are_not_called():
    # Stock reads str/int/float subclasses' data, so their __str__/__repr__ never run
    assert_same_as_stock([Shout("x"), Ratio(2.5)], encoded=True)


# --- Options and replaced functions send the call to stock -----------------------------------


class OwnIterencode(DjangoJSONEncoder):
    def iterencode(self, o, _one_shot=False):
        return super().iterencode(o, _one_shot)


class NoInit(DjangoJSONEncoder):
    def __init__(self, **kwargs):  # skips JSONEncoder.__init__: stock raises AttributeError
        pass


@pytest.mark.parametrize(
    ("kwargs", "encoded"),
    [
        ({}, True),
        ({"ensure_ascii": False}, False),
        ({"ensure_ascii": 1}, False),  # truthy, not True: stock decides
        ({"indent": 2}, False),
        ({"sort_keys": True}, False),
        ({"separators": ("，", "：")}, False),  # non-ASCII
        ({"separators": (Shout(","), Shout(":"))}, False),  # str subclasses: stock decides
        ({"cls": OwnIterencode}, False),
        ({"cls": NoInit}, False),
    ],
    ids=[
        "plain",
        "ensure_ascii-off",
        "ensure_ascii-1",
        "indent",
        "sort_keys",
        "sep",
        "sep-subclass",
        "iterencode",
        "no-init",
    ],
)
def test_options(kwargs, encoded):
    assert_same_as_stock({"a": [1, "é"], "at": dt.datetime(2026, 1, 1)}, encoded=encoded, **kwargs)


def test_instance_iterencode_goes_to_stock():
    enc = DjangoJSONEncoder()
    enc.iterencode = lambda o, _one_shot=False: iter(["replaced"])
    assert enc.encode([1]) == "replaced"


def test_replaced_json_functions_go_to_stock(monkeypatch):
    monkeypatch.setattr(json.encoder, "encode_basestring_ascii", lambda s: '"replaced"')
    assert_same_as_stock("x", encoded=False)


def test_setting_turns_it_off():
    with override_settings(DJ_ENCORE={"ENCODE_PAYLOAD": False}):
        assert_same_as_stock([1], encoded=False)
    assert_same_as_stock([1], encoded=True)


@pytest.mark.parametrize(
    "make",
    [
        lambda: (lambda v: (v.append(v), v)[1])([]),  # cycle: stock raises ValueError
        lambda: (lambda d: (d.__setitem__("d", d), d)[1])({}),
        lambda: [10**5000],  # past the digit limit: stock raises ValueError
        lambda: {(1, 2): "tuple key"},  # stock raises TypeError
    ],
    ids=["list-cycle", "dict-cycle", "digit-limit", "tuple-key"],
)
def test_give_ups_raise_as_stock(make):
    assert_same_as_stock(make(), encoded=False)


@pytest.mark.parametrize("value", [-1, 2**128], ids=["negative", "past-128-bits"])
def test_uuid_int_outside_128_bits_goes_to_django(value):
    """UUID() never makes one, but its `int` is a plain attribute: stock's '%032x' decides."""
    odd = uuid.UUID(int=0)
    object.__setattr__(odd, "int", value)
    assert_same_as_stock(odd, encoded=False, rust_default=False)
    assert_same_as_stock({"id": odd}, encoded=False, rust_default=False, separators=(",", ":"))


def test_deep_nesting_gives_up():
    deep = []
    for _ in range(300):
        deep = [deep]
    assert_same_as_stock(deep, encoded=False)
    shallow = []
    for _ in range(100):
        shallow = [shallow]
    assert_same_as_stock(shallow, encoded=True)


# --- Startup check ---------------------------------------------------------------------------


def test_startup_check_passes_here():
    assert encoder._encoder_ok is True


def test_startup_check_refuses_unknown_options():
    def init(
        self,
        *,
        skipkeys=False,
        ensure_ascii=True,
        check_circular=True,
        allow_nan=True,
        sort_keys=False,
        indent=None,
        separators=None,
        default=None,
        new_option=None,
    ):
        pass

    with pytest.warns(RuntimeWarning, match="options it doesn't know"):
        assert not selfcheck.check_encoder(
            dj_encore.DjangoJSONEncoder, encoder.STOCK_ENCODE, encoder_init=init
        )


def test_startup_check_refuses_different_output():
    with pytest.warns(RuntimeWarning, match="output differs"):
        assert not selfcheck.check_encoder(
            dj_encore.DjangoJSONEncoder, lambda enc, value: "something else"
        )


@pytest.fixture
def restore_install():
    was = dj_encore.installed()
    yield
    (dj_encore.install if was else dj_encore.uninstall)()


# --- Another library got there first ---------------------------------------------------------


def test_install_leaves_another_librarys_encode(restore_install):
    def theirs(self, o):
        return "theirs"

    dj_encore.uninstall()
    DjangoJSONEncoder.encode = theirs
    try:
        with pytest.warns(RuntimeWarning, match=r"DjangoJSONEncoder.encode was already replaced"):
            dj_encore.install()
        assert DjangoJSONEncoder.__dict__["encode"] is theirs
        assert DjangoJSONEncoder.__dict__["default"] is encoder.default
        dj_encore.uninstall()
        assert DjangoJSONEncoder.__dict__["encode"] is theirs  # theirs to remove, not ours
        assert DjangoJSONEncoder.__dict__["default"] is encoder.STOCK_DEFAULT
    finally:
        del DjangoJSONEncoder.encode
