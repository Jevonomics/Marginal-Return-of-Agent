import sys,time; sys.path.insert(0,'.')
from harness.client import Client
from harness.grid import expand
from harness.money import Ledger, usd
from harness.providers import HTTPProvider
from harness.run import run_many
specs=[s for n,r in ((32,3),(8,4),(1,6)) for s in expand("C","pilot",ns=[n],runs=r,first=500,tag="noise")]
led=Ledger("results/ledger.sqlite"); s0=led.spent("muse"); t=time.time()
print(len(specs),"runs, allowance $",sum(s["budget"]*s["N"] for s in specs)/1e12,"already spent $",round(usd(s0),3),flush=True)
c=Client("muse",HTTPProvider("muse","pilot"),led,"pilot")
done=lambda r: print(round((time.time()-t)/60,1),"min",r["id"],"done, rounds",r["rounds"],"pilot $",round(usd(led.spent("muse")),3),flush=True)
res,err=run_many(specs,c,"results/raw",len(specs),done)
print({k:repr(v)[:200] for k,v in err.items()},c.reason,"this step $",round(usd(led.spent("muse")-s0),3),"pilot total $",round(usd(led.spent("muse")),3))
