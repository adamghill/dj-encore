# ruff: noqa: E402, T201, B023 - a script: Django configured before imports, prints its table, lambdas timed in their own loop iteration
"""ADR 0012: what plain `json.dumps` and `json.dump` to a stream would gain.

    .venv/bin/python docs/research/stdlib.py

Part A, `json.dump` to a stream. Stock passes `_one_shot=False` to `iterencode`, so it never
uses CPython's C encoder: the pure-Python `_make_iterencode` yields chunks and each is a
`write()`. Variants, all checked identical to stock first:
  stock          json.dump, dj_encore uninstalled
  today          json.dump, dj_encore installed (Python chunks, Rust default)
  one write      fp.write(json.dumps(...)), dj_encore installed: the narrow encoder when the
                 options allow it, else the C encoder with the Rust default
  stock 1 write  fp.write(json.dumps(...)), dj_encore uninstalled: the C encoder alone

Part B, plain `json.dumps` (no cls). Stock is the C encoder. "narrow" patches
`json.JSONEncoder.encode` with the same checks dj_encore's DjangoJSONEncoder.encode makes.
"""

import datetime as dt
import decimal
import io
import json
import statistics
import sys
import time
from collections import OrderedDict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))

from testapp.settings import configure

configure()

from django.core.serializers.json import DjangoJSONEncoder

from dj_encore import _encore, stock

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


def plain(n):
    return [{"id": i, "name": f"Car {i}", "price": i * 1.5, "ok": i % 2 == 0} for i in range(n)]


def strings(n):
    return [
        {"id": i, "vin": f"VIN-{i:05}", "owner": f"Owner {i}", "color": "Red", "tags": ["a", "b"]}
        for i in range(n)
    ]


def dump_object(i):
    """The shape Django's json serializer passes to json.dump, one model instance per call."""
    return {
        "model": "cars.car",
        "pk": i,
        "fields": {
            "vin": f"VIN-{i:05}",
            "owner": f"Owner {i} é",
            "price": decimal.Decimal(f"{i}.50"),
            "created_at": BASE + dt.timedelta(seconds=i),
            "model": i % 200,
        },
    }


def timed(fn, budget=0.3):
    """Median ms per call over batches of ~10 ms."""
    for _ in range(3):
        fn()
    start = time.perf_counter()
    fn()
    one = time.perf_counter() - start
    number = max(1, int(0.01 / max(one, 1e-9)))
    times = []
    for _ in range(max(7, int(budget / max(one * number, 1e-9)))):
        start = time.perf_counter()
        for _ in range(number):
            fn()
        times.append((time.perf_counter() - start) / number)
    return statistics.median(times) * 1000


class CountingIO(io.StringIO):
    writes = 0

    def write(self, s):
        CountingIO.writes += 1
        return super().write(s)


# --- Part A: json.dump --------------------------------------------------------------------

SERIALIZER = {"cls": DjangoJSONEncoder, "ensure_ascii": False, "separators": (",", ": ")}
DUMP_CASES = {  # label: (list of values dumped one by one, json.dump kwargs)
    "10,000 rows, one dump": ([rows(10_000)], {"cls": DjangoJSONEncoder}),
    "10,000 plain rows, one dump": ([plain(10_000)], {"cls": DjangoJSONEncoder}),
    "10,000 rows, one dump, ensure_ascii=False": (
        [rows(10_000)],
        {"cls": DjangoJSONEncoder, "ensure_ascii": False},
    ),
    "serializer: 1,000 objects, a dump each": (
        [dump_object(i) for i in range(1_000)],
        SERIALIZER,
    ),
    "serializer, ensure_ascii=True": (
        [dump_object(i) for i in range(1_000)],
        {**SERIALIZER, "ensure_ascii": True},
    ),
}


def dump_all(values, kwargs):
    fp = io.StringIO()
    for v in values:
        json.dump(v, fp, **kwargs)
    return fp.getvalue()


def write_all(values, kwargs):
    fp = io.StringIO()
    for v in values:
        fp.write(json.dumps(v, **kwargs))
    return fp.getvalue()


