import json, sys
def nest(n):
    o = []
    for _ in range(n): o = [o]
    return o
def fails(n):
    try: json.dumps(nest(n)); return False
    except RecursionError as e: return str(e)
lo, hi = 1, 2_000_000
while lo < hi:
    mid = (lo+hi)//2
    if fails(mid): hi = mid
    else: lo = mid+1
print(sys.version.split()[0], "recursionlimit", sys.getrecursionlimit(), "first failing depth", lo, fails(lo))
sys.setrecursionlimit(100)
lo, hi = 1, 2_000_000
while lo < hi:
    mid = (lo+hi)//2
    if fails(mid): hi = mid
    else: lo = mid+1
print(" with recursionlimit 100 ->", lo)
