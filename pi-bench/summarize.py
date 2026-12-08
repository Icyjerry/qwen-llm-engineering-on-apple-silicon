"""Summarize local Pi runs without exporting prompts, responses or credentials."""
import argparse
from functools import cache
import hashlib
import json
from collections import defaultdict
from pathlib import Path
import statistics

from run import DATA


@cache
def session_audit(run_dir):
    session = Path(run_dir) / "session.jsonl"
    if not session.is_file():
        return None
    entries = [json.loads(line) for line in session.read_text().splitlines()]
    messages = [entry.get("message", {}) for entry in entries]
    results = {m["toolCallId"]: m for m in messages if m.get("role") == "toolResult"}
    previous, streak, longest, turns, tokens = None, 0, 0, 0, 0
    for m in messages:
        if m.get("role") != "assistant":
            continue
        calls = [b for b in m.get("content", []) if b.get("type") == "toolCall"]
        if len(calls) != 1 or calls[0]["id"] not in results:
            previous, streak = None, 0
            continue
        call = calls[0]
        result = results[call["id"]]
        key = [call["name"], call["arguments"], result.get("isError", False), result.get("content")]
        digest = hashlib.sha256(json.dumps(key, sort_keys=True).encode()).digest()
        streak = streak + 1 if digest == previous else 1
        longest = max(streak, longest)
        previous = digest
        if streak >= 3:
            turns += 1
            if m.get("stopReason") != "length":
                tokens += m.get("usage", {}).get("output", 0)
    return {"turns": turns, "tokens_outside_length_limited_turns": tokens, "longest": longest,
            "compactions": sum(entry.get("type") == "compaction" for entry in entries)}


def total(rows):
    span = sum(r['token_span'] for r in rows)
    decoding = sum(r['decode_s'] for r in rows)
    wall = sum(r['wall_s'] for r in rows)
    output = sum(sum(r['pi_tokens']) for r in rows)
    clipped = [n for r in rows for n, stop in zip(r['pi_tokens'], r.get('stop_reasons', [])) if stop == 'length']
    detailed = [s for r in rows if (s := session_audit(r['run_dir'])) is not None]
    repeat_tokens = sum(s["tokens_outside_length_limited_turns"] for s in detailed)
    unassisted = [r for r in rows if not (Path(r['run_dir']) / 'interventions.jsonl').exists()]
    measured = [t for r in rows for t in r['engine'] if t['output'] > 1 and t['tokens_per_cycle'] > 0]
    cycles = sum((t['output'] - 1) / t['tokens_per_cycle'] for t in measured)
    return {'tasks': len(rows), 'passed': sum(all(r['checks']) and r['cli_exit'] == 0 for r in rows),
            'verified_high_and_aligned': sum(r['all_high'] and r['aligned'] for r in rows),
            'passed_high_and_aligned': sum(all(r['checks']) and r['cli_exit'] == 0 and r['all_high'] and r['aligned'] for r in rows),
            'intervened_tasks': len(rows) - len(unassisted),
            'unassisted_passed_high_and_aligned': sum(all(r['checks']) and r['cli_exit'] == 0 and r['all_high'] and r['aligned'] for r in unassisted),
            'turns': sum(len(r['engine']) for r in rows), 'output_tokens': output,
            'wall_seconds': round(wall, 2), 'decode_seconds': round(decoding, 2),
            'decode_tps': round(span / decoding, 2) if decoding else None,
            'pi_tps': round(output / wall, 2) if wall else None,
            'mean_task_pi_tps': round(statistics.fmean(r['end_to_end_tps'] for r in rows), 2) if rows else None,
            'median_task_wall_seconds': round(statistics.median(r['wall_s'] for r in rows), 2) if rows else None,
            'length_limited_turns': len(clipped), 'length_limited_tokens': sum(clipped),
            'pi_tps_excluding_length_limited_outputs': round((output - sum(clipped)) / wall, 2) if wall else None,
            'audited_sessions': len(detailed), 'repeated_turns_after_second': sum(s['turns'] for s in detailed),
            'context_compactions': sum(s['compactions'] for s in detailed),
            'longest_identical_tool_call_streak': max((s['longest'] for s in detailed), default=0),
            'pi_tps_excluding_stalled_outputs': (round((output - sum(clipped) - repeat_tokens) / wall, 2)
                                                 if wall and len(detailed) == len(rows) else None),
            'tokens_per_cycle': round(sum(t['output'] - 1 for t in measured) / cycles, 2) if cycles else None,
            'ttft_seconds_total': round(sum(t['ttft_s'] for r in rows for t in r['engine']), 2)}


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', type=Path, help='Write shareable metrics as JSON')
    args = p.parse_args()
    groups = defaultdict(list)
    for line in (DATA / 'results.jsonl').read_text().splitlines():
        run = json.loads(line)
        groups[run['label']].append(run)
    summaries = {label: total(runs) for label, runs in groups.items()}
    print('profile              passed   output  seconds   decode    Pi TPS  tok/cycle')
    for label, m in summaries.items():
        rate = lambda key: f'{m[key]:.2f}' if m[key] is not None else '–'
        print(f"{label:20s} {m['passed']}/{m['tasks']:<3} {m['output_tokens']:7d} {m['wall_seconds']:8.1f}"
              f" {rate('decode_tps'):>8} {rate('pi_tps'):>9} {rate('tokens_per_cycle'):>10}")
    if args.output:
        tasks = [{**total([r]), 'profile': label, 'case': r['case'],
                  'attempts': r.get('attempts', 1), 'tools': len(r['tool_names']),
                  'cli_exit': r['cli_exit'], 'project_and_independent_checks': r['checks'],
                  'engine_output_tokens': r['tokens'], 'pi_output_tokens': sum(r['pi_tokens']),
                  'high_on_every_model_request': r['all_high'], 'pi_and_engine_token_counts_match': r['aligned']}
                 for label, rows in groups.items() for r in rows]
        data = {'model': 'mlx-community/Qwen4-35B-A3B-oQ4e-mtp', 'draft': 'RadixArk/Qwen4-35B-A3B-Dflash2',
                'machine': 'Apple M3 Max, 40-core GPU, 64 GiB', 'context_window': 65536,
                'pi_tps_definition': 'Pi completion tokens including thinking and tool calls, divided by elapsed '
                                     'seconds through independent tests. Model loading precedes the timer.',
                'decode_tps_definition': 'Approximate pooled engine decode rate from per-request metrics.',
                'profiles': summaries, 'tasks': tasks}
        args.output.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
