import json

from django.core.serializers.json import DjangoJSONEncoder

from dj_encore import stock
from dj_encore.encoder import Stats


def outcome(call):
    """("ok", output) or ("raise", type, message, notes): exceptions must match too."""
    try:
        return ("ok", call())
    except Exception as e:
        return ("raise", type(e), str(e), getattr(e, "__notes__", None))


def assert_same_as_stock(obj, *, rust_default=None, encoded=None, cls=DjangoJSONEncoder, **kwargs):
    """json.dumps(obj, cls=cls, **kwargs) with dj_encore == without it: the same str, or the
    same exception (type, message, notes). Checked when not None: `encoded`, the narrow encoder
    served the call (True) or left it to stock (False); `rust_default`, the Rust default formatted
    at least one value (True) or none (False)."""

    def call():
        return json.dumps(obj, cls=cls, **kwargs)

    Stats.reset()
    got = outcome(call)
    counts = Stats.get()
    with stock():
        want = outcome(call)
    assert got == want, f"\nencore: {got!r}\nstock:  {want!r}"
    if encoded is not None:
        assert bool(counts.encoded) is encoded, f"narrow encoder {'gave up' if encoded else 'ran'}"
    if rust_default is not None:
        assert bool(counts.default_rust) is rust_default, (
            f"Rust default {'did not run' if rust_default else 'ran'}"
        )
    return got
