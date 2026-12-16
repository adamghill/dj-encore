# 0009. Benchmark against the other JSON libraries, and say which match stock

Status: Accepted · 2026-12-16 · not yet committed

## Context
"3x faster than stock" doesn't say how far from the state of the art dj-encore is, or whether
another library with Django's `default` would do as well.

## Decision
- A `bench` dependency group (orjson, msgspec, ujson, simplejson), installed by default.
- `just compare` runs the same Django-shaped payloads through stock, dj-encore, `json` with
  `default=str`, and each library with Django's `default` and with dj-encore's, and reports
  whether each output equals stock's. dj-encore's must, or the run fails.
- `just bench-micro` splits the cost: ns per `default` call by type, PyO3's call overhead, and
  the 10,000-row payload as structure, hook and formatting.
- `just bench` stays the stock-vs-dj-encore check, with a warm-up before each timing (a cold
  first run once showed a false 1.88x).

## Consequences
- The comparison showed that once `default` is native, CPython's C encoder is about as fast as
  ujson's, and that orjson with dj-encore's `default` (3.5 ms) is roughly where a Rust encoder
  could get to ([0010](0010-full-encoder-deferred.md)).
