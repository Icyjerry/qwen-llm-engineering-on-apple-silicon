# 复现实验

**简体中文** · [English](REPRODUCING.en.md)

如果只想核对文章，先走第一节。后面的命令才会调用模型、编译 Metal 或训练草稿。除注明之处，命令均从仓库根目录执行，输出写进被 Git 忽略的 `reproduction-output/`。

## 用公开数据复算

```sh
python3 -B reproduce.py
./pi-harness/pi-qwen compare blog/qwen4-pi-runs.csv --baseline stock --candidate rerank --brief
python3 -B blog/figures/check_oracle.py
```

| 想核对的结果 | 最小输入 | 预期结果 |
| --- | --- | --- |
| 三四行内核涉及多少专家计算块 | [640 组路由](data/moe-routes.txt) · [160 次分段计时](data/moe-layer-times.csv) | 18,432 个块中，三行 2,026 个，四行 1,286 个。原实验每层 0.2794 / 0.2835 ms。 |
| 草稿微调在完整任务上是否有收益 | [LoRA 八场](data/lora-pi-runs.csv) · [固定前缀验证](data/lora-validation.json) | 原版 3/4，LoRA 4/4。只看双方通过的三对，294.3 / 351.8 秒。 |
| 最多调三行的 Oracle | [428 个周期](blog/figures/tree-replay.csv) · [早期四项任务及示意树](blog/figures/inference-audit.json) | 原树 1,776，实测 1,820，两种 Oracle 为 2,365 和 2,366 个词元，均计锚点。 |
| 自由生成与完整编程任务 | [固定前缀后的自由解码](data/branch-free-decode.json) · [八场 Pi](blog/qwen4-pi-runs.csv) | Pi 两边各通过 4/4。加权纯解码 154.5 / 203.8 tokens/s，到验收合计 344.3 / 678.4 秒。 |
| Pi 配置的实际耗时 | [118 次运行](pi-harness/evaluation/results/runs.json) · [按实验分组](pi-harness/evaluation/results/summary.json) | 主对照 22 对，857.6 / 966.1 秒。后来三对日用补测 79.8 / 80.7 秒。 |
| 故障恢复能否交付 | [四份记账程序](data/repair-artifacts/) · [独立验收](pi-bench/cases/ledger/acceptance.py) · [用时记录](pi-harness/evaluation/results/recovery.json) | 四份产物都通过项目测试。沿原会话的两份未通过 CLI 验收，另开会话的两份通过。 |

`reproduce.py` 从逐场数据重新计算主对照和日用补测，并与保存的完整分组结果比较。验收会在临时副本里运行。它打印的 99.2、54.7、55.2 秒取自当时的 Agent 任务，今天重跑的是留下的程序。

### 指标怎么读

- `wall_s` 从提交任务计到验收结束，含工具操作和允许的一次修复。冷加载另记为 `load_s`。短请求的解码速度从首个输出之后计时。
- Pi 的 `tokens` 是客户端计量。合并纯解码速度用 `sum(decode_tokens) / sum(decode_s)`。端到端 Pi 速度用 `sum(tokens) / sum(wall_s)`。生成触顶或上下文压缩时，客户端与引擎计数可有差异。
- 相对用时只对同题、同轮配对。失败也计入“全部运行耗时”，双方均通过的子集另外列出。树回放的原版与重排始终读取同一前缀，Oracle 可以看已知续文。
- 四份个人日常会话只贡献汇总数字。99 次先前的性能实验与本轮 118 条运行有不同的采集范围；主对照 44 条属于这 118 条。请按 `round` 和 `variant` 选实验组。[样本来源](pi-harness/evaluation/results/usage.json) · [评测方法](pi-harness/evaluation/METHODS.md)

## 重画文章和 README 的图

