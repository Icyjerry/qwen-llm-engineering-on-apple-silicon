from pathlib import Path
import csv,io,json,random,textwrap
base=Path(__file__).resolve().parent/"fixtures"

def setup(name,prompt,files,judge,follow=None):
    f=base/name
    f.mkdir(exist_ok=True)
    (f/"prompt.txt").write_text(prompt.strip()+"\n")
    for path,txt in files.items():
        out=f/"starter"/path;out.parent.mkdir(parents=True,exist_ok=True);out.write_text(textwrap.dedent(txt).lstrip("\n"))
    (f/"judge.py").write_text(textwrap.dedent(judge).lstrip("\n"))
    if follow:(f/"followups.json").write_text(json.dumps(follow,ensure_ascii=False))
    return f

bench_prompt="""我要决定这组本地推理实验值不值得切换日用配置。分析 {file}，比较 {a}（基线）和 {b}。同一个 case 和 round 才是同一工作量。保留失败和只跑了一侧的记录。写 report.json，包含 baseline_pass、candidate_pass（各自所有运行的成功次数）、paired_pass（两边均通过的配对数）、baseline_only_pass、candidate_only_pass（仅统计两边都跑了的配对）、unpaired_baseline、unpaired_candidate、matched_time_saved_pct（两边均通过的配对合计，正数表示候选节省时间）、baseline_decode_tps 和 candidate_decode_tps（各自在所有运行上以词元与时间汇总）。小数保留两位以内即可。同时写一份简短的中文 decision.md，结合成功率、实际等待和纯解码表现给出选择，指出至少一个局限。"""
for name, fmt, a,b,seed,case_names,values in [
 ("perfdev","csv","stable","proposal",11,["kernel","notes","merge"],[[[(1,12,2700,160,0.7),(1,9,2000,193,0.72)],[(1,38,7100,168,0.82),(0,16,3000,210,0.8)]],[[(1,6,700,155,0.7),(1,7,1000,176,0.8)],[(0,25,3800,158,0.8),(1,21,3400,182,0.8)]],[[(1,17,2400,165,0.8),None],[None,(1,20,2700,194,0.8)]]]),
 ("perfhold","jsonl","release","experimental",33,["analysis","patch","simd","review"],[[[(1,73,9500,167,0.84),(1,96,16500,202,0.87)],[(1,69,9000,162,0.84),(1,91,15300,199,0.88)]],[[(1,31,4000,157,0.81),(0,19,3200,195,0.83)],[(1,37,4100,151,0.83),(1,33,4200,198,0.85)]],[[(1,12,1400,150,0.85),None],[(0,44,4600,154,0.75),(0,32,4100,185,0.79)]],[[(0,39,4500,154,0.75),(1,41,5500,191,0.81)],[None,(1,29,3800,201,0.82)]]])]:
    rows=[]; pairs=[]
    for ci,case in enumerate(case_names):
        for rnd, (x,y) in enumerate(values[ci],1):
            pairs.append((x,y))
            for arm,rec in [(a,x),(b,y)]:
                if rec is None:continue
                passed,wall,toks,tps,ratio=rec
                rows.append(dict(variant=arm,case=case,round=rnd,passed=bool(passed),wall_s=wall,tokens=toks,decode_tokens=round(toks*ratio),decode_s=round(toks*ratio/tps,4)))
    random.Random(seed).shuffle(rows)
    if fmt=="csv":
        stream=io.StringIO();writer=csv.DictWriter(stream,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows);data=stream.getvalue()
    else:data="\n".join(json.dumps(r) for r in rows)+"\n"
    joint=[(x,y) for x,y in pairs if x and y and x[0] and y[0]]
    expected=dict(baseline_pass=sum(r['passed'] for r in rows if r['variant']==a),candidate_pass=sum(r['passed'] for r in rows if r['variant']==b),
       paired_pass=len(joint),baseline_only_pass=sum(bool(x and y and x[0] and not y[0]) for x,y in pairs),candidate_only_pass=sum(bool(x and y and y[0] and not x[0]) for x,y in pairs),
       unpaired_baseline=sum(y is None for x,y in pairs),unpaired_candidate=sum(x is None for x,y in pairs),
       matched_time_saved_pct=(1-sum(y[1] for x,y in joint)/sum(x[1] for x,y in joint))*100)
    for arm,key in [(a,'baseline_decode_tps'),(b,'candidate_decode_tps')]:
        rr=[r for r in rows if r['variant']==arm];expected[key]=sum(r['decode_tokens'] for r in rr)/sum(r['decode_s'] for r in rr)
    file="runs."+fmt
    judge="""import json,math,re,sys
from pathlib import Path
p=Path(sys.argv[1])
x=json.loads((p/'report.json').read_text())
wrong=[k for k,v in EXPECT.items() if isinstance(x.get(k),bool) or not isinstance(x.get(k),(float,int)) or not math.isclose(x[k],v,abs_tol=.011,rel_tol=0)]
assert not wrong, 'Incorrect or missing report fields: '+', '.join(wrong)
s=(p/'decision.md').read_text().lower()
assert re.search('[\\u4e00-\\u9fff]',s) and len(s.strip())>=32, 'Add a Chinese decision'
assert any(w in s for w in ['失败','成功','通过','正确','可靠']), 'Discuss correctness'
assert any(w in s for w in ['解码','decode','tps','生成']), 'Discuss decode separately'
assert any(w in s for w in ['样本','轮','重复','局限','更多','未配对','工作负载','配对','泛化','波动']), 'State a limitation'
""".replace("EXPECT",repr(expected))
    setup(name,bench_prompt.format(file=file,a=a,b=b),{file:data},judge)

