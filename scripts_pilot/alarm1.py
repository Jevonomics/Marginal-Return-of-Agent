import sys; sys.path.insert(0,'.')
from harness.client import Client
from harness.grid import expand
from harness.money import Ledger, usd
from harness.providers import HTTPProvider
from harness.run import run_many
specs=expand("NC","pilot",ns=[8],levels=["loose"],runs=5,first=300,tag="alarm1")+expand("NC","pilot",ns=[1],levels=["loose"],runs=10,first=300,tag="alarm1")
print(len(specs),"runs, allowance $",sum(s["budget"]*s["N"] for s in specs)/1e12,flush=True)
led=Ledger("results/ledger.sqlite"); s0=led.spent("muse")
c=Client("muse",HTTPProvider("muse","pilot"),led,"pilot")
res,err=run_many(specs,c,"results/raw",15)
print({k:str(v)[:200] for k,v in err.items()},c.reason,"this step $",round(usd(led.spent("muse")-s0),3),"pilot total $",round(usd(led.spent("muse")),3))
