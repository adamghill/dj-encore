import? '../django-lib-conventions/django-suite.justfile'
import? '../django-lib-conventions/release.justfile'

# List commands
_default:
    just --list --unsorted --justfile {{ justfile() }} --list-heading $'Available commands:\n'

# Set up .venv and build the Rust extension into it; re-run after any change under src/
sync:
    uv sync
    uv run maturin develop --release
    uvx prek install

# Run unit tests: everything compared with stock DjangoJSONEncoder
test *ARGS:
    .venv/bin/python -m pytest tests/unit {{ ARGS }}

# The lines and branches the tests miss: test them, delete them, or leave them on purpose
coverage *ARGS:
    .venv/bin/python -m pytest tests/unit --cov=dj_encore {{ ARGS }}

# Run the fuzz tests with HYPOTHESIS_PROFILE=thorough
fuzz *ARGS:
    HYPOTHESIS_PROFILE=thorough .venv/bin/python -m pytest tests/unit -k fuzz {{ ARGS }}

# The CI matrix (python x django) locally, via nox + uv
matrix *ARGS="-s tests":
    uvx nox {{ ARGS }}

# The suite on Django's main branch (nox + uv): the next release's output
test-django-main *ARGS:
    uvx nox -s django_main {{ ARGS }}

# Stock vs dj-encore on the plan's payloads; output checked identical first
bench *ARGS:
    env -u PYTHONDONTWRITEBYTECODE .venv/bin/python tests/bench/bench.py {{ ARGS }}

# dj-encore on its own in a Django project: views, JSONField, json_script, serializers; filter by label words
bench-django *ARGS:
    env -u PYTHONDONTWRITEBYTECODE .venv/bin/python tests/bench/django_bench.py {{ ARGS }}

# Put each known bug back and check the tests catch it (rebuilds the extension per Rust bug)
mutation-check:
    .venv/bin/python ci/mutation_check.py

# Where the time goes: per-value costs of default, the 10,000-row payload in parts
bench-micro:
    env -u PYTHONDONTWRITEBYTECODE .venv/bin/python tests/bench/micro.py

# dj-encore vs stock, json, simplejson, ujson, orjson and msgspec; filter cases by label words
compare *ARGS:
    env -u PYTHONDONTWRITEBYTECODE .venv/bin/python tests/bench/compare.py {{ ARGS }}

# Django's own test suite: test-django-suite, test-django-suite-all (django-lib-conventions'
# django-suite.justfile)
suite_settings := "djencore_sqlite"
suite_runtests_args := "--parallel=auto"
suite_packages := ""

# Lint Python
lint:
    .venv/bin/ruff check python tests ci noxfile.py
    .venv/bin/ruff format --check python tests ci noxfile.py

# Format Python
fmt:
    .venv/bin/ruff format python tests ci noxfile.py
    .venv/bin/ruff check --fix python tests ci noxfile.py

# Functions with a cyclomatic complexity over MAX: a reason to look, not to split. Never fails
complexity MAX="10":
    .venv/bin/ruff check --select C901 --config "lint.mccabe.max-complexity={{ MAX }}" --output-format concise --exit-zero python

# Check types
type *ARGS="python":
    .venv/bin/ty check {{ ARGS }}

# Lint Rust
rust:
    cargo fmt --check
    cargo clippy -- -D warnings

# Build this Python's wheel and the sdist into dist/ (release.yml builds every Python's)
build:
    rm -rf dist
    uv run maturin build --release --out dist
    uv run maturin sdist --out dist

# Lint everything, type, and test
check:
    just lint
    just type
    just rust
    just test
