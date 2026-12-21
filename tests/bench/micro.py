"""Where the time goes: per-value costs of `default`, and the 10,000-row payload in parts.

    just bench-micro

Nanoseconds per value (or ms per payload), median of 30. Numbers to compare between builds, not
an output check: `just bench` and `just compare` check output.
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

from dj_encore import _encore, encoder
from dj_encore.encoder import STOCK_DEFAULT

N = 20_000
BASE = dt.datetime(2026, 3, 8, 7, 30, 15, 123456, tzinfo=dt.UTC)
CHICAGO = dt.timezone(dt.timedelta(hours=-6))
aware = [BASE + dt.timedelta(seconds=i) for i in range(N)]
offset = [d.astimezone(CHICAGO) for d in aware]
naive = [d.replace(tzinfo=None) for d in aware]
dates = [d.date() for d in aware]
decimals = [decimal.Decimal(f"{i}.50") for i in range(N)]
formatted = [STOCK_DEFAULT(DjangoJSONEncoder(), d) for d in aware]
enc = DjangoJSONEncoder()
rust_default = _encore.default


def per_value(fn, n=30):
    fn()
    times = []
    for _ in range(n):
        start = time.perf_counter()
        fn()
        times.append(time.perf_counter() - start)
    return statistics.median(times) * 1e9 / N


def rows(n=10_000):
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


def main():
    print("ns per value")
    calls = {
        # The loop every row below shares: the baseline is the comprehension itself
        "list comprehension alone": lambda: [x for x in aware],  # noqa: C416
        "PyO3 call overhead (_encore.noop)": lambda: [_encore.noop(enc, x) for x in aware],
        "Django default, aware UTC datetime": lambda: [STOCK_DEFAULT(enc, x) for x in aware],
        "Rust default, aware UTC datetime": lambda: [rust_default(enc, x) for x in aware],
        "Rust default, fixed-offset datetime": lambda: [rust_default(enc, x) for x in offset],
        "Rust default, naive datetime": lambda: [rust_default(enc, x) for x in naive],
        "Rust default, date": lambda: [rust_default(enc, x) for x in dates],
        "Rust default, Decimal": lambda: [rust_default(enc, x) for x in decimals],
        "json.dumps, already strings": lambda: json.dumps(formatted),
        "json.dumps, default returns a constant": lambda: json.dumps(aware, default=lambda o: ""),
        "json.dumps, Rust default": lambda: json.dumps(aware, cls=DjangoJSONEncoder),
    }
    for label, fn in calls.items():
        print(f"{per_value(fn):9.1f}  {label}")

    print("\n10,000 rows (2 datetimes + Decimal each), ms")
    data = rows()
    pre = [
        {k: rust_default(enc, v) if not isinstance(v, int | str) else v for k, v in r.items()}
        for r in data
    ]
    assert json.dumps(pre) == json.dumps(data, cls=DjangoJSONEncoder)
    parts = {
        "structure only (values pre-formatted)": lambda: json.dumps(pre),
        "structure + a free default (constant)": lambda: json.dumps(data, default=lambda o: ""),
        "dj-encore, Rust default only": lambda: json.dumps(data, cls=DjangoJSONEncoder),
        "dj-encore (narrow encoder)": lambda: json.dumps(data, cls=DjangoJSONEncoder),
    }
    for label, fn in parts.items():
        encoder.set_encode_payload("narrow" in label)
        print(f"{per_value(fn, 20) * N / 1e6:9.2f}  {label}")
    encoder.set_encode_payload(True)


if __name__ == "__main__":
    main()
