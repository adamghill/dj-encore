# Narrow-encoder prototype (ADR 0011)

Throwaway prototype, kept so the measurements in
[../../adr/0011-narrow-encoder-restart-on-stock.md](../../adr/0011-narrow-encoder-restart-on-stock.md)
can be repeated. Not built, linted or tested in place.

To rebuild it: copy the repo, add `narrow.rs` as `src/narrow.rs`, apply the three diffs
(`patch -p0`), add `itoa = "1"` to `Cargo.toml`, `maturin develop --release`, and run with
`ENCORE_NARROW=1` (it turns on the `encode` patch). In `tests/unit/helpers.py`, skip the
`native=` assertion when `NARROW` is on: the narrow encoder also serves values that never
reach `default`.

- `narrow.rs`: the encoder (exact builtins plus phase 1's six types; gives up on anything else).
- `test_narrow.py`: Hypothesis on the accepted set; asserts it never gave up and matched stock.
- `bench_narrow.py`: stock vs phase 1 vs narrow vs orjson with dj-encore's `default`.
- `bench_worst_case.py`: a give-up at the last row of a payload with no Django types.
- `bench_errors_and_separators.py`: the give-up cost on an `ErrorDict` response; default vs compact separators (ADR 0013).
