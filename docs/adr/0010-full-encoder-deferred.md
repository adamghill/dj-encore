# 0010. A full encoder identical to stock's (phase 2)

Status: Deferred · 2026-12-16 · relates to [0002](0002-native-default-not-whole-encoder.md), [0011](0011-narrow-encoder-restart-on-stock.md)

## Context
After phase 1, the 10,000-row payload takes 9.9 ms: 5.4 ms is CPython's C encoder and 1.4 ms
the `default` hook. orjson with dj-encore's `default` does the same payload in 3.5 ms, with
different output. A Rust encoder replacing `encode` could reach ~3 ms.

## Why deferred
Identical output means matching all of `docs/plan.md`'s "Output rules":

- float `repr` digits and layout;
- string escaping in both `ensure_ascii` modes, lone surrogates included;
- dict key coercion and its errors, `sort_keys`, `indent`, `separators`, `skipkeys`, `allow_nan`;
- calling dict and list subclasses' `items()` and `__iter__` exactly as stock does;
- circular references, the recursion limit (not matchable on 3.14) and 3.14's `__notes__`;
- behaviour that differs by CPython minor and patch release.

That's an estimated 2–3k lines of Rust plus a much larger test suite. Every CPython release
needs a re-audit of `_json.c`, and a bug gives wrong JSON in every response, not a slow one.
The gain is ~7 ms on a 10,000-row payload: usually less than the query and the ORM time behind
that payload.

## Revisit when
An end-to-end measurement of a real endpoint (a list view in an experimental REST prototype, say) shows JSON encoding
after phase 1 as a large share of the request. Consider [0011](0011-narrow-encoder-restart-on-stock.md)
first.
