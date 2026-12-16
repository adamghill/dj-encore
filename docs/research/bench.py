"""Ceiling estimate for a native DjangoJSONEncoder. Stock Python only, plus orjson/msgspec if importable."""
import datetime as dt, json, statistics, sys, time
from django.conf import settings
settings.configure()
from django.core.serializers.json import DjangoJSONEncoder

N = 10_000
utc = dt.timezone.utc
base = dt.datetime(2026, 1, 1, tzinfo=utc)
rows = [
    {"id": i, "name": f"car {i}", "model_id": i % 7, "price": i * 3,
     "created_at": base + dt.timedelta(seconds=i, microseconds=i * 37),
     "updated_at": base + dt.timedelta(seconds=2 * i, microseconds=i * 91)}
    for i in range(N)
]
enc = DjangoJSONEncoder()
def pre(r):
    return {k: (enc.default(v) if isinstance(v, dt.datetime) else v) for k, v in r.items()}
rows_str = [pre(r) for r in rows]
rows_nodt = [{k: v for k, v in r.items() if not isinstance(v, dt.datetime)} for r in rows]
dts = [v for r in rows for v in (r["created_at"], r["updated_at"])]

def t(fn, n=25):
    fn()
    xs = []
    for _ in range(n):
        s = time.perf_counter(); fn(); xs.append(time.perf_counter() - s)
    return statistics.median(xs) * 1e3

stock = json.dumps(rows, cls=DjangoJSONEncoder)
assert stock == json.dumps(rows_str, cls=DjangoJSONEncoder)
res = {
 "stock json.dumps(cls=DjangoJSONEncoder)": t(lambda: json.dumps(rows, cls=DjangoJSONEncoder)),
 "json.dumps, datetimes pre-stringified": t(lambda: json.dumps(rows_str, cls=DjangoJSONEncoder)),
 "json.dumps, datetime keys removed": t(lambda: json.dumps(rows_nodt)),
 "enc.default() on 20k datetimes (Python loop)": t(lambda: [enc.default(x) for x in dts]),
 "dt.isoformat() on 20k datetimes": t(lambda: [x.isoformat() for x in dts]),
 "json.dumps, ensure_ascii=False, pre-stringified": t(lambda: json.dumps(rows_str, ensure_ascii=False)),
}
try:
    import orjson
    res["orjson.dumps (native datetimes; output differs)"] = t(lambda: orjson.dumps(rows))
    res["orjson.dumps pre-stringified (output differs: separators)"] = t(lambda: orjson.dumps(rows_str))
    o = orjson.dumps(rows_str).decode()
    res["  orjson == stock (pre-stringified)?"] = float(o == stock)
except ImportError:
    pass
try:
    import msgspec
    e = msgspec.json.Encoder()
    res["msgspec encode (native datetimes; output differs)"] = t(lambda: e.encode(rows))
except ImportError:
    pass
print(sys.version.split()[0], "bytes", len(stock))
for k, v in res.items():
    print(f"{v:8.2f}  {k}")
print(stock[:220])
