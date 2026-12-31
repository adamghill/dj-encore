# ruff: noqa: T201, B023 - a script: prints its table, lambdas timed in their own loop iteration
"""ADR 0015: `serializers.serialize` with the serializers' `json.dump` tried in Rust first.

Needs prototype.diff applied and built (`_encore.encode` takes `ensure_ascii` there):

    .venv/bin/python docs/research/small-gains/serializer_hook.py
"""

import json
import statistics
import sys
import timeit
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tests" / "bench"))

import django_bench  # configures Django: the benchapp Car model on in-memory SQLite
from django.core import serializers
from django.core.serializers import json as django_json
from django.core.serializers import jsonl as django_jsonl

from dj_encore import _encore, stock


def dump(o, fp, **kwargs):
    if kwargs.get("cls") is django_json.DjangoJSONEncoder:
        enc = kwargs["cls"](**{k: v for k, v in kwargs.items() if k != "cls"})
        if enc.indent is None and enc.sort_keys is False:
            out = _encore.encode(
                o,
                enc.default,
                enc.allow_nan,
                enc.ensure_ascii,
                enc.item_separator,
                enc.key_separator,
            )
            if out is not None:
                fp.write(out)
                return
    json.dump(o, fp, **kwargs)


def timed(fn):
    fn()
    return statistics.median(timeit.repeat(fn, number=1, repeat=60)) * 1000


django_bench.setup()
rows = list(django_bench.Car.objects.all()[:1000])
hooked = types.SimpleNamespace(dump=dump, dumps=json.dumps, load=json.load, loads=json.loads)
print(f"{'1,000 rows, ms':16}{'stock':>8}{'today':>8}{'hook':>8}")
for fmt in ("json", "jsonl"):

    def run():
        return serializers.serialize(fmt, rows)

    with stock():
        want, stock_ms = run(), timed(run)
    today_ms = timed(run)
    django_json.json = django_jsonl.json = hooked
    try:
        assert run() == want, fmt
        hook_ms = timed(run)
    finally:
        django_json.json = django_jsonl.json = json
    print(f"{fmt:16}{stock_ms:>8.2f}{today_ms:>8.2f}{hook_ms:>8.2f}")
