"""The native `DjangoJSONEncoder.default` (phase 1, docs/plan.md "Phases").

CPython's encoder still encodes the structure; only `default`, which it calls for each value it
doesn't know, is native. `_encore.default` formats exact datetime/date/time/timedelta/Decimal/
UUID values itself and calls Django's own `default` for everything else.
"""

import datetime as dt
import decimal
import json
import uuid
import zoneinfo

from django.core.serializers.json import DjangoJSONEncoder as DjangoStockEncoder

from dj_encore import _encore, conf, selfcheck

# Django's own default, captured before any patch: what the engine calls for other types
STOCK_DEFAULT = DjangoStockEncoder.__dict__["default"]

_encore.init(STOCK_DEFAULT, dt.timezone, zoneinfo.ZoneInfo, decimal.Decimal, uuid.UUID)

# An instancemethod around the builtin: `self.default` binds without a Python frame per call
default = _encore.as_method(_encore.default)


def set_native_types(types) -> None:
    """Format `types` natively, less any whose startup probe differs from Django's output."""
    ok = selfcheck.check(types, STOCK_DEFAULT)
    _encore.set_native_types(sum(conf.TYPE_BITS[t] for t in ok))


# Every type until settings say otherwise (AppConfig.ready()): install() alone is enough
set_native_types(conf.ALL_NATIVE_TYPES)


class Stats:
    """How many `default` calls the engine formatted (native) and handed to Django's `default`
    (stock): tests assert the fast path ran (docs/conventions.md)."""

    @staticmethod
    def reset():
        _encore.reset_stats()

    @staticmethod
    def get() -> tuple[int, int]:
        return _encore.stats()


class DjangoJSONEncoder(DjangoStockEncoder):
    """Django's DjangoJSONEncoder with the native default, for `cls=` without the patch."""

    default = default


def dumps(obj, **kwargs) -> str:
    """`json.dumps(obj, cls=DjangoJSONEncoder, **kwargs)`, natively."""
    return json.dumps(obj, cls=DjangoJSONEncoder, **kwargs)
