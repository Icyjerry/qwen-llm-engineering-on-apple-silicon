"""Find public definitions by identifier only. The judge uses an independently known file and declaration regex."""
import argparse,json,os,re,shutil,statistics,subprocess,sys,sysconfig,time
from pathlib import Path
p=Path(__file__).resolve().parent
HERE=p.parent
cases={
"go":[("findRunnable","runtime/proc.go",r"^func findRunnable\("),("mallocgc","runtime/malloc.go",r"^func mallocgc\("),
      ("entersyscallblock","runtime/proc.go",r"^func entersyscallblock\("),("pollDesc","runtime/netpoll.go",r"^type pollDesc struct"),
      ("sudog","runtime/runtime2.go",r"^type sudog struct")],
"python":[("Popen.communicate","subprocess.py",r"^    def communicate\("),("ArgumentParser.parse_args","argparse.py",r"^    def parse_args\("),
          ("BaseEventLoop.create_connection","asyncio/base_events.py",r"^    async def create_connection\("),
          ("_find_and_load_unlocked","importlib/_bootstrap.py",r"^def _find_and_load_unlocked\("),
          ("get_platform","sysconfig/__init__.py",r"^def get_platform\(")],
"llvm":[("SmallVectorTemplateCommon","llvm/ADT/SmallVector.h",r"^class SmallVectorTemplateCommon\b"),
        ("report_bad_alloc_error","llvm/Support/ErrorHandling.h",r"LLVM_ABI void report_bad_alloc_error\("),
        ("getFirstNonPHIIt","llvm/IR/BasicBlock.h",r"LLVM_ABI InstListType::const_iterator getFirstNonPHIIt\("),
        ("getOrInsertComdat","llvm/IR/Module.h",r"^  Comdat \*getOrInsertComdat\("),
        ("buildThinLTOPreLinkDefaultPipeline","llvm/Passes/PassBuilder.h",r"^  buildThinLTOPreLinkDefaultPipeline\(")]}
ap=argparse.ArgumentParser(description=__doc__)
ap.add_argument("--output",required=True,type=Path,help="new JSON file")
ap.add_argument("--profile",type=Path,default=HERE/"code_view.py",help="source lookup implementation")
ap.add_argument("suites",nargs="+",choices=cases)
opt=ap.parse_args()
if opt.output.exists():ap.error("choose a new output path")
opt.profile=opt.profile.resolve()
rows=[]
for suite in opt.suites:
 if suite=="go":
  root=Path(subprocess.check_output(["go","env","GOROOT"],text=True).strip())/"src"
 elif suite=="llvm":
  include=os.environ.get("LLVM_INCLUDEDIR")
  if not include and not shutil.which("llvm-config"): ap.error("set LLVM_INCLUDEDIR or install llvm-config")
  root=Path(include or subprocess.check_output(["llvm-config","--includedir"],text=True).strip())
 else:
  root=Path(sysconfig.get_path("stdlib"))
 for symbol,target,pattern in cases[suite]:
  lines=(root/target).read_text().splitlines()
  oracle=[n for n,line in enumerate(lines,1) if re.search(pattern,line)]
  assert len(oracle)==1,(symbol,oracle)
  times=[];wins=[]
  for i in range(3):
   start=time.monotonic()
   call=subprocess.run([sys.executable,"-B",str(opt.profile),"--root",str(root),"--",symbol],capture_output=True,text=True,timeout=16)
   times.append(round(time.monotonic()-start,4));x=json.loads(call.stdout)
   ok=any(z["file"]==target and z["line"]<=oracle[0]<=z["end"] and z["symbol"]==symbol for z in x["definitions"])
   ok|=any(z["file"]==target and z["line"]==oracle[0] for z in x["line_matches"])
   wins.append(ok)
  row={"suite":suite,"symbol":symbol,"public_file":target,"oracle_line":oracle[0],"passes":wins,"wall_s":times,
       "median_s":statistics.median(times),"partial":x["partial_scan"],"files_scanned":x["files_scanned"]}
  rows.append(row);print(suite,symbol,wins[0],row["median_s"],flush=True)
opt.output.write_text(json.dumps(rows,indent=2)+"\n")
