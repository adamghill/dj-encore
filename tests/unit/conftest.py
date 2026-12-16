"""Every test compares dj_encore's output with stock DjangoJSONEncoder's (helpers.py)."""

import os

from hypothesis import HealthCheck, settings

from testapp.settings import configure

configure()

settings.register_profile("default", max_examples=200, deadline=None)
settings.register_profile(
    "thorough", max_examples=5000, deadline=None, suppress_health_check=[HealthCheck.too_slow]
)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "default"))
