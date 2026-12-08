"""Measure single-request, streamed Qwen4 generation using a local oMLX server."""

import argparse
import ast
import difflib
import os
import json
import pathlib
import re
import time
import urllib.error
import urllib.request


PROMPTS = {
    "zh": "为一家社区图书馆写一封约六百字的公开信。热门新书的预约队伍很长，请提出一种公平且方便照顾孩子的家庭使用的轮候办法，用两个具体场景说明取舍，并回应一位老读者的反对意见。写成自然连贯的中文，不要使用表格。",
    "en": "Write a 550-word magazine feature about a small coastal town choosing where to put its first public weather station. Follow a ferry mechanic and a schoolteacher through one morning. Explain a genuine measurement tradeoff and let the two disagree without making either a villain. Use precise, original prose.",
    "code": "Write a complete Python implementation of a streaming moving average over irregularly timed measurements. Expire old samples by elapsed time, handle repeated timestamps, reject backwards time, and show several usage examples including a gap with no readings. Use only the standard library. Give the code first, then explain its complexity.",
    "reason": "A bakery sells two kinds of bread that need different proofing and baking schedules. Invent a small, internally consistent one-day scheduling problem with one oven and two trays, then solve it step by step. Check the proposed schedule against all your constraints. Explain the tradeoffs in about five hundred words.",
    "sql": "Design a PostgreSQL schema for a small equipment lending library. Return executable SQL for patrons, equipment, reservations, loans and repairs. Model cancellation and return timestamps, use constraints to prevent impossible dates, and create indexes for current loans and future reservations. Add a view for equipment availability and one useful report query. Explain any assumption in a brief SQL comment.",
    "science": "给没有物理背景的成年读者写一篇约六百字的科普专栏：为什么冬天晴朗无风的夜晚，谷底比山坡更容易出现霜？用一晚上的时间顺序展开，区分辐射冷却、冷空气下沉和露点，并说明一个园丁如何用两支温度计检验解释。用日常语言连贯叙述。",
    "schedule_zh": "社区活动从 09:00 开始布置。两名志愿者各自一次只能做一项工作，每项工作只需一人，开始后不能中断。A 布置签到台需 12 分钟，B 调试音响需 18 分钟，C 摆椅子需 15 分钟，三者都可立即开始。D 联调需 10 分钟，须等 A 和 B 完成。E 最终检查需 5 分钟，须等 C 和 D 完成。最早几点能完成 E？用中文给出一个可行安排，再用一句话说明为什么不能更早。限 150 字。",
    "tests": "Write an executable Python unittest module for a function parse_duration(text: str) -> int in durations.py. Its grammar accepts adjacent nonnegative integer components with h, m and s in that order, returning seconds. Whitespace is allowed only around the whole input. Invalid types raise TypeError and malformed strings raise ValueError. Cover all units alone, multiple units, a long duration, zero, surrounding whitespace, unknown units, repeats, reversed order, embedded whitespace, leading signs, decimals, and empty input. Organize related cases clearly and show meaningful failure messages. Return only code.",
    "lru": "Implement a type-annotated LRU cache in Python with the standard library. Use OrderedDict, reject invalid capacities, move keys to the most recent position on both reads and updates, distinguish a missing key from a stored None, implement len and membership, and provide unit tests for eviction and replacement. Deliver a complete, readable module with short docstrings. Return only code.",
    "api": "Write a complete FastAPI module implementing a small in-memory book lending service with endpoints to add a book, borrow one, return one and list overdue loans. Use Pydantic models, real date arithmetic, dependency injection for today's date, an enum for loan status, and consistent 404 and 409 responses. Include a small set of TestClient tests that check a normal borrow and return and the double-borrow error. Return Python code only.",
    "openapi": "Write a valid OpenAPI 3.1 YAML specification for a library reservation service. Include endpoints to create and cancel a reservation and list the queue for a title. Model waitlist position, expiration time, branch, patron and title identifiers. Include a reusable error response, sensible HTTP status codes, a pagination cursor, and examples for a successful reservation and a conflict. Output YAML only.",
    "edit2": """Copyedit the following public notice. Fix spelling, grammar and punctuation. Keep the facts, paragraph order and headings, use plain English, and return only the revised notice.

How to collect a repaired bicycle

From Monday the workshop will use the blue side door for collections. The front counter is still open for new repairs. We made this change because riders collecting a bicycle was queuing behind customers who needed an estimate. The new door faces the courtyard and has a bell beside the handle. Please ring once and wait for a mechanic to answer.

Bring the numbered ticket you were given when you dropped the bicycle of. If the ticket is missing, tell us your name and describe one feature that would help us identify the machine. We will ask for a telephone number only if two bicycles match that description. A parent or friend can collect on your behalf with the ticket and a short message from you.

Check the brakes before you leave the courtyard. The mechanic will explain which parts were replaced, what they cost and when you should return for a follow-up adjustment. Adjustments related to the same repair are free for thirty days. Damage caused by a new accident are assessed separately, and the mechanic will always give you a price before starting another job.

The side door closes at six on weekdays and at four on Saturdays. On wet evenings the courtyard stones can become slipery, so please walk your bicycle to the gate. The workshop has no covered storage outside overnight. If you cannot collect on the agreed date, call before the end of the week so we can set aside a space for you.""",
    "edit": """Copyedit this field report for publication. Correct spelling, agreement, and punctuation while preserving all observations, numbers, and paragraph breaks. Return only the corrected report.

The observatory sit on a narrow shelf above the north shore. When we arrived on Tuesday, three of the four wind sensors were reporting the same speed to within a tenth of a metre per second. The fourth sensor was not broken: its cable had come lose from a clip and was tapping against the mounting pole. We secured the cable before recording the first comparison.

Each of the two volunteers were responsible for a different part of the morning check. Mara logged the serial numbers while I photographed the instrument housings. We worked from west to east so that every photograph showed the same side of its housing. That choice mattered later, when an engineer wanted to compare the shadows cast by two different radiation shields.

At 9:40 a fishing boat passed behind the breakwater. Its wake reached the small pressure gauge eight minutes latter. The instrument saved one reading every ten seconds, which gave us enough resolution to distinguish the wake from the movement of a nearby floating dock. Three consecutive readings showed a rise, followed by four smaller oscillations. We left the original values intact.

By noon a thin layer of cloud had spread across most of the bay. The air temperature leveled off, although the water temperature continued to climb. Neither the cloud cover nor the sheltered location were sufficient to explain the difference between the gauges. We therefore decided to keep both sensors in place for another week rather than adjust one to match the other.

Before leaving we wrote the next visits date in the paper log. A replacement bracket should arrive on Friday, and a member of the harbor crew has offered to unlock the equipment shed that morning. The repaired station will report under its existing identifier so that readers following the data can trace the full sequence of observations.""",
    "edit_zh": """你是社区报纸的校对员。请只改正错别字、标点和明显的语病，保留原意、数字和段落。直接输出可以刊登的稿件。

上周六，溪桥社区第一次把旧物修理摊搬进菜市场旁的空铺面。早上八点，两位志愿者到场时，门外以经有三位居民在等。有人带来少了一颗扣子的外套，也有人拎着转起来会发响的电风扇。市场管理员借给大家两张长桌，并提醒摊位前要留出足够的通道，以免防碍送货的小车。

负责登记的小陈把物品分成了三类。能够现场处理的排进当天的队伍，需要另购配件的留下联系方式，涉及燃气和高压电路的则建议送到专业维修点。登记薄上只记姓氏和物品特征，联系电话写在单独的纸条上，领取物品后当场交还。这样一来，排在后面的人也能够知道大致要等多久。

下午三点，一位老人回来取修好的台灯。他发现开关的位置比原来稍高，便请志愿者在桌边贴了一张使用说明。这个小小的建议很快用到了其他的物品上。当天收下的二十七件旧物中，有十九件在闭摊前交回主人，另外八件约好下周在来。社区计划月底再办一次，并邀请愿意教人缝补的邻居加入。""",
    "warmup": "用两段中文说明为什么冬天的湖通常从水面开始结冰。",
}

