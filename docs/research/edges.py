import json, sys, datetime as dt, decimal, uuid, enum, collections
from zoneinfo import ZoneInfo
try:
    from django.core.serializers.json import DjangoJSONEncoder as E
except ImportError:
    E = json.JSONEncoder
def d(o, **kw):
    try: return json.dumps(o, cls=E, **kw)
    except Exception as e: return f"{type(e).__name__}: {e} notes={getattr(e,'__notes__',None)}"
print(sys.version.split()[0])
class F(float):
    def __repr__(self): return "F!"
class I(int):
    def __repr__(self): return "I!"
class S(str):
    def __str__(self): return "S!"
class IE(enum.IntEnum): A = 1
class SE(str, enum.Enum): A = "x"
class D(dict):
    def items(self): return [("k", 1)]
class D2(dict):
    def items(self): return [("k", 1)]
class L(list):
    def __iter__(self): return iter([9])
od = collections.OrderedDict(a=1, b=2); od.move_to_end("a")
cases = {
 "floats": [1e16, 1e15, 1e-4, 1e-5, -0.0, 0.1, 1/3, 5e-324, 1.7976931348623157e308, 123456789012345678.0],
 "nan": [float("nan"), float("inf"), -float("inf")],
 "subclasses": [F(1.5), I(3), S("s"), IE.A, SE.A, True],
 "dictsub_items": D(a=1),
 "dictsub_empty_storage": D2(),
 "listsub_iter": L([1, 2]),
 "odict_moved": od,
 "keys": {1: 1, 1.5: 2, True: 3, None: 4, float("nan"): 5, IE.A+1: 6},
 "strs": ["\x00\x1f\x7f\"\\/ \U0001F600", "\ud800"],
 "bigint": 10**30,
 "tuple": (1, (2,)),
}
for k, v in cases.items():
    print(k, d(v), "|", ascii(d(v, ensure_ascii=False)))
print("sort", d({"b":1, "a":2, 1:3}, sort_keys=True))
print("sortsub", d(D(a=1), sort_keys=True))
print("badkey", d({(1,): 1}))
print("badkey nested", d({"a": [{(1,): 1}]}))
print("obj nested", d({"a": [1, object()]}))
print("skip", d({(1,): 1, "a": 2}, skipkeys=True))
print("allow_nan", d([1, {"x": float("nan")}], allow_nan=False))
print("nankey", d({float("nan"): 1}, allow_nan=False))
c = []; c.append(c); print("circ", d({"x": c}))
print("indent", repr(d({"a": [1, {}], "b": {}, "c": []}, indent=2)))
print("indent skip all", repr(d({(1,): 1}, indent=2, skipkeys=True)), repr(d(D2(), indent=2)))
print("indent str", repr(d([1], indent="\t")), repr(d([1], indent=0)), repr(d([1], indent=-1)))
print("seps", d({"a": [1, 2]}, separators=(",", ":")))
print("hugeint", d(10**5000)[:80])
if E is not json.JSONEncoder:
    utc = dt.timezone.utc
    vals = [dt.datetime(2024,1,2,3,4,5), dt.datetime(2024,1,2,3,4,5,123456,tzinfo=utc),
      dt.datetime(2024,1,2,3,4,5,500,tzinfo=utc), dt.datetime(5,1,2,tzinfo=dt.timezone(dt.timedelta(hours=-5, seconds=7, microseconds=8))),
      dt.datetime(2024,6,1,12,tzinfo=ZoneInfo("America/New_York")),
      dt.date(2024,1,2), dt.time(1,2,3,4567), dt.time(1,2,3,999), dt.timedelta(days=-1, seconds=5, microseconds=7),
      dt.timedelta(0), decimal.Decimal("1E+2"), decimal.Decimal("-0.00"), decimal.Decimal("NaN"), uuid.UUID(int=255)]
    print("django", d(vals))
    print("awaretime", d([dt.time(1, tzinfo=utc)]))
    from django.utils.functional import lazy
    print("promise", d([lazy(lambda: "lazy", str)()]))
    class DT(dt.datetime):
        def isoformat(self, *a, **k): return "custom"
    print("dtsub", d([DT(2024,1,1)]))
    print("default kw", d([dt.date(2024,1,1)], default=lambda o: "X"))
