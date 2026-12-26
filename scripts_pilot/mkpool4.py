import sys,json,threading,pathlib,collections; sys.path.insert(0,'.')
from harness.client import Client
from harness.money import Ledger, usd, USD, cost
from harness.providers import HTTPProvider
from tasks.pool import *
led=Ledger("results/ledger.sqlite"); start=led.spent("muse")
from pathlib import Path
mark=Path("results/raw/pool4_start.txt")
if not mark.exists(): mark.write_text(str(start))
TRIAL=int(mark.read_text())+USD*28//10      # $2.80 on top
led.phase_caps={**led.phase_caps,("muse","pilot"):TRIAL}
c=Client("muse",HTTPProvider("muse","pilot"),led,"pilot")
f=open("results/raw/pool_calls.jsonl","a"); lock=threading.Lock()
def ask(name,prompt,mx):
    body={"model":"muse-ember-1.1","messages":[{"role":"user","content":prompt}],"max_tokens":mx,"reasoning_effort":"minimal"}
    def save(cid,r):
        with lock: f.write(json.dumps({"call":cid,"prompt":prompt,"reply":r})+"\n"); f.flush()
    r=c.call(body,{"run":"pool-"+name,"round":0,"agent":0,"session":"pool-"+name},len(prompt.encode())+400,save,lambda u:cost("muse",u["prompt"],0,u["output"]))
    return r["message"].get("content")
import time
kept=load_pool("pilot2.jsonl#af701513963e"); lost=[]
for seed in (2031,2032,2033):
    part=pathlib.Path(f"results/raw/pool_part_{seed}.jsonl")
    if part.exists(): kept+=[json.loads(x) for x in part.read_text().splitlines()]; continue
    t=time.time(); k,d=make_pool(ask,119,seed,64); save_pool(part,k); kept+=k; lost+=d
    print(seed,"kept",len(k),"dropped",len(d),"seconds",round(time.time()-t),"spent",round(usd(led.spent("muse")-start),3),"stop:",c.reason,flush=True)
ref=save_pool(pathlib.Path("tasks/pools/full.jsonl"),kept); save_pool(pathlib.Path("results/raw/pool_dropped4.jsonl"),lost)
print("total",len(kept),ref,"distinct texts",len({e["prose"] for e in kept}),"spent",round(usd(led.spent("muse")-start),3))
print(sorted(collections.Counter((e["role"],e["type"]) for e in kept).items()))
from tasks.generate import generate
t=time.time(); p=generate(1,6144,"linked",kept); print("largest project builds:",len(p.fns),round(time.time()-t,1),"s")
