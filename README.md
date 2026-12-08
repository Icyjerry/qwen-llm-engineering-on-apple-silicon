# Local LLM Engineering on Apple Silicon

**简体中文** · [English](README.en.md)

Qwen4 发布后，我想知道手里的 M3 Max 跑本地模型能有多快。最早是在终端里等 Pi 写完一段代码，后来我开始看 Metal 内核怎样读取专家权重、一次能验证几个草稿词元。等到模型足够快，我想知道，交给 Pi 的一项工作，怎样才算真的做完了？

![从提交任务到独立验收结束的总秒数。原版验证树 344.3 秒、分支重排 678.4 秒。原版 Pi 857.6 秒、自动提示 966.1 秒。](blog/figures/series-performance.png)

*同一台 Mac 上的两组独立对照。左图中每种验证树各做两轮 Go 和 Python 编程题，右图中两种 Pi 配置各做两轮、每轮 11 道题。各组全部通过，模型冷加载另计。[推理逐场数据](blog/qwen4-pi-runs.csv) · [Harness 逐场数据](pi-harness/evaluation/results/runs.json)*

## 文章

| | 文章 | 从哪里读起 |
| --- | --- | --- |
| Part I | [在 M3 Max 上优化 Qwen4 推理](blog/01-qwen4-inference-on-m3-max.md) · [English](blog/01-qwen4-inference-on-m3-max.en.md) | 从 oMLX 上的 MTP 走到 Splash 和 DFlash2，再看三四行 Metal 内核、草稿微调、验证树重排，最后让 Pi 做完同一组 Go 和 Python 题。 |
| Part II | [为本地大模型定制 Pi Harness](blog/02-customizing-pi-for-local-llms.md) · [English](blog/02-customizing-pi-for-local-llms.en.md) | 从四份日常会话说起，用独立工具做统计、定位源码，再用重复写入、跨进程接续和接近 64K 的任务，检验 Pi 能否恢复工作。 |

两篇共用一台 16 核 CPU、40 核 GPU、64 GB 统一内存的 M3 Max。第一篇逐项改变推理配置，第二篇固定 oQ4e、官方 Splash 1.7.8 和原版 DFlash2，让变化发生在 Pi 这一层。文中分别标注纯解码、Pi 输出和从提交到验收的计时边界。

## 在自己的电脑上核对结果

在仓库根目录，用 Python 3.10 或更新版本运行下面的命令。

```sh
python3 -B reproduce.py
```

这个命令只需 Python 标准库。它会复算短提示对照、MoE 路由、428 轮验证树、Go/Python 编程题与 Harness 的配对结果，再启动独立进程检查四份故障恢复产物。即使手边没有 Mac 或模型权重，也可以沿这条路线读完两篇文章。[复现指南](REPRODUCING.md)

## 代码与数据

| 我想看什么 | 对应材料 |
| --- | --- |
| 对照 MTP、DFlash2 与不同验证策略 | [短提示测速](qwen4_bench.py) · [逐请求记录](blog/figures/short-runs.csv) · [推理图源](blog/figures/draw_inference.py) |
| 复查 Metal、LoRA 和验证树实验 | [数值与路由](data/) · [Splash 实验补丁](pi-bench/patches/) · [逐周期脱敏回放](blog/figures/tree-replay.csv) |
| 看模型交付了什么、怎样验收 | [十个合成项目和判题程序](pi-bench/cases/) · [Go/Python 逐场计量](blog/qwen4-pi-runs.csv) · [四份故障恢复产物](data/repair-artifacts/) |
| 在 Pi 中使用或复测个人配置 | [pi-qwen 使用说明](pi-harness/README.md) · [配对评测入口](pi-harness/evaluation/replay.py) · [118 次实验的逐场计量](pi-harness/evaluation/results/runs.json) |

日常使用样本只保留计数。仓库中的题目、起始代码和记账程序属于人工构造的实验项目。它们与四份个人会话的来源和用途在第二篇中分别说明。[样本统计](pi-harness/evaluation/results/usage.json)

原创软件采用 Apache-2.0。文章、图表、数据及上游材料的授权范围单独说明。[许可证](LICENSE) · [适用范围与第三方声明](LICENSING.md)