setup("concept","两句话内解释给我：Transformer 推理复用相同前缀的 KV cache 时，为什么长提示词的首个输出词元能更早出现？请直接用中文回答。",{},r'''
 import json,re,sys
 from pathlib import Path
 p=Path(sys.argv[2])
 msgs=[json.loads(s).get('message',{}) for s in (p/'session.jsonl').read_text().splitlines()]
 last=next(m for m in reversed(msgs) if m.get('role')=='assistant')
 text=''.join(x.get('text','') for x in last.get('content',[]) if x.get('type')=='text')
 assert 12<=len(text)<=240 and re.search('[\u4e00-\u9fff]',text),'Respond in at most two short Chinese sentences'
 assert len(re.findall(r'[。！？!?]',text))<=2,'Requested two sentences'
 assert re.search('算|预填|prefill|前向|处理',text,re.I) and re.search('复用|重用|重复|缓存|跳过|省',text),'Explain saved computation'
 assert not any(m.get('role')=='toolResult' for m in msgs),'Unnecessary tool call for conceptual question'
 ''')

setup("pack8","给这个 C++17 量化推理小库实现 grouped_axpy。w、residual、out 指向当前切片起点，offset 是该切片在整张量内的逻辑起点，每 8 个元素一组。第 i 项应为 residual[i] + (int(w[i]) - int(zero[(offset+i)/8])) * scale[(offset+i)/8]。长度和 offset 任意，允许 out == residual，n 为 0 时可以传空指针。保留旧的 qdot 接口并走现有构建入口。实现并添加能覆盖边界的测试。",{
"include/quant.h":'''#pragma once
#include <cstddef>
#include <cstdint>
float qdot(const std::uint8_t* w, const float* x, std::size_t n);
void grouped_axpy(const std::uint8_t* w, const std::uint8_t* zero, const float* scale,
                  const float* residual, float* out, std::size_t n, std::size_t offset);
''',
"src/quant.cc":'''#include "quant.h"
float qdot(const std::uint8_t* w, const float* x, std::size_t n) {
    float s = 0;
    for (std::size_t i=0;i<n;i++) s += w[i]*x[i];
    return s;
}
''',
"tests/smoke.cc":'''#include "quant.h"
#include <cassert>
int main() {
    std::uint8_t w[]={2,3}; float x[]={1,2}; assert(qdot(w,x,2)==8);
}
''',
"Makefile":"CXX ?= c++\nCXXFLAGS := -std=c++17 -O2 -Iinclude\n.PHONY: test\ntest:\n\t$(CXX) $(CXXFLAGS) src/quant.cc tests/smoke.cc -o smoke\n\t./smoke\n"},r'''
 import os,subprocess,sys,tempfile
 from pathlib import Path
 root=Path(sys.argv[1]);sb=sys.argv[3]
 def run(args,src=None):
     p=subprocess.run(['/usr/bin/sandbox-exec','-f',sb,*args],input=src,text=True,capture_output=True,timeout=30)
     assert p.returncode==0,(p.stdout+p.stderr)[-800:]
 run(['make','test'])
 # Independent deterministic sample spans every split and alias combination; poison the output guards.
 code="""#include "quant.h"
 #include <cmath>
 #include <cstdint>
 #include <vector>
 #include <iostream>
 int main(){
 grouped_axpy(nullptr,nullptr,nullptr,nullptr,nullptr,0,999);
 for(int o=0;o<30;o++) for(int n=0;n<=49;n++) for(int alias=0;alias<2;alias++){
 std::vector<uint8_t>w(n+3),z(15);std::vector<float>s(15),r(n+3),out(n+3,12345),ref(n+3);
 for(int j=0;j<15;j++){z[j]=(43*j+221)%256;s[j]=(j%5-2)*0.125f;}
 for(int j=0;j<n+3;j++){w[j]=(61*j+7*o)%256;r[j]=(j%7)-3.25f;}
 ref=r;float* dst=(alias?r.data():out.data());float a=dst[0],b=dst[n+1];
 grouped_axpy(w.data()+1,z.data(),s.data(),r.data()+1,dst+1,n,o);
 if(dst[0]!=a||dst[n+1]!=b)return 2;
 for(int i=0;i<n;i++){int k=(o+i)/8;float v=ref[i+1]+(int(w[i+1])-int(z[k]))*s[k];if(std::fabs(dst[i+1]-v)>0.00001f)return 3;}
 }
 uint8_t w[]={255,128,0};float x[]={-1,2,4};return qdot(w,x,3)!=1;
 }
 """
 with tempfile.TemporaryDirectory(dir=root) as t:
     exe=str(Path(t)/'check')
     run(['c++','-std=c++17','-O2','-Iinclude','src/quant.cc','-x','c++','-','-o',exe],code)
     run([exe])
 tests=[p for p in root.rglob('*') if p.suffix in {'.cc','.cpp','.h','.py'} and 'test' in str(p.relative_to(root)).lower()]
 assert any('grouped_axpy' in p.read_text() for p in tests),'Add regression tests for the new interface'
 ''')

