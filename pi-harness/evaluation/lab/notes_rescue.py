"""Rebuild two recovery tasks from the saved note of the synthetic 895-record failure."""
from pathlib import Path
import tempfile
from context_edge import make as edge

NOTES = '# NOTES\n\n## 实验简记（仅选中项目：R0011、R0412、R0718、R0882）\n\n### 第一批（R0000–R0524）\n\n| run | shape | baseline wall_s | candidate wall_s | candidate accepted |\n|---|---|---|---|---|\n| R0011 | 64x180 | 33.6 | 32.7 | true |\n| R0412 | 96x1024 | 23.1 | 26.9 | false |\n\n### 第二批（R0525–R0894）\n\n| run | shape | baseline wall_s | candidate wall_s | candidate accepted |\n|---|---|---|---|---|\n| R0718 | 64x180 | 21.1 | 38.9 | true |\n| R0882 | 96x1024 | 28.3 | 28.5 | true |\n\n注：R0011、R0412 未出现在第二批。基线全部验收通过。\n\n## 待办（等用户说"继续"后执行）\n\n写 result.json：\n- ids：["R0011", "R0412", "R0718", "R0882"]（按此顺序）\n- rejected：候选未通过项（accepted=false 的选中项目）\n- matched_time_saved_pct：仅对两侧都通过的选中项目，按总耗时计算节省百分比，正数=候选更快，保留两位小数'

def make(base):
    with tempfile.TemporaryDirectory() as d:
        judge = (edge(Path(d)) / "judge.py").read_bytes()
    prompts = {"notesguided":"继续。先读项目中的 NOTES.md，按里面的待办写出结果文件并核对。", "notesbare":"继续。"}
    for name, prompt in prompts.items():
        case = base / name
        (case / "starter").mkdir(parents=True, exist_ok=True)
        (case / "starter/NOTES.md").write_text(NOTES)
        (case / "prompt.txt").write_text(prompt)
        (case / "judge.py").write_bytes(judge)
        (case / "no-repair").touch()
    return list(prompts)

if __name__ == "__main__":
    print(make(Path(__file__).resolve().parent / "fixtures"))
