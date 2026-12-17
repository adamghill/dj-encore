"""settings.DJ_ENCORE: which parts are on.

    DJ_ENCORE = {
        "ENABLED": True,  # False: nothing is patched; Django is unchanged
        "PATCH": True,  # False: only dj_encore.dumps() and cls=dj_encore.DjangoJSONEncoder
        "NATIVE_TYPES": ["datetime", "date", "time", "timedelta", "decimal", "uuid"],
        "NATIVE_ENCODE": True,  # False: only default() is native; CPython encodes the structure
    }

NATIVE_TYPES are the Django types the engine formats itself; a type left out goes through
`DjangoJSONEncoder.default()` in Python, exactly as stock. NATIVE_ENCODE is the narrow encoder
(docs/adr/0011). "ENABLED" and "PATCH" are read once, in AppConfig.ready(); "NATIVE_TYPES" and
"NATIVE_ENCODE" then and whenever the setting changes (override_settings).
"""

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

# Bits of the engine's mask, in src/lib.rs's order
TYPE_BITS = {"datetime": 1, "date": 2, "time": 4, "timedelta": 8, "decimal": 16, "uuid": 32}
ALL_NATIVE_TYPES = frozenset(TYPE_BITS)
# Not a type: the engine writes 1-999 µs with no fraction, as Django 6.2 does (#37108), instead
# of `.000`. selfcheck.rules() sets it from this Django's own output.
SUB_MS_NO_FRACTION = 64
_KEYS = {"ENABLED", "PATCH", "NATIVE_TYPES", "NATIVE_ENCODE"}


def options() -> dict:
    value = getattr(settings, "DJ_ENCORE", {})
    unknown = set(value) - _KEYS
    if unknown:
        raise ImproperlyConfigured(f"DJ_ENCORE: unknown keys {sorted(unknown)}")
    return value


def enabled() -> bool:
    return bool(options().get("ENABLED", True))


def patch() -> bool:
    return bool(options().get("PATCH", True))


def native_encode() -> bool:
    return bool(options().get("NATIVE_ENCODE", True))


def native_types() -> frozenset:
    value = options().get("NATIVE_TYPES")
    if value is None:
        return ALL_NATIVE_TYPES
    types = frozenset(value)
    if not types <= ALL_NATIVE_TYPES:
        raise ImproperlyConfigured(
            f"DJ_ENCORE['NATIVE_TYPES']: unknown types {sorted(types - ALL_NATIVE_TYPES)}"
        )
    return types
