"""Workloads. Usage: wl.py time [names] | run NAME SECS | prof"""
import sys, time, statistics, json, uuid, zoneinfo, datetime as dt, decimal, os
ROOT=os.environ.get("ENC_ROOT",os.path.abspath(__file__+"/../../../.."))
sys.dont_write_bytecode=True
sys.path.insert(0,ROOT+"/tests"); sys.path.insert(0,ROOT+"/tests/bench")
import bench
from bench import rows,export,plain,with_last,lazy_str,BASE,DjangoJSONEncoder,stock
from dj_encore import encoder
CH=zoneinfo.ZoneInfo("America/Chicago")
def mixed(n):
    return [{"id":uuid.UUID(int=(i*0x9E3779B97F4A7C15F39CC0605CEDC835)&((1<<128)-1)),"day":(BASE+dt.timedelta(days=i%4000)).date(),
      "opens":dt.time(i%24,i%60,i%60),"took":dt.timedelta(seconds=i*37,microseconds=i),
      "at":(BASE+dt.timedelta(hours=i)).astimezone(CH),"name":f"Item {i}","n":i} for i in range(n)]
def ints(n):
    return [{"id":i,"a":i*7,"b":i%10,"c":i*100003,"d":-i,"e":i*10**9,"f":i%300,"g":2020} for i in range(n)]
def longstr(n): return [{"id":i,"body":"The quick brown fox jumps over it. "*30} for i in range(n)]
W={
 "w1_rows":lambda:(rows(10000),{}),
 "w2_export":lambda:(export(10000),{}),
 "w3_plain":lambda:(plain(10000),{}),
 "w4_small":lambda:({"id":1,"name":"x","at":BASE},{}),
 "w5_nonascii":lambda:(["é ü 中 😀 "*20]*1000,{}),
 "w5b_latin1":lambda:(["é ü à ça va très bien "*10]*1000,{}),
 "w6_mixed":lambda:(mixed(10000),{}),
 "w7_ints":lambda:(ints(10000),{}),
 "w8a_indent":lambda:(rows(1000),{"indent":2}),
 "w8b_sort":lambda:(rows(1000),{"sort_keys":True}),
 "w8c_give1":lambda:(with_last(export(10000)[::-1],"owner",lazy_str)[::-1],{}),
 "w8d_givelast":lambda:(with_last(export(10000),"owner",lazy_str),{}),
 "w9_big_export":lambda:(export(40000),{}),
 "wA_uuid":lambda:([{"id":uuid.UUID(int=(i*0x9E3779B97F4A7C15F39CC0605CEDC835)&((1<<128)-1)),"owner_id":uuid.UUID(int=(i*0x7F4A7C15F39CC0605CEDC8359E3779B9)&((1<<128)-1)),"name":f"Item {i}"} for i in range(10000)],{}),
 "w9b_big_str":lambda:(longstr(8000),{}),
}
def one(v,k,secs=1.5):
    f=lambda:json.dumps(v,cls=DjangoJSONEncoder,**k)
    f();t=time.perf_counter();f();o=time.perf_counter()-t
    n=max(1,int(.01/max(o,1e-9)));ts=[]
    end=time.perf_counter()+secs
    while time.perf_counter()<end:
        t=time.perf_counter()
        for _ in range(n): f()
        ts.append((time.perf_counter()-t)/n*1e3)
    ts.sort();return statistics.median(ts),ts[len(ts)//10],ts[len(ts)*9//10],len(ts)
if __name__=="__main__":
    if sys.argv[1]=="time":
        for n in (sys.argv[2:] or W):
            v,k=W[n]();m,a,b,c=one(v,k)
            with stock(): s=one(v,k)[0]
            print(f"{n:15} {m:10.5f} ms p10 {a:.5f} p90 {b:.5f} n={c} stock {s:.5f} out={len(json.dumps(v,cls=DjangoJSONEncoder,**k))}",flush=True)
    elif sys.argv[1]=="run":
        import ctypes
        n=sys.argv[2];secs=float(sys.argv[3]);v,k=W[n]()
        L=ctypes.CDLL(os.path.abspath(__file__+"/../libsamp.dylib"))
        m,a,b,c=one(v,k,3)
        d=json.dumps;C=DjangoJSONEncoder
        batch=range(max(1,int(20/m)))
        print("READY",os.getpid(),flush=True)
        ext=len(sys.argv)>4   # external `sample` attaches instead
        if not ext: L.samp_start(500)
        t=time.perf_counter();N=0
        while time.perf_counter()-t<secs:
            for _ in batch: d(v,cls=C,**k)
            N+=len(batch)
        el=time.perf_counter()-t
        q=0 if ext else L.samp_stop(f"{n}.pcs".encode())
        print(f"{n} unprofiled {m:.5f} ms (p10 {a:.5f} p90 {b:.5f} batches {c}); while sampling {el/N*1e3:.5f} ms/call; samples {q}")
