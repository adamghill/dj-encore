"""Stock DjangoJSONEncoder vs dj-encore: output checked identical before anything is timed.
Columns: stock, dj-encore with only the native default (ENCODE_PAYLOAD off), dj-encore.

    just bench

Fails if dj-encore is slower than stock on any case but those in KNOWN_SLOWER (ADR 0011).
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
from django.utils.functional import lazy

from dj_encore import encoder, stock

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


def export(n):
    """An experimental REST prototype's export rows: ints, short strings, two UTC datetimes."""
    return [
        {
            "id": i,
            "vin": f"VIN-{i:05}",
            "owner": f"Owner {i} é",
            "car_model_id": i % 200,
            "car_model_name": f"Car Model {i % 200}",
            "car_model_year": 2010 + i % 15,
            "color": "Red",
            "created_at": BASE,
            "updated_at": BASE + dt.timedelta(milliseconds=7),
        }
        for i in range(n)
    ]


def plain(n):
    return [{"id": i, "name": f"Car {i}", "price": i * 1.5, "ok": i % 2 == 0} for i in range(n)]


def with_last(value, key, last):
    value[-1][key] = last
    return value


lazy_str = lazy(lambda: "lazy", str)()

CASES = {  # label: (value, json.dumps kwargs)
    "10,000 rows, 2 datetimes + Decimal": (rows(10_000), {}),
    "10,000 export rows": (export(10_000), {}),
    "10,000 export rows, compact": (export(10_000), {"separators": (",", ":")}),
    "10,000 plain rows (floats)": (plain(10_000), {}),
    "3-key dict": ({"id": 1, "name": "x", "at": BASE}, {}),
    "non-ASCII strings": (["é ü 中 😀 " * 20] * 1000, {}),
    "non-ASCII, ensure_ascii=False": (["é ü 中 😀 " * 20] * 1000, {"ensure_ascii": False}),
    "1,000 rows, indent=2": (rows(1_000), {"indent": 2}),
    "1,000 rows, sort_keys": (rows(1_000), {"sort_keys": True}),
    "give-up at row 1 (lazy str)": (with_last(export(10_000)[::-1], "owner", lazy_str)[::-1], {}),
    "give-up at the last row": (with_last(export(10_000), "owner", lazy_str), {}),
    "give-up at the last row, plain": (with_last(plain(10_000), "name", lazy_str), {}),
}

# The narrow encoder's known cost (ADR 0011): a payload with no Django types that it gives up
# on at its end pays for the attempt and for stock. Homogeneous rows give up on the first row.
KNOWN_SLOWER = {"give-up at the last row, plain"}


def timed(value, kwargs, budget=0.3):
    """Median ms per call over batches of ~10 ms."""
    for _ in range(3):  # warm up: the first case's stock run was otherwise timed cold
        json.dumps(value, cls=DjangoJSONEncoder, **kwargs)
    start = time.perf_counter()
    json.dumps(value, cls=DjangoJSONEncoder, **kwargs)
    one = time.perf_counter() - start
    number = max(1, int(0.01 / max(one, 1e-9)))
    times = []
    for _ in range(max(7, int(budget / max(one * number, 1e-9)))):
        start = time.perf_counter()
        for _ in range(number):
            json.dumps(value, cls=DjangoJSONEncoder, **kwargs)
        times.append((time.perf_counter() - start) / number)
    return statistics.median(times) * 1000


# Speedups down to this count as "not slower": cases stock serves (ensure_ascii=False) sit at
# ~1.0x, and one noisy run has measured 0.95x
TOLERANCE = 0.95


def stock_ms_of(value, kwargs):
    with stock():
        return timed(value, kwargs)


def main():
    print(f"{'case':36}{'stock ms':>11}{'default ms':>11}{'encore ms':>11}{'speedup':>9}")
    slower = []
    for label, (value, kwargs) in CASES.items():
        fast = json.dumps(value, cls=DjangoJSONEncoder, **kwargs)
        with stock():
            want = json.dumps(value, cls=DjangoJSONEncoder, **kwargs)
            assert want == fast, f"{label}: output differs"
            stock_ms = timed(value, kwargs)
        encoder.set_native_encode(False)
        try:
            default_ms = timed(value, kwargs)
        finally:
            encoder.set_native_encode(True)
        encore_ms = timed(value, kwargs)
        speedup = stock_ms / encore_ms
        if speedup < TOLERANCE and label not in KNOWN_SLOWER:
            # Time both once more before calling it a regression: one noisy batch isn't one
            stock_ms, encore_ms = stock_ms_of(value, kwargs), timed(value, kwargs)
            speedup = stock_ms / encore_ms
        note = ""
        if speedup < TOLERANCE:
            note = "  (known: ADR 0011)" if label in KNOWN_SLOWER else "  SLOWER THAN STOCK"
            if label not in KNOWN_SLOWER:
                slower.append(label)
        print(
            f"{label:36}{stock_ms:>11.3f}{default_ms:>11.3f}{encore_ms:>11.3f}{speedup:>8.2f}x{note}"
        )
    if slower:
        sys.exit(f"slower than stock: {slower}")


if __name__ == "__main__":
    main()
