# Reproducing the experiments

**English** · [简体中文](REPRODUCING.md)

Start with the first section to check the published measurements. The on-device sections farther down use a local model, compile Metal or train a drafter. Run commands from the repository root. The on-device examples write under the Git-ignored `reproduction-output/` directory unless otherwise noted.

## Recalculate the published results

```sh
python3 -B reproduce.py
./pi-harness/pi-qwen compare blog/qwen4-pi-runs.csv --baseline stock --candidate rerank --brief
python3 -B blog/figures/check_oracle.py
```

The first and third commands work with the Python standard library alone. The comparison subcommand reads the same CSV as Part I. Omit `--brief` to see the structured JSON fields in place of the short Chinese terminal summary.

| Question | Inputs | Expected observation |
| --- | --- | --- |
| How many expert tiles have three or four rows? | [640 route sets](data/moe-routes.txt) · [160 block timings](data/moe-layer-times.csv) | Of 18,432 tiles, 2,026 have three rows and 1,286 have four. The original replay measured 0.2794 / 0.2835 ms per layer. |
| Does draft fine-tuning help on complete tasks? | [Eight LoRA comparison runs](data/lora-pi-runs.csv) · [Fixed-prefix validation](data/lora-validation.json) | Stock passed 3/4 and LoRA 4/4. On the three pairs that both passed, totals were 294.3 / 351.8 seconds. |
| How much room does the tree oracle find? | [428 cycles](blog/figures/tree-replay.csv) · [Early-task counts and illustrated tree](blog/figures/inference-audit.json) | Stock 1,776 tokens, actual reranking 1,820. The two oracle calculations give 2,365 and 2,366, including the anchor. |
| How do free decoding and complete tasks compare? | [Free continuations from fixed prefixes](data/branch-free-decode.json) · [Eight Pi runs](blog/qwen4-pi-runs.csv) | Both arms passed 4/4. Pooled engine decode was 154.5 / 203.8 tokens/s. Total time through acceptance was 344.3 / 678.4 seconds. |
| How long did the Pi profiles take? | [118 measured runs](pi-harness/evaluation/results/runs.json) · [Grouped summaries](pi-harness/evaluation/results/summary.json) | The 22 main pairs took 857.6 / 966.1 seconds. The separate three everyday-profile pairs took 79.8 / 80.7 seconds. |
| Did the saved repairs satisfy both checks? | [Four ledger projects](data/repair-artifacts/) · [Independent check](pi-bench/cases/ledger/acceptance.py) · [Historical timings](pi-harness/evaluation/results/recovery.json) | All four pass their project tests. Both same-session repairs fail the independent CLI check and both fresh-session repairs pass. |

`reproduce.py` rebuilds the main and everyday summaries from individual measurements and compares them with the saved grouped results. It reruns both graders on temporary copies of the ledger projects. The 99.2, 54.7 and 55.2 seconds printed alongside those checks are the original agent times.

### Reading the measurements

- `wall_s` measures task submission through acceptance, including tools and the one permitted repair. Cold loading is recorded separately as `load_s`. The short-request client measures decoding after the first output.
- Pi’s `tokens` are client-side counts. Pooled decode throughput is `sum(decode_tokens) / sum(decode_s)`. End-to-end Pi throughput is `sum(tokens) / sum(wall_s)`. Output limits and compaction can cause the client and engine totals to differ.
- Relative times pair the same task and round. Total time for all runs includes failures. The jointly passing subset is reported separately. Fixed-tree replays share a prefix. The retrospective oracle can use the known continuation.
- The four everyday sessions contribute aggregate counts only. The 99 earlier performance runs and the 118 harness runs were collected for different studies. The 44 main-comparison runs are part of the 118. Select a group by `round` and `variant`. [Sample counts](pi-harness/evaluation/results/usage.json) · [Evaluation methods, in Chinese](pi-harness/evaluation/METHODS.md)

## Redraw the figures

