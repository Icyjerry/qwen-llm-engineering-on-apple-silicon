"""Rebuild the four article figures with Python 3 and Matplotlib.

Pass --lang en for English. Chinese is the default and accepts QWEN_FIGURE_FONT.
Inputs are the adjacent anonymized data and ../qwen4-pi-runs.csv.
"""

import argparse
import csv
import json
import os
from pathlib import Path
from statistics import median

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from figure_labels import translator
from matplotlib.lines import Line2D
from matplotlib.patches import Circle, FancyBboxPatch, Patch


HERE = Path(__file__).resolve().parent
INK, MUTED, GRID = "#1e303b", "#536673", "#dae3e6"
SLATE, TEAL, AMBER, BLUE = "#526578", "#08776c", "#a35c2c", "#3c63a0"


def figure_language():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lang", choices=("zh", "en"), default="zh")
    return parser.parse_args().lang


def set_font(lang="zh"):
    font_path = os.environ.get("QWEN_FIGURE_FONT")
    if lang == "en":
        family = "DejaVu Sans"
    elif font_path:
        font_manager.fontManager.addfont(font_path)
        family = font_manager.FontProperties(fname=font_path).get_name()
    else:
        families = {font.name for font in font_manager.fontManager.ttflist}
        family = next((f for f in ("Noto Sans CJK SC", "Source Han Sans SC", "Heiti SC", "PingFang SC")
                       if f in families), None)
        if not family:
            raise SystemExit("Set QWEN_FIGURE_FONT to a Chinese sans-serif font.")
    plt.rcParams.update({"font.family": [family, "DejaVu Sans"], "font.size": 11,
                         "text.color": INK, "axes.labelcolor": MUTED, "axes.unicode_minus": False})


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def save(fig, name, lang="zh", dpi=190):
    path = HERE / name
    if lang == "en":
        path = path.with_suffix(".en.png")
    fig.savefig(path, dpi=dpi, facecolor="white", metadata={"Software": None})
    plt.close(fig)


def chart_axis(ax):
    ax.set_axisbelow(True)
    ax.grid(axis="x", color=GRID, linewidth=0.7)
    ax.tick_params(axis="both", length=0, pad=6, colors=MUTED, labelsize=10)
    for spine in ax.spines.values():
        spine.set_visible(False)


def architecture(lang="zh"):
    tr = translator(lang)
    fig, ax = plt.subplots(figsize=(9.8, 4.5))
    fig.subplots_adjust(left=.025, right=.975, bottom=.035, top=.98)
    ax.set(xlim=(0, 10), ylim=(0, 4.62))
    ax.axis("off")

    def box(x, y, w, h, title, detail, border, fill):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.09",
                                    edgecolor=border, facecolor=fill, linewidth=1.25, zorder=2))
        ax.text(x+w/2, y+h*.65, tr(title), ha="center", va="center", fontsize=15)
        ax.text(x+w/2, y+h*.28, tr(detail), ha="center", va="center", fontsize=10, color=MUTED)

    def arrow(start, end, color=MUTED):
        ax.annotate("", xy=end, xytext=start, arrowprops=dict(arrowstyle="-|>", color=color,
                    lw=1.3, shrinkA=0, shrinkB=0, mutation_scale=12))

    box(.35, 3.5, 2.05, .9, "Pi", "本地编程会话", SLATE, "#f3f6f8")
    box(3.61, 3.5, 3.55, .9, "oMLX.app", "本地 API · 按模型条目选择后端", SLATE, "#f3f6f8")
    arrow((2.44, 3.95), (3.56, 3.95))
    ax.plot([5.39, 5.39], [3.47, 2.92], color=MUTED, lw=1.3)
    ax.plot([2.46, 7.54], [2.92, 2.92], color=MUTED, lw=1.3)
    for x in (2.46, 7.54):
        arrow((x, 2.92), (x, 2.45))
    box(.32, 1.40, 4.28, .99, "原生 MLX 后端", "内置 MTP 头或外接 DFlash2 草稿", TEAL, "#eaf5f2")
    box(5.40, 1.40, 4.28, .99, "Splash 1.7.8 · Metal", "外部进程 · DFlash2 起草、Qwen4 验证", BLUE, "#edf2f8")
    box(.32, .10, 9.36, .78, "本机模型文件", "oQ4e 主权重     ·     启用 DFlash2 时额外读取 RadixArk 草稿", "#a3b1b6", "#f7f8f8")
    for x in (2.46, 7.54):
        arrow((x, .92), (x, 1.36), "#899ca4")
    save(fig, "01-omlx-splash.png", lang)


