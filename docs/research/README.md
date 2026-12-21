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
