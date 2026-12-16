"""Test matrix: py3.11-3.14 x django 5.2/6.0/6.1, plus free-threaded 3.14t.

    nox -s tests        # the whole supported matrix
    nox -s tests-3.13   # one interpreter, all django versions

Building the extension needs a Rust toolchain (cargo) on PATH.
"""

import nox

nox.options.default_venv_backend = "uv"

# (python, django) pairs Django itself supports
_MATRIX = {
    "3.11": ["django>=5.2,<6.0"],
    "3.12": ["django>=5.2,<6.0", "django>=6.0,<6.1"],
    "3.13": ["django>=5.2,<6.0", "django>=6.0,<6.1", "django>=6.1,<7.0"],
    "3.14": ["django>=6.0,<6.1", "django>=6.1,<7.0"],
    # Free-threaded: the narrow encoder's critical sections (tests/unit/test_threads.py)
    "3.14t": ["django>=6.0,<6.1", "django>=6.1,<7.0"],
}
_DJANGOS = sorted({d for v in _MATRIX.values() for d in v})


@nox.session(python=list(_MATRIX))
@nox.parametrize("django", _DJANGOS)
def tests(session, django):
    if django not in _MATRIX[session.python]:
        session.skip(f"django {django} doesn't support python {session.python}")
    session.install("maturin", django, "pytest", "hypothesis", "tzdata")
    session.install("-e", ".")
    session.run("pytest", "tests/unit", *session.posargs)
