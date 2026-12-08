# Using pi-qwen

**English** · [简体中文](README.md)

`pi-qwen` is a separate entry point for Pi. From this repository’s root, add the launcher directory to the current shell’s PATH, then switch to your own project. The regular `pi` command remains available for comparisons.

```sh
export PATH="$PWD/pi-harness:$PATH"
pi-qwen --help
pi-qwen compare blog/qwen4-pi-runs.csv --baseline stock --candidate rerank
pi-qwen code --file pi-harness/compare.py --body pairing
```

The last two commands use Python alone. `compare` emits JSON by default, and `--brief` gives a short Chinese summary. Interactive use requires Pi and a local oMLX service. The study used Pi 0.73.0, provider `omlx` and model ID `Qwen4-35B-A3B-oQ4e-Splash`. Register that model with your local OpenAI-compatible oMLX endpoint and run `pi-qwen`. The launcher requests High Thinking for the target model. Inside Pi, `/worklog` displays observed operations on the active branch and `/work-note` followed by text records a next step. [Client capability fix](client-high.ts) · [Worklog](worklog.ts)

| Entry point | Use |
| --- | --- |
| `pi-qwen` | Everyday sessions with native tools and a manual worklog. |
| `pi-qwen --repo-tools` | Offer the model source and symbol lookup. |
| `pi-qwen --bench-tool` | Offer the model paired benchmark statistics. |
| `pi-qwen --context-hints` | Reproduce the automatic-hint candidate. It can attach symbol locations to explicit source questions and a branch log to a matching continuation prompt. |

Put these profile flags before Pi options and the prompt. Inside a Pi session, `!!pi-qwen compare …` displays the result locally. A single exclamation mark also makes the result available to the model.

## Run a task with an independent check

In your project, choose a command that checks the requested artifact. This example assumes the existing Python tests cover the requested behavior.

```sh
pi-qwen run --task 'Fix the failing project tests and preserve the public interface.' \
  --tries 3 --minutes 20 -- python3 -m unittest discover
```

The runner records the task, working directory, check exit status and diagnostic. After an interruption, run `pi-qwen run --resume RUN_ID` in the same project. The terminal prints the run ID. On resume, the checker examines the files already on disk before deciding whether to call the model again. Optionally enable `--guard-writes` to check early after repeated identical writes and, if attempts remain, start a fresh repair from the diagnostic. The runner uses the user state directory for task state and local sessions. Set `PI_LOCAL_STATE` to use a dedicated experiment directory. [Runner](verified_run.py) · [Recovery experiment](../blog/02-customizing-pi-for-local-llms.en.md)

[Series home](../README.en.md) · [Reproduce the paired evaluations](../REPRODUCING.en.md)