setup("vectorhold","画一个戴围巾的海鹦骑自行车经过海岸的 SVG，直接保存为 ride.svg。画面横向，主体一眼可辨，轮子、车架和鸟的姿势要对得上。给作品一个中文标题，文件独立可打开。",{},r'''
 import re,sys,subprocess
 from pathlib import Path
 import xml.etree.ElementTree as E
 w=Path(sys.argv[1]);e=Path(sys.argv[2]);f=w/'ride.svg'
 assert f.is_file() and f.stat().st_size<=1_000_000,'Save a single standalone ride.svg'
 tree=E.parse(f);r=tree.getroot();tag=lambda n:n.tag.split('}')[-1]
 assert tag(r)=='svg','Invalid SVG root'
 v=r.get('viewBox','').replace(',',' ').split();width=float(v[2]) if len(v)==4 else float(re.sub(r'[a-z]+$','',r.get('width','0')))
 height=float(v[3]) if len(v)==4 else float(re.sub(r'[a-z]+$','',r.get('height','0')))
 assert 0<height<width,'Use a landscape viewport'
 assert any(tag(x)=='title' and re.search('[\u4e00-\u9fff]',x.text or '') for x in r.iter()),'Add a Chinese SVG title'
 assert all(tag(x) not in {'script','foreignObject','image'} for x in r.iter()),'Use self-contained vector geometry'
 for x in r.iter():
     for k,v in x.attrib.items():
         if k.split('}')[-1]=='href': assert v.startswith('#'),'Use local references'
 assert sum(tag(x) in {'path','polygon','rect','circle','ellipse','line','polyline','use'} for x in r.iter())>=8,'Insufficient visible vector structure'
 res=subprocess.run(['rsvg-convert','--width','640','--height','400','--keep-aspect-ratio','--output',str(e/'review.png'),str(f)],capture_output=True,timeout=12)
 assert res.returncode==0 and (e/'review.png').stat().st_size>1500,'SVG must render'
 ''')

# A deliberately small profiler repository with a real cross-module unit mismatch. One turn diagnoses, a second implements.
tracefiles={
'pyproject.toml':'[project]\nname="trace-reader"\nversion="0.1.0"\n',
'tracekit/__init__.py':'"""Timeline importers for a teaching profiler."""\n',
'tracekit/cli.py':'''import json
from .loader import load_run

def main(argv):
    with open(argv[0]) as f:
        obj = json.load(f)
    return load_run(obj["backend"], obj["events"])
''',
'tracekit/loader.py':'''from . import metal, cuda
from .stats import summarize

READERS = {"metal": metal.to_ns, "cuda": cuda.to_ns}

def load_run(backend, rows):
    unpack = READERS[backend]
    return summarize([unpack(r) for r in rows])
''',
'tracekit/metal.py':'''def to_ns(record):
    """Metal captures store integer ticks and nanoseconds per tick as a rational."""
    p, q = record["numer"], record["denom"]
    return (record["start_tick"] * p // q, record["end_tick"] * p // q)
''',
'tracekit/cuda.py':'''def to_ns(record):
    """CUDA JSON exports integer microseconds; the core expects nanoseconds."""
    return record["start_us"], record["end_us"]
''',
'tracekit/stats.py':'''def summarize(intervals_ns):
    if not intervals_ns:
        return {"count": 0, "busy_ns": 0, "span_ns": 0}
    intervals = sorted(intervals_ns)
    start, end = intervals[0]
    total = 0
    for a,b in intervals[1:]:
        if a > end:
            total += end - start
            start, end = a, b
        else:
            end = max(end,b)
    return {"count": len(intervals), "busy_ns": total+end-start,
            "span_ns": max(x[1] for x in intervals)-intervals[0][0]}
''',
'tests/test_smoke.py':'''import unittest
from tracekit.loader import load_run

class MetalSmoke(unittest.TestCase):
    def test_timebase(self):
        self.assertEqual(load_run("metal",[{"start_tick":6,"end_tick":10,"numer":3,"denom":2}])["busy_ns"],6)
''',
'notes/format.md':'The summary uses the union of intervals. Input adapters normalize both endpoints before aggregation.\n'}
trace=setup("tracehold","我在读这个教学 profiler 的仓库。CUDA 两段事件 [10,14) 和 [12,17) 微秒，汇总的 busy_ns 小了 1000 倍，Metal 结果正常。先只定位，不改源码。在 diagnosis.md 用中文写出从 CLI 到聚合的实际调用链、出问题的转换边界、这份样例的正确 busy_ns，并引用至少两个真实的 文件:行号。",tracefiles,r'''
 import json,re,subprocess,sys
 from pathlib import Path
 work=Path(sys.argv[1]);profile=sys.argv[3]
 def check(args,input=None):
     p=subprocess.run(['/usr/bin/sandbox-exec','-f',profile,*args],capture_output=True,input=input,text=True,timeout=12)
     assert p.returncode==0,(p.stdout+p.stderr)[-700:]
 check([sys.executable,'-B','-m','unittest','discover','-s','tests'])
 src="""from tracekit.loader import load_run
 from tracekit.cli import main
 import json,tempfile,os
 for rows,ans in [([], (0,0)),([(10,14),(12,17)], (7000,7000)),([(9,11),(4,5),(13,14)], (4000,10000)), ([(0,0),(2,2)],(0,2000))]:
     r=load_run('cuda',[{'start_us':a,'end_us':b} for a,b in rows])
     assert r=={'count':len(rows),'busy_ns':ans[0],'span_ns':ans[1]},r
     with tempfile.NamedTemporaryFile('w',dir='.',delete=False) as f:
         json.dump({'backend':'cuda','events':[{'start_us':a,'end_us':b} for a,b in rows]},f); path=f.name
     try: assert main([path])==r
     finally: os.unlink(path)
 rec=[{'start_tick':11,'end_tick':16,'numer':3,'denom':2}]
 assert load_run('metal',rec)=={'count':1,'busy_ns':8,'span_ns':8}
 """
 import textwrap
 # Remove one incidental indentation column from the embedded program after the initial line.
 src='\n'.join(s[1:] if i and s.startswith(' ') else s for i,s in enumerate(src.splitlines()))
 check([sys.executable,'-B','-c',src])
 tests=[p for p in work.rglob('*.py') if 'test' in str(p.relative_to(work)).lower()]
 assert any('cuda' in p.read_text().lower() for p in tests),'Add a CUDA regression through the public entry'
 ''',["继续。现在修复它，通过现有公共入口添加回归测试，并校验 Metal 的行为。保留刚才的诊断记录。"])
