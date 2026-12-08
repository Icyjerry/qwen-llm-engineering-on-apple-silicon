"""Recompute the two three-row Oracle bounds from anonymized tree-replay.csv.

Each y marks a match to the recorded continuation at one draft position.
Prefix lengths include the root. Run with Python 3.10+ from any directory.
"""

import csv
from pathlib import Path


def prefix_lengths(draft, lookup):
    assert len(draft) == len(lookup) <= 7 and set(draft + lookup) <= {"y", "-"}
    single_source = 1 + max(len(hits) - len(hits.lstrip("y")) for hits in (draft, lookup))
    lookup_live = draft_live = True
    reachable = 1
    for draft_hit, lookup_hit in zip(draft, lookup):
        lookup_live = lookup_live and lookup_hit == "y"
        if not (lookup_live or (draft_live and draft_hit == "y")):
            break
        # A lookup path that overlaps the shortlist can grow draft children again.
        draft_live = draft_hit == "y"
        reachable += 1
    return single_source, reachable


if __name__ == "__main__":
    with Path(__file__).with_name("tree-replay.csv").open(encoding="utf-8", newline="") as source:
        rows = list(csv.DictReader(source))
    stock_total = rerank_total = single_total = reachable_total = 0
    changed = []
    for row in rows:
        single, reachable = prefix_lengths(row["gold_in_top16"], row["gold_matches_lookup"])
        assert (single, reachable) == (int(row["single_source_prefix"]), int(row["reachable_prefix"]))
        stock, rerank = int(row["stock"]), int(row["rerank3"])
        old_bound, bound = min(stock + 3, single), min(stock + 3, reachable)
        assert 1 <= stock <= bound and 1 <= rerank <= bound
        if old_bound != bound:
            changed.append(row["cycle"])
        stock_total += stock
        rerank_total += rerank
        single_total += old_bound
        reachable_total += bound

    print(f"Cycles: {len(rows)}. Changed capped bound in cycle(s): {', '.join(changed)}.")
    for label, total in (("Stock", stock_total), ("Actual rerank", rerank_total),
                         ("Single-source Oracle", single_total), ("Reachable Oracle", reachable_total)):
        print(f"{label:20} {total:5,} tokens  {total / len(rows):.3f}/cycle  "
              f"{total / stock_total - 1:+.1%} vs stock")
