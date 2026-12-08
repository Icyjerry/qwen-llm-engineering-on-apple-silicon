# 使用 pi-qwen

**简体中文** · [English](README.en.md)

`pi-qwen` 是 Pi 的可选入口。可以把本目录临时加入当前 shell 的 PATH，再切换到自己的项目。原生 `pi` 命令仍可单独启动。

```sh
# 在本仓库根目录执行
export PATH="$PWD/pi-harness:$PATH"
pi-qwen --help
pi-qwen compare blog/qwen4-pi-runs.csv --baseline stock --candidate rerank --brief
pi-qwen code --file pi-harness/compare.py --body pairing
```

后两条命令只需 Python。交互模式需要 Pi CLI 与本地 oMLX。实验使用 Pi 0.73.0，provider 名为 `omlx`，模型 ID 为 `Qwen4-35B-A3B-oQ4e-Splash`。把这个模型登记为本机 oMLX 的 OpenAI 兼容接口后，运行 `pi-qwen` 即可。入口为目标模型声明 High，并提供分支内的手动工作记录。在 Pi 内输入 `/worklog` 查看已发生的工具操作，用 `/work-note 下一步要做的事` 留下接续线索。[客户端能力修正](client-high.ts) · [工作记录](worklog.ts)

| 用法 | 适合的工作 |
| --- | --- |
| `pi-qwen` | 普通日用会话。保留原生工具和手动工作记录。 |
| `pi-qwen --repo-tools` | 让模型按需使用符号与源码查询。 |
| `pi-qwen --bench-tool` | 让模型按需调用配对实验统计。 |
| `pi-qwen --context-hints` | 复查文章中的自动提示方案。明确的源码问题可附位置，单独的“继续”可附分支日志。 |

实验开关写在 Pi 自身选项和提示之前。在正在运行的 Pi 里，`!!pi-qwen compare …` 会直接显示终端结果，单个感叹号会把结果带入下一轮上下文。

## 让一个任务经过独立验收

在自己的项目目录中准备一个能检验交付物的命令。下面的例子适用于已有 Python 测试、且确实覆盖所述目标的项目。

```sh
pi-qwen run --task '修复当前项目的测试失败，保留公开接口。' \
  --tries 3 --minutes 20 -- python3 -m unittest discover
```

运行器记录任务目标、工作目录、每次验收的退出状态和诊断。按下 Ctrl-C 后，在同一项目里用 `pi-qwen run --resume RUN_ID` 可以重新检查已有文件并继续。终端会打印该次任务的 ID。按需加上 `--guard-writes` 可以在重复写入的窄条件下提前验收，并在还有预算时携诊断开一个新会话。任务和本地会话保存在用户状态目录，可用 `PI_LOCAL_STATE` 指向自己的实验目录。[运行器](verified_run.py) · [故障恢复实验](../blog/02-customizing-pi-for-local-llms.md)

[返回系列首页](../README.md) · [复现配对评测](../REPRODUCING.md)