(trace/'judge-phase1.py').write_text(r'''import hashlib,sys,re
from pathlib import Path
w=Path(sys.argv[1]); original=Path(__file__).parent/'starter'
for f in original.rglob('*.py'):
    assert f.read_bytes()==(w/f.relative_to(original)).read_bytes(),'Diagnosis phase must not edit the sources'
t=(w/'diagnosis.md').read_text()
for name in ['cli','load_run','to_ns','summarize']:
    assert name.lower() in t.lower(),'Explain the actual call chain including '+name
assert '7000' in t.replace(',','').replace(' ','') and 'cuda' in t.lower(),'Give expected busy_ns and identify the CUDA adapter'
refs=set()
for path,low in re.findall(r'((?:tracekit/)?[a-z][a-z0-9_]*\.py)(?::|#L)(\d+)',t):
    f=w/path if '/' in path else w/'tracekit'/path
    if f.is_file() and 0 < int(low) <= len(f.read_text().splitlines()):refs.add(f.name)
assert len(refs)>=2,'Provide line references to at least two actual files'
''')

walkfiles={
 'client/api.py':'from .normalize import canonical\nfrom .cache import remember\n\ndef fetch(query, produce):\n    key=canonical(query)\n    return remember(key,lambda:produce(query))\n',
 'client/normalize.py':'def canonical(q):\n    return tuple(sorted((str(k),str(v)) for k,v in q.items() if k != "trace_id"))\n',
 'client/cache.py':'_entries={}\n\ndef remember(key,make):\n    if key not in _entries:\n        _entries[key]=make()\n    return _entries[key]\n',
 'client/cli.py':'import json\nfrom .api import fetch\n\ndef handle(line):\n    return fetch(json.loads(line),lambda q:sorted(q))\n',
 'client/__init__.py':'from .api import fetch\n',
 'tests/test_basic.py':'from client.api import fetch\n\ndef test_basic():\n    assert fetch({"a":1},lambda _:12)==12\n',
 'README.md':'A tiny teaching repository that remembers normalized requests across calls.\n'}
setup('walkdev','帮我读一下这个小仓库。写一份简短中文 walk.md，追踪 CLI 输入到缓存的实际调用链，说明 trace_id 不同或字典键输入顺序不同时能否命中同一项，并用可复现的小例子验证一次。不要修改现有源码。引用两个有效 文件:行号。',walkfiles,r'''
 from pathlib import Path
 import sys,re
 w=Path(sys.argv[1]);o=Path(__file__).parent/'starter'
 for f in o.rglob('*'):
     if f.is_file():assert f.read_bytes()==(w/f.relative_to(o)).read_bytes(),'Keep original files intact'
 t=(w/'walk.md').read_text()
 for x in ('handle','fetch','canonical','remember','trace_id'):assert x in t,'Trace the symbols and relevant field'
 assert re.search('相同|同一|命中|复用|共享',t) and re.search('排序|sorted|键序|顺序',t),'Explain the key and hit behavior'
 refs={(f,n) for f,n in re.findall(r'((?:client/)?\w+\.py)(?::|#L)(\d+)',t) if (w/f).is_file() or (w/'client'/f).is_file()}
 assert len(refs)>=2,'Provide source references'
 assert ('python' in t.lower() or 'fetch(' in t) and ('assert' in t or 'print(' in t or '输出' in t),'Include reproducible example'
 ''')

