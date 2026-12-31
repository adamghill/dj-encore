# Research scripts

The throwaway scripts behind docs/plan.md's measurements, kept as written (not linted, not
tested). Run the third-party ones in an isolated env, e.g.
`uv run --isolated --no-project --with django --with orjson python compat.py`.

- `bench.py`: stock DjangoJSONEncoder on the 10,000-row payload, and its parts.
- `compat.py`: orjson, ujson, rapidjson, simplejson, msgspec and ssrjson against stock
  `json.dumps` on a small corpus.
- `edges.py`: stock's behaviour on the edge cases in "Output rules" (run on each Python).
- `depth.py`: where deep nesting hits RecursionError.
- `stdlib.py`: ADR 0012. `json.dump` to a stream (stock's Python chunks vs one write) and
  plain `json.dumps` through a patched `JSONEncoder.encode`.
- `stdlib_serialize.py`: ADR 0012. `serializers.serialize` end to end with a one-chunk
  `iterencode` prototype, on `tests/bench/django_bench.py`'s rows.
- `narrow-prototype/`: the narrow encoder of ADR 0011 (code, tests, benchmarks; see its README).
- `small-gains/`: ADR 0015. `prototype.diff` (against 0.1.0: floats, string scanning, direct
  writes, `ensure_ascii=False`), `kinds.py` (ns per value of each type, stock against
  dj-encore) and `serializer_hook.py` (`serializers.serialize` with a `json.dump` stand-in; the
  hook itself needs the prototype).
- `cpu-profile/`: ADRs 0016-0025. CPU profiles of 0.1.0 and the workloads behind them (see its README).
