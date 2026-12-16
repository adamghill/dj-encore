import contextlib

from django.apps import AppConfig
from django.core.exceptions import ImproperlyConfigured
from django.core.signals import setting_changed


def apply_native_types():
    """Tell the engine which types to format (NATIVE_TYPES, less any whose startup probe
    differs from Django's own output: selfcheck.py) and whether to encode (NATIVE_ENCODE)."""
    from dj_encore import conf, encoder

    encoder.set_native_types(conf.native_types())
    encoder.set_native_encode(conf.native_encode())


def on_setting_changed(setting, **kwargs):
    """DJ_ENCORE changed (override_settings): apply NATIVE_TYPES and NATIVE_ENCODE again. A bad value is
    ready()'s to report, as at startup; until then the types stay as they were."""
    if setting == "DJ_ENCORE":
        with contextlib.suppress(ImproperlyConfigured):
            apply_native_types()


class DjEncoreConfig(AppConfig):
    name = "dj_encore"
    verbose_name = "dj-encore"

    def ready(self):
        from dj_encore import conf, install

        apply_native_types()  # a bad setting fails at startup, not on the first response
        setting_changed.connect(on_setting_changed, dispatch_uid="dj_encore.native_types")
        if conf.enabled() and conf.patch():
            install()
