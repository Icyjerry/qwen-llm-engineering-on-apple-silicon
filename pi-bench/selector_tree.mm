// Replay the release draft_select_tree on recorded lattices at fixed Pi contexts.
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include "metal/abi/Sampling.h"
#include "model/VerifyBudget.hpp"
#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdio>
#include <fstream>
#include <stdexcept>

constexpr size_t P = SPLASH_DRAFT_PROPOSAL_TOKENS, C = SPLASH_DRAFT_CANDIDATES;
constexpr size_t R = SPLASH_TARGET_VERIFY_ROWS, L = SPLASH_TREE_CHAIN_TOKENS;
struct Input {
  uint32_t anchor, lookupSize, lookup[L];
  float rates[L * SPLASH_TREE_AGREEMENTS];
  uint32_t ids[P * C];
  float unary[P * C], edges[P * C * C];
};
struct Scratch {
  Input in;
  float partials[P * SPLASH_DRAFT_SAMPLING_MOST_SHARDS * C + P * C * C];
  uint32_t tokens[R];
  SplashTreeRow tree[R];
  float scores[R * 2];
  uint32_t size;
  uint8_t draws[R * SPLASH_TREE_CHILDREN];
  float next[R * C], caps[R];
};

int main(int argc, char **argv) {
  @autoreleasepool {
    if (argc != 4) return 2;
    std::ifstream in(argv[2], std::ios::binary);
    std::ofstream out(argv[3], std::ios::binary);
    if (!in || !out) return 2;
    id<MTLDevice> device = MTLCreateSystemDefaultDevice();
    NSError *error = nil;
    id<MTLLibrary> lib = [device newLibraryWithURL:[NSURL fileURLWithPath:@(argv[1])] error:&error];
    id<MTLFunction> fn = [lib newFunctionWithName:@"draft_select_tree"];
    if (!fn) { NSLog(@"Could not load draft_select_tree: %@", error); return 1; }
    id<MTLComputePipelineState> pipe = [device newComputePipelineStateWithFunction:fn error:&error];
    if (!pipe) { NSLog(@"Pipeline: %@", error); return 1; }
    id<MTLCommandQueue> queue = [device newCommandQueue];
    constexpr size_t batch = 32, stride = (sizeof(Scratch) + 255) & ~size_t(255);
    id<MTLBuffer> buffer = [device newBufferWithLength:batch * stride options:MTLResourceStorageModeShared];
    const size_t offsets[] = {offsetof(Scratch,in) + offsetof(Input,ids), offsetof(Scratch,in) + offsetof(Input,unary),
        offsetof(Scratch,partials), offsetof(Scratch,in) + offsetof(Input,lookup), offsetof(Scratch,in) + offsetof(Input,rates),
        offsetof(Scratch,tokens), offsetof(Scratch,tree), offsetof(Scratch,scores), offsetof(Scratch,size),
        offsetof(Scratch,draws), offsetof(Scratch,next), offsetof(Scratch,caps)};
    auto slot = [&](size_t index) { return reinterpret_cast<Scratch *>(static_cast<char *>(buffer.contents) + index * stride); };
    DraftTreeParams params{};
    params.lanes = 1;
    params.depth[0] = R - 1;
    params.children[0] = SPLASH_TREE_CHILDREN;
    params.stop_tokens[0] = 248044; params.stop_tokens[1] = 248046;
    std::fill(params.stop_tokens + 2, params.stop_tokens + SPLASH_STOP_TOKENS, UINT32_MAX);
    constexpr auto calibration = splash::model::VerifyBudget::kPrior;
    params.slope[0] = calibration.slope;
    std::copy(calibration.intercepts.begin(), calibration.intercepts.end(), params.intercept[0]);
    while (in.peek() != EOF) {
      @autoreleasepool {
        id<MTLCommandBuffer> command = [queue commandBuffer];
        id<MTLComputeCommandEncoder> encoder = [command computeCommandEncoder];
        [encoder setComputePipelineState:pipe];
        size_t n = 0;
        while (n < batch && in.peek() != EOF) {
          auto &s = *slot(n);
          if (!in.read(reinterpret_cast<char *>(&s.in), sizeof(s.in)) || s.in.lookupSize > L) return 2;
          std::copy(std::begin(s.in.edges), std::end(s.in.edges), s.partials + P * SPLASH_DRAFT_SAMPLING_MOST_SHARDS * C);
          params.anchor[0] = s.in.anchor; params.chain[0] = s.in.lookupSize;
          for (size_t b = 0; b < std::size(offsets); ++b) [encoder setBuffer:buffer offset:n*stride + offsets[b] atIndex:b];
          [encoder setBytes:&params length:sizeof(params) atIndex:12];
          [encoder dispatchThreadgroups:MTLSizeMake(1,1,1) threadsPerThreadgroup:MTLSizeMake(P*C,1,1)];
          ++n;
        }
        [encoder endEncoding]; [command commit]; [command waitUntilCompleted];
        if (command.status == MTLCommandBufferStatusError) { NSLog(@"Dispatch: %@", command.error); return 1; }
        for (size_t i = 0; i < n; ++i) {
          const auto &s = *slot(i);
          const uint32_t used = std::min<uint32_t>(8, s.size);
          if (!used) return 2;
          // Single-lane all-row verification takes the first eight best-first nodes, then reorders them.
          std::array<uint32_t,17> result{};
          result[0] = used;
          for (uint32_t j = 0; j < used; ++j) { result[1+j] = s.tokens[j]; result[9+j] = s.tree[j].parent; }
          out.write(reinterpret_cast<const char *>(result.data()), sizeof(result));
        }
      }
    }
    return out.good() ? 0 : 1;
  }
}
