# CPU profile of 0.1.0

What ADRs [0016](../../adr/0016-json-script-without-translate.md) to
[0025](../../adr/0025-cheaper-small-calls.md) are based on. Taken 2026-12-31 on Python 3.14.10,
Django 6.1.4 and an M1 Pro, on benchmark payloads, not production traffic. Other work was running
(load 3-5); timings vary by about 3%.

**No change was prototyped.** Shares and current timings are measured; speedups are estimates,
1 / (1 - share × the fraction assumed to go). They overlap, so they don't multiply.

An ordinary `JsonResponse` view spends 1.5-11% of its time encoding, so a free encoder would make
it at most ~1.13x faster.

- `operations.txt`: self time by operation, per workload.
- `nonascii.txt`: ns per string for different texts, against stock (`na.py`).
- `django.txt`: parts of `json_script`, fallbacks and small calls, timed in Django.
- `wl.py`: the workloads. `wl.py time [names]` times them against stock.
- `json_script_and_text.py`: `translate` against `replace`, and four texts against stock.
- `samp.c`: the sampler `wl.py run` loads as `libsamp.dylib` (macOS only). The raw samples (93 MB)
  weren't kept, nor the script that turned them into `operations.txt`.

Not measured: Linux, Windows, x86, other Pythons, free-threaded builds.
