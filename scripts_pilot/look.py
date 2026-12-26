import json,sys,pathlib,sqlite3
sys.path.insert(0,'.')
from harness.run import read_log
raw=pathlib.Path('results/raw')
for d in sorted(raw.iterdir()):
    if len(sys.argv)>1 and sys.argv[1] not in d.name: continue
    if (d/'result.json').exists():
        r=json.loads((d/'result.json').read_text()); print(d.name,{k:r[k] for k in('M','Y','share','why','calls','rounds','ended','cut_off','compactions','spent_usd','unused_usd','real_usd','tokens')}); print({k:round(v/r['spent_usd'],3) for k,v in r['spend_by_purpose_usd'].items()})
    else: print(d.name,'UNFINISHED')
    for e in read_log(d/'events.jsonl'):
        if e['type']=='reply':
            m=e['reply']['message']; u=e['reply']['usage']
            print(f"r{e['round']} a{e['agent']} {e['reply']['finish']} p{u['prompt']} c{u['cached']} o{u['output']} rs{u['reasoning']}", (m.get('content') or '')[:160].replace('\n',' '), [(t['function']['name'],t['function']['arguments'][:90]) for t in m.get('tool_calls') or []][:9])
        if e['type']=='action': print('    ->',[x[:110].replace('\n','|') for x in e['results']][:9])
