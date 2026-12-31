import wl,json,sys
C=wl.DjangoJSONEncoder
T={"ASCII only":"The quick brown fox jumps over the lazy dog again. ",
"French prose (few accents)":"Le garçon a mangé une pomme près de la forêt hier. ",
"latin1 dense (w5b)":"é ü à ça va très bien ",
"all é":"é"*50,
"Cyrillic":"Быстрая лиса прыгает через ленивую собаку снова. ",
"Chinese":"敏捷的棕色狐狸跳过了懒狗然后又跳了回来","emoji mix (w5)":"é ü 中 😀 ",
"ASCII with quotes/newlines":'He said "hi"\n and left\t"now"\n',
"English + one ’":"It’s a long sentence of English text with one curly quote in it. "}
for nm,t in T.items():
  for L in (20,200):
    s=(t*20)[:L]; v=[s+str(i%10) for i in range(2000)]
    r=[]
    for _ in range(3):
        a=wl.one(v,{},.25)[0]
        with wl.stock(): b=wl.one(v,{},.25)[0]
        r.append((b/a,a*1e6/2000,b*1e6/2000))
    r.sort();x=r[1];print(f"{nm:28} len {L+1:4} encore {x[1]:7.1f} ns/str stock {x[2]:7.1f}  speedup {x[0]:.2f}x  (range {r[0][0]:.2f}-{r[2][0]:.2f})",flush=True)
