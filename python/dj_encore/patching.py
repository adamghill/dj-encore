"""Patching Django's DjangoJSONEncoder.default, and putting it back."""

import contextlib

from django.core.serializers.json import DjangoJSONEncoder

from dj_encore import encoder

_installed: bool = False


def install():
    """Give Django's DjangoJSONEncoder (and subclasses that don't override default, or that call
    super().default()) the native default. Idempotent."""
    global _installed
    if _installed:
        return
    assert DjangoJSONEncoder.__dict__["default"] is encoder.STOCK_DEFAULT, "default already set"
    DjangoJSONEncoder.default = encoder.default
    _installed = True


def uninstall():
    """Undo install(): Django's class is as it was. Idempotent."""
    global _installed
    if not _installed:
        return
    DjangoJSONEncoder.default = encoder.STOCK_DEFAULT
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
