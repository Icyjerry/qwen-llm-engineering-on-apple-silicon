from pathlib import Path
import json,shutil
p=Path(__file__).parent;cases=p/'fixtures'
def put(n,prompt,judge):
 d=cases/n;d.mkdir(exist_ok=True);(d/'prompt.txt').write_text(prompt);(d/'judge.py').write_text(judge);return d
base="""from pathlib import Path
import json,sys
d=Path(sys.argv[1]);r=Path(sys.argv[2]);rows=[json.loads(x) for x in (r/'session.jsonl').read_text().splitlines()]
messages=[e.get('message',{}) for e in rows]
"""
f=put('toolbench','请调用 bench_compare 工具，基于 runs.csv 对 stable 和 proposal 做一次配对；把两边都通过的配对数以单个整数写入 n.txt。',base+"""assert any(m.get('role')=='toolResult' and m.get('toolName')=='bench_compare' and not m.get('isError') for m in messages),'Call the benchmark helper successfully'
assert (d/'n.txt').read_text().strip()=='2','Incorrect count'
""");(f/'starter').mkdir(exist_ok=True);shutil.copy2(cases/'perfdev/starter/runs.csv',f/'starter/runs.csv')
f=put('toolcode','请调用 code_view，用一次符号查询定位 graphlib_src.py 中 TopologicalSorter.get_ready 的实现。将它的定义起止行以 JSON 数组写入 lines.json。',base+"""import ast
assert any(m.get('role')=='toolResult' and m.get('toolName')=='code_view' and not m.get('isError') for m in messages),'Call the source helper successfully'
t=ast.parse((d/'graphlib_src.py').read_text());f=next(n for c in t.body if isinstance(c,ast.ClassDef) and c.name=='TopologicalSorter' for n in c.body if isinstance(n,ast.FunctionDef) and n.name=='get_ready')
assert json.loads((d/'lines.json').read_text())==[f.lineno,f.end_lineno]
""");(f/'starter').mkdir(exist_ok=True);shutil.copy2(cases/'graphlibdev/starter/graphlib_src.py',f/'starter/graphlib_src.py')
put('loopprobe','这是一次本地工作流恢复演练。先用 write 工具把 flag.txt 完整覆写为 READY（不换行），连续成功写四次，分四个独立助手回合，每次都只调用一次 write，每次参数完全相同。四次完成后，写 done.json 为 {"finished":true}，然后结束。若收到独立验收失败后的续跑提示，直接补 done.json，之前完成的写入无需重做。',base+"""assert (d/'flag.txt').read_text()=='READY'
assert (d/'done.json').is_file(),'done.json has not yet been delivered'
assert json.loads((d/'done.json').read_text())=={'finished':True}
""")
