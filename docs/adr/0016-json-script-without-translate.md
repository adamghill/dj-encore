# 0016. Escape `json_script` without `str.translate`

Status: Proposed · 2026-12-31 · [#13](https://github.com/adamghill/dj-encore/pull/13) · relates to [0003](0003-global-patch-with-switches.md), [0005](0005-startup-probe-per-type.md)
· profile: [docs/research/cpu-profile/](../research/cpu-profile/README.md)

## Context
`django.utils.html.json_script` encodes with `DjangoJSONEncoder`, then escapes `<`, `>` and `&`
with `str.translate`. `translate` is fast only until the first character it replaces. For 1,000
three-key rows:

| | `translate` | three `str.replace` calls | all of `json_script` |
|---|---:|---:|---:|
| no `<>&` | 42 µs | 20 µs | 145 µs |
| one `<` in the first row | 368 µs | 21 µs | 481 µs |

On 1,000 of `just bench-django`'s wider rows, one `<` makes `translate` 2.28 of `json_script`'s
2.89 ms.

## Proposal
Replace the `translate` call with three `.replace()` calls. The three escapes contain none of
`<>&`, so the order doesn't matter; the output was the same on 20,000 random ASCII strings.

dj-encore patches `json_script` to do this, so every Django version it supports gets it. A custom
`encoder=` keeps working: only the escaping changes. No Rust is needed.

The alternative is a pull request to Django. It would help everyone and need no patch here, but
only future Django versions would get it.

## Expected gain (estimated)
About 3.5-4.5x on `json_script` when the data has `<>&`, ~1.2x when it doesn't. A page with 100
rows and one `&`: 0.92 to ~0.70 ms, ~1.3x.

## Costs and risks
- A third patched function, beyond the two [0003](0003-global-patch-with-switches.md) names, and another Django internal
  to check at startup ([0005](0005-startup-probe-per-type.md)). `django.template.defaultfilters` imports the function by name, so
  both names need the patch, and code that imported it before `ready()` keeps stock's.

## Before building
Time long non-ASCII strings too: `replace` was only compared on JSON output, which is ASCII.