def part_a():
    print("Part A: json.dump to io.StringIO (ms)")
    print(f"{'case':44}{'writes':>8}{'stock':>8}{'today':>8}{'1 write':>9}{'stock 1w':>10}")
    for label, (values, kwargs) in DUMP_CASES.items():
        with stock():
            want = dump_all(values, kwargs)
            assert write_all(values, kwargs) == want
            CountingIO.writes = 0
            fp = CountingIO()
            for v in values:
                json.dump(v, fp, **kwargs)
            writes = CountingIO.writes
            stock_ms = timed(lambda: dump_all(values, kwargs))
            stock_one_ms = timed(lambda: write_all(values, kwargs))
        assert dump_all(values, kwargs) == want, label
        assert write_all(values, kwargs) == want, label
        today_ms = timed(lambda: dump_all(values, kwargs))
        one_ms = timed(lambda: write_all(values, kwargs))
        print(
            f"{label:44}{writes:>8}{stock_ms:>8.1f}{today_ms:>8.1f}{one_ms:>9.1f}{stock_one_ms:>10.1f}"
        )
    print(
        f"  output size of '10,000 rows, one dump': {len(dump_all(*DUMP_CASES['10,000 rows, one dump'])) / 1e6:.1f} MB"
    )


# --- Part B: plain json.dumps -------------------------------------------------------------

STOCK_ENCODE = json.JSONEncoder.encode
_ITERENCODE = json.JSONEncoder.iterencode


def narrow_encode(self, o):
    """What a patched JSONEncoder.encode would do: stock's str shortcut, then
    dj_encore.encoder.encode's checks."""
    if isinstance(o, str):
        return STOCK_ENCODE(self, o)
    if (
        self.ensure_ascii is True
        and self.indent is None
        and self.sort_keys is False
        and type(self).iterencode is _ITERENCODE
        and (self.allow_nan is True or self.allow_nan is False)
    ):
        out = _encore.encode(
            o, self.default, self.allow_nan, self.item_separator, self.key_separator
        )
        if out is not None:
            return out
    return STOCK_ENCODE(self, o)


def gives_up_last(value):
    value[-1] = OrderedDict(value[-1])
    return value


DUMPS_CASES = {  # label: (value, json.dumps kwargs)
    "10,000 plain rows (floats)": (plain(10_000), {}),
    "10,000 string rows": (strings(10_000), {}),
    "10,000 string rows, compact": (strings(10_000), {"separators": (",", ":")}),
    "3-key dict": ({"id": 1, "name": "x", "ok": True}, {}),
    "signing-sized dict, compact": (
        {"_auth_user_id": "42", "_auth_user_hash": "a" * 64, "next": "/cars/"},
        {"separators": (",", ":")},
    ),
    "a short string": ("hello", {}),
    "1,000 non-ASCII strings": (["é ü 中 😀 " * 20] * 1000, {}),
    "give-up at row 1 (OrderedDict)": (gives_up_last(strings(10_000)[::-1])[::-1], {}),
    "give-up at the last row": (gives_up_last(strings(10_000)), {}),
}


def part_b():
    print("\nPart B: plain json.dumps (µs)")
    print(f"{'case':36}{'stock':>9}{'narrow':>9}{'speedup':>9}")
    for label, (value, kwargs) in DUMPS_CASES.items():
        want = json.dumps(value, **kwargs)
        stock_ms = timed(lambda: json.dumps(value, **kwargs))
        json.JSONEncoder.encode = narrow_encode
        try:
            assert json.dumps(value, **kwargs) == want, label
            narrow_ms = timed(lambda: json.dumps(value, **kwargs))
        finally:
            json.JSONEncoder.encode = STOCK_ENCODE
        print(
            f"{label:36}{stock_ms * 1000:>9.2f}{narrow_ms * 1000:>9.2f}{stock_ms / narrow_ms:>8.2f}x"
        )


if __name__ == "__main__":
    print(f"Python {sys.version.split()[0]}")
    part_a()
    part_b()
