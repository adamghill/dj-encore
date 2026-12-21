"""Django's JSON encoder, in Rust: the same output as
`json.dumps(obj, cls=DjangoJSONEncoder)`, character for character, in a fraction of the time.

Add "dj_encore" to INSTALLED_APPS: every `DjangoJSONEncoder` (JsonResponse, JSONField,
json_script, REST libraries) gets dj-encore's encoder. Or call it explicitly:

    from dj_encore import dumps, DjangoJSONEncoder
"""

from dj_encore.encoder import DjangoJSONEncoder, dumps
from dj_encore.patching import install, installed, stock, uninstall

__all__ = ["DjangoJSONEncoder", "dumps", "install", "installed", "stock", "uninstall"]
