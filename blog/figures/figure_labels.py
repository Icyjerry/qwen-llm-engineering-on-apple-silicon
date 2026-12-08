"""English figure labels. Numerical values and plotting logic are shared by both editions."""

ENGLISH = {
    "本地编程会话": "Local coding session",
    "本地 API · 按模型条目选择后端": "Local API · backend per model",
    "原生 MLX 后端": "Native MLX backend",
    "内置 MTP 头或外接 DFlash2 草稿": "Built-in MTP head or DFlash2 drafter",
    "外部进程 · DFlash2 起草、Qwen4 验证": "Separate process · DFlash2 drafts, Qwen4 verifies",
    "本机模型文件": "Local model files",
    "oQ4e 主权重     ·     启用 DFlash2 时额外读取 RadixArk 草稿": "oQ4e target weights · RadixArk draft weights when DFlash2 is enabled",
    "oMLX · DFlash2 块 4": "oMLX · DFlash2, block 4",
    "Splash · 自动": "Splash · auto",
    "Splash · 全行": "Splash · all rows",
    "同一原生后端，切换起草方案": "Two drafters on native MLX",
    "种子 42，各测一次": "One run per arm, seed 42",
    "同一 DFlash2 草稿，切换后端与验证策略": "One drafter, three backend settings",
    "三次中位数及实测范围": "Median and range across three seeds",
    "客户端解码速度（tokens/s）": "Client-side decode rate (tokens/s)",
    "中文公开信": "Chinese open letter",
    "英文特写": "English feature",
    "Python 移动平均": "Python moving average",
    "原版八行树": "Stock eight-row tree",
    "重排后的八行树": "Reranked eight-row tree",
    "{tree}  ·  接受 {n} 个草稿词元": "{tree}\n{n} draft tokens accepted",
    "R 为锚点，每个圆占一行。深色是接受路径，虚线圈出换出或换入的行。":
        "R is the anchor. Each node uses one row. Dark nodes were accepted. Dashed circles mark the swap.",
    "引擎纯解码（tokens/s）": "Engine decode (tokens/s)",
    "Pi 输出（词元）": "Pi output (tokens)",
    "到验收结束（秒）": "Through acceptance (s)",
    "Go 塔防": "Go tower defense",
    "Python 租约": "Python leases",
    "两题合计": "Both tasks",
    "原版": "Stock",
    "分支重排": "Branch reranker",
    "6 万": "60k",
    "12 万": "120k",
    "Go 塔防回归": "Go tower defense",
    "Python 跨进程租约": "Python cross-process leases",
    "C++ 分组量化": "C++ grouped quantization",
    "跨进程继续时钟回绕": "Resume wrapping clock",
    "定位 profiler 单位错误": "Profiler unit diagnosis",
    "阅读 PyPA 源码": "Read PyPA source",
    "OpenMP 强扩展实验": "OpenMP strong scaling",
    "汇总推理实验": "Inference measurements",
    "撰写组会备忘录": "Research meeting memo",
    "生成 SVG": "Draw an SVG",
    "解释前缀缓存": "Explain prefix caching",
    "原版 Pi": "Stock Pi",
    "自动提示": "Automatic hints",
    "从提交任务到验收结束的平均秒数（两轮）": "Mean seconds from submission through acceptance (two rounds)",
    "11 项 Pi 任务的实测用时": "Time to complete eleven Pi tasks",
    "两组均为 22 / 22 首次通过，模型冷加载另计。": "22/22 passed on the first attempt in each arm. Cold load timed separately.",
}


def translator(language):
    if language == "zh":
        return str
    return lambda label: ENGLISH.get(label, label)