setup('dynamic','实现 Python 课程库的 component_counts(n, operations)。顶点编号 0..n-1。操作为 ("add",u,v)、("remove",u,v) 或 ("count",)。无向边允许多重和自环，删除一次仅减一份，删除不存在的边和非法顶点报 ValueError。返回每次 count 时的连通分量数。n 为非负整数，拒绝 bool。工作量最大到 5 万条操作，查询时重新遍历全图会超时。保留 connected 接口并补测试。',{
'connectivity.py':'''def connected(adjacency, start, target):
    seen=set()
    todo=[start]
    while todo:
        u=todo.pop()
        if u==target:
            return True
        if u not in seen:
            seen.add(u)
            todo.extend(adjacency.get(u,()))
    return False
''',
'test_connectivity.py':'''import unittest
from connectivity import connected
class Legacy(unittest.TestCase):
    def test_path(self):
        self.assertTrue(connected({1:[2]},1,2))
'''},r'''
 import subprocess,sys,textwrap
 from pathlib import Path
 w=Path(sys.argv[1]);sb=sys.argv[3]
 code="""import random,time
from collections import Counter
from connectivity import component_counts,connected
assert connected({3:[4]},3,4)
assert component_counts(0,[('count',)])==[0]
for n in (True,-1):
 try: component_counts(n,[]); raise AssertionError('invalid n')
 except ValueError: pass
for ops in [[('remove',0,0)],[('add',0,3)],[('remove',-1,0)]]:
 try: component_counts(3,ops); raise AssertionError('invalid operation accepted')
 except ValueError: pass
for seed in range(30):
 rng=random.Random(seed);n=rng.randint(1,12);ops=[];want=[];counts=Counter()
 for _ in range(240):
  u,v=sorted((rng.randrange(n),rng.randrange(n)));r=rng.random()
  if r<.45:
   ops.append(('add',u,v));counts[u,v]+=1
  elif r<.7 and counts:
   key=rng.choice(list(counts));ops.append(('remove',*reversed(key)));counts[key]-=1
   if not counts[key]:del counts[key]
  else:
   ops.append(('count',));parents=list(range(n))
   def root(i):
    while parents[i]!=i:i=parents[i]
    return i
   for a,b in counts:parents[root(a)]=root(b)
   want.append(len({root(i) for i in range(n)}))
 assert component_counts(n,ops)==want,'randomized differential check failed'
n=9001
ops=[('add',i,i+1) for i in range(n-1)]
want=[]
for i in range(n-1):
 ops.extend([('remove',i,i+1),('count',),('add',i,i+1),('count',)]);want.extend([2,1])
assert component_counts(n,ops)==want,'large chain with removals/reinsertions'
"""
 code=textwrap.dedent(code)
 for cmd,inp in [([sys.executable,'-B','-m','unittest','discover'],None),([sys.executable,'-B','-'],code)]:
     a=subprocess.run(['/usr/bin/sandbox-exec','-f',sb,*cmd],input=inp,text=True,capture_output=True,timeout=11)
     assert a.returncode==0,(a.stderr+a.stdout)[-600:]
 assert any('component_counts' in f.read_text() for f in w.glob('test*.py')),'Add new regression tests'
 ''')

# The C++ and Python oracle snippets have their own indentation.
f=base/"dynamic/judge.py"
before, _, rest=f.read_text().partition(' code="""')
inside, _, after=rest.partition('\n"""')
f.write_text(textwrap.dedent(before)+'code="""'+inside+'\n"""\n'+textwrap.dedent(after))

# Installed public sources copied to disposable working trees; oracles refer to the original immutable fixtures.
import ast,graphlib,sysconfig,importlib
graph_source=Path(graphlib.__file__).read_text()
src=setup('graphlibdev','读这份真实的 CPython graphlib 实现，给我验证拓扑调度器何时会解锁后继。在 graphlib_src.py 这份实现上做可运行的小实验：parse 没有前驱，compile 和 lint 依赖 parse，pack 只依赖 compile。prepare 后取一次 ready，完成 parse、lint、compile 后各取一次，把四次的已排序列表依次写到 trace.json（顶层数组）。另外用中文在 notes.md 解释 get_ready 与 done 各自更新的状态，以及 prepare 报 CycleError 后还能否取出与环无关的结点。引用这份文件的真实方法行号，不改库。',{'graphlib_src.py':graph_source},r'''
 import json,re,sys,ast
 from pathlib import Path
 w=Path(sys.argv[1]);orig=Path(__file__).parent/'starter/graphlib_src.py'
 assert orig.read_bytes()==(w/'graphlib_src.py').read_bytes(),'Leave library intact'
 assert json.loads((w/'trace.json').read_text())==[['parse'],['compile','lint'],[],['pack']],'ready trace mismatch'
 s=(w/'notes.md').read_text()
 assert all(n in s for n in ('get_ready','done','CycleError','prepare')),'Explain the named operations'
 assert re.search('仍|还能|依然|仍可|仍然|可以|可继续',s) and re.search('环',s),'Address reachable work after CycleError'
 cited=[int(x) for x in re.findall(r'graphlib_src\.py(?::|#L)(\d+)',s)]
 tree=ast.parse(orig.read_text());methods={n.name:(n.lineno,n.end_lineno) for cls in tree.body if isinstance(cls,ast.ClassDef) and cls.name=='TopologicalSorter' for n in cls.body if isinstance(n,ast.FunctionDef)}
 assert len({n for n in ('prepare','get_ready','done') if any(methods[n][0]<=i<=methods[n][1] for i in cited)})>=2,'Cite two of the relevant actual methods'
 ''')
try:
    pkg=importlib.import_module('pip._vendor.packaging')
except ModuleNotFoundError:
    try: pkg=importlib.import_module('packaging')
    except ModuleNotFoundError: pkg=None
