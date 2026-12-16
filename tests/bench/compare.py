"""dj-encore against stock and the other JSON libraries, on Django-shaped payloads.

Each library runs in its closest configuration to `json.dumps(obj, cls=DjangoJSONEncoder)`:
Django's own `default` (or dj-encore's) for types it doesn't know, its own native datetime/Decimal/UUID support
where it has one. Only dj-encore has to give stock's output; the "same" column shows which of
the others do. Bytes are decoded to `str` (what `json.dumps` returns) in a second orjson row.

    just compare                 # every case
    just compare rows            # cases whose label contains "rows"
"""

import datetime as dt
import decimal
import json
import statistics
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from testapp.settings import configure

configure()

import msgspec
import orjson
import simplejson
import ujson
from django.core.serializers.json import DjangoJSONEncoder

from dj_encore import stock
from dj_encore.encoder import STOCK_DEFAULT
from dj_encore.encoder import default as encore_method

BASE = dt.datetime(2026, 3, 8, 7, 30, 15, 123456, tzinfo=dt.UTC)
ENC = DjangoJSONEncoder()
# default= callables for the other libraries: Django's own, and dj-encore's
stock_default = STOCK_DEFAULT.__get__(ENC)
encore_default = encore_method.__get__(ENC)


def rows(n):
    """A typical model list: ints, a non-ASCII str, a Decimal, two aware datetimes."""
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


def plain_rows(n):
    """JSON types only: what the C encoder does without Django's types."""
    return [
        {"id": i, "name": f"Car {i}", "model_id": i % 200, "price": i * 1.5, "active": i % 2 == 0}
        for i in range(n)
    ]


def mixed_rows(n):
    """Every type Django's default formats: date, naive time, timedelta, UUID."""
    return [
        {
            "id": uuid.UUID(int=i * 7919),
            "day": dt.date(2026, 1, 1) + dt.timedelta(days=i % 365),
            "opens": dt.time(9, i % 60, 0, 250000),
            "duration": dt.timedelta(hours=1, seconds=i),
        }
        for i in range(n)
    ]


CASES = {
    "10,000 rows, 2 datetimes + Decimal": rows(10_000),
    "10,000 plain rows (JSON types only)": plain_rows(10_000),
    "10,000 rows of UUID/date/time/timedelta": mixed_rows(10_000),
    "3-key dict with a datetime": {"id": 1, "name": "x", "at": BASE},
}

MSGSPEC = msgspec.json.Encoder()

# label: callable(value) -> str | bytes
ENCODERS = {
    "stock DjangoJSONEncoder": lambda v: json.dumps(v, cls=DjangoJSONEncoder),
    "dj-encore": lambda v: json.dumps(v, cls=DjangoJSONEncoder),
    "json, default=str": lambda v: json.dumps(v, default=str),
    "simplejson, default=django": lambda v: simplejson.dumps(v, default=stock_default),
    "simplejson, default=encore": lambda v: simplejson.dumps(v, default=encore_default),
    "ujson, default=django": lambda v: ujson.dumps(
        v, default=stock_default, separators=(", ", ": "), escape_forward_slashes=False
    ),
    "ujson, default=encore": lambda v: ujson.dumps(
        v, default=encore_default, separators=(", ", ": "), escape_forward_slashes=False
    ),
    "orjson, default=django (bytes)": lambda v: orjson.dumps(v, default=stock_default),
    "orjson, default=django (str)": lambda v: orjson.dumps(v, default=stock_default).decode(),
    "orjson, default=encore (str)": lambda v: orjson.dumps(v, default=encore_default).decode(),
    "msgspec (bytes)": lambda v: MSGSPEC.encode(v),
}


def timed(fn, value, budget=0.4):
    """Median seconds per call over batches filling ~budget seconds."""
    fn(value)
    start = time.perf_counter()
    fn(value)
    one = time.perf_counter() - start
    number = max(1, int(0.01 / max(one, 1e-9)))  # ~10 ms batches
    batches = max(5, int(budget / max(one * number, 1e-9)))
    times = []
    for _ in range(batches):
        start = time.perf_counter()
        for _ in range(number):
            fn(value)
        times.append((time.perf_counter() - start) / number)
    return statistics.median(times)


def fmt(seconds):
    return f"{seconds * 1e3:.3f} ms" if seconds >= 1e-4 else f"{seconds * 1e6:.2f} µs"


def main():
    wanted = sys.argv[1:]
    print(f"Python {sys.version.split()[0]}")
    for label, value in CASES.items():
        if wanted and not any(w in label for w in wanted):
            continue
        with stock():
            want = json.dumps(value, cls=DjangoJSONEncoder)
            base = timed(ENCODERS["stock DjangoJSONEncoder"], value)
        print(f"\n{label} ({len(want):,} chars)")
        print(f"  {'':34}{'time':>12}{'vs stock':>10}  same")
        for name, fn in ENCODERS.items():
            if name.startswith("stock"):
                seconds, same = base, True
            else:
                try:
                    out = fn(value)
                except Exception as e:
                    print(f"  {name:34}{'error':>12}  {type(e).__name__}: {e}")
                    continue
                if isinstance(out, bytes):
                    out = out.decode()
                same = out == want
                if name == "dj-encore":
                    assert same, f"{label}: dj-encore's output differs from stock"
                seconds = timed(fn, value)
            print(
                f"  {name:34}{fmt(seconds):>12}{base / seconds:>9.2f}x  {'yes' if same else 'no'}"
            )


if __name__ == "__main__":
    main()