def short_requests(lang="zh"):
    tr = translator(lang)
    data = read_csv(HERE / "short-runs.csv")
    profiles = {"omlx_mtp": ("oMLX · MTP", SLATE, "o"),
                "omlx_dflash2": ("oMLX · DFlash2 块 4", TEAL, "D"),
                "splash_auto": ("Splash · 自动", AMBER, "^"), "splash_full": ("Splash · 全行", BLUE, "s")}
    fig, axes = plt.subplots(1, 2, figsize=(10.8, 4.3), sharey=True)
    fig.subplots_adjust(left=.18 if lang == "en" else .135, right=.988, top=.77, bottom=.235, wspace=.13)
    panels = [("同一原生后端，切换起草方案", "种子 42，各测一次", ["omlx_mtp", "omlx_dflash2"]),
              ("同一 DFlash2 草稿，切换后端与验证策略", "三次中位数及实测范围", ["omlx_dflash2", "splash_auto", "splash_full"])]
    for panel, (ax, (title, note, keys)) in enumerate(zip(axes, panels)):
        ax.set_title(tr(title), loc="left", y=1.15, fontsize=13)
        ax.text(0, 1.05, tr(note), transform=ax.transAxes, fontsize=10, color=MUTED)
        for row, case in zip((2, 1, 0), ("zh", "en", "code")):
            for j, key in enumerate(keys):
                rates = [float(d["decode_tps"]) for d in data if d["profile"] == key and d["case"] == case
                         and (panel == 1 or d["seed"] == "42")]
                value, right = median(rates), max(rates)
                _, color, marker = profiles[key]
                y = row + ((len(keys)-1)/2 - j) * .24
                ax.plot([min(rates), right], [y, y], color=color, lw=1.6)
                ax.scatter(value, y, marker=marker, color=color, s=36, zorder=3)
                label = f"{value:.2f}" if panel == 0 else f"{value:.1f}"
                ax.annotate(label, (right, y), xytext=(5, 0), textcoords="offset points",
                            va="center", fontsize=9, color=color)
        ax.set(xlim=(50, 203), ylim=(-.50, 2.48), xlabel=tr("客户端解码速度（tokens/s）"))
        ax.set_xticks([60, 100, 140, 180])
        chart_axis(ax)
    axes[0].set_yticks([2, 1, 0], [tr(label) for label in ("中文公开信", "英文特写", "Python 移动平均")])
    keys = [Line2D([], [], marker=m, linestyle="none", color=c, label=tr(k)) for k, c, m in profiles.values()]
    fig.legend(handles=keys, loc="lower center", ncol=4, frameon=False, fontsize=10)
    save(fig, "02-decoding-rates.png", lang)