Matplotlib renders the four inference figures, the per-task harness chart and the two-panel README chart. The per-task chart averages the two rounds for each task and profile, giving eleven pairs of points from 44 measurements. The English plots use DejaVu Sans. For Chinese, omit `--lang en` and provide a Chinese sans-serif font via `QWEN_FIGURE_FONT` if needed.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install matplotlib
python -B blog/figures/draw_inference.py --lang en
python -B blog/figures/draw_harness.py --lang en
python -B blog/figures/draw_overview.py --lang en
```

The harness architecture diagram is supplied as Mermaid source for both languages. With Mermaid CLI and Chromium installed, the following renders the English version. Font and renderer versions can affect layout. [English diagram source](blog/figures/pi-harness.en.mmd) · [Chinese diagram source](blog/figures/pi-harness.mmd)

```sh
mmdc -i blog/figures/pi-harness.en.mmd -o blog/figures/pi-harness.en.png -b white -s 2
```

## Run paired Pi tasks on a Mac

The recorded machine was a 16-core CPU, 40-core GPU M3 Max with 64 GB of unified memory running macOS 27.0.1. Pi 0.73.0 called official Splash 1.7.8 through oMLX 0.8.6rc1. The harness experiments used oQ4e, stock RadixArk DFlash2, High Thinking, a 65,536-token context limit, INT8 KV cache, eight-row full verification, and a single inference lane. The N-gram table and expert weights were resident in memory. The main Pi comparison used temperature 0 and High Power on AC. The older three/four-row kernel comparison in Part I ran on battery in Automatic mode. [Recorded environment](pi-harness/evaluation/results/environment.json) · [Target model](https://huggingface.co/mlx-community/Qwen4-35B-A3B-oQ4e-mtp) · [Draft model](https://huggingface.co/RadixArk/Qwen4-35B-A3B-Dflash2) · [oMLX integration](https://github.com/jundot/omlx/blob/v0.8.6rc1/docs/Splash.md)

Register the local model and drafter in oMLX. In Pi, use provider `omlx` and model ID `Qwen4-35B-A3B-oQ4e-Splash`. Start your usual oMLX instance with its management API reachable and unload any resident model first. The paired runner reads the installed model locations, starts a separate loopback instance with temporary authentication and separate caches, and requires a new output directory for each run. For nonstandard installations the overrides are `OMLX_SETTINGS`, `OMLX_PORT`, `OMLX_CLI`, `SPLASH_RELEASE_DIR` and `PI_CODING_AGENT_DIR`. The last directory should contain Pi’s local `models.json` and `settings.json`.

```sh
# Smoke test: one Chinese conceptual question per arm
python3 -B pi-harness/evaluation/replay.py concept \
  --profile study --rounds 1 --minutes 5 --output reproduction-output/smoke

# Main eleven tasks, reversing profiles and task order in round two
python3 -B pi-harness/evaluation/replay.py \
  beacon perfhold pack8 resumehold claim leases packaging concept tracehold vectorhold scaling \
  --profile study --rounds 2 --minutes 120 --output reproduction-output/main

# Final everyday profile, reported separately
python3 -B pi-harness/evaluation/replay.py concept resumehold packaging \
  --profile daily --rounds 1 --minutes 25 --output reproduction-output/daily
```

The study candidate starts through `pi-qwen --context-hints`. The daily candidate uses the final everyday launcher. In `runs.json`, check `passed` for acceptance, `all_high` for actual reasoning effort, `fixed_runtime` for the inference settings and `aligned` for token accounting. Source-reading tasks compare the local source fingerprints to those recorded in the study. The complete main set uses the macOS toolchain, Go, a C++ compiler and `rsvg-convert`. Check `public-source-audit.json` when using another version of the installed public sources. The fixtures retain the original prompts so language and tokenization stay consistent with the measured workloads. [Task and check generator](pi-harness/evaluation/lab/build_cases.py) · [Pair integrity](pi-harness/evaluation/results/pair-integrity.json) · [Scoring rubric](pi-harness/evaluation/blind-rubric.md) · [Blind ratings for eight artifacts](pi-harness/evaluation/results/blind-ratings.json)

These commands test the tools, branch-aware records and recovery. With the Pi CLI installed, the Python RPC test uses the real client against a temporary local test server. That test is marked skipped when the CLI is unavailable.

```sh
python3 -B -m unittest discover -s pi-harness/tests
node --test pi-harness/tests/progress.test.mjs
```

## Run the inference experiments in Part I

**Short requests.** In oMLX select the backend and draft settings, then set `MODEL_ID` to the model ID exposed by that configuration. The three prompts have 81, 82 and 83 input tokens. This comparison disables thinking and requests 512 output tokens with temperature 1, top-p 0.95 and top-k 20. Native MTP with automatic depth was measured at seed 42. Native DFlash2 with adaptive block size 4, Splash auto and Splash full-row verification were each measured at seeds 42, 73 and 127. [Thirty individual requests](blog/figures/short-runs.csv)

```sh
python3 -B qwen4_bench.py --model "$MODEL_ID" --label omlx_mtp --seed 42 --warmup
# Switch the oMLX settings first. Set PROFILE and MODEL_ID to match the selected arm.
for seed in 42 73 127; do
  python3 -B qwen4_bench.py --model "$MODEL_ID" --label "$PROFILE" --seed "$seed" --warmup
