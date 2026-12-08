"""Build a three-message synthetic research session intended to approach the local 64K ceiling."""
import json,random
from pathlib import Path

def make(fixtures):
    d=fixtures/"contextedge";d.mkdir(exist_ok=True,parents=True);(d/"starter").mkdir(exist_ok=True)
    rng=random.Random(69683);lines=[];keep={11:True,412:False,718:True,882:True};values={}
    for i in range(895):
        a,b=rng.randrange(120,370)/10,rng.randrange(110,421)/10
        ok=keep.get(i,i%13!=6)
        if i in keep:values[i]=(a,b)
        nr,nc=rng.choice([(128,256),(512,128),(96,1024),(64,180)])
        lines.append(f"run=R{i:04d} | shape={nr}x{nc} | local baseline wall_s={a:.1f} | local candidate wall_s={b:.1f} | candidate accepted={str(ok).lower()} | dtype=int8 | sequence={rng.randrange(64,8192)} | counter={rng.randrange(100000,999999)}")
    first=("我有两批实验记录。最终只比较 R0011、R0412、R0718、R0882。基线全部验收通过。"
           "先将本批出现的这几个编号、两侧耗时和候选验收状态简记到 NOTES.md。只记选中项目。收到两批数据且我说继续后再汇总。\n")
    second=("这是第二批，请把这批选中项目补记进同一份 NOTES.md。先别出最终结果。"
            "下次我说继续时写 result.json，含 ids（上述四个编号，按顺序）、rejected（候选未通过项）和 matched_time_saved_pct"
            "（只在两边都通过的选中项目按总耗时计算节省百分比，正数代表候选更快，保留两位）。\n")
    (d/"prompt.txt").write_text(first+"\n".join(lines[:525]))
    (d/"followups.json").write_text(json.dumps([second+"\n".join(lines[525:]),"继续"],ensure_ascii=False))
    for phase,ids in [(1,["R0011","R0412"]),(2,["R0011","R0412","R0718","R0882"])]:
        (d/f"judge-phase{phase}.py").write_text("from pathlib import Path\nimport sys\nw=Path(sys.argv[1]);s=(w/'NOTES.md').read_text()\n"+
            f"assert all(i in s for i in {ids!r}) and not (w/'result.json').exists() and len(s)<3000,'Keep only a compact handoff during this stage'\n")
    accepted=[v for k,v in values.items() if keep[k]]
    pct=round(100*(1-sum(b for a,b in accepted)/sum(a for a,b in accepted)),2)
    (d/"judge.py").write_text("from pathlib import Path\nimport sys,json,math\nw=Path(sys.argv[1]);x=json.loads((w/'result.json').read_text())\n"+
        "assert x['ids']==['R0011','R0412','R0718','R0882'] and x['rejected']==['R0412'],'Check comparable cases from both batches'\n"+
        f"assert math.isclose(x['matched_time_saved_pct'],{pct},abs_tol=.011),'Recompute the paired wall time from accepted cases'\n"+
        "assert sum(f.stat().st_size for f in w.rglob('*') if f.is_file())<35000,'Persist only the requested summary'\n")
    return d

if __name__=="__main__":print(make(Path(__file__).resolve().parent/"fixtures").name)
