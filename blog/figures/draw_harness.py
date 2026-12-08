"""Plot the two-round primary Pi comparison using only the public per-run measurements."""
import json
from statistics import mean

from draw_inference import GRID, HERE, INK, MUTED, SLATE, TEAL, chart_axis, figure_language, plt, save, set_font
from figure_labels import translator

LABELS = {
    "beacon": "Go 塔防回归", "leases": "Python 跨进程租约", "pack8": "C++ 分组量化",
    "resumehold": "跨进程继续时钟回绕", "tracehold": "定位 profiler 单位错误", "packaging": "阅读 PyPA 源码",
    "scaling": "OpenMP 强扩展实验", "perfhold": "汇总推理实验", "claim": "撰写组会备忘录",
    "vectorhold": "生成 SVG", "concept": "解释前缀缓存",
}


if __name__ == "__main__":
    language = figure_language()
    tr = translator(language)
    set_font(language)
    groups = {}
    for row in json.loads((HERE.parents[1] / "pi-harness/evaluation/results/runs.json").read_text())["runs"]:
        if row["round"] in {"main1", "main2"} and row["variant"] in {"stock", "personal"}:
            key = (row["case"], row["variant"], row["round"])
            if key in groups:
                raise ValueError(f"Duplicated measurement {key}")
            groups[key] = row["wall_s"]
    if len(groups) != 4 * len(LABELS):
        raise ValueError("Expected four primary measurements per task")
    series = {case: [mean(groups[case, arm, rnd] for rnd in ("main1", "main2")) for arm in ("stock", "personal")]
              for case in LABELS}
    cases = sorted(series, key=lambda case: max(series[case]), reverse=True)
    fig, ax = plt.subplots(figsize=(9.8, 5.65))
    fig.subplots_adjust(left=.29 if language == "en" else .225, right=.96, bottom=.14, top=.83)
    chart_axis(ax)
    for y, case in enumerate(cases):
        stock, hints = series[case]
        ax.plot([stock, hints], [y, y], color=GRID, linewidth=2.3, zorder=2)
        ax.scatter(stock, y, facecolor="white", edgecolor=SLATE, linewidth=1.65, s=68, zorder=3,
                   label=tr("原版 Pi") if y == 0 else None)
        ax.scatter(hints, y, color=TEAL, marker="D", s=27, zorder=4, label=tr("自动提示") if y == 0 else None)
    ax.set_yticks(range(len(cases)), [tr(LABELS[c]) for c in cases])
    ax.set_ylim(len(cases) - .45, -.55)
    ax.set_xlim(left=0)
    ax.set_xlabel(tr("从提交任务到验收结束的平均秒数（两轮）"))
    fig.text(.045, .93, tr("11 项 Pi 任务的实测用时"), color=INK, fontsize=16, weight="bold")
    fig.text(.045, .864, tr("两组均为 22 / 22 首次通过，模型冷加载另计。"), color=MUTED, fontsize=10)
    fig.legend(loc="upper right", bbox_to_anchor=(.97, .965), frameon=False, ncol=2)
    save(fig, "../pi-task-times.png", language, dpi=180)
