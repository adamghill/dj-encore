# ruff: noqa: T201, S311 - a script: prints its table, lambdas timed in their own loop iteration
"""ADR 0015: ns per value of each type, stock against dj-encore, for both ensure_ascii values.

.venv/bin/python docs/research/small-gains/kinds.py
"""

import datetime as dt
import json
import random
import statistics
import sys
import timeit
import uuid
from decimal import Decimal

import django
from django.conf import settings

settings.configure(INSTALLED_APPS=["dj_encore"], USE_TZ=True)
django.setup()

from django.core.serializers.json import DjangoJSONEncoder  # noqa: E402

from dj_encore import stock  # noqa: E402

N = 30_000
rng = random.Random(1)
BASE = dt.datetime(2026, 1, 1, 1, 2, 3, 456789, dt.UTC)
KINDS = {
    "None": [None] * N,
    "int": list(range(N)),
    "float, 2 decimals": [round(rng.random() * 1000, 2) for _ in range(N)],
    "float, full": [rng.random() for _ in range(N)],
    "str, 10 ASCII": ["abcdefghij"] * N,
    "str, 200 ASCII": ["abcdefghij" * 20] * N,
    "str, 200 accented": ["abcdefghi\u00e9" * 20] * N,
    "str, 200 Chinese": ["\u4e2d" * 200] * N,
    "Decimal": [Decimal(i) / 100 for i in range(N)],
    "datetime, UTC": [BASE + dt.timedelta(seconds=i) for i in range(N)],
    "date": [dt.date(2026, 1, 1) + dt.timedelta(days=i % 999) for i in range(N)],
    "UUID": [uuid.UUID(int=rng.getrandbits(128)) for _ in range(N)],
}


def measure(value, ensure_ascii):
    def run():
        return json.dumps(value, cls=DjangoJSONEncoder, ensure_ascii=ensure_ascii)

    out = run()
    return out, statistics.median(timeit.repeat(run, number=1, repeat=15)) * 1e9 / N


print(f"Python {sys.version.split()[0]}, ns per value")
print(f"{'':20}{'stock':>8}{'encore':>8}   ensure_ascii=False:{'stock':>8}{'encore':>8}")
for label, value in KINDS.items():
    cells = []
    for ensure_ascii in (True, False):
        with stock():
            want, stock_ns = measure(value, ensure_ascii)
        got, encore_ns = measure(value, ensure_ascii)
        assert got == want, label
        cells.append(f"{stock_ns:>8.0f}{encore_ns:>8.0f}")
    print(f"{label:20}{cells[0]}{'':22}{cells[1]}")
