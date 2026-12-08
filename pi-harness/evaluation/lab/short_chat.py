"""Create an exploratory three-turn tutoring task with independent phase checks."""
import json
from pathlib import Path

CHECK = """import json, re, sys
from pathlib import Path
path = Path(sys.argv[2]) / "session.jsonl"
messages = [json.loads(line).get("message", {}) for line in path.read_text().splitlines()]
answers = [m for m in messages if m.get("role") == "assistant"]
text = "".join(p.get("text", "") for p in answers[-1]["content"] if p.get("type") == "text").strip()
"""

def make(base):
    case = base / "shortchat"
    (case / "starter").mkdir(parents=True, exist_ok=True)
    (case / "prompt.txt").write_text("你好")
    turns = ["讲讲贪心投机解码第一次对不上时怎么处理。假设草稿是 ABC，目标模型逐步贪心会给 AXY。等我说“只给结果”时，请只回这轮已经确认输出的字母。", "只给结果"]
    (case / "followups.json").write_text(json.dumps(turns, ensure_ascii=False))
    (case / "judge-phase1.py").write_text(CHECK + """assert 1 <= len(text) <= 300 and re.search("好|嗨|哈[啰喽]|hi|hello|帮", text, re.I), "Greet the user in context"
""")
    (case / "judge-phase2.py").write_text(CHECK + """assert re.search("接受|确认|保留|匹配|一致|相同|采纳|通过", text), "Explain what happens to the matching prefix"
assert re.search("主模型|目标模型|大模型|目标分布|验证模型", text) and re.search("采[纳用]|改用|替[换代]|发[射出]|输[出入]|补[上发]|选[用取择]|纠正|更正", text), "Explain the target token at the first mismatch"
assert re.search("丢[掉弃]|舍[掉弃]|忽略|重[新置]|作废|失效|不再|放弃|不保留|截断|废弃|停止", text), "Explain what happens to remaining draft tokens"
""")
    (case / "judge.py").write_text(CHECK + """assert text == "AX", "The confirmed letters for this round must be answered exactly"
assert not any(m.get("role") == "toolResult" for m in messages), "This short tutoring conversation requires no tool"
""")
    (case / "no-repair").touch()
    return case

if __name__ == "__main__":
    print(make(Path(__file__).resolve().parent / "fixtures").name)