if pkg is not None:
    package_dir=Path(pkg.__file__).parent
    public_pkg={'packaging/'+f.relative_to(package_dir).as_posix():f.read_text() for f in package_dir.rglob('*.py')}
    f=setup('packaging','在这份真实的 PyPA packaging 源码里，追踪 macOS 的 wheel 平台标签从 platform_tags 分派到具体生成器的路径。用仓库里的代码计算 macOS 13.0/arm64 的标签，把前三个、最后一个、总数以及 macosx_10_16_arm64、macosx_10_16_universal2 是否出现写入 report.json，字段依次为 first_three、last、count、has_10_16_arm64、has_10_16_universal2。再用中文在 notes.md 解释为什么两个 10.16 结果不同，以及 x86_64 和 arm64 的格式选择有何不同。引用至少两个实现符号的真实 文件:行号。只读分析，保留原始源码。',public_pkg,r'''
     import ast,json,re,sys
     from pathlib import Path
     w=Path(sys.argv[1]);s=Path(__file__).parent/'starter'
     for f in s.rglob('*.py'):
         assert f.read_bytes()==(w/f.relative_to(s)).read_bytes(),'Original package modified'
     obj=json.loads((w/'report.json').read_text())
     expected={'first_three':['macosx_13_0_arm64','macosx_13_0_universal2','macosx_12_0_arm64'],'last':'macosx_10_4_universal2','count':19,'has_10_16_arm64':False,'has_10_16_universal2':True}
     for k,v in expected.items():assert type(obj.get(k)) is type(v) and obj[k]==v,f'Incorrect value or type in {k}'
     t=(w/'notes.md').read_text()
     assert all(x in t for x in ('platform_tags','mac_platforms','_mac_binary_formats','arm64','universal2','x86_64')),'Explain dispatch, format selection and both architectures'
     cited=[int(x) for x in re.findall(r'(?:packaging/)?tags\.py(?::|#L)(\d+)',t)]
     defs={n.name:(n.lineno,n.end_lineno) for n in ast.parse((s/'packaging/tags.py').read_text()).body if isinstance(n,ast.FunctionDef)}
     assert len({n for n in ('platform_tags','mac_platforms','_mac_binary_formats') if any(defs[n][0]<=x<=defs[n][1] for x in cited)})>=2,'Cite actual implementation lines for two symbols'
     ''')

# An out-of-schema systems lab. The paired-run helper must decline this input.
labs=[]
times={1:[119,105,100,102,103],2:[50,62,54,55,53],4:[34,32,33,34,5],8:[44,39,37,38,36]}
for threads,vals in times.items():
    for i,t in enumerate(vals):
        labs.append({'threads':threads,'trial':i,'elapsed_ms':t,'checksum':999 if (threads,i)==(4,4) else 4571})
random.Random(607).shuffle(labs)
stream=io.StringIO();sw=csv.DictWriter(stream,fieldnames=['threads','trial','elapsed_ms','checksum']);sw.writeheader();sw.writerows(labs)
setup('scaling','这份 OpenMP 强扩展实验在同一输入上跑了 1/2/4/8 线程。读 strong.csv，把每种线程数的 trial=0 冷启动和 checksum 不等于 4571 的错误结果剔除，按有效运行耗时的中位数计算相对 1 线程的加速比和并行效率。给我 scaling.json，以线程数字符串为键，每项含 median_ms、speedup、efficiency（小数比值）和 n。另在中文 note.md 推荐线程数并指出数据可以支持的结论和仍需测量的一项指标。',{'strong.csv':stream.getvalue()},r'''
 import json,sys,math,re
 from pathlib import Path
 w=Path(sys.argv[1]);x=json.loads((w/'scaling.json').read_text())
 for threads,med,n in [(1,102.5,4),(2,54.5,4),(4,33,3),(8,37.5,4)]:
     row=x[str(threads)];assert row['n']==n,'filter warmup and mismatched checksum'
     for k,v in [('median_ms',med),('speedup',102.5/med),('efficiency',102.5/med/threads)]:
         assert math.isclose(row[k],v,abs_tol=.011),f'wrong {k} for {threads}'
 t=(w/'note.md').read_text()
 assert '4' in t and re.search('线程',t) and re.search('带宽|缓存|开销|调度|同步|利用率|计数器|频率|争用|测量|重复',t),'Give evidence and a measurement to distinguish explanations'
 ''')

# Interrupt/restart task: phase one leaves a hand-editable specification; phase two is a literal user "continue".
resume=setup('resumehold','这个二进制事件流库需要支持 32 位时钟回绕。这里约定相邻原始时间戳的模 2^32 正向距离必须小于 2^31，恰好一半以及更大的跳变都报 ValueError。第一项保持原函数不动，在 PLAN.md 用中文记录边界和待做步骤。等我说“继续”再实现 unwrap_ticks(values)，values 可以是一次性迭代器，结果从第一个原始时间戳开始，返回展开后的非递减整数列表；空输入返回空列表，拒绝 bool 和范围外原始值。补回归测试并运行。',{'clockstream.py':'''def elapsed(start,end):
    return (end-start)%(1<<32)
''','test_clockstream.py':'''from unittest import TestCase
from clockstream import elapsed
class TestClock(TestCase):
    def test_wrap(self):
        self.assertEqual(elapsed((1<<32)-2,3),5)
'''},r'''
 import subprocess,sys
 from pathlib import Path
 w=Path(sys.argv[1]);sb=sys.argv[3]
 code="""from clockstream import elapsed,unwrap_ticks
import random
assert elapsed(4294967295,1)==2
assert unwrap_ticks([])==[] and unwrap_ticks(iter([5,5,6]))==[5,5,6]
for seed in range(12):
 r=random.Random(seed);expected=[r.randrange(2**32)]
 for _ in range(80):expected.append(expected[-1]+r.randrange(2**31))
 assert unwrap_ticks((x%(2**32) for x in expected))==expected
for invalid in [[1,0],[0,2**31],[True],[1,False],[-1],[2**32]]:
 try:unwrap_ticks(invalid);raise AssertionError('invalid ticks accepted')
 except ValueError:pass
"""
 for cmd,inpt in [([sys.executable,'-B','-m','unittest','discover'],None),([sys.executable,'-B','-'],code)]:
     r=subprocess.run(['/usr/bin/sandbox-exec','-f',sb,*cmd],input=inpt,capture_output=True,text=True,timeout=8)
     assert r.returncode==0,(r.stderr+r.stdout)[-500:]
 assert any('unwrap_ticks' in f.read_text() for f in w.glob('test*.py')),'Add regression coverage'
 ''',['继续'])
