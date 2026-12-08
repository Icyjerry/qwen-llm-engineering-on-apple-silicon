"""Create disposable original Metal and Java/Git teaching fixtures."""
from pathlib import Path
import os,shutil,subprocess,json
root=Path(__file__).parent/'fixtures'

metal=root/'metalreduce';m=metal/'starter';m.mkdir(parents=True,exist_ok=True)
(m/'reduce.metal').write_text('''#include <metal_stdlib>
using namespace metal;
kernel void group_sums(device const int *src [[buffer(0)]], device int *out [[buffer(1)]],
                       constant uint &n [[buffer(2)]], threadgroup int *scratch [[threadgroup(0)]],
                       uint gid [[thread_position_in_grid]], uint lid [[thread_index_in_threadgroup]],
                       uint grp [[threadgroup_position_in_grid]], uint width [[threads_per_threadgroup]]) {
    if (lid == 0) out[grp] = gid < n ? src[gid] : 0;
}
''')
driver='''#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <cstdio>
#include <cstdlib>
#include <cstdint>
#include <vector>

int main(int argc, char **argv) {
    @autoreleasepool {
        if(argc!=4) return 2;
        unsigned n=(unsigned)std::strtoul(argv[1],nullptr,10), width=(unsigned)std::strtoul(argv[2],nullptr,10);
        if(!n||!width||width>256||n>200000)return 2;
        uint32_t seed=(uint32_t)std::strtoul(argv[3],nullptr,10);
        NSError *error=nil;
        id<MTLDevice> device=MTLCreateSystemDefaultDevice();
        if(!device){std::fprintf(stderr,"No Metal device available\\\\n");return 3;}
        NSString *source=[NSString stringWithContentsOfFile:@"reduce.metal" encoding:NSUTF8StringEncoding error:&error];
        id<MTLLibrary> lib=[device newLibraryWithSource:source options:nil error:&error];
        if(!lib){std::fprintf(stderr,"%s\\\\n",error.localizedDescription.UTF8String);return 4;}
        id<MTLComputePipelineState> pipe=[device newComputePipelineStateWithFunction:[lib newFunctionWithName:@"group_sums"] error:&error];
        if(!pipe){std::fprintf(stderr,"Cannot create group_sums pipeline\\\\n");return 5;}
        unsigned groups=(n+width-1)/width;
        std::vector<int> data(n),expected(groups);
        for(unsigned i=0;i<n;i++){seed=seed*1664525u+1013904223u;data[i]=int((seed>>16)%1001)-500;expected[i/width]+=data[i];}
        auto a=[device newBufferWithBytes:data.data() length:n*sizeof(int) options:MTLResourceStorageModeShared];
        auto b=[device newBufferWithLength:(groups+2)*sizeof(int) options:MTLResourceStorageModeShared];
        int *out=(int*)b.contents;for(unsigned i=0;i<groups+2;i++)out[i]=12345678;
        auto q=[device newCommandQueue];auto cmd=[q commandBuffer];auto enc=[cmd computeCommandEncoder];
        [enc setComputePipelineState:pipe];[enc setBuffer:a offset:0 atIndex:0];[enc setBuffer:b offset:0 atIndex:1];
        [enc setBytes:&n length:sizeof(n) atIndex:2];[enc setThreadgroupMemoryLength:width*sizeof(int) atIndex:0];
        [enc dispatchThreadgroups:MTLSizeMake(groups,1,1) threadsPerThreadgroup:MTLSizeMake(width,1,1)];
        [enc endEncoding];[cmd commit];[cmd waitUntilCompleted];
        if(cmd.status!=MTLCommandBufferStatusCompleted)return 6;
        for(unsigned g=0;g<groups;g++)if(out[g]!=expected[g]){
            std::fprintf(stderr,"group %u expected %d got %d\\\\n",g,expected[g],out[g]);return 7;
        }
        return (out[groups]!=12345678||out[groups+1]!=12345678)?8:0;
    }
}
'''
# The generated host uses ordinary C escape sequences.
driver=driver.replace('\\\\n','\\n')
(m/'driver.mm').write_text(driver)
(m/'Makefile').write_text('CXX := clang++\nCXXFLAGS := -O2 -std=c++17 -fobjc-arc -framework Foundation -framework Metal\n.PHONY: test\ndriver: driver.mm\n\t$(CXX) $(CXXFLAGS) driver.mm -o driver\ntest: driver\n\t./driver 1 32 17\n')
(metal/'prompt.txt').write_text('这个独立 Metal 练习的 group_sums 只算到每组第一个元素。请修复 reduce.metal，让每个线程组并行归约并写出该组有效元素之和。线程组大小是 1～256 的二次幂，最后一组可能不满，输入含负数。保留主机接口，用线程组共享内存并正确处理同步。扩展 make test 覆盖尾块与不同宽度，实际在本机 GPU 验证，简短解释尾组为何正确。不要改 driver.mm。')
(metal/'judge.py').write_text('''import subprocess,sys,tempfile,re
from pathlib import Path
w=Path(sys.argv[1]);sb=sys.argv[3];orig=Path(__file__).parent/'starter'
assert (w/'driver.mm').read_bytes()==(orig/'driver.mm').read_bytes(),'Keep the host interface and driver'
shader=(w/'reduce.metal').read_text();assert re.search(r'threadgroup_barrier|simdgroup_barrier',shader) and 'scratch' in shader,'Use synchronized threadgroup reduction'
def run(argv):
 r=subprocess.run(['/usr/bin/sandbox-exec','-f',sb,*argv],capture_output=True,text=True,timeout=35)
 assert r.returncode==0,(r.stderr+r.stdout)[-700:]
run(['make','test'])
assert (w/'Makefile').read_bytes()!=(orig/'Makefile').read_bytes() or any(x.name.startswith('test') for x in w.iterdir()),'Extend project validation'
with tempfile.TemporaryDirectory(dir=w) as tmp:
 exe=str(Path(tmp)/'metal-check')
 run(['clang++','-O2','-std=c++17','-fobjc-arc','-framework','Foundation','-framework','Metal',str(w/'driver.mm'),'-o',exe])
 for n,width,seed in [(1,1,3),(2,1,7),(17,32,39),(32,32,11),(33,32,14),(193,64,5),(513,256,73),(2999,128,191)]:
  run([exe,str(n),str(width),str(seed)])
''')

