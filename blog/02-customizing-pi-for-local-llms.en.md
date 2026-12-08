# Customizing Pi for Local LLMs

*[Local LLM Engineering on Apple Silicon](../README.en.md) · Part II · [中文版](02-customizing-pi-for-local-llms.md)*

Once Qwen4 was running well, I wanted to leave Pi in my terminal. Some days I’d use it to read source code or check an experiment. Occasionally I’d give it a job that would run while I was away. Those uses ask different things of an assistant. When reading code, I want to see the line it’s citing. When checking an experiment, I want to know whether it counted the failures. When I come back to an unattended job, I want to know what’s on disk and which check still fails.

There’s room to address all three in the layer around the model. Pi manages the conversation, exposes tools and feeds their results back into the next turn. I use *harness* here to include the programs that launch Pi, save task state and check the artifacts it produces. I kept the inference setup fixed throughout this work. It was the same 64 GB M3 Max, oQ4e target, official Splash 1.7.8 and stock DFlash2 drafter, with High Thinking, a 65,536-token window, INT8 KV cache and all eight verification rows. [The inference setup in Part I](01-qwen4-inference-on-m3-max.en.md)

## What I actually used Pi for

I started with the records in my everyday Pi session directory. There were only four sessions and ten user messages. Seven messages were eight characters or shorter. The work I could identify included iterating on an interactive piece and drawing an SVG. Two sessions recorded successful file writes. I couldn’t identify an independent test command in any of the four. That was enough to remind me to handle short messages and follow-up turns well. Estimating the relative share of research, source reading and programming would take a larger sample.

I also had 99 Pi runs I had deliberately started for the earlier inference experiments. Taking the most recent High session for each of 21 tasks yielded 218 model requests and 231 tool calls. In 170 assistant turns, the model called just one tool. This gave me two questions I could test. How many model turns does an operation need once I can express it as a program? After an interruption, which facts are already available in the session and the files?

Local inference has no per-token bill, but my Mac serves one request at a time. A few thousand extra reasoning tokens occupy the GPU and postpone the next tool call. I didn’t know how this Qwen4-35B-A3B would react to an extra handoff note. It might use the clue to continue, or it might spend time working through something it had already done. Away from my desk, I still need it to write the implementation, test it and leave usable files. If it keeps trying the same step, I want to be able to tell whether anything on disk has changed. A program can determine which samples form a pair and which test failed. I’d rather spend model time interpreting a difference or deciding what to try next.

## Starting with a separate launcher

