import sys,json; sys.path.insert(0,'.')
from harness.client import Client
from harness.grid import common, make_spec
from harness.money import Ledger, usd
from harness.providers import HTTPProvider
from harness.run import run_many
# args: tag level:N:m:budget:runs ...
tag=sys.argv[1]; specs=[]
for a in sys.argv[2:]:
    lv,N,m,b,n=a.split(":"); com={**common(),"m":{lv:int(m)},"b_usd":{"muse":float(b)},"pool":"pilot.jsonl#24b188348a45"}
    specs+=[make_spec("C","muse",lv,int(N),900200+i,com,"pilot",tag=f"{tag}-m{m}-b{b}") for i in range(int(n))]
led=Ledger("results/ledger.sqlite"); s0=led.spent("muse")
c=Client("muse",HTTPProvider("muse","pilot"),led,"pilot")
res,err=run_many(specs,c,"results/raw",8)
print({k:str(v)[:200] for k,v in err.items()},c.reason,"this step $",round(usd(led.spent("muse")-s0),3),"pilot total $",round(usd(led.spent("muse")),3))
