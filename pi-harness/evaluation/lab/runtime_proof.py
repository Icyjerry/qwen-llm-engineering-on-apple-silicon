from pathlib import Path
import datetime,json,re
p=Path(__file__).resolve().parent
log=next((p/'omlx/logs/splash').glob('*.log'))
lines=log.read_text(errors='replace').splitlines();starts=[];buf=[]
for line in lines:
    buf.append(line)
    if ' Ready · ' in line:
        t=re.match(r'(\d\d:\d\d:\d\d)',line)
        h='\n'.join(buf[-48:])
        if t:starts.append({'ready':line.strip(),'clock':t[1],'kv': 'int8' if 'KV cache int8' in h else None,
                   'all_rows':'verify every row' in h or '--verify-rows all' in h,'gpu_cores_40':'40 cores' in h})
        buf=[]
by={r['ready']:r for r in starts}
cfg=json.loads((p/'omlx/settings.json').read_text())['integrations']
draft=json.loads((Path(json.loads((p/'endpoint.json').read_text())['draft_dir'])/'config.json').read_text())
n=0;bad=[]
for f in (p/'trials').glob('*/result.json'):
    r=json.loads(f.read_text());rt=r['runtime'];header=by.get(rt['ready'].strip(),{})
    proof={'startup':header.get('clock'),'startup_kv':header.get('kv'),'startup_all_rows':header.get('all_rows'),
      'startup_gpu_40':header.get('gpu_cores_40'),'draft_block':draft['block_size'],'configured_lanes':cfg['splash_max_concurrent_requests'],
      'configured_kv':cfg['splash_kv_format'],'ac_watts':rt.get('adapter_w')}
    (f.parent/'engine-startup.json').write_text(json.dumps(proof))
    if not (proof['startup_kv']=='int8' and proof['startup_all_rows'] and proof['startup_gpu_40']):bad.append(f.parent.name)
    n+=1
for d in (p/'live').glob('*') if (p/'live').is_dir() else []:
    if not (d/'result.json').exists():continue
    ev=[json.loads(x) for x in (d/'timing.jsonl').read_text().splitlines()];first=min(x['t'] for x in ev if x['e']=='request')
    h=datetime.datetime.fromtimestamp(first/1000).strftime('%H:%M:%S')
    before=[r for r in starts if r['clock']<=h]
    if before:
        header=before[-1];(d/'engine-startup.json').write_text(json.dumps({k:v for k,v in header.items() if k!='ready'}|{'lanes':cfg['splash_max_concurrent_requests'],'draft_block':draft['block_size']}))
print('startup records',len(starts),'matched trials',n-len(bad),'unmatched',bad)