def tree_example(lang="zh"):
    tr = translator(lang)
    example = json.loads((HERE / "inference-audit.json").read_text())["tree_example"]
    positions = {"R": (2.36, 3.53), "A": (.87, 2.58), "D": (3.13, 2.58),
                 "B": (.87, 1.58), "E": (2.2, 1.58), "G": (3.13, 1.58),
                 "H": (4.06, 1.58), "C": (.87, .58), "F": (2.2, .58)}
    stock, rerank = set(example["stock_paths"]), set(example["rerank_paths"])
    fig, axes = plt.subplots(1, 2, figsize=(9.5, 4.7))
    fig.subplots_adjust(left=.03, right=.97, top=.83, bottom=.13, wspace=.10)
    for ax, key, title in zip(axes, ("stock", "rerank"), ("原版八行树", "重排后的八行树")):
        paths, matched = example[key+"_paths"], example[key+"_matched_path"]
        ax.set_title(tr("{tree}  ·  接受 {n} 个草稿词元").format(tree=tr(title), n=len(matched)-1), fontsize=14, pad=10)
        ax.set(xlim=(.40, 4.52), ylim=(.2, 3.98), aspect="equal")
        ax.axis("off")
        for path in paths:
            x, y = positions[path[-1]]
            hit = matched.startswith(path)
            if len(path) > 1:
                px, py = positions[path[-2]]
                ax.plot([px, x], [py, y], lw=2.2 if hit else 1.25, color=TEAL if hit else "#a5b5bb", zorder=1)
            ax.add_patch(Circle((x, y), .18, facecolor=TEAL if hit else "white",
                                edgecolor=TEAL if hit else SLATE, lw=1.35, zorder=2))
            ax.text(x, y, path[-1], va="center", ha="center", color="white" if hit else INK,
                    fontsize=12, fontfamily="DejaVu Sans", zorder=3)
            if path in (stock ^ rerank):
                ax.add_patch(Circle((x, y), .235, fill=False, edgecolor=AMBER, lw=1.5, linestyle="--", zorder=2.5))
    fig.text(.5, .055, tr("R 为锚点，每个圆占一行。深色是接受路径，虚线圈出换出或换入的行。"),
             ha="center", color=MUTED, fontsize=11)
    save(fig, "03-verification-tree.png", lang)


def task_cost(lang="zh"):
    tr = translator(lang)
    data = read_csv(HERE.parent / "qwen4-pi-runs.csv")
    fig, axes = plt.subplots(1, 3, figsize=(10.8, 4.15), sharey=True)
    fig.subplots_adjust(left=.135, right=.99, top=.83, bottom=.19, wspace=.15)
    for row, case in zip((2, 1, 0), ("go-tower", "python-lease", None)):
        for variant, dy, color in (("stock", .16, SLATE), ("rerank", -.16, TEAL)):
            runs = [r for r in data if r["variant"] == variant and (case is None or r["case"] == case)]
            speed = sum(int(r["decode_tokens"]) for r in runs) / sum(float(r["decode_s"]) for r in runs)
            tokens = sum(int(r["tokens"]) for r in runs)
            wall = sum(float(r["wall_s"]) for r in runs)
            for ax, value, label in zip(axes, (speed, tokens, wall), (f"{speed:.1f}", f"{tokens:,}", f"{wall:.1f}")):
                ax.barh(row+dy, value, height=.22, color=color, zorder=2)
                ax.annotate(label, (value, row+dy), xytext=(3, 0), textcoords="offset points", va="center", fontsize=9)
    for ax, title, limit, ticks, labels in zip(axes,
            ("引擎纯解码（tokens/s）", "Pi 输出（词元）", "到验收结束（秒）"),
            (269, 156000, 855), ([0, 100, 200], [0, 60000, 120000], [0, 300, 600]),
            (["0", "100", "200"], ["0", "6 万", "12 万"], ["0", "300", "600"])):
        ax.set_title(tr(title), loc="left", fontsize=13, pad=13)
        ax.axhspan(-.45, .45, color="#f1f5f5", zorder=0)
        ax.set(xlim=(0, limit), ylim=(-.48, 2.48))
        ax.set_xticks(ticks, [tr(label) for label in labels])
        chart_axis(ax)
    axes[0].set_yticks([2, 1, 0], [tr(label) for label in ("Go 塔防", "Python 租约", "两题合计")])
    fig.legend(handles=[Patch(color=SLATE, label=tr("原版")), Patch(color=TEAL, label=tr("分支重排"))],
               loc="lower center", ncol=2, frameon=False, fontsize=11)
    save(fig, "04-task-cost.png", lang)


if __name__ == "__main__":
    language = figure_language()
    set_font(language)
    architecture(language)
    short_requests(language)
    tree_example(language)
    task_cost(language)
