"""dj-encore's `DjangoJSONEncoder.encode` and `.default`, backed by Rust.

`encode` (docs/adr/0011) hands the whole call to `_encore.encode`, which encodes payloads made of
exact builtins and Django's types in Rust, or gives up before any user code has run; stock's
`encode` then runs the call from the start. Options the Rust side doesn't take are checked here
first, by identity only (no `__bool__`/`__eq__` of an odd option value runs).

`default` (docs/adr/0002) serves every call stock's C encoder makes: `_encore.default` formats
exact datetime/date/time/timedelta/Decimal/UUID values and calls Django's own `default` for
everything else.
"""

import datetime as dt
import decimal
import json
import json.encoder
import uuid
import zoneinfo
from typing import NamedTuple

from django.core.serializers.json import DjangoJSONEncoder as DjangoStockEncoder

from dj_encore import _encore, conf, selfcheck

# Django's own default, captured before any patch: what the engine calls for other types
STOCK_DEFAULT = DjangoStockEncoder.__dict__["default"]
# JSONEncoder.encode, as Django's encoder inherits it: what runs when the narrow encoder doesn't
STOCK_ENCODE = json.JSONEncoder.encode

_encore.init(
    STOCK_DEFAULT, _encore.default, dt.timezone, zoneinfo.ZoneInfo, decimal.Decimal, uuid.UUID
)

# An instancemethod around the builtin: `self.default` binds without a Python frame per call
default = _encore.as_method(_encore.default)

# What stock's encode/iterencode look up at call time: if a project replaced any of them, stock
# would run that code, so the narrow encoder stands aside
_ITERENCODE = json.JSONEncoder.iterencode
# Private names typeshed doesn't declare; None without the _json C module
_C_ESCAPE_ASCII = getattr(json.encoder, "c_encode_basestring_ascii", None)
_C_MAKE_ENCODER = getattr(json.encoder, "c_make_encoder", None)
_json_encoder = json.encoder

# Set by set_encode_payload() (DJ_ENCORE["ENCODE_PAYLOAD"]); off without CPython's C encoder
_encode_payload: bool = False
# selfcheck.check_encoder()'s answer, once per process
_encoder_ok: bool | None = None


def set_types(types) -> None:
    """Format `types` in Rust, following this Django's rules, less any whose startup probe
    differs from Django's output."""
    ok = selfcheck.check(types, STOCK_DEFAULT)
    _encore.set_types(sum(conf.TYPE_BITS[t] for t in ok) | selfcheck.rules(STOCK_DEFAULT))


def set_encode_payload(on: bool) -> None:
    """Turn the narrow encoder on (if this runtime allows it and its startup check passes) or
    off."""
    global _encode_payload, _encoder_ok
    allowed = _C_ESCAPE_ASCII is not None and _C_MAKE_ENCODER is not None
    if on and allowed and _encoder_ok is None:
        _encoder_ok = selfcheck.check_encoder(DjangoJSONEncoder, STOCK_ENCODE)
    _encode_payload = bool(on and allowed and _encoder_ok)


def encode(self, o):
    """DjangoJSONEncoder.encode, patched in: the narrow encoder when the options allow it and it
    doesn't give up, else stock's, for the whole call."""
    try:
        if (
            _encode_payload
            and self.ensure_ascii is True
            and self.indent is None
            and self.sort_keys is False
            and type(self).iterencode is _ITERENCODE
            and "iterencode" not in self.__dict__
            and _json_encoder.encode_basestring_ascii is _C_ESCAPE_ASCII
            and _json_encoder.c_make_encoder is _C_MAKE_ENCODER  # ty: ignore[missing-attribute] - private, see _C_MAKE_ENCODER
        ):
            allow_nan = self.allow_nan
            if allow_nan is True or allow_nan is False:
                out = _encore.encode(
                    o, self.default, allow_nan, self.item_separator, self.key_separator
                )
                if out is not None:
                    return out
    except AttributeError:
        pass  # an encoder missing an attribute: stock raises its own error, in its own order
    return STOCK_ENCODE(self, o)


class Counts(NamedTuple):
    default_rust: int  # default() calls formatted in Rust
    default_stock: int  # default() calls handed to Django's default
    encoded: int  # encode() calls served whole by the narrow encoder
    gave_up: int  # encode() calls the narrow encoder left to stock


class Stats:
    """Counters for tests: which fast path ran (docs/conventions.md)."""

    @staticmethod
    def reset():
        _encore.reset_stats()

    @staticmethod
    def get() -> Counts:
        return Counts(*_encore.stats())


class DjangoJSONEncoder(DjangoStockEncoder):
    """Django's DjangoJSONEncoder with dj-encore's encode and default, for `cls=` without the
    patch."""

    encode = encode
    default = default


def dumps(obj, **kwargs) -> str:
    """`json.dumps(obj, cls=DjangoJSONEncoder, **kwargs)`, with dj-encore's encoder."""
    return json.dumps(obj, cls=DjangoJSONEncoder, **kwargs)


# Everything on until settings say otherwise (AppConfig.ready()): install() alone is enough
set_types(conf.ALL_TYPES)
set_encode_payload(True)
