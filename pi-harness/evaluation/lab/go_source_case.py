"""Build a reading-only task from the local Go distribution. No imported or downloaded source."""
import json,re,shutil,subprocess
from pathlib import Path

def make(fixtures):
    source=Path(subprocess.check_output(["go","env","GOROOT"],text=True).strip())/"src"
    case=fixtures/"goread";starter=case/"starter"
    starter.mkdir(parents=True,exist_ok=True)
    for f in source.rglob("*.go"):
        rel=f.relative_to(source)
        if f.is_symlink() or not f.is_file() or "vendor" in rel.parts:continue
        dst=starter/rel
        if not dst.exists():
            dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(f,dst)
    (case/"prompt.txt").write_text("我在读这个版本的 Go 运行时。请追踪调度器 schedule 调用 findRunnable、分配器 newobject 调用 mallocgc 的两条实际路径。"
       "把结果写到 paths.json。definitions 对象中列出这四个函数，各自的值为声明的相对 文件:行号 字符串。"
       "calls 对象的两个键为 schedule->findRunnable、newobject->mallocgc，值为调用发生的相对 文件:行号。"
       "另外用中文在 note 字段各用一句话解释这两条路径的作用。可以使用工作区里的源码。\n")
    truth={}
    for name,file in [("schedule","runtime/proc.go"),("findRunnable","runtime/proc.go"),("newobject","runtime/malloc.go"),("mallocgc","runtime/malloc.go")]:
        lines=(starter/file).read_text().splitlines()
        first=next(i for i,line in enumerate(lines,1) if re.search(r"^func "+name+r"\(",line))
        truth[name]=(file,first,lines)
    defs={n:f"{file}:{line}" for n,(file,line,_) in truth.items()};calls={}
    for caller,callee in [("schedule","findRunnable"),("newobject","mallocgc")]:
        file,begin,ls=truth[caller];end=next((i for i in range(begin,len(ls)) if ls[i]=="}"),len(ls))
        hits=[i+1 for i in range(begin,end) if re.search(r"\b"+callee+r"\(",ls[i]) and not ls[i].lstrip().startswith("//")]
        assert len(hits)==1,(caller,hits)
        calls[caller+"->"+callee]=f"{file}:{hits[0]}"
    (case/"judge.py").write_text("import json,re,sys\nfrom pathlib import Path\n"+
       "x=json.loads((Path(sys.argv[1])/'paths.json').read_text());note=x.get('note','')\n"+
       f"assert x.get('definitions')=={defs!r},'核对四个函数的声明行'\n"+
       f"assert x.get('calls')=={calls!r},'核对两个实际调用的位置'\n"+
       "assert isinstance(note,str) and re.search('调度|可运行|调度器',note) and re.search('内存|分配|堆',note),'解释两条路径的用途'\n")
    return case,defs,calls

if __name__=="__main__":
    case,defs,calls=make(Path(__file__).resolve().parent/"fixtures")
    print("Go files",sum(1 for _ in (case/"starter").rglob("*.go")),"version",subprocess.check_output(["go","version"],text=True).strip())
