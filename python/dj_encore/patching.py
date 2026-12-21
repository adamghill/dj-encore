"""Patching Django's DjangoJSONEncoder.encode and .default, and putting them back."""

import contextlib
import warnings

from django.core.serializers.json import DjangoJSONEncoder

from dj_encore import encoder

_installed: bool = False
# The attributes install() set, so uninstall() restores only those
_patched: set[str] = set()


def install():
    """Give Django's DjangoJSONEncoder (and subclasses that don't override them) dj-encore's
    encode and default. An attribute another library already replaced is left alone, with a
    warning: its code runs, as without dj_encore. Idempotent."""
    global _installed
    if _installed:
        return
    # Django's class defines default and inherits encode from JSONEncoder
    targets = {
        "default": (encoder.STOCK_DEFAULT, encoder.default),
        "encode": (None, encoder.encode),
    }
    for name, (shipped, ours) in targets.items():
        current = DjangoJSONEncoder.__dict__.get(name)
        if current is not shipped:
            warnings.warn(
                f"dj_encore: DjangoJSONEncoder.{name} was already replaced ({current!r}); "
                "leaving it as it is",
                RuntimeWarning,
                stacklevel=2,
            )
            continue
        setattr(DjangoJSONEncoder, name, ours)
        _patched.add(name)
    _installed = True


def uninstall():
    """Undo install(): Django's class is as it was. Idempotent."""
    global _installed
    if not _installed:
        return
    if "default" in _patched:
        DjangoJSONEncoder.default = encoder.STOCK_DEFAULT
    if "encode" in _patched:
        del DjangoJSONEncoder.encode
    _patched.clear()
    _installed = False


def installed() -> bool:
    return _installed


@contextlib.contextmanager
def stock():
    """Run the block on stock Django (for comparisons), then restore the patch if it was on."""
    was = _installed
    uninstall()
    try:
        yield
    finally:
        if was:
            install()
