"""Build the isolated native and fixed-lattice benchmarks from a traced Splash checkout."""
import json
from pathlib import Path
import re
import subprocess
import sys

repo, study = map(Path, sys.argv[1:])
here = Path(__file__).resolve().parent
runtime = repo / "runtime"

def replace_once(source, old, new):
    assert source.count(old) == 1, old
    return source.replace(old, new)

def flatten(source, seen):
    def include(match):
        header = match[1]
        if header in seen:
            return ""
        seen.add(header)
        return flatten((runtime/header).read_text(), seen)
    return re.sub(r'^#include "(metal/[^"]+)"', include, source, flags=re.M).replace("#pragma once", "")

sampling = (runtime/"metal/kernels/decode/sampling.metal").read_text()
marker = "kernel void draft_select_tree("
call = "    if (simd_lane == 0)\n      sizes[lane] = rows.made;"
weights = json.loads((study/"weights.json").read_text())["weights"]
coeffs = ", ".join(f"{v:.9e}f" for v in weights)
for moves in (2, 3):
    body = (f"constant float kPiWeights[19] = {{{coeffs}}};\nconstant uint kPiMoves = {moves};\n" +
            (here/"branch_rerank.metal").read_text())
    shader = replace_once(sampling, marker, body+"\n"+marker)
    shader = replace_once(shader, call, "    pi_rerank(rows, lattice, unary, chain, rates, params, simd_lane);\n"+call)
    (study/f"moves{moves}.metal").write_text(flatten(shader, set()))

compile_source = """
    MTLCompileOptions *options = [MTLCompileOptions new];
    options.languageVersion = MTLLanguageVersion4_0;
    NSString *source = [NSString stringWithContentsOfFile:path encoding:NSUTF8StringEncoding error:&error];
    if (source) lib = [device newLibraryWithSource:source options:options error:&error];
"""
replay = (here/"selector_tree.mm").read_text()
replay = replace_once(replay, "id<MTLLibrary> lib = [device newLibraryWithURL:[NSURL fileURLWithPath:@(argv[1])] error:&error];",
    'NSString *path = @(argv[1]); id<MTLLibrary> lib = nil;\n'
    '    if ([path.pathExtension isEqualToString:@"metal"]) {'+compile_source+
    '} else { lib = [device newLibraryWithURL:[NSURL fileURLWithPath:path] error:&error]; }')
(study/"replay.mm").write_text(replay)
backend = (runtime/"metal/MetalBackend.mm").read_text()
backend = replace_once(backend, "__strong id<MTLLibrary> library = nil;", "__strong id<MTLLibrary> library = nil, piLibrary = nil;")
backend = replace_once(backend, "createPipeline(device, library, requested[index].name,",
    'createPipeline(device, piLibrary && requested[index].name == "draft_select_tree" ? piLibrary : library, requested[index].name,')
backend = replace_once(backend, "impl_->library = loadLibrary(impl_->device, metallibPath);",
    'impl_->library = loadLibrary(impl_->device, metallibPath);\n'
    '        if (const char *sourcePath = std::getenv("SPLASH_PI_BRANCH_SOURCE")) {\n'
    '            NSString *path = checkedNSString(sourcePath, "Pi tree source"); NSError *error = nil;\n'
    '            id<MTLDevice> device = impl_->device; id<MTLLibrary> lib = nil;'+compile_source+
    '            if (!lib) throw MetalBackendError("compile Pi tree: " + errorDescription(error));\n'
    '            impl_->piLibrary = lib; logLine("Pi branch selector: ", sourcePath);\n        }')
(study/"MetalBackend.mm").write_text(backend)

# The existing traced tool owns full 64K KV, unforced greedy Pi prefixes and
# VerifyRows::All. Time it without copying vocabulary logits or writing traces.
bench = (repo/"dev/benchmarks/teacher_logits.mm").read_text()
bench = replace_once(bench, "if (train || selectorTrace) {\n    examples.exceptions",
    "const bool timed = selectorTrace && std::getenv(\"SPLASH_PI_FAST\");\n"
    "  std::vector<uint32_t> outputIds; uint32_t cycles=0, firstTokens=0, shortCycles=0, accepted=0; double firstSeconds=0.;\n"
    "  if (train || (selectorTrace && !timed)) {\n    examples.exceptions")
bench = replace_once(bench, "position < window.end + kRows", "position < window.end + (timed ? 0 : kRows)")
bench = replace_once(bench, "  executor.end(id);\n  const double totalSeconds = std::chrono::duration<double>(std::chrono::steady_clock::now() - started).count();",
    "  const double totalSeconds = std::chrono::duration<double>(std::chrono::steady_clock::now() - started).count();\n  executor.end(id);")
bench = replace_once(bench, "    if (selectorTrace) {\n      using I", """
    if (timed) {
      require(!emitted.empty(), "empty free decode");
      ++cycles;
      shortCycles += model::RuntimeInstrumentation::lastVerifyRows(executor, 0) != kRows;
      accepted += results[0].acceptedDraftTokens;
      outputIds.insert(outputIds.end(), emitted.begin(), emitted.end());
      if (cycles == 1) {
        firstTokens = emitted.size();
        firstSeconds = std::chrono::duration<double>(std::chrono::steady_clock::now()-started).count() - prefillSeconds;
      }
      position += emitted.size() - results[0].outputTokensWithoutKv;
      if (results[0].finished || results[0].outputTokensWithoutKv) break;
      continue;
    }
    if (selectorTrace) {
      using I""")
bench = replace_once(bench, "  if (train || selectorTrace) {\n    examples.close();", """  if (timed) {
    std::ofstream dst(output+"-"+std::to_string(window.end)+".u32", std::ios::binary);
    dst.write(reinterpret_cast<const char *>(outputIds.data()), outputIds.size()*sizeof(uint32_t));
    require(bool(dst), "failed to save generated ids");
    std::printf("BENCH %u %u %zu %u %u %u %.8f %.8f %u %.8f\\n", start, window.end,
                outputIds.size(), cycles, accepted, shortCycles, prefillSeconds, totalSeconds-prefillSeconds,
                firstTokens, firstSeconds);
    std::fflush(stdout);
    return;
  }
  if (train || selectorTrace) {
    examples.close();""")
(study/"bench.mm").write_text(bench)

cc = ["xcrun","-sdk","macosx","clang++","-std=c++20","-O3","-fobjc-arc","-mmacosx-version-min=26.4",
      "-I"+str(runtime), "-I"+str(repo/"dev"), "-I"+str(runtime/"metal")]
libs = ["-framework","Foundation","-framework","Metal","-framework","IOKit","-framework","IOSurface"]
subprocess.run([*cc, study/"replay.mm", *libs, "-o", study/"replay"], check=True)
subprocess.run([*cc,"-DSPLASH_BACKEND_INSTRUMENTATION=1","-c", study/"MetalBackend.mm", "-o", study/"backend.o"],check=True)
subprocess.run([*cc, study/"bench.mm", study/"backend.o", repo/"build/engine/model/RuntimeInstrumented.o",
                repo/"build/engine/libsplash.a", *libs, "-o", study/"bench"], check=True)