四张推理图、Harness 的逐题耗时图和首页的两组对照图使用 Matplotlib。逐题耗时图把 44 次实测按任务和配置各取两轮平均，画成 11 对点。需要中文字体，可通过 `QWEN_FIGURE_FONT` 指向本机的字体文件。

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install matplotlib
python -B blog/figures/draw_inference.py
python -B blog/figures/draw_harness.py
python -B blog/figures/draw_overview.py
```

三个绘图命令加上 `--lang en` 即可生成对应的英文版。英文架构图也有单独的 [Mermaid 图源](blog/figures/pi-harness.en.mmd)。

Harness 架构图的 Mermaid 源文件带有节点、路径、配色和中文替代说明。装有 Mermaid CLI 和 Chromium 的环境可以直接出图，字体和渲染器版本会影响排版。[架构图源](blog/figures/pi-harness.mmd)

```sh
mmdc -i blog/figures/pi-harness.mmd -o blog/figures/pi-harness.png -b white -s 2
```

## 用本机模型重跑 Pi 对照

原机为 16 核 CPU、40 核 GPU、64 GB 统一内存的 M3 Max。Pi 0.73.0 通过 oMLX 0.8.6rc1 调用官方 Splash 1.7.8。使用 oQ4e、原版 RadixArk DFlash2、High Thinking、65,536 上下文、INT8 KV、八行全量验证、单路推理，N-gram 与专家权重驻内存。Pi 的主对照使用温度 0 和接电高功率。实验记录的系统版本是 macOS 27.0.1。[机器与软件版本](pi-harness/evaluation/results/environment.json)

第一篇早期三四行内核的原始测量使用电池自动模式，读取该组结果时应保留这个条件。[主模型](https://huggingface.co/mlx-community/Qwen4-35B-A3B-oQ4e-mtp) · [草稿](https://huggingface.co/RadixArk/Qwen4-35B-A3B-Dflash2) · [oMLX 集成说明](https://github.com/jundot/omlx/blob/v0.8.6rc1/docs/Splash.md)

先在 oMLX 和 Pi 中登记这个本地模型与草稿，模型入口和 provider 名见 [pi-qwen 使用说明](pi-harness/README.md)。启动日常 oMLX，让其管理接口可访问，并先卸载驻留模型。配对程序从现有配置读取模型位置，在回环地址另起独立实例，使用临时认证和独立缓存。输出目录每次使用新名称。默认可定位标准安装；非标准位置可设置 `OMLX_SETTINGS`、`OMLX_PORT`、`OMLX_CLI`、`SPLASH_RELEASE_DIR` 和 `PI_CODING_AGENT_DIR`。后者应包含 Pi 的本地 `models.json` 与 `settings.json`。

```sh
# 小规模冒烟，原版和冻结的自动提示配置各做一次中文问答
python3 -B pi-harness/evaluation/replay.py concept \
  --profile study --rounds 1 --minutes 5 --output reproduction-output/smoke

# 第二篇的 11 道主对照，第二轮交换先后并反转题序
python3 -B pi-harness/evaluation/replay.py \
  beacon perfhold pack8 resumehold claim leases packaging concept tracehold vectorhold scaling \
  --profile study --rounds 2 --minutes 120 --output reproduction-output/main

# 调整后的日用档，与主对照分开统计
python3 -B pi-harness/evaluation/replay.py concept resumehold packaging \
  --profile daily --rounds 1 --minutes 25 --output reproduction-output/daily
```

`--profile study` 让候选通过 `pi-qwen --context-hints` 启动，`--profile daily` 则使用最终日用入口。读 `runs.json` 中的 `passed`、`all_high`、`fixed_runtime` 和 `aligned` 可分别核对验收、思考强度、运行配置和词元计数。公开源码任务会记录本机来源文件与原始指纹是否相同。使用原平台的 macOS 工具链、Go、C++ 编译器及 `rsvg-convert` 可覆盖主对照；使用不同版本的系统附带源码时查看 `public-source-audit.json`。[生成题目和验收](pi-harness/evaluation/lab/build_cases.py) · [配对记录](pi-harness/evaluation/results/pair-integrity.json) · [主观评分标准](pi-harness/evaluation/blind-rubric.md) · [八份作品的逐项盲评分](pi-harness/evaluation/results/blind-ratings.json)

以下命令检查工具、分支记录和恢复行为。有 Pi CLI 时，Python 的 RPC 测试会用真正的 Pi 连接一个临时本地测试服务；没有 Pi CLI 时该项会显示跳过。

```sh
python3 -B -m unittest discover -s pi-harness/tests
node --test pi-harness/tests/progress.test.mjs
```

## 重跑第一篇的推理实验

**短提示。** 在 oMLX 中选好待测后端和草稿模式后，用它实际暴露的模型 ID 替换 `MODEL_ID`。这组实验关闭思考，输入依次为 81、82、83 词元，输出 512，温度 1、top-p 0.95、top-k 20。原生 MTP 自动深度只测种子 42。原生 DFlash2 使用自适应验证块 4，Splash 则分自动与全行两组，这三组各测种子 42、73、127。[30 次短请求](blog/figures/short-runs.csv)

```sh
python3 -B qwen4_bench.py --model "$MODEL_ID" --label omlx_mtp --seed 42 --warmup
# 在界面切换对应的待测配置后重跑，PROFILE 和 MODEL_ID 对应当前配置
for seed in 42 73 127; do
  python3 -B qwen4_bench.py --model "$MODEL_ID" --label "$PROFILE" --seed "$seed" --warmup
