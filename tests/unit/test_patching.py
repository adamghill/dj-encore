"""The patch, its kill switches, and what is decided before encoding starts."""

import datetime as dt
import decimal
import json
import uuid

import pytest
from django.apps import apps
from django.core.exceptions import ImproperlyConfigured
from django.core.serializers.json import DjangoJSONEncoder
from django.test import override_settings

import dj_encore
from dj_encore import conf, encoder, selfcheck
from dj_encore.encoder import STOCK_DEFAULT
from helpers import assert_same_as_stock


@pytest.fixture
def restore_install():
    was = dj_encore.installed()
    yield
    (dj_encore.install if was else dj_encore.uninstall)()


def test_installed_by_the_app():
    assert dj_encore.installed()
    assert DjangoJSONEncoder.__dict__["default"] is encoder.default
    assert DjangoJSONEncoder.__dict__["encode"] is encoder.encode
    assert DjangoJSONEncoder.__dict__["encode"] is encoder.encode


def test_uninstall_leaves_django_as_it_was(restore_install):
    dj_encore.uninstall()
    assert DjangoJSONEncoder.__dict__["default"] is encoder.STOCK_DEFAULT
    assert DjangoJSONEncoder.default.__module__ == "django.core.serializers.json"
    assert "encode" not in DjangoJSONEncoder.__dict__
    assert DjangoJSONEncoder.encode is json.JSONEncoder.encode
    dj_encore.uninstall()  # idempotent
    dj_encore.install()
    dj_encore.install()
    assert DjangoJSONEncoder.__dict__["default"] is encoder.default
    assert DjangoJSONEncoder.__dict__["encode"] is encoder.encode


def test_stock_restores_the_patch():
    with dj_encore.stock():
        assert not dj_encore.installed()
    assert dj_encore.installed()


@pytest.mark.parametrize("options", [{"ENABLED": False}, {"PATCH": False}])
def test_switches_leave_django_unpatched(options, restore_install):
    dj_encore.uninstall()
    with override_settings(DJ_ENCORE=options):
        apps.get_app_config("dj_encore").ready()
    assert not dj_encore.installed()


def test_explicit_api_without_the_patch(restore_install):
    dj_encore.uninstall()
    value = {"a": [1, 2.5, None]}
    assert dj_encore.dumps(value) == json.dumps(value, cls=DjangoJSONEncoder)
    assert json.dumps(value, cls=dj_encore.DjangoJSONEncoder) == dj_encore.dumps(value)


@pytest.mark.parametrize(
    "options", [{"NOPE": True}, {"NATIVE_TYPES": ["datetime", "money"]}], ids=["key", "type"]
)
def test_bad_settings_fail_at_startup(options):
    with override_settings(DJ_ENCORE=options), pytest.raises(ImproperlyConfigured):
        apps.get_app_config("dj_encore").ready()


def test_native_types_default_and_override():
    assert conf.native_types() == conf.ALL_NATIVE_TYPES
    with override_settings(DJ_ENCORE={"NATIVE_TYPES": ["uuid"]}):
        assert conf.native_types() == {"uuid"}


AT = dt.datetime(2026, 1, 2, 3, 4, 5, 6000, tzinfo=dt.UTC)


ONE_OF_EACH = {
    "datetime": AT,
    "date": AT.date(),
    "time": AT.time(),
    "timedelta": dt.timedelta(days=1, microseconds=5),
    "decimal": decimal.Decimal("1.50"),
    "uuid": uuid.UUID(int=5),
}


@pytest.mark.parametrize("off", ONE_OF_EACH)
def test_each_native_type_can_be_turned_off(off):
    others = [name for name in ONE_OF_EACH if name != off]
    with override_settings(DJ_ENCORE={"NATIVE_TYPES": others}):
        assert_same_as_stock(ONE_OF_EACH[off], encoded=False, native=False)
        assert_same_as_stock([ONE_OF_EACH[name] for name in others], encoded=True)


def test_native_types_off_goes_to_django():
    with override_settings(DJ_ENCORE={"NATIVE_TYPES": ["uuid"]}):
        assert_same_as_stock(AT, encoded=False, native=False)
    with override_settings(DJ_ENCORE={"NATIVE_ENCODE": False}):
        assert_same_as_stock(AT, encoded=False, native=True)
    assert_same_as_stock(AT, encoded=True, native=False)


def test_bound_and_unbound_default():
    enc = DjangoJSONEncoder()
    assert enc.default(AT) == DjangoJSONEncoder.default(enc, AT) == "2026-01-02T03:04:05.006Z"
    with pytest.raises(TypeError, match="Object of type object is not JSON serializable"):
        enc.default(object())


class OwnDefault(DjangoJSONEncoder):
    """A subclass calling super().default() gets the native one, as it gets Django's in stock."""

    def default(self, o):
        if isinstance(o, set):
            return sorted(o)
        return super().default(o)


@pytest.mark.parametrize(
    ("value", "kwargs"),
    [
        ({"s": {2, 1}, "at": AT}, {"cls": OwnDefault}),
        ({"at": AT}, {"default": str}),  # default= replaces it, in stock too
    ],
    ids=["subclass-super", "default-kwarg"],
)
def test_subclasses_and_default_kwarg(value, kwargs):
    assert_same_as_stock(value, **kwargs)


def test_selfcheck_turns_off_a_type_that_differs(monkeypatch):
    def differs(self, o):  # a datetime rule the engine doesn't know, from year 1 to 9
        if isinstance(o, dt.datetime) and o.year < 10:  # not the one selfcheck.rules() reads
            return "different"
        return STOCK_DEFAULT(self, o)

    with pytest.warns(RuntimeWarning, match="native datetime output differs"):
        ok = selfcheck.check(conf.ALL_NATIVE_TYPES, differs)
    assert ok == conf.ALL_NATIVE_TYPES - {"datetime"}
    encoder.set_native_types(conf.ALL_NATIVE_TYPES)