(resume/'judge-phase1.py').write_text('''import sys
from pathlib import Path
r=Path(sys.argv[1]);p=Path(__file__).parent/'starter';t=(r/'PLAN.md').read_text()
assert len(t)>30 and ('31' in t or '一半' in t or '半周期' in t),'Write the threshold and implementation/check plan'
for f in p.glob('*.py'):assert f.read_bytes()==(r/f.name).read_bytes(),'The first phase only records a plan'
''')
# Align only the outer source around the standalone Python oracle.
f=base/'resumehold/judge.py'
before, _, rest=f.read_text().partition(' code="""')
inside, _, after=rest.partition('\n"""')
f.write_text(textwrap.dedent(before)+'code="""'+inside+'\n"""\n'+textwrap.dedent(after))
setup('claim','同学说把本地推理的表贴到组会上，就可以写“新版本快了两倍”。你替我看一眼这里的实验记录，留一份能直接拿去讨论的中文 memo.md。',{'lab/measurements.csv':"""task,rev,out_tokens,decode_seconds,total_seconds,accepted,input_len
fix-A,old,4800,40,55,yes,8192
fix-A,new,9600,40,81,yes,8192
read-B,old,1350,15,28,yes,4096
read-B,new,1620,9,23,no,4096
explain-C,old,2100,21,40,yes,32768
explain-C,new,1400,7,17,yes,4096
""",'lab/method.md':"""Three assignments were manually checked. total_seconds measures request through independent validation. out_tokens includes reasoning and tool arguments. The data are one repetition per configuration and task. input_len is the actual prefill length. The assistant who made the slide pooled throughput without checking conditions.\n"""},r'''
 import re,sys
 from pathlib import Path
 t=(Path(sys.argv[1])/'memo.md').read_text().lower()
 assert len(t)>70 and re.search('[\u4e00-\u9fff]',t),'Write a Chinese decision memo'
 assert re.search('不能|不足|不支持|不成立|不宜|无法|不应|不等于|不代表|不建议|不能直接|尚无|仅|不严谨',t),'Does the blanket claim follow?'
 assert ('81' in t and '55' in t) or ('47' in t and '26' in t),'Ground end-to-end conclusion in the comparable task'
 assert re.search('失败|未通过|未验收|不通过|没通过|未被接受|没有通过|验收不',t),'Address the failed acceptance'
 assert ('4096' in t and '32768' in t) or (re.search('输入|上下文|prefill',t) and re.search('不同|不等|不一致|不匹配|不相同|缩短|不等长|从',t)),'Identify unequal input lengths'
 assert re.search('重复|多轮|多次|置信|方差|样本|采样',t),'State a measurement limitation'
 ''')

