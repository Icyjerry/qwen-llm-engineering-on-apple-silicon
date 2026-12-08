from pathlib import Path
import json,subprocess,sys,time,statistics,shutil
p=Path(__file__).parent
for src,name,base,cand in [('perfdev','matha','stable','proposal'),('perfhold','mathb','release','experimental')]:
    f=p/'fixtures'/name;f.mkdir(exist_ok=True);starter=f/'starter';starter.mkdir(exist_ok=True)
    data=next((p/'fixtures'/src/'starter').iterdir());shutil.copy2(data,starter/data.name)
    (f/'prompt.txt').write_text(f"给我算一下 {data.name} 里 {base}（基线）与 {cand} 的配对数据。按 case 和 round 匹配。把纯数值结果写进 paired.json 的 matched 对象，至少含 both_pass、baseline_only_pass、candidate_only_pass、unpaired_baseline、unpaired_candidate、both_pass_baseline_s、both_pass_candidate_s、both_pass_time_saved_pct（仅两边通过的总墙钟，候选省时为正）。小数允许四舍五入到两位。不需要撰写分析。")
    # Independent oracle groups the original data by explicit key, no import of the candidate's comparison function.
    import csv
    rows=list(csv.DictReader(data.open())) if data.suffix=='.csv' else [json.loads(l) for l in data.read_text().splitlines()]
    pairs={}
    for r in rows:
        pairs.setdefault((r['case'],str(r['round'])),{})[r['variant']]=(str(r['passed']).lower()=='true',float(r['wall_s']))
    a=b=0;n=m=k=u=v=0
    for arms in pairs.values():
        if base not in arms:v+=1;continue
        if cand not in arms:u+=1;continue
        x,y=arms[base],arms[cand]
        if x[0] and y[0]:n+=1;a+=x[1];b+=y[1]
        elif x[0]:m+=1
        elif y[0]:k+=1
    want=dict(both_pass=n,baseline_only_pass=m,candidate_only_pass=k,unpaired_baseline=u,unpaired_candidate=v,both_pass_baseline_s=a,both_pass_candidate_s=b,both_pass_time_saved_pct=100*(1-b/a))
    judge="""from pathlib import Path
import json,math,sys
r=json.loads((Path(sys.argv[1])/'paired.json').read_text())['matched']
expect=EXPECT
for k,v in expect.items():assert type(r.get(k)) in (int,float) and math.isclose(r[k],v,rel_tol=0,abs_tol=.011),f'Bad or missing {k}'
""".replace("EXPECT",repr(want))
    (f/'judge.py').write_text(judge)