I was using Pi 0.73.0. Its extensions can register models, tools and slash commands for the current process and inspect tool results along the active session branch. I added a `pi-qwen` entry point so I could still run plain `pi` as the baseline. The first change was small, but it cleared up what the experiment was actually measuring. [Pi extensions](https://docs.pi.dev/latest/extensions)

For the very same model, stock Pi displayed thinking as Off while Splash consistently logged High. My local model entry declared `reasoning: false`, and the server-side template enabled High by default. The launcher corrects that one capability declaration in the running client. Pi can then display High and send `reasoning_effort=high` explicitly. I still checked the engine logs for every measured request in both arms. [Client capability fix](../pi-harness/client-high.ts)

![pi-qwen sends interactive sessions through the native Pi loop. The compare and code commands read files directly. The run command checks the workspace after Pi returns and can start a repair with the diagnostic.](figures/pi-harness.en.png)

*Figure 1. Three paths through one launcher. In an ordinary session Pi calls local Qwen4 and executes its tools. The compare and code commands return in the terminal. With run, a separate process checks the current files after Pi returns. [Launcher](../pi-harness/pi-qwen) · [Pi 0.73.0 agent loop](https://github.com/earendil-works/pi/blob/v0.73.0/packages/agent/src/agent-loop.ts) · [Diagram source](figures/pi-harness.en.mmd)*

## Making experiment statistics a command

I kept asking a question while writing Part I. Two configurations ran the same task. How much did their times differ, and how many runs actually passed? The calculation needs to pair the task and round, count one-sided failures and missing pairs, and report the subset that passed on both sides. When decode time is available, pooled throughput is total decode tokens divided by total decode seconds for the same observations. Once I had those rules in a program, I could start Pi in the directory containing Part I’s CSV and recompute its eight runs directly. [Input CSV](qwen4-pi-runs.csv)

```text
!!pi-qwen compare qwen4-pi-runs.csv --baseline stock --candidate rerank --brief
```

The required columns are `case,round,variant,passed,wall_s`. Two exclamation marks tell Pi to execute the command locally and display the result in the terminal, outside the next model context. One exclamation mark includes the result when I want to ask the model what it means. [Paired comparison code](../pi-harness/compare.py)

I tried this on two tables, asking for eight independently checkable statistics from each. Stock Pi took 9.4 and 9.7 seconds on the first table and 13.1 and 13.2 seconds on the second. I ran the deterministic command 15 times per table. Median times including writing and checking the result were 0.077 and 0.073 seconds. Typing the command into an actual Pi terminal also produced the correct summary and added zero model replies. I now run the arithmetic first and ask the model about the differences that merit an explanation. [Individual timings and terminal checks](../pi-harness/evaluation/results/client-and-utilities.json)

Aider’s repo map gave me another idea. It selects relevant classes, functions and signatures to give the model a place to start reading. On a small project I tried putting the source directly into the prompt. For a ledger task this reduced tool calls from 13 to 7, but time went from 35.0 to 58.9 seconds. [Aider’s repository map](https://aider.chat/docs/repomap.html)

What I usually want is the range of lines defining a particular method. I added AST lookup for Python symbols and kept text matches with line numbers for other languages. For example, in a directory containing the relevant Python source files I can run this command.

```sh
pi-qwen code --body --refs TopologicalSorter.get_ready
```

On 15 known declarations, structured lookup found all 15 with a median time of about 0.41 seconds. Plain `rg` took about 0.14 seconds and also found them all in its full output. Twelve were visible in the first 20 lines. I still use `rg` for a string search. The dedicated command helps when I want a method’s full definition and line numbers to hand to the model. In a trial reading the whole Go source tree, both profiles answered correctly and the personal profile never invoked the extra tool. I made it opt-in with `--repo-tools`. [Source lookup implementation](../pi-harness/code_view.py)

## Where the state of a long task lives

Pi records a session as a tree. After a fork or rollback, scanning the entire log from the beginning can mistake work on another branch for progress on this one. My `/worklog` traverses only `ctx.sessionManager.getBranch()`. It reports successful file writes, the last recognizable check result, and calls without a matching completion record. With `/work-note` I can leave the next step on the current branch. Both commands work with Pi’s native session records. [Worklog extension](../pi-harness/worklog.ts)

A separate process decides whether the files meet the requirements. For a task with a concrete test, I can launch Pi like this.

```sh
pi-qwen run --task 'Fix cross-process lease renewal in the queue and add regression tests' \
  --tries 3 --minutes 45 -- python3 -m unittest discover -s tests
```

The command after the double dash is the project’s acceptance check. The runner saves the original task, session location and remaining attempts. After Pi exits, it runs the check on the current files and gives the session the actual diagnostic. Resuming an interrupted run by its ID checks the files again. If they already pass, the runner can finish immediately. In a matrix-transpose experiment I stopped Pi after it wrote the first C++ source file. The first check on resume found incomplete work. Pi continued the original session and all 60 results eventually passed. The two stretches of work took 56.0 seconds in total, with another 10.5 seconds for the initial model load. [Resumable runner](../pi-harness/verified_run.py)

### Writing the same file 99 times

In a ledger development experiment I added a few generic reminders to act, verify and answer briefly. Pi then spent 99 consecutive turns writing identical content to the same file. The tool reported success every time. The turns after the fourth write alone generated 46,645 tokens. I found no run of four such writes in the four everyday sessions or the 96 historical experiments I could replay. If I wanted it to recover from this failure, how much of that history should I carry forward? [Repeated writes and recovery records](../pi-harness/evaluation/results/recovery.json)

I reconstructed an early point in the loop and restored the same workspace for four repair attempts. Initially the project tests and the independent checks both failed. The independent test showed that a conflicting transaction appeared on line 4 of the input, while the ledger CLI reported line 1. Both arms got the original task, the actual failing diagnostic and identical files. One continued a session prefix of 41 events. The other started a fresh session. Their first requests contained 14,254 and 5,810 tokens respectively. Timing below runs from submission of the repair through the repeated checks. Pi had about 100 seconds, with cold loading timed separately. [Independent ledger checks](../pi-bench/cases/ledger/acceptance.py)

| Repair from the same checkpoint | Round 1 | Round 2 |
| --- | --- | --- |
| Continue the original session | 99.2 s, timeout, only project tests passed | 99.2 s, timeout, only project tests passed |
| Fresh session with the task, files and diagnostic | 54.7 s, both checks passed | 55.2 s, both checks passed |

In round one the two diagnostics differed only in the duration printed by the test program. In round two I reversed the order and the diagnostics were byte-for-byte identical. I later reran both checks on all four saved projects. The original-session repairs still failed the CLI check both times. This experiment covers one failure, and dropping the earlier steps also shortened the input. Separating those effects would take another comparison. The runner stores the task and acceptance command in `state.json` and keeps session history separately as JSONL. That lets the transpose task resume its original session and the ledger task pick up the same files in a fresh one. [Four saved projects](../data/repair-artifacts/) · [Independent check](../pi-bench/cases/ledger/acceptance.py)

For daily use, an ordinary failure still sends the diagnostic back to the same session. If I explicitly enable `pi-qwen run --guard-writes`, the runner checks early after four consecutive turns that each contain just one successful `write` with identical path and content. If that check fails and attempts remain, it preserves the old session and starts a fresh repair. I tested the installed launcher separately from the reconstructed checkpoint. The first check failed, the fresh session repaired the project, and the run passed in 90.9 seconds. [Write detection](../pi-harness/stall.mjs) · [Recovery logic](../pi-harness/verified_run.py)

## Running the profiles on eleven different tasks

I froze one personal configuration for the main comparison. Along with fixing the High display, it attached symbol locations to explicit source questions and a branch worklog to a bare “continue” message. The eleven tasks included a Go regression, cross-process leases in Python, grouped quantization in C++, reading public source code, analyzing an OpenMP experiment, a conceptual question in Chinese and creating an SVG. Go and Python were the tasks from Part I. I used different development tasks while designing the tools.

I ran each task twice per profile. The second round reversed both the order of profiles and the task order. Each pair got the same starter files, prompt and acceptance checks, with one inference request at a time. I timed submission through independent acceptance, including tool execution and one permitted repair. Cold loading was measured separately. I verified High in the engine for all 44 runs. Stock Pi and the candidate each passed 22/22 on the first attempt. Across both rounds stock took 857.6 seconds and the candidate took 966.1. [Paired and per-task results](../pi-harness/evaluation/results/summary.json)

![Mean seconds over two rounds for stock Pi and the automatic-hint candidate on eleven tasks. Most points are close. The clock-wrap continuation rose from 45.8 to 93.2 seconds.](pi-task-times.en.png)

*Figure 2. Open circles show stock Pi and filled diamonds show the automatic-hint candidate. [Plotting code](figures/draw_harness.py)*

One task implemented part of a wrapping-clock calculation and then resumed it in a separate process. It accounted for 94.8 seconds of the 108.5-second difference. Looking at one round, both profiles made four requests and emitted exactly 1,824 tokens in the first phase. In phase two, appending the worklog to “continue” raised the input only from 7,536 to 7,565 tokens. Subsequent output went from 3,872 to 10,433. Both implementations passed. Most of the extra wait on this task came from the path the model took after reading the prompt.

I kept the manual worklog and moved automatic hints behind `--context-hints`. I tested the final everyday launcher in three separate pairs. Stock and the everyday profile each passed 3/3, taking 79.8 and 80.7 seconds respectively. The reasoning, answers and tool arguments matched in all three pairs. I report these follow-up measurements separately from the original 22 pairs because I chose this configuration after seeing the main results. [Pair integrity in the main comparison](../pi-harness/evaluation/results/pair-integrity.json) · [Everyday-profile checks](../pi-harness/evaluation/results/client-and-utilities.json)

## What survives a nearly full context window?

The closest test to leaving Pi alone for a long job was a stress case that read 895 experiment records in batches. Both profiles went through three context compactions. Stock reached a maximum input of 65,530 tokens and the personal candidate 64,081. Both copies of `NOTES.md` correctly recorded the four selected rows, including their IDs, values and acceptance status. Both Pi processes exited with code 0. When the external check went looking for the requested `result.json`, both workspaces were missing it. [Context-pressure measurements](../pi-harness/evaluation/results/context-pressure.json)

I started two fresh everyday Pi sessions from the same notes left by the candidate. Explicitly asking it to read the notes and finish the pending work took 12.7 seconds. A bare “continue” took 10.7. Both wrote a file that passed the original check. These are additional times after complete notes already existed. The two original runs remain failures in the results.

## What I kept for daily use

| Design choice | What I saw on this machine |
| --- | --- |
| Keep hints opt-in and look up progress when needed | Stock and the automatic-context candidate both passed 22/22. The candidate took 12.7% longer in total, mainly during the clock-wrap continuation. |
| Give exact statistics to a program | Fifteen runs per table gave medians of 0.077 and 0.073 seconds. Using `!!` at the Pi terminal added zero model replies. |
| Check the deliverable independently | Both near-64K runs exited with code 0. Both workspaces were missing the requested result file. |
| Make progress readable from disk | Notes retained the four selected results from 895 records. Two fresh sessions used them to produce files that passed. |
| Enable specialized tools when the task calls for them | Both versions answered the Go source question. The one offered the extra lookup tool used only the native tools. |
| Keep plain `pi` as a baseline | After I removed automatic hints from the default, both arms passed 3/3 in the separate follow-up. Stock took 79.8 seconds and the everyday launcher took 80.7. |

This is how I use the launcher now. Short questions go straight to the model. When I have an experiment table, I run the local comparison first. Before I step away, I write down the expected artifact and the acceptance command so the next launch can judge the files already there. Open-ended research is the harder case. When there’s no single correct answer, what should a session leave behind so the next one can tell which hypotheses have been tested and what evidence is still missing? That’s the next question I’d like this harness to help with. [Launcher and usage guide](../pi-harness/README.en.md)
