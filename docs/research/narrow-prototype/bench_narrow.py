"""PROTOTYPE: stock vs phase 1 vs the narrow encoder, plus give-up costs."""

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
import orjson
from django.core.serializers.json import DjangoJSONEncoder
from django.utils.functional import lazy

from dj_encore import encoder, stock


class Narrow(DjangoJSONEncoder):  # Django's class is patched (phase 1 default) already
    encode = encoder.encode


BASE = dt.datetime(2026, 3, 8, 7, 30, 15, 123000, tzinfo=dt.UTC)
lazy_str = lazy(lambda: "lazy", str)()
encore_default = encoder.default.__get__(DjangoJSONEncoder())


def export(n=10_000):
    return [
        {
            "id": i, "vin": f"VIN-{i:05}", "model": i % 200, "owner": f"Owner {i} é",
            "car_model_id": i % 200, "car_model_name": f"Car Model {i % 200}",
            "car_model_year": 2010 + i % 15, "color": "Red", "created_at": BASE,
            "updated_at": BASE + dt.timedelta(milliseconds=7),
        }
        for i in range(n)
    ]


def rows(n=10_000):
    return [
        {"id": i, "name": f"Car {i} é", "model_id": i % 200, "price": decimal.Decimal(f"{i}.50"),
         "created_at": BASE + dt.timedelta(seconds=i), "updated_at": BASE}
        for i in range(n)
    ]


def plain(n=10_000):
    return [{"id": i, "name": f"Car {i}", "price": i * 1.5, "ok": i % 2 == 0} for i in range(n)]


late = export()
late[-1]["owner"] = lazy_str
early = export()
early[0]["owner"] = lazy_str

CASES = {
    "export-shaped, 10k rows": export(),
    "plan's 10k rows (Decimal)": rows(),
    "10k plain rows (floats)": plain(),
    "3-key dict": {"id": 1, "name": "x", "at": BASE},
    "give-up at the LAST row": late,
    "give-up at the first row": early,
}


def timed(fn, budget=0.5):
    fn()
    s = time.perf_counter(); fn(); one = time.perf_counter() - s
    number = max(1, int(0.01 / max(one, 1e-9)))
    times = []
    for _ in range(max(5, int(budget / max(one * number, 1e-9)))):
        s = time.perf_counter()
        for _ in range(number):
            fn()
        times.append((time.perf_counter() - s) / number)
    return statistics.median(times)


def fmt(t):
    return f"{t * 1e3:8.2f} ms" if t >= 1e-4 else f"{t * 1e6:8.2f} µs"


print(f"{'':28}{'stock':>12}{'phase 1':>12}{'narrow':>12}{'orjson+def':>12}  narrow vs p1")
for label, v in CASES.items():
    with stock():
        want = json.dumps(v, cls=DjangoJSONEncoder)
        t_stock = timed(lambda: json.dumps(v, cls=DjangoJSONEncoder))
    assert json.dumps(v, cls=DjangoJSONEncoder) == want
    assert json.dumps(v, cls=Narrow) == want, label
    t1 = timed(lambda: json.dumps(v, cls=DjangoJSONEncoder))
    tn = timed(lambda: json.dumps(v, cls=Narrow))
    to = timed(lambda: orjson.dumps(v, default=encore_default).decode())
    print(f"{label:28}{fmt(t_stock):>12}{fmt(t1):>12}{fmt(tn):>12}{fmt(to):>12}  {t1 / tn:5.2f}x")
