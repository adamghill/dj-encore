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


def assert_same_as_stock(obj, *, native=None, cls=DjangoJSONEncoder, **kwargs):
    """json.dumps(obj, cls=cls, **kwargs) with dj_encore == without it: the same str, or the
    same exception (type, message, notes). `native`: the engine must (True) or must not (False)
    have formatted at least one value itself; None: don't check."""

    def call():
        return json.dumps(obj, cls=cls, **kwargs)

    Stats.reset()
    got = outcome(call)
    served, _ = Stats.get()
    with stock():
        want = outcome(call)
    assert got == want, f"\nencore: {got!r}\nstock:  {want!r}"
    if native is not None:
        assert bool(served) is native, f"native path {'did not run' if native else 'ran'}"
    return got
