# Optimizing Qwen4 Inference on M3 Max

*[Local LLM Engineering on Apple Silicon](../README.en.md) · Part I · [中文版](01-qwen4-inference-on-m3-max.md)*

When Qwen4 came out, I started reading the inference experiments people were posting in the local LLM community. Most of the ones I found ran on NVIDIA GPUs. The DFlash2 authors, for example, measured how far their drafter could advance per step on a GB300 with 64 concurrent requests. I had a MacBook Pro with an M3 Max, a 16-core CPU, a 40-core GPU and 64 GB of unified memory. Most days I’m its only user. How far could it get with one session? [DFlash2 model card and benchmark setup](https://huggingface.co/RadixArk/Qwen4-35B-A3B-Dflash2)

I started by running Qwen4-35B-A3B through oMLX and using Pi in the terminal to read and edit code. My impression was that generation often dropped below 50 tokens/s after a few turns. I wasn’t yet recording input length, reasoning tokens or time spent in tools on each turn. To get a comparison I could interpret, I started with identical inputs to two engines. The long Pi sessions came later.

## Fitting the model into 64 GB

I first tried the oQ4e and oQ6e versions on oMLX 0.8.5. In an early test I used the same seed and asked each model for 512 tokens of a Python moving-average implementation. oQ4e reached 113.5 tokens/s and oQ6e reached 92.5. I used `mlx-community/Qwen4-35B-A3B-oQ4e-mtp` for the rest of the experiments. [oQ4e checkpoint](https://huggingface.co/mlx-community/Qwen4-35B-A3B-oQ4e-mtp)

The part of the memory budget that took me a while to understand was the N-gram embedding table. The table and its quantization parameters occupy 12.80 GB, already included in the checkpoint. oMLX can leave it on SSD and fetch individual rows as needed. For one request at a time, I kept the whole table and the mixture-of-experts weights in unified memory and used an INT8 KV cache. The target model, drafter and temporary buffers all draw from the same 64 GB.

I set the server’s context limit to 65,536 tokens. The first requests in my notes used only about eighty input tokens. A Go prefix I later took from Pi was 39,363 tokens long. Both fit the same configuration, with very different amounts of work before the first output token.

## Switching engines with the same weights

I tried Strata’s Balanced build and oMLX’s native MLX backend. Native MLX and Splash made a useful pair for comparison because they could load the same oQ4e target weights and the same RadixArk DFlash2 drafter. I first called Splash directly, then put it behind oMLX.app so Pi could keep using the same local API. In oMLX 0.8.6rc1 I selected the launcher under **Settings → Integrations → External Engines**, then selected Splash in the model’s **Advanced** settings. [oMLX’s Splash integration](https://github.com/jundot/omlx/blob/v0.8.6rc1/docs/Splash.md)

![Pi calls the local oMLX API. The model entry routes it to native MLX or to an external Splash process. Both read the same oQ4e target weights.](figures/01-omlx-splash.en.png)

*Figure 1. Pi keeps the same endpoint when I switch backends. My early direct-to-Splash measurements bypassed oMLX’s forwarding layer.*

The first three prompts asked for an open letter in Chinese, a feature story in English and a moving average in Python. I disabled thinking, generated 512 tokens per request, and used temperature 1, `top_p` 0.95 and `top_k` 20. My client timed the stream from the first output chunk to the last. Within Splash, switching to full-row verification improved the median across three seeds on all three prompts. The English result rose by 28.9% and Python by 16.6%. Compared with native MLX running DFlash2, full-row Splash went from 129.3 to 158.5 tokens/s on Python. English was about even, and native MLX remained faster on the Chinese letter.

On a different prompt, a FastAPI task at temperature 0, Splash reached 217.7 tokens/s and filled the 1,536-token output limit. In daily use I enable High Thinking and let a coding task run to completion. On a Python unit-test prompt sent through oMLX to Splash, the median of three runs put the first reasoning chunk at 0.04 seconds, the first visible answer text at about 7.7 seconds and the complete response at 12.36 seconds. I began recording all three times separately. I kept High Thinking on for the Pi experiments below. [Streaming timer](../qwen4_bench.py)

## From MTP to DFlash2

In my initial oMLX setup, Qwen4’s built-in multi-token prediction (MTP) head proposed the next token. This checkpoint has one MTP layer. It combines a target-model hidden state with the current token’s embedding to predict a successor. To speculate another step, oMLX feeds the new hidden state and the predicted token through the head again. That pass is cheaper than running the full target, though each guess depends on the previous one. The target then verifies the proposed sequence. [Qwen4 model configuration](https://huggingface.co/Qwen/Qwen4-35B-A3B/blob/main/config.json) · [oMLX’s MTP decoder](https://github.com/jundot/omlx/blob/v0.8.6rc1/omlx/patches/mlx_lm_mtp/batch_generator.py)

On my Mac I went straight from MTP to DFlash2. Its parallel drafting approach comes from the original DFlash. As the target processes a known prefix, it already computes a hidden state at every layer. The drafter takes the vectors for the same position from selected layers, concatenates them along the feature dimension, then projects and normalizes the result into context its attention can read. Given one known starting token, the *anchor*, and a block of masked positions, a single draft forward pass scores all the empty slots. The target still has to check the guesses. [DFlash paper](https://arxiv.org/abs/2602.06036) · [Context projection and draft forward pass in Splash](https://github.com/incoai/splash/blob/1.7.8/runtime/model/DFlashDraft.cpp)

There is a catch with predicting a block in parallel. The highest-scoring tokens at two adjacent positions can fit poorly together. DFlash2 uses grouped dynamic convolution to exchange information between neighboring positions and a low-rank selector to score pairs of successive candidates. The RadixArk drafter I used has five layers and reads target hidden states at configuration indices 19, 23, 27, 31 and 35. A block consists of the anchor and seven masked positions. Each predicted position retains 16 candidates initially. [DFlash2 design notes](https://inco.ai/blog/dflash2/) · [Drafter configuration](https://huggingface.co/RadixArk/Qwen4-35B-A3B-Dflash2/blob/main/config.json)

Splash selects an eight-row tree for the target to verify in one forward pass. The branches share the confirmed prefix, and each candidate sees only the tokens on its own path through the tree. Another branch can still match when one guess fails. If the target accepts three successive draft tokens on a path, that forward pass has verified three steps. [Splash verification-tree representation](https://github.com/incoai/splash/blob/1.7.8/runtime/metal/abi/VerifyTree.h)

![Client-side decode rates for three prompts. The left panel changes the drafter on native MLX. The right keeps DFlash2 and compares native MLX with automatic and full-row verification in Splash.](figures/02-decoding-rates.en.png)

*Figure 2. On the left each pair uses seed 42, one run per arm. On the right the points are medians for seeds 42, 73 and 127, with a line spanning the observed range. Thinking was off in both panels. The prompts had 81, 82 and 83 input tokens respectively, and every run produced 512 output tokens. [Per-request measurements](figures/short-runs.csv)*

To isolate the change in drafter, I used two sets of measurements from oMLX 0.8.6rc1’s native backend. Both used the same oQ4e target, 64K context limit, warmup and sampling parameters, with the N-gram table resident in memory. MTP used the head updated on December 7 and automatic draft depth. DFlash2 used a four-bit drafter with adaptive verification block size 4. At the same seed, Chinese went from 83.51 to 83.03 tokens/s, English from 76.66 to 87.35, and Python from 126.72 to 137.95. The Python prompt benefited from the drafter change alone. The eight-row Splash measurements were a separate backend and verification experiment.

I then kept full-row Splash, turned on High Thinking, and let stock Pi complete a Go tower-defense task and a Python lease-queue task. Both passed independent checks. Pi generated 20,763 tokens in 142.750 seconds from submission through acceptance, or **145.45 Pi tokens/s**, including time spent running tools. Those two tasks are the basis for my everyday figure of “about 145 TPS.” Calculating a speedup from my initial 50 tokens/s impression would take matching MTP runs on the same tasks with the same timer. [Token counts and timing for both tasks](figures/inference-audit.json)

In the engine log I watched two quantities. How many milliseconds did drafting, tree selection and verification take together? How many tokens did that cycle advance? At 25 milliseconds per cycle, four tokens yield 160 tokens/s and five yield 200. I tried working on both sides of that arithmetic.

## A Metal kernel for three and four input rows

Full-row verification submits eight rows, but the MoE router can give a particular expert just three or four. I collected 640 sets of expert routes from real prefixes. Tiles of these two sizes accounted for 17.97% of the 18,432 expert compute tiles. I wanted to see whether a specialized gate/up projection could amortize dequantization across the few input rows that actually reached an expert.

First the kernel has to locate those rows in the input.

```metal
device const bfloat *active[4];
for (uint row = 0; row < tile.rows; ++row)
    active[row] = input + ulong(input_row(row)) * K;
```

Here `row` indexes the rows assigned to this expert, `input_row(row)` finds the corresponding row in the eight-row input, and `K` is its width. With these pointers, a GPU thread can own one output column and apply the same dequantized weights to several inputs. Other routing sizes take the original path.

Writing the projection as `Y[m, N] = X[m, K] × W[K, N]` helped me see what removing a padded row could save. It removes some multiply-adds and may avoid reading some activations. The required output columns still traverse the same quantized weights and scales. The original kernel already reused weights across rows, and the routed input rows needn’t be contiguous. The change in bytes read from unified memory depends on access patterns and cache hits. I timed the whole layer in this replay. Attributing a difference to bandwidth would require memory-traffic counters.

I fixed the routes and gave both kernels identical inputs and test weights, in stock–candidate–candidate–stock order. Mean time for the complete MoE layer went from 0.2794 to 0.2835 milliseconds. Of roughly 5.746 million intermediate BF16 values in the affected calculation, 2,434 differed. Back on the real model, the two paths also produced different token sequences from the same short prefix. [Route and numerical replay](../pi-bench/replay_moe.py) · [Block timings](../data/moe-layer-times.csv)

These comparisons ran on battery in Automatic power mode. The candidate completed the Python queue twice. Its two Go projects passed their own tests, but both missed the same boundary condition in the independent check. A tower with zero cooldown should have been rejected. The fixed-work replay gave me no time saving, so I left the kernel in the experiments directory and moved on to the drafter. [Kernel comparison driver](../pi-bench/moe34_ab.py) · [Independent Go checks](../pi-bench/cases/beacon/acceptance.py)

## Fine-tuning DFlash2 on Pi continuations

A drafter working for Pi has to predict reasoning and tool arguments as well as code. I took six successful sessions from earlier Pi coding experiments covering four tasks, reconstructed their prefixes with the original High template and cut 33 segments. That gave me 12,110 prediction positions for training. Nearly half, 6,104, were reasoning tokens. I held out two other tasks for selecting the training epoch and kept the original Go and Python problems for the final test.

I trained on the M3 Max. I replayed the prefixes with oQ4e, saved the target’s scores for candidate tokens and used MLX to train a rank-8 LoRA on the output projection of the drafter’s last MLP. The two trainable matrices were 6,144 × 8 and 8 × 2,048, for 65,536 parameters. The two validation tasks selected the second epoch. I merged the update at 50% strength into a separate copy of the drafter. [LoRA training code](../pi-bench/draft_pi_lora.py) · [Corpus and parameter counts](figures/inference-audit.json)

For the same validation prefixes, I followed the drafter’s own top-scoring tokens until the first miss. Mean consecutive matches rose from 2.883 to 3.136. I then ran four complete tasks per version, plugged in and in High Power mode. Stock passed 3/4 in a total of 436.0 seconds. The fine-tuned draft passed 4/4 in 414.6 seconds. One stock Python repair hit the output limit and still failed. On the three pairs both versions completed, stock took 294.3 seconds and the tuned version took 351.8. This amount of training changed the draft’s behavior. I’d want more projects before predicting its effect on my daily workload. [All eight runs and their checks](../data/lora-pi-runs.csv)

## How to spend eight verification rows

Something else showed up during fine-tuning. The right token might already be in the drafter’s shortlist, yet the target never gets to see it because the tree doesn’t expand its parent. I started with a retrospective question. With the target’s actual continuation in hand, how far could an ideal tree selector, an *oracle*, have gone using the available candidates?

Across 3,122 cycles from the first four training tasks, the draft candidates and history-match chains left room for at least one more token in 1,870 cycles. In 857, the last accepted node was a leaf with no children left to verify. After the anchor, an eight-row tree has just seven rows to spend. Giving a parent another child covers uncertainty near the start. Extending an existing branch rewards a correct guess with another step. Either choice costs a row. [Cycle labeling](../pi-bench/selector_replay.py) · [Counts for the four tasks](figures/inference-audit.json)

![Two eight-row trees from one cycle. The stock tree keeps H under D and matches R–A–B. Moving that row to C under B extends the accepted path to R–A–B–C.](figures/03-verification-tree.en.png)

*Figure 3. One cycle from the lantern task. Letters replace the original tokens. The parent–child relationships and accepted paths come from the Metal replay. Both trees verify eight rows. Moving one row gains one draft token in this cycle. [Anonymized tree](figures/inference-audit.json)*

During inference the selector has no access to the true continuation. I expanded training to 16 tasks and fit a ranker with 19 coefficients on 7,052 verification cycles. Its inputs included draft probabilities, the gap between the top two candidates, confidence at the next position and matches in the existing text. On 428 fixed development cycles from the graph-planning and lantern tasks, I replayed both the stock tree and a ranker that could replace at most three rows. I computed an oracle bound on the same candidates using the known continuations. All counts below include the anchor. [Ranker fitting and replay](../pi-bench/branch_rerank.py) · [Metal tree selection](../pi-bench/branch_rerank.metal)

| Same 428 cycles | Total matching tokens | Tokens per cycle | Change from stock |
| --- | ---: | ---: | ---: |
| Stock eight-row tree | 1,776 | 4.150 | Baseline |
| Actual reranker, up to three replacements | 1,820 | 4.252 | +2.5% |
| Oracle, up to three replacements | 2,366 | 5.528 | +33.2% |

You can recompute the oracle row by row. Find the longest prefix of the known continuation reachable from the candidates, and cap it at the stock match length plus three. My early replay treated draft and history paths separately and counted 2,365 tokens. When I checked it again, cycle 183 could take one token the draft missed from a history match and then rejoin the draft candidates. That adds one token to the bound. Both bounds round to 33.2%. The actual ranker gained 105 tokens over 66 cycles and lost 61 over 41 cycles, a net gain of 44. These are fixed-prefix counts. An engine also spends time selecting and verifying the tree. [Anonymized replay rows](figures/tree-replay.csv) · [Oracle calculation](figures/check_oracle.py)

Next I let both versions generate freely from given prefixes. Pooled steady-state throughput on seven development prefixes went from 153.1 to 169.3 tokens/s. After freezing the parameters I took a separate reasoning prefix from each of the original Go and Python tasks. Pooled throughput there went from 121.3 to 120.4. Across the nine prefixes, five produced different token sequences between versions. I could reproduce each version’s own output. The numerical cause of the first divergence is still open.

## Letting Pi finish the projects

Finally I put the reranker back behind Pi. The Go task asked for tower-defense replay with backward compatibility for an existing CLI. Its independent checks covered 83 battle replays and 14 invalid inputs. The Python task asked for a cross-process lease queue. Its checker claimed a job in one CLI process and acknowledged it in another using the lease. [Python lease checks](../pi-bench/cases/leases/acceptance.py)

Both arms ran the same Splash test binary and stock drafter. The rerank arm substituted the Metal shader that selects the tree. Both started from identical prompts and starter files and ran twice per task in interleaved order, plugged in on High Power, with temperature 0 and one request at a time. Timing started after model readiness and ended after the project tests and independent checks. Pi was allowed one repair.

![All four runs per arm passed. Pooled decode throughput increased from 154.5 to 203.8 tokens/s, Pi output from 47,196 to 119,434 tokens, and total time through acceptance from 344.3 to 678.4 seconds.](figures/04-task-cost.en.png)

*Figure 4. Two rounds per task and version. The left panel pools engine tokens over decode seconds. The middle sums Pi output. The right times the work through independent acceptance. Cold model loading was measured separately. [Per-run CSV](qwen4-pi-runs.csv) · [Plotting code](figures/draw_inference.py)*

All eight runs passed. Engine logs put pooled decode throughput at 154.5 tokens/s for stock and 203.8 for the reranker. On Python the reranker generated about three thousand fewer tokens and finished 21.4 seconds earlier across the two runs. Each of the two reranked Go runs hit the 32,000-token limit on one response and then triggered context compaction. Pi’s output count in the figure includes reasoning, answer text and tool arguments. The two compactions generated another 2,788 tokens visible only to the engine. Their time is included in the wall clock.

My everyday setup now starts official Splash 1.7.8 from oMLX.app, with the stock DFlash2 drafter, High Thinking and a 64K window. That’s fast enough to leave Pi in my terminal and write code with it. After a few sessions I found myself thinking about different questions. How do I pick up the source file I was reading yesterday? If an experiment stops halfway through, how do I find out what actually made it to disk? For the next set of experiments I moved up to Pi. [Customizing Pi for Local LLMs](02-customizing-pi-for-local-llms.en.md)
