# Django test-suite settings: test_sqlite + dj_encore installed globally.
# Copied into the django checkout's tests/ directory by `just test-django-suite`;
# test_sqlite ships with the suite itself.
from test_sqlite import *  # noqa: F403

import dj_encore

dj_encore.install()