done
```

**Three/four-row Metal kernel.** Apply the patch to an isolated source checkout of Splash 1.7.8. The tag resolves to `5c70870d77156074615081e173eecc09db3fee31`. Use an Xcode and Metal toolchain supported by that release. The driver replays identical expert routes in stock–candidate–candidate–stock order and compares the final BF16 outputs bit by bit. [Tagged upstream source](https://github.com/incoai/splash/tree/1.7.8) · [Patches and upstream notices](pi-bench/patches/)

```sh
mkdir -p reproduction-output
git clone --branch 1.7.8 --depth 1 https://github.com/incoai/splash.git reproduction-output/splash-moe
export SPLASH_CHECKOUT="$PWD/reproduction-output/splash-moe"
git -C "$SPLASH_CHECKOUT" apply "$PWD/pi-bench/patches/moe34.patch"
make -C "$SPLASH_CHECKOUT" build/engine-tests/gguf-moe-benchmark build/splash.metallib
python3 -B pi-bench/replay_moe.py "$SPLASH_CHECKOUT" --csv reproduction-output/moe.csv
```

The published replay found 2,434 differing BF16 values out of 5,745,664. Clock rates, load and power mode affect the time per layer. The separate full-task kernel driver temporarily switches the Splash configuration of the oMLX instance it targets. Use the route replay above for the numerical check alone. [Full-task driver](pi-bench/moe34_ab.py) · [Eight recorded runs](data/moe-pi-runs.csv)

**Verification tree.** The standard-library command in the first section recalculates the 428-cycle oracle. To exercise the policy on hardware, generate the shader from the 19 published coefficients and run the eight paired Pi coding trials with the frozen policy. Use a separate 1.7.8 checkout for this experiment.

```sh
git clone --branch 1.7.8 --depth 1 https://github.com/incoai/splash.git reproduction-output/splash-tree
export SPLASH_CHECKOUT="$PWD/reproduction-output/splash-tree"
git -C "$SPLASH_CHECKOUT" apply "$PWD/pi-bench/patches/teacher-trace.patch"
make -C "$SPLASH_CHECKOUT" build/engine-tests/teacher-logits build/splash.metallib
study="$PWD/reproduction-output/branch-study"
mkdir -p "$study"
cp data/branch-weights.json "$study/weights.json"
python3 -B pi-bench/branch_rerank_build.py "$SPLASH_CHECKOUT" "$study"
python3 -B pi-bench/rerank_pi.py "$SPLASH_CHECKOUT" "$study"
```

The final command runs stock and reranking with one test binary. It checks the shader fingerprint, stock draft, active shader and temperature 0. Its separate oMLX instance shares the machine’s physical memory, so keep the daily model unloaded during measurement. [Frozen policy and trial order](data/branch-policy.json) · [Fitting and fixed-state replay](pi-bench/branch_rerank.py) · [Free-decode comparison](pi-bench/branch_rerank_live.py)

**LoRA and collecting new data.** The original dataset takes reasoning and answer positions from six Pi sessions across four synthetic tasks. Two separate tasks select the checkpoint. Go and Python are reserved for end-to-end evaluation. The release includes the split, shapes and counts, development metrics and complete-task timings. The original sessions, reconstructible token IDs, hidden states and training checkpoints stayed on the collection machine. Recreating the exact original adapter would require those inputs. To collect and train on a new sample, use the following procedure. [Split](data/training-split.json) · [Shapes and counts](blog/figures/inference-audit.json) · [Validation metrics](data/lora-validation.json) · [Complete-task timings](data/lora-pi-runs.csv)

1. Run your tasks through the Pi collector with `--label` and `--cases`. Set `PI_BENCH_DATA` to your experiment directory. In a separate `corpus` directory, list the chosen tasks and labels in `design.json` using the published split as a template. The collector runs full tasks and leaves local sessions and workspaces. [Collector](pi-bench/run.py) · [Split format](data/training-split.json)
2. Prepare the build with `teacher-trace.patch`, an official model assembly directory `ASSEMBLY` containing `model.json` and `draft/`, and the original oQ4e directory `QWEN_MLX_DIR` with its tokenizer, weight index and projection configuration. Install compatible versions of `transformers`, `mlx` and `numpy`. Fitting the branch ranker also uses `scipy`.
3. Set the path variables to your own directories. Export `QWEN_MLX_DIR` and `SPLASH_CHECKOUT`, then run the following on macOS. The teacher replay, MLX training and draft merging all run locally.

```sh
export QWEN_MLX_DIR SPLASH_CHECKOUT
printf '%s\n' "$ASSEMBLY" > "$corpus/stock-assembly.txt"
python3 -B pi-bench/draft_pi_data.py "$corpus" --history "$PI_BENCH_DATA" --tokenizer "$QWEN_MLX_DIR"
python3 -B pi-bench/draft_pi_data.py "$corpus" --assembly "$ASSEMBLY" --destination "$corpus/stock-blocks"
python3 -B pi-bench/draft_pi_lora.py "$corpus" --parity-only
python3 -B pi-bench/draft_pi_lora.py "$corpus" --epochs 2
python3 -B pi-bench/draft_pi_variant.py "$corpus"
for blend in 0.5 1; do
  python3 -B pi-bench/draft_pi_data.py "$corpus" --group validation \
    --assembly "$(cat "$corpus/assembly-x$blend.txt")" --destination "$corpus/native-x$blend"
done
python3 -B pi-bench/draft_pi_variant.py "$corpus" --select
```

The original two-task validation selected epoch two of the rank-8 adapter and a 50% merge. Reruns select weights using their own validation sample. Newly collected sessions, assembly paths, requests and logs are local experiment outputs. The distributed measurements, synthetic workspaces and anonymized match indicators are enough for the offline checks above.

[Back to the series](README.en.md)