done
```

**三四行 Metal。** 在独立的 Splash 1.7.8 源码副本应用补丁，保留本机安装的官方二进制。以下命令使用上游标签对应的提交 `5c70870d77156074615081e173eecc09db3fee31`。需要支持该版本的 Xcode 与 Metal 工具链。回放驱动使用相同专家序列按原版、候选、候选、原版运行，并逐位对比最后一次 BF16 输出。[上游仓库](https://github.com/incoai/splash/tree/1.7.8) · [补丁及上游许可](pi-bench/patches/)

```sh
mkdir -p reproduction-output
git clone --branch 1.7.8 --depth 1 https://github.com/incoai/splash.git reproduction-output/splash-moe
export SPLASH_CHECKOUT="$PWD/reproduction-output/splash-moe"
git -C "$SPLASH_CHECKOUT" apply "$PWD/pi-bench/patches/moe34.patch"
make -C "$SPLASH_CHECKOUT" build/engine-tests/gguf-moe-benchmark build/splash.metallib
python3 -B pi-bench/replay_moe.py "$SPLASH_CHECKOUT" --csv reproduction-output/moe.csv
```

历史检查在 5,745,664 个 BF16 值里看到 2,434 个位级差异。时钟、系统负载和功率模式会改变实测毫秒数。完整 Pi 内核对照的 [历史驱动](pi-bench/moe34_ab.py) 会临时切换所指 oMLX 实例的 Splash 配置，专做数值复核时运行上面的路由回放即可。[八场任务记录](data/moe-pi-runs.csv)

**验证树。** 复算 428 周期的 Oracle 只需开头的标准库命令。若要验证真正上机的排序策略，可以从 19 个公开系数生成着色器，并用文章中的同一份冻结策略复测八场 Pi 编程题。为这一组另取一份 1.7.8 源码。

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

最后一条命令用同一个测试二进制运行原版与重排版，会检查着色器指纹、原版草稿、实际生效的着色器以及温度 0。它另起一套 oMLX，不占用日常服务实例的模型槽位；两者仍共享物理内存。测量时日常实例应保持已卸载。[冻结策略与交错顺序](data/branch-policy.json) · [分支训练与固定状态回放](pi-bench/branch_rerank.py) · [自由生成对照](pi-bench/branch_rerank_live.py)

**LoRA 与重新采集。** 原训练集从四个合成任务的六条 Pi 运行提取思考与回答位置，两项另外的任务选权重，Go/Python 两题留作整题验收。公开材料保留了[划分](data/training-split.json)、[形状与计数](blog/figures/inference-audit.json)、[开发集指标](data/lora-validation.json)和[整题计时](data/lora-pi-runs.csv)。原始会话、可还原续文的 token ID、隐藏状态和训练检查点留在采集机器上。精确重建原始权重需要这些输入。若用自己的任务重做，可沿下面的步骤得到一份新样本。

1. 用 [Pi 采集器](pi-bench/run.py) 的 `--label` 和 `--cases` 运行自己的若干组题，结果写入 `PI_BENCH_DATA`。在实验目录 `corpus` 下将所选的题名与标签保存为 `design.json`，结构见 [划分示例](data/training-split.json)。采集器做完整 Pi 任务，会留下本地会话与工作区，适合在专用实验目录运行。
2. 准备上一节带 `teacher-trace.patch` 的构建、官方模型装配目录 `ASSEMBLY` 和原始 oQ4e 权重目录 `QWEN_MLX_DIR`。前者含 `model.json` 和 `draft/`，后者含 tokenizer、权重索引和投影配置。安装与当前模型兼容的 `transformers`、`mlx` 和 `numpy`。拟合分支排序器还需要 `scipy`。
3. 在 macOS 上运行下面的命令。`corpus`、`PI_BENCH_DATA`、`QWEN_MLX_DIR` 和 `ASSEMBLY` 均指向读者自己的目录，`QWEN_MLX_DIR` 和 `SPLASH_CHECKOUT` 需要导出。教师回放、MLX 训练和候选草稿在本机完成。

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

原实验选择第二轮 rank-8 检查点并以 50% 强度合并。自己的训练会依照自己的开发集选权重。新运行生成的会话、模型装配路径、请求与本机日志只用于本地复测。仓库里的公开数据保留逐场数值、合成工作区与匿名匹配关系，可直接用于文章复核。

[返回系列首页](README.md)
