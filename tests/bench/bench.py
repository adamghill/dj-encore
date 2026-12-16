"""Stock DjangoJSONEncoder vs dj-encore: the payloads from docs/plan.md, output checked
identical before anything is timed. Median of 25 runs, milliseconds.

    just bench
"""

import datetime as dt
import decimal
import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from testapp.settings import configure

configure()

from django.core.serializers.json import DjangoJSONEncoder

from dj_encore import stock

BASE = dt.datetime(2026, 3, 8, 7, 30, 15, 123456, tzinfo=dt.UTC)


def rows(n):
    return [
        {
            "id": i,
            "name": f"Car {i} é",
            "model_id": i % 200,
            "price": decimal.Decimal(f"{i}.50"),
            "created_at": BASE + dt.timedelta(seconds=i),
            "updated_at": BASE + dt.timedelta(seconds=i, microseconds=7000),
        }
        for i in range(n)
    ]


CASES = {  # label: (value, json.dumps kwargs)
    "10,000 rows, 2 datetimes each": (rows(10_000), {}),
    "3-key dict": ({"id": 1, "name": "x", "at": BASE}, {}),
    "non-ASCII strings": (["é ü 中 😀 " * 20] * 1000, {}),
    "non-ASCII, ensure_ascii=False": (["é ü 中 😀 " * 20] * 1000, {"ensure_ascii": False}),
    "1,000 rows, indent=2": (rows(1_000), {"indent": 2}),
    "1,000 rows, sort_keys": (rows(1_000), {"sort_keys": True}),
}


def timed(value, kwargs, rounds=25):
    for _ in range(3):  # warm up: the first case's stock run was otherwise timed cold
        json.dumps(value, cls=DjangoJSONEncoder, **kwargs)
    times = []
    for _ in range(rounds):
        start = time.perf_counter()
        json.dumps(value, cls=DjangoJSONEncoder, **kwargs)
        times.append(time.perf_counter() - start)
    return statistics.median(times) * 1000


def main():
    print(f"{'case':34}{'stock ms':>11}{'encore ms':>11}{'speedup':>9}")
    for label, (value, kwargs) in CASES.items():
        fast = json.dumps(value, cls=DjangoJSONEncoder, **kwargs)
        with stock():
            want = json.dumps(value, cls=DjangoJSONEncoder, **kwargs)
            assert want == fast, f"{label}: output differs"
            stock_ms = timed(value, kwargs)
        encore_ms = timed(value, kwargs)
        print(f"{label:34}{stock_ms:>11.3f}{encore_ms:>11.3f}{stock_ms / encore_ms:>8.2f}x")


if __name__ == "__main__":
    main()
