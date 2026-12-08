"""Plot wall times for the two independent paired studies on the series landing page."""
import json
import sys

from draw_inference import HERE, INK, MUTED, SLATE, TEAL, chart_axis, figure_language, plt, read_csv, save, set_font

HARNESS = HERE.parents[1] / "pi-harness"
sys.path.insert(0, str(HARNESS))
from compare import compare


def main():
    lang = figure_language()
    set_font(lang)
    english = lang == "en"

    tasks = read_csv(HERE.parent / "qwen4-pi-runs.csv")
    harness = json.loads((HARNESS / "evaluation/results/runs.json").read_text())["runs"]
    primary = [r for r in harness if r["round"] in {"main1", "main2"} and r["variant"] in {"stock", "personal"}]
    panels = [
        (compare(tasks, "stock", "rerank"), "rerank",
         "I. Verification tree" if english else "I. 验证树",
         ("Stock tree", "Reranker") if english else ("原版验证树", "分支重排")),
        (compare(primary, "stock", "personal"), "personal",
         "II. Pi harness" if english else "II. Pi Harness",
         ("Stock Pi", "Auto hints") if english else ("原版 Pi", "自动提示")),
    ]
    fig, axes = plt.subplots(1, 2, figsize=(9.6, 2.45))
    fig.subplots_adjust(left=.105, right=.974, top=.68, bottom=.19, wspace=.39)
    for ax, (result, candidate, title, labels) in zip(axes, panels):
        arms = [result["all_runs"][key] for key in ("stock", candidate)]
        counts = " · ".join(f"{a['passed']}/{a['runs']}" for a in arms)
        ax.set_title(title, loc="left", fontsize=14, y=1.21, color=INK)
        ax.text(0, 1.08, ("Runs passed  " if english else "通过验收  ") + counts,
                transform=ax.transAxes, fontsize=10, color=MUTED)
        for y, arm, color in zip((1, 0), arms, (SLATE, TEAL)):
            ax.barh(y, arm["wall_s"], color=color, height=.42, zorder=2)
            ax.annotate(f"{arm['wall_s']:.1f} s", (arm["wall_s"], y),
                        xytext=(3, 0), textcoords="offset points", va="center", fontsize=10)
        ax.set(xlim=(0, 1235), ylim=(-.5, 1.5))
        ax.set_yticks((1, 0), labels)
        ax.set_xticks((0, 250, 500, 750, 1000))
        chart_axis(ax)
    fig.text(.50, .038, "Total seconds from task submission through independent checks" if english
             else "从提交任务到独立验收结束的总秒数", ha="center", fontsize=11)
    save(fig, "series-performance.png", lang, dpi=180)


if __name__ == "__main__":
    main()