EDIT_ERRORS = {
    "edit": ("observatory sit ", "come lose", "volunteers were responsible", "minutes latter", "next visits date"),
    "edit2": ("bicycle was queuing", "the bicycle of.", "new accident are assessed", "slipery"),
    "edit_zh": ("以经", "防碍", "登记薄", "下周在来"),
}


def measure(args, case, token_limit, key):
    payload = {
        "model": args.model,
        "messages": [{"role": "user", "content": PROMPTS[case]}],
        "max_tokens": token_limit,
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    if not args.server_defaults:
        payload.update(temperature=args.temperature, top_p=0.95, top_k=20, seed=args.seed,
                       chat_template_kwargs={"enable_thinking": args.thinking != "off",
                                            "reasoning_effort": args.thinking})
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = "Bearer " + key
    request = urllib.request.Request(
        f"http://127.0.0.1:{args.port}/v1/chat/completions",
        data=json.dumps(payload).encode(),
        headers=headers,
    )
    started = time.perf_counter()
    first = last = first_answer = None
    usage = {}
    chunks = []
    reasoning = []
    finish = None
    try:
        with urllib.request.urlopen(request, timeout=240) as response:
            for line in response:
                line = line.decode().strip()
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                frame = json.loads(data)
                if "error" in frame:
                    raise RuntimeError(str(frame["error"])[:500])
                if frame.get("usage"):
                    usage = frame["usage"]
                for choice in frame.get("choices", []):
                    delta = choice.get("delta") or {}
                    word = delta.get("content") or ""
                    thought = delta.get("reasoning_content") or ""
                    if word or thought:
                        now = time.perf_counter()
                        if first is None:
                            first = now
                        if first_answer is None and word.strip():
                            first_answer = now
                        last = now
                        chunks.append(word)
                        reasoning.append(thought)
                    if choice.get("finish_reason"):
                        finish = choice["finish_reason"]
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"HTTP {exc.code}: {exc.read(800).decode(errors='replace')}") from None
    ended = time.perf_counter()
    tokens = usage.get("completion_tokens", 0)
    answer = "".join(chunks).strip()
    has_output = bool(answer) or (case == "warmup" and any(reasoning))
    if not has_output or not finish or tokens < 2 or first is None or last <= first:
        raise RuntimeError(f"Incomplete answer: finish={finish!r}, tokens={tokens}")
    result = {
        "label": args.label, "model": args.model, "port": args.port, "case": case,
        "seed": payload.get("seed"), "temperature": payload.get("temperature"), "max_tokens": token_limit,
        "input": usage.get("prompt_tokens"), "output": tokens, "finish": finish,
        "decode_tps": round((tokens - 1) / (last - first), 2),
        "wall_tps": round(tokens / (ended - started), 2), "ttft_s": round(first - started, 3),
        "wall_s": round(ended - started, 3), "reasoning_chars": sum(map(len, reasoning)),
        "thinking": "server_default" if args.server_defaults else args.thinking,
        "reasoning_tokens": (usage.get("completion_tokens_details") or {}).get("reasoning_tokens"),
        "first_answer_s": round(first_answer - started, 3) if first_answer is not None else None,
    }
    if case in EDIT_ERRORS:
        source = PROMPTS[case].split("\n\n", 1)[1].strip()
        result["source_similarity"] = round(difflib.SequenceMatcher(None, source, answer, autojunk=False).ratio(), 3)
        result["remaining_typos"] = [error for error in EDIT_ERRORS[case] if error in answer]
    if case in ("tests", "lru", "api") and finish == "stop":
        fenced = re.search(r"```(?:python)?\s*\n(.*?)```", answer, re.DOTALL)
        code = fenced[1] if fenced else answer
        try:
            tree = ast.parse(code)
        except SyntaxError:
            result["python_syntax_ok"] = False
        else:
            result["python_syntax_ok"] = True
            result["test_methods"] = sum(isinstance(node, ast.FunctionDef) and node.name.startswith("test_")
                                         for node in ast.walk(tree))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--label", required=True)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--model", default="Qwen4-35B-A3B-oQ4e-mtp")
    parser.add_argument("--settings", type=pathlib.Path, default=pathlib.Path.home()/".omlx/settings.json")
    parser.add_argument("--no-auth", action="store_true", help="For a loopback server that does not require a key")
    parser.add_argument("--cases", nargs="+", choices=PROMPTS, default=["zh", "en", "code"])
    parser.add_argument("--max-tokens", type=int, default=512)
    parser.add_argument("--temperature", type=float, default=1.0)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--server-defaults", action="store_true", help="Use the server's sampling and reasoning defaults")
    mode.add_argument("--thinking", choices=("off", "low", "high"), default="off",
                      help="Reasoning effort sent in the model's chat template (default: off)")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--rounds", type=int, default=1)
    parser.add_argument("--warmup", action="store_true")
    parser.add_argument("--out", type=pathlib.Path, default=pathlib.Path("reproduction-output/short-runs.jsonl"))
    args = parser.parse_args()
    key = None if args.no_auth else (os.environ.get("OMLX_API_KEY") or json.loads(args.settings.expanduser().read_bytes())["auth"]["api_key"])
    args.out.parent.mkdir(parents=True, exist_ok=True)
    if args.warmup:
        measure(args, "warmup", 48, key)
    for _ in range(args.rounds):
        for case in args.cases:
            row = measure(args, case, args.max_tokens, key)
            with args.out.open("a", encoding="utf-8") as file:
                file.write(json.dumps(row, ensure_ascii=False) + "\n")
            print(f"{case:7} {row['output']:4} tokens  {row['decode_tps']:7.2f} decode TPS  "
                  f"{row['ttft_s']:.2f}s TTFT  {row['wall_s']:.2f}s total", flush=True)


if __name__ == "__main__":
    main()
