import json, importlib, datetime as dt, decimal, sys
vals = {
 "plain": {"a": 1, "b": [1, 2.5, None, True], "c": "x"},
 "float": [1e16, 1e-5, 0.1, 1.2345678901234568e+17, -0.0],
 "nonascii": ["é \U0001F600", "\x7f"],
 "slash": "a/b",
 "intkey": {1: 2},
 "bigint": 2**70,
 "nan": float("nan"),
 "tuple": (1, 2),
}
def stock(v, **kw): return json.dumps(v, **kw)
libs = {}
def tryimp(n):
    try: return importlib.import_module(n)
    except Exception as e: return None
orjson, ujson, rapidjson, simplejson, msgspec, ssrjson = map(tryimp, ["orjson", "ujson", "rapidjson", "simplejson", "msgspec", "ssrjson"])
def run(name, fn):
    out = []
    for k, v in vals.items():
        try:
            r = fn(v); r = r.decode() if isinstance(r, bytes) else r
        except Exception as e:
            r = f"<{type(e).__name__}: {str(e)[:60]}>"
        s = stock(v)
        if r != s: out.append(f"{k}: {r!r} != {s!r}")
    print(f"== {name}: {'IDENTICAL' if not out else str(len(out)) + ' diffs'}")
    for o in out: print("   ", o)
if orjson: run(f"orjson {orjson.__version__} (OPT_NON_STR_KEYS)", lambda v: orjson.dumps(v, option=orjson.OPT_NON_STR_KEYS))
if ujson: run(f"ujson {ujson.__version__} (ensure_ascii, separators, escape_forward_slashes=False)", lambda v: ujson.dumps(v, ensure_ascii=True, escape_forward_slashes=False, separators=(", ", ": ")))
if rapidjson: run(f"rapidjson {rapidjson.__version__}", lambda v: rapidjson.dumps(v, ensure_ascii=True, number_mode=rapidjson.NM_NAN))
if simplejson: run(f"simplejson {simplejson.__version__} c={bool(simplejson._import_c_make_encoder())}", lambda v: simplejson.dumps(v))
if msgspec: run(f"msgspec {msgspec.__version__}", lambda v: msgspec.json.encode(v))
if ssrjson: run(f"ssrjson {getattr(ssrjson,'__version__','?')}", lambda v: ssrjson.dumps(v))
# datetime
d = dt.datetime(2026,1,1,1,2,3,456789,tzinfo=dt.timezone.utc)
print("django wants:", '"2026-01-01T01:02:03.456Z"')
if orjson: print("orjson:", orjson.dumps(d, option=orjson.OPT_UTC_Z), orjson.dumps(d, option=orjson.OPT_UTC_Z|orjson.OPT_OMIT_MICROSECONDS))
if msgspec: print("msgspec:", msgspec.json.encode(d))
if rapidjson: print("rapidjson:", rapidjson.dumps(d, datetime_mode=rapidjson.DM_ISO8601))
if ujson:
    try: print("ujson:", ujson.dumps(d))
    except Exception as e: print("ujson:", type(e).__name__, e)
if ssrjson:
    try: print("ssrjson:", ssrjson.dumps(d))
    except Exception as e: print("ssrjson:", type(e).__name__, e)
