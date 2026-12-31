# 0017. Accept `OrderedDict`, `ReturnDict` and `ReturnList` in the narrow encoder

Status: Proposed · 2026-12-31 · [#13](https://github.com/adamghill/dj-encore/pull/13) · relates to [0011](0011-narrow-encoder-restart-on-stock.md)
· profile: [docs/research/cpu-profile/](../research/cpu-profile/README.md)

## Context
A dict or list subclass anywhere makes the narrow encoder give up. [0011](0011-narrow-encoder-restart-on-stock.md) lists exact `OrderedDict`
as acceptable, since stock reads it without Python code, but it wasn't built. Django REST
framework's `serializer.data` is a `ReturnDict` or `ReturnList`, so those payloads give up too.

For 100 rows, against 56 µs when the narrow encoder accepts them:

| Payload | dj-encore | |
|---|---:|---:|
| a `ReturnList` of plain dicts | 151 µs | 2.7x as long |
| every row a `ReturnDict` | 177 µs | 3.1x |
| an `OrderedDict` as the last row | 209 µs | 3.7x |

## Proposal
Accept exact `OrderedDict`, and dict and list subclasses that provably iterate as their base type
does. Everything else still gives up.

## Expected gain
Encoding a `ReturnList` of 1,000 rows took 862 µs, and 339 µs as a plain list: **2.5x**
(measured by converting it first). The whole `JsonResponse(serializer.data)`: ~1.03x (estimated),
because the serializer is most of it. DRF's own `Response` doesn't use `DjangoJSONEncoder`, so it
gains nothing.

## Costs and risks
- It must keep [0011](0011-narrow-encoder-restart-on-stock.md)'s rule: no user code before giving up. The type must not override `items` or
  `__iter__`, and a `ReturnDict` instance has a `__dict__` that could hide `items`.
- `OrderedDict` keeps its own order (`move_to_end`), so `PyDict_Next` can give the wrong one.
- Reading the type's attributes costs time on each subclass instance.

## Before building
Find a real project that encodes these through `DjangoJSONEncoder`.
