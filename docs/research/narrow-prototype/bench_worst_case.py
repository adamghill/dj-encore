import sys; sys.argv=["x"]; sys.path.insert(0, "tests")
exec(open("tests/bench/narrow.py").read().split("print(f\"{'':28}")[0])
p = plain(); p[-1]["name"] = lazy_str
k = plain(); k[-1] = {1: "int key"}
big = plain(); big[-1]["id"] = 10**5000  # stock raises ValueError: digits limit
s = export()
print("export payload chars:", len(json.dumps(s, cls=DjangoJSONEncoder)))
for label, v in {"plain rows, lazy str at the end": p, "plain rows, int key at the end": k}.items():
    with stock():
        t_stock = timed(lambda: json.dumps(v, cls=DjangoJSONEncoder))
    t1 = timed(lambda: json.dumps(v, cls=DjangoJSONEncoder))
    tn = timed(lambda: json.dumps(v, cls=Narrow))
    print(f"{label:34} stock {fmt(t_stock)}  phase1 {fmt(t1)}  narrow {fmt(tn)}  narrow vs stock {t_stock/tn:.2f}x")
for cls in (DjangoJSONEncoder, Narrow):
    try: json.dumps(big, cls=cls)
    except ValueError as e: print(cls.__name__, "raises", str(e)[:60])