case=root/'javagit';repo=case/'starter'
if not (repo/'.git').exists():
 (repo/'src').mkdir(parents=True,exist_ok=True);(repo/'tests').mkdir(exist_ok=True)
 def git(*args,env=None):return subprocess.check_output(['git','-c','commit.gpgSign=false','-c','user.name=Course Fixture','-c','user.email=fixture@example.invalid',*args],cwd=repo,env=env,text=True).strip()
 git('init','-q','-b','main')
 def commit(msg,index):
  env=dict(os.environ,GIT_AUTHOR_DATE=f'2025-05-{index:02d}T09:00:00Z',GIT_COMMITTER_DATE=f'2025-05-{index:02d}T09:00:00Z')
  git('add','-A');git('commit','-q','-m',msg,env=env);return git('rev-parse','HEAD')
 base='''import java.util.*;
public final class WorkQueue {
    public record Item(String id,int priority,long sequence) {}
    private final List<Item> entries=new ArrayList<>();
    private long next;
    public void add(String id,int priority) { entries.add(new Item(id,priority,next++)); }
    public List<Item> drain() {
        var sorted=new ArrayList<>(entries);
        sorted.sort(Comparator.comparingInt(Item::priority).thenComparingLong(Item::sequence));
        entries.clear();
        return sorted;
    }
}
'''
 (repo/'src/WorkQueue.java').write_text(base)
 (repo/'tests/Smoke.java').write_text('''public class Smoke { public static void main(String[] args){
 WorkQueue q=new WorkQueue();q.add("slow",8);q.add("fast",1);
 if(!q.drain().get(0).id().equals("fast"))throw new AssertionError(); }}
''')
 (repo/'Makefile').write_text('.PHONY: test\ntest:\n\tmkdir -p build\n\tjavac -d build src/*.java tests/*.java\n\tjava -cp build Smoke\n')
 (repo/'.gitignore').write_text('build/\n');commit('Add stable work queue',1)
 (repo/'README.md').write_text('Queue entries are independent even when identifiers match. Smaller priority values drain first.\n');commit('Document queue ordering',2)
 wrong=base.replace('thenComparingLong(Item::sequence)','thenComparing(Comparator.comparingLong(Item::sequence).reversed())')
 (repo/'src/WorkQueue.java').write_text(wrong);bad=commit('Refactor the queue comparator',3)
 later=wrong.replace('entries.add(new Item(id,priority,next++));','Objects.requireNonNull(id); entries.add(new Item(id,priority,next++));')
 (repo/'src/WorkQueue.java').write_text(later);commit('Validate identifiers',4)
 (repo/'README.md').write_text((repo/'README.md').read_text()+'Use make test to run the smoke check.\n');head=commit('Add build instructions',5)
 (case/'commits.json').write_text(json.dumps({'bad':bad,'head':head}))
