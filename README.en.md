# Local LLM Engineering on Apple Silicon

**English** · [简体中文](README.md)

An empirical study of local LLM inference optimization and agent harness engineering on Apple Silicon. I started with a 64 GB M3 Max and one question about Qwen4 in my terminal. How fast could it run a single session? Once I could use it comfortably in Pi, I wanted to know how often it could finish a project I could actually check.

![Total seconds through independent acceptance. Stock tree 344.3, reranker 678.4. Stock Pi 857.6, automatic hints 966.1.](blog/figures/series-performance.en.png)

*Two separate comparisons on the same Mac. On the left, each tree policy ran the Go and Python projects twice. On the right, each Pi profile ran eleven tasks twice. Both arms of each comparison passed every run. Cold model loading was timed separately. [Inference runs](blog/qwen4-pi-runs.csv) · [Harness runs](pi-harness/evaluation/results/runs.json)*

## Articles

| | Article | What I tried |
| --- | --- | --- |
| Part I | [Optimizing Qwen4 Inference on M3 Max](blog/01-qwen4-inference-on-m3-max.en.md) | Native MTP, DFlash2 and Splash, followed by a three/four-row Metal kernel, draft fine-tuning and verification-tree reranking. The last comparison runs the same Go and Python projects through Pi. |
| Part II | [Customizing Pi for Local LLMs](blog/02-customizing-pi-for-local-llms.en.md) | Four everyday sessions informed the design. Paired experiments tested local statistics, source lookup, automatic hints and recovery from an interrupted task, a repeated write and a nearly full context window. |

Both articles use a 16-core CPU, 40-core GPU M3 Max with 64 GB of unified memory. Part I changes the inference configuration. Part II keeps oQ4e, official Splash 1.7.8, stock DFlash2 and High Thinking fixed while changing the harness.

## Check the results on your own computer

From the repository root, run this with Python 3.10 or later.

```sh
python3 -B reproduce.py
```

The default check uses the Python standard library. It recalculates the short-request comparisons, MoE routing counts, 428 verification-tree cycles and paired task results, then launches both graders on each of four saved ledger projects. You can do this on a machine without a GPU or model weights. The guide also gives the steps for a new on-device run. [Reproduction guide](REPRODUCING.en.md)

## Code and evidence

| Experiment | Materials |
| --- | --- |
| MTP, DFlash2 and verifier settings | [Streaming benchmark](qwen4_bench.py) · [Short-request measurements](blog/figures/short-runs.csv) · [Plotting code](blog/figures/draw_inference.py) |
| Metal, LoRA and tree selection | [Routes and numerical observations](data/) · [Splash patches](pi-bench/patches/) · [Anonymized tree replay](blog/figures/tree-replay.csv) |
| Coding tasks and acceptance | [Ten synthetic projects and their graders](pi-bench/cases/) · [Paired Go/Python measurements](blog/qwen4-pi-runs.csv) · [Four repair artifacts](data/repair-artifacts/) |
| Using or evaluating the Pi profile | [Launcher and usage guide](pi-harness/README.en.md) · [Paired evaluation driver](pi-harness/evaluation/replay.py) · [118 measured harness runs](pi-harness/evaluation/results/runs.json) |

Everyday sessions contribute aggregate counts only. The public prompts, starter projects and ledger artifacts come from deliberately constructed experiments. [Sample provenance](pi-harness/evaluation/results/usage.json)

The original software uses Apache-2.0. The articles, figures, data and upstream materials have separate terms. [License](LICENSE) · [Scope and third-party notices](LICENSING.md)
