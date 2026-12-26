import sys; sys.path.insert(0,'.')
from harness.client import Client
from harness.grid import expand
from harness.money import Ledger, usd
from harness.providers import HTTPProvider
from harness.run import run_many
# args: level:N:runs:first ...
from harness.grid import common
com=common(); com["b_usd"]["deepseek"]=0.03
specs=[]
for a in sys.argv[1:]:
    lv,n,r,f=a.split(":"); specs+=expand("DC","pilot",com=com,ns=[int(n)],levels=[lv],runs=int(r),first=int(f),tag="ds03")
led=Ledger("results/ledger.sqlite"); s0=led.spent("deepseek")
c=Client("deepseek",HTTPProvider("deepseek","pilot"),led,"pilot")
res,err=run_many(specs,c,"results/raw",12)
print({k:str(v)[:300] for k,v in err.items()},c.reason,"this step $",round(usd(led.spent("deepseek")-s0),4),"deepseek total $",round(usd(led.spent("deepseek")),4))
