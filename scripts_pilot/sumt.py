import json,glob,sys; sys.path.insert(0,'.')
import numpy as np
g={}
for f in glob.glob(f'results/raw/*{sys.argv[1]}*/result.json'):
    r=json.load(open(f)); g.setdefault((r['budget_usd'],r['level'],r['N'],r['M']),[]).append(r)
for k,rs in sorted(g.items()):
    y=np.array([r['Y'] for r in rs]); s=lambda c:round(float(np.mean([r['spend_by_purpose_usd'].get(c,0)/r['spent_usd'] for r in rs])),2)
    why={}
    for r in rs:
        for a,b in r['why'].items(): why[a]=round(why.get(a,0)+b/r['M']/len(rs),3)
    print(k,'Y',y.tolist(),'per agent',round(y.mean()/k[2],1),'share',round(y.mean()/k[3],2),'cv',round(y.std(ddof=1)/max(y.mean(),1),2),'\n   ',why,'dup',round(np.mean([r['written_by_several']/max(r['written'],1) for r in rs]),2),'cut',[r['cut_off'] for r in rs],'unused',round(float(np.mean([r['unused_usd']/(r['budget_usd']*r['N']) for r in rs])),3),'posts',[r['posts'] for r in rs],'rounds',[r['rounds'] for r in rs],'\n    spend',{c:s(c) for c in ('orientation','spec','code','board','context','compaction','no action')},'real/meter',round(sum(r['real_usd'] for r in rs)/sum(r['spent_usd'] for r in rs),2))
