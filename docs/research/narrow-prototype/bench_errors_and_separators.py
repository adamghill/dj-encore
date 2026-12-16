import sys, gzip; sys.argv=["x"]; sys.path.insert(0, "tests")
exec(open("tests/bench/narrow.py").read().split("print(f\"{'':28}")[0])
from django import forms
from dj_encore.encoder import Stats

class F(forms.Form):
    vin = forms.CharField(max_length=5)
    year = forms.IntegerField(min_value=2000)
    email = forms.EmailField()
f = F({"vin": "TOO-LONG-VIN", "year": "1990", "email": "nope"}); f.is_valid()
errs = {"errors": f.errors}
with stock():
    want = json.dumps(errs, cls=DjangoJSONEncoder); ts = timed(lambda: json.dumps(errs, cls=DjangoJSONEncoder))
assert json.dumps(errs, cls=Narrow) == want
Stats.reset(); json.dumps(errs, cls=Narrow); print("ErrorDict: (native, gave_up) =", Stats.get())
t1 = timed(lambda: json.dumps(errs, cls=DjangoJSONEncoder)); tn = timed(lambda: json.dumps(errs, cls=Narrow))
print(f"ErrorDict response ({len(want)} chars): stock {fmt(ts)}  phase1 {fmt(t1)}  narrow(give-up) {fmt(tn)}")
print(want)

v = export()
compact = (",", ":")
for label, seps in {"default separators": None, "compact separators": compact}.items():
    with stock():
        want = json.dumps(v, cls=DjangoJSONEncoder, separators=seps)
        ts = timed(lambda: json.dumps(v, cls=DjangoJSONEncoder, separators=seps))
    assert json.dumps(v, cls=Narrow, separators=seps) == want
    tn = timed(lambda: json.dumps(v, cls=Narrow, separators=seps))
    b = want.encode()
    print(f"export, {label:19} {len(b):>10,} bytes  gzip {len(gzip.compress(b, 6)):>9,}  stock {fmt(ts)}  narrow {fmt(tn)}")