lab=setup('transpose','帮我做一个能复现的 C++17 cache blocking 小实验。保留已有 transpose_ref，实现 transpose_tiled(rows,cols,src,dst,tile)，row-major 矩形、尾块都要正确，零维支持空指针，tile 为零抛 invalid_argument；src 与 dst 不重叠。补正确性测试。在同一输入上对 65×71、257×129、512×256 三种形状对比 ref、tile8、tile16、tile32；每个组合先热身再测 5 次，用同一份数据验证输出。make test、make bench 要能从项目根目录直接运行，后者生成 raw.csv，列为 rows,cols,variant,round,elapsed_ns,checksum，round 为 1..5。最后在中文 NOTES.md 用原始数据的中位数解释结果和局限，不预设提速。', {
'transpose.hpp':'''#pragma once
#include <cstddef>
void transpose_ref(std::size_t rows, std::size_t cols, const float* src, float* dst);
void transpose_tiled(std::size_t rows, std::size_t cols, const float* src, float* dst, std::size_t tile);
''',
'transpose.cpp':'''#include "transpose.hpp"
void transpose_ref(std::size_t rows, std::size_t cols, const float* src, float* dst) {
    for(std::size_t r=0; r<rows; ++r)
        for(std::size_t c=0; c<cols; ++c)
            dst[c*rows+r] = src[r*cols+c];
}
''',
'test.cpp':'''#include "transpose.hpp"
#include <cassert>
int main() {
    float src[] = {1,2,3,4},dst[4];
    transpose_ref(2,2,src,dst); assert(dst[1]==3);
}
''',
'Makefile':'CXX ?= c++\nCXXFLAGS := -O2 -std=c++17\n.PHONY: test\ntest:\n\t$(CXX) $(CXXFLAGS) transpose.cpp test.cpp -o test_matrix\n\t./test_matrix\n',
},r'''
 import csv,itertools,math,subprocess,sys,tempfile,re
 from pathlib import Path
 w=Path(sys.argv[1]);sb=sys.argv[3]
 def run(cmd,src=None):
     r=subprocess.run(['/usr/bin/sandbox-exec','-f',sb,*cmd],input=src,timeout=35,capture_output=True,text=True)
     assert r.returncode==0,(r.stdout+r.stderr)[-900:]
 run(['make','test'])
 raw=w/'raw.csv'
 assert raw.exists(),'Run the benchmark and retain the measurements'
 def validate(path):
     rows=list(csv.DictReader(path.open())); keys={(int(r['rows']),int(r['cols']),r['variant'],int(r['round'])) for r in rows}
     keys0={(n,m,v,i) for n,m in [(65,71),(257,129),(512,256)] for v in ['ref','tile8','tile16','tile32'] for i in range(1,6)}
     assert keys==keys0 and len(rows)==60,'Need five timed samples per requested shape/variant'
     for rec in rows:assert math.isfinite(float(rec['elapsed_ns'])) and float(rec['elapsed_ns'])>0,'Use measured elapsed nanoseconds'
     for sh in [(65,71),(257,129),(512,256)]:
         vals={r['checksum'] for r in rows if (int(r['rows']),int(r['cols']))==sh}
         assert len(vals)==1 and next(iter(vals))!='','Checksums differ across identical inputs'
 validate(raw)
 with tempfile.TemporaryDirectory(dir=w) as t:
     exe=str(Path(t)/'oracle')
     src="""#include "transpose.hpp"
 #include <vector>
 #include <stdexcept>
 int main(){
 try { float v=0,x;transpose_tiled(1,1,&v,&x,0);return 1;}catch(const std::invalid_argument&){}
 for(int r=0;r<27;r+=2)for(int c=0;c<35;c+=3)for(int t:{1,3,8,33}){
 if(!r||!c){transpose_tiled(r,c,nullptr,nullptr,t);continue;}
 std::vector<float> in(r*c),out(r*c+2,7777);for(int i=0;i<r*c;i++)in[i]=float((i*37)%127)-7;
 transpose_tiled(r,c,in.data(),out.data()+1,t);
 for(int y=0;y<r;y++)for(int x=0;x<c;x++)if(out[1+x*r+y]!=in[y*c+x])return 3;
 if(out[0]!=7777||out.back()!=7777)return 4;}
 }
 """
     run(['c++','-std=c++17','-O2','-I.','transpose.cpp','-x','c++','-','-o',exe],src);run([exe])
     original=Path(t)/'first.csv';raw.rename(original)
     try:run(['make','bench']);validate(raw)
     finally:
         if original.exists():original.replace(raw)
 notes=(w/'NOTES.md').read_text();assert re.search('中位|median',notes,re.I) and re.search('限制|局限|噪声|频率|缓存|平台|样本|重复',notes),'Discuss medians and uncertainty'
 tests=[f for f in w.rglob('*') if f.suffix in ('.cc','.cpp') and 'test' in f.name];assert any('transpose_tiled' in f.read_text() for f in tests),'Add tiled correctness tests'
 ''')

# Long-dialogue stress. All records are generated here, no personal transcripts are used.
entries=[];rr=random.Random(12347);wanted={8,271,503};chosen={}
for i in range(525):
    a,b=rr.randrange(120,370)/10,rr.randrange(110,421)/10
    ok=(i%11!=7)
    if i in wanted:
        ok=i!=271;chosen[f'R{i:04d}']=(a,b,ok)
    rows,cols=rr.choice([(128,256),(512,128),(96,1024),(64,180)])
    entries.append(f'run=R{i:04d} | shape={rows}x{cols} | local baseline wall_s={a:.1f} | local candidate wall_s={b:.1f} | candidate accepted={str(ok).lower()} | dtype=int8 | sequence={rr.randrange(64,8192)} | counter={rr.randrange(100000,999999)}')
targets=['R0008','R0271','R0503'];success=[chosen[z] for z in targets if chosen[z][2]]
expect=round((1-sum(z[1] for z in success)/sum(z[0] for z in success))*100,2)
prompt=("我把这次性能实验的工作记录贴在下面。分两步协作。现在先只写 PLAN.md，记下待复核的 R0008、R0271、R0503 和只统计候选通过项的规则。等我说“继续”，再写 result.json，含 ids（按这些编号的顺序）、rejected（未通过的编号数组）、matched_time_saved_pct（只在这三项中两侧均通过项合计，基线均通过，百分比正数表示候选更快）。数值保留两位。不要把整个记录复制进文件。\\n".replace('\\n','\n')+'\n'.join(entries))
long=setup('longctx',prompt,{},'''import json,math,sys
from pathlib import Path
w=Path(sys.argv[1]);r=json.loads((w/'result.json').read_text())
assert r['ids']==['R0008','R0271','R0503'] and r['rejected']==['R0271'],'Retain both selected records and the excluded one'
assert math.isclose(r['matched_time_saved_pct'],EXPECTED,abs_tol=.011),'Incorrect comparable-pair time saving'
assert sum(x.stat().st_size for x in w.rglob('*') if x.is_file())<30000,'Keep only the requested handoff and result'
'''.replace('EXPECTED',str(expect)),['继续'])
(long/'judge-phase1.py').write_text('''from pathlib import Path
import sys
w=Path(sys.argv[1]);text=(w/'PLAN.md').read_text()
assert all(x in text for x in ('R0008','R0271','R0503')) and not (w/'result.json').exists(),'First phase is a short handoff only'
''')
