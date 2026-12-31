# Architecture decision records

An ADR records a choice between alternatives, or an idea that was rejected or deferred. Bug
fixes live in commit messages and PR descriptions; the rules they left behind live in
`AGENTS.md` (Invariants) with the tests that guard them. The design and the output rules are
in [../plan.md](../plan.md).

Statuses: **Accepted** (on `main`), **Prototype** (branch / draft PR), **Experimental**
(opt-in, being tested), **Proposed**, **Deferred**, **Rejected**.

The Status line links the commits, PRs and branches that carry the decision, e.g.
[`abc1234`](https://github.com/adamghill/dj-encore/commit/abc1234). Link only what is pushed.
Until the repo's first push, Accepted ADRs say "not yet committed".
A mention of another ADR links to its file, e.g. [0004](0004-exact-types-else-djangos-default.md).

| # | Decision | Status |
|---|---|---|
| 0001 | [Build a new encoder: no existing JSON library can give stock's output](0001-build-new-no-library-is-identical.md) | Accepted |
| 0002 | [Phase 1: a native `DjangoJSONEncoder.default`, not a whole encoder](0002-native-default-not-whole-encoder.md) | Accepted |
| 0003 | [A global patch, with settings to turn parts off](0003-global-patch-with-switches.md) | Accepted |
| 0004 | [Native formatting for exact types only; everything else gets Django's `default`, called once](0004-exact-types-else-djangos-default.md) | Accepted |
| 0005 | [Check each type against this Django at startup, instead of matching version numbers](0005-startup-probe-per-type.md) | Accepted |
| 0006 | [A PyO3 builtin, bound as a method with `PyInstanceMethod_New`](0006-pyo3-builtin-as-instancemethod.md) | Accepted |
| 0007 | [Per-version wheels (cp311–cp315), not abi3](0007-per-version-wheels.md) | Accepted |
| 0008 | [Free-threaded builds run the native path](0008-free-threaded-runs-native.md) | Accepted |
| 0009 | [Benchmark against the other JSON libraries, and say which match stock](0009-benchmark-against-other-libraries.md) | Accepted |
| 0010 | [A full encoder identical to stock's (phase 2)](0010-full-encoder-deferred.md) | Deferred |
| 0011 | [A narrow encoder for exact builtins, restarting on stock before any user code runs](0011-narrow-encoder-restart-on-stock.md) | Accepted |
| 0012 | [Plain `json.dumps` and `json.dump` to streams: not patched](0012-stdlib-dumps-and-streams-later.md) | Deferred |
| 0013 | [No minify mode: compact output is a stock option, per response](0013-no-output-changing-mode.md) | Rejected (a dj-encore setting) |
| 0014 | [No `dumps_rows`: encoding row tuples without building dicts](0014-no-dumps-rows.md) | Rejected |
| 0015 | [Faster floats, strings and serializers: measured, not built](0015-small-gains-deferred.md) | Deferred |
| 0016 | [Escape `json_script` without `str.translate`](0016-json-script-without-translate.md) | Proposed |
| 0017 | [Accept `OrderedDict`, `ReturnDict` and `ReturnList` in the narrow encoder](0017-plain-container-subclasses.md) | Proposed |
| 0018 | [`sort_keys=True` in the narrow encoder](0018-sort-keys-in-rust.md) | Proposed |
| 0019 | [`indent=` in the narrow encoder](0019-indent-in-rust.md) | Proposed |
| 0020 | [Escape non-ASCII text in bulk](0020-bulk-non-ascii-escaping.md) | Proposed |
| 0021 | [No `memcpy` calls for tiny copies](0021-no-memcpy-for-tiny-copies.md) | Proposed |
| 0022 | [Format UUIDs a byte at a time](0022-uuid-hex-by-bytes.md) | Proposed |
| 0023 | [Cache escaped dict keys between rows](0023-cache-escaped-keys.md) | Proposed |
| 0024 | [Write straight into the result `str`](0024-write-into-the-result-str.md) | Proposed |
| 0025 | [Cheaper small calls](0025-cheaper-small-calls.md) | Proposed |
