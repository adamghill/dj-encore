import sys, json, os, timeit
sys.path.insert(0,os.path.abspath(__file__+'/../../../../tests'))
from testapp.settings import configure; configure()
from django.core.serializers.json import DjangoJSONEncoder as D
from django.utils.html import json_script, _json_script_escapes as T
from dj_encore import stock, encoder, install
install()
def t(f):
    n=max(1,int(.02/timeit.timeit(f,number=1)))
    return min(timeit.repeat(f,number=n,repeat=15))/n*1e6
for name,s in {'all-e':'é'*200,'cyrillic':'Привет мир '*18,'french':"L'été dernier, à Noël, le garçon a mangé. "*5,'ascii':'x'*200}.items():
    v=[s]*1000; f=lambda: json.dumps(v,cls=D)
    encoder.Stats.reset(); a=f(); assert encoder.Stats.get().encoded==1
    e=t(f)
    with stock(): assert f()==a; k=t(f)
    print(f'{name:9} encore {e:8.0f}us stock {k:8.0f}us  {k/e:.2f}x')
r=[{'id':i,'name':f'Car {i}','n':'abc'} for i in range(1000)]
for nm in ('clean','one <'):
    if nm!='clean': r[0]['name']='<b'
    s=json.dumps(r,cls=D)
    g=lambda: s.replace('>','\\u003E').replace('<','\\u003C').replace('&','\\u0026')
    assert s.translate(T)==g()
    print(nm,'translate',round(t(lambda:s.translate(T))),'replace',round(t(g)),'json_script total',round(t(lambda:json_script(r,'x'))),'us')