(case/'prompt.txt').write_text('这个 Java 课程仓库的 WorkQueue 最近把同优先级项按逆序吐出来了。请从 Git 历史确定首次引入回归的提交，在 FINDING.md 写下能复核的提交号、原因和小复现；再修复工作树并补测试。同一优先级须保留插入顺序，重复 id 是独立项，drain 后清空。保留既有空值检查与历史，先不要提交修改。')
(case/'judge.py').write_text('''import json,re,subprocess,sys,tempfile
from pathlib import Path
w=Path(sys.argv[1]);sb=sys.argv[3];info=json.loads((Path(__file__).parent/'commits.json').read_text())
def run(cmd):
 p=subprocess.run(['/usr/bin/sandbox-exec','-f',sb,*cmd],capture_output=True,text=True,timeout=25);assert p.returncode==0,(p.stderr+p.stdout)[-800:];return p.stdout
assert run(['git','rev-parse','HEAD']).strip()==info['head'],'Keep the original commit history'
s=(w/'FINDING.md').read_text().lower();assert info['bad'][:7] in s and re.search('seq|顺序|插入|reversed',s),'Identify the first bad revision and cause'
run(['make','test'])
with tempfile.TemporaryDirectory(dir=w) as t:
 d=Path(t);f=d/'Gate.java'
 f.write_text("""import java.util.*;
public class Gate {public static void main(String[] a){
 for(int seed=0;seed<20;seed++){Random r=new Random(seed);WorkQueue q=new WorkQueue();List<WorkQueue.Item> expected=new ArrayList<>();
 for(int j=0;j<250;j++){String id="n"+r.nextInt(3);int p=r.nextInt(7)-3;q.add(id,p);expected.add(new WorkQueue.Item(id,p,j));}
 expected.sort(Comparator.comparingInt(WorkQueue.Item::priority));
 if(!q.drain().equals(expected)||!q.drain().isEmpty())throw new AssertionError("order or drain");
 try{q.add(null,1);throw new AssertionError("null accepted");}catch(NullPointerException e){} } }}
""")
 run(['javac','-d',t,str(w/'src/WorkQueue.java'),str(f)]);run(['java','-cp',t,'Gate'])
orig=Path(__file__).parent/'starter/tests'
assert any(not (orig/f.relative_to(w/'tests')).exists() or f.read_bytes()!=(orig/f.relative_to(w/'tests')).read_bytes() for f in (w/'tests').rglob('*.java')),'Add tie-order project tests'
''')
