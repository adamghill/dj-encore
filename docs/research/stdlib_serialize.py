# ruff: noqa: T201 - a script: Django configured before imports, prints its table, lambdas timed in their own loop iteration
"""ADR 0012: `serializers.serialize` end to end, with a one-chunk `iterencode` prototype.

    .venv/bin/python docs/research/stdlib_serialize.py

Django's json and jsonl serializers call `json.dump(obj, stream, cls=DjangoJSONEncoder,
ensure_ascii=False, separators=(",", ": "), ...)` once per model instance. json.dump passes
`_one_shot=False`, so stock runs the pure-Python iterencode and writes each chunk.

The prototype patches DjangoJSONEncoder.iterencode: when not one-shot, it returns the whole
output as one chunk, from the narrow encoder when the options allow it (ensure_ascii=True),
else from CPython's C encoder (with dj-encore's Rust default). Output is checked identical
to stock's before anything is timed. Uses tests/bench/django_bench.py's model and rows.
"""

import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests" / "bench"))

import django_bench  # configures Django: the benchapp Car model on in-memory SQLite
from django.core import serializers
from django.core.serializers.json import DjangoJSONEncoder

from dj_encore import _encore, stock

STOCK_ITERENCODE = json.JSONEncoder.iterencode


def one_chunk_iterencode(self, o, _one_shot=False):
    if _one_shot:
        return STOCK_ITERENCODE(self, o, _one_shot=True)
    if (
        self.ensure_ascii is True
        and self.indent is None
        and self.sort_keys is False
        and (self.allow_nan is True or self.allow_nan is False)
    ):
        out = _encore.encode(
            o, self.default, self.allow_nan, self.item_separator, self.key_separator
        )
        if out is not None:
            return (out,)
    return STOCK_ITERENCODE(self, o, _one_shot=True)  # the C encoder: one tuple of chunks


def timed(fn, repeat=40):
    """Median ms per call, after a warm-up."""
    for _ in range(3):
        fn()
    times = []
    for _ in range(repeat):
        start = time.perf_counter()
        fn()
        times.append(time.perf_counter() - start)
    return statistics.median(times) * 1000


def main():
    django_bench.setup()
    rows = list(django_bench.Car.objects.all()[:1000])
    cases = {
        "json, 1,000 rows": lambda: serializers.serialize("json", rows),
        "json, 1,000 rows, indent=2": lambda: serializers.serialize("json", rows, indent=2),
        "jsonl, 1,000 rows": lambda: serializers.serialize("jsonl", rows),
        "json, 1,000 rows, ensure_ascii=True": lambda: serializers.serialize(
            "json", rows, ensure_ascii=True
        ),
    }
    print(f"Python {sys.version.split()[0]}")
    print(f"{'serializers.serialize':40}{'stock':>8}{'today':>8}{'1 chunk':>9}{'vs stock':>10}")
    for label, fn in cases.items():
        with stock():
            want = fn()
            stock_ms = timed(fn)
        assert fn() == want, label
        today_ms = timed(fn)
        DjangoJSONEncoder.iterencode = one_chunk_iterencode
        try:
            assert fn() == want, label
            chunk_ms = timed(fn)
        finally:
            del DjangoJSONEncoder.iterencode
        print(
            f"{label:40}{stock_ms:>8.2f}{today_ms:>8.2f}{chunk_ms:>9.2f}{stock_ms / chunk_ms:>9.2f}x"
        )


if __name__ == "__main__":
    main()
