"""Replay the held-out cases through lockmerge with the development set's own grading.

`grade` and `summarise` are imported from `results/lockmerge-2026-11-25/evaluate.py` unchanged
(registration §4). Only the cases differ: they are the mined set's, cut by the registration's
stopping rule. Wilson 95% intervals are added after the unchanged summary.

    PYTHONPATH=src:lockmerge/src python score.py \\
        REPO_ROOT MINED_JSONL CANDIDATES_JSON CACHE OUT_DIR [RENAMED_TXT]

RENAMED_TXT (from `renames.py`) lists candidates that are an earlier study's repository under a
new name. They are dropped from the pools before the stopping rule is applied, as the name check
would have dropped them had it seen through the rename.
"""

from __future__ import annotations

import concurrent.futures
import json
import math
import sys
from pathlib import Path, PurePosixPath

TARGET = 300


def wilson(k: int, n: int) -> str:
    if not n:
        return "n/a"
    z, p = 1.959964, k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return f"{max(0, centre - half):.3f}-{min(1, centre + half):.3f}"


def cut(mined: list[dict], candidates: dict) -> tuple[list[dict], dict]:
    """The registration's stopping rule: each pool in order, up to the repository crossing 300."""
    by = {(r["pool"], r["repo"]): r for r in mined}
    chosen, used = [], {}
    for pool in ("npm", "composer"):
        total, repos = 0, []
        for entry in candidates[pool]["kept"]:
            row = by.get((pool, entry["repo"]))
            if row is None:
                break
            repos.append(row)
            total += len(row["cases"])
            if total >= TARGET:
                break
        used[pool] = repos
        chosen += [c for r in repos for c in r["cases"]]
    return chosen, used


def main() -> int:
    root, mined_path, cand_path, cache, out = (Path(a) for a in sys.argv[1:6])
    sys.path.insert(0, str(root / "results/lockmerge-2026-11-25"))
    import evaluate  # noqa: E402

    mined = [json.loads(line) for line in mined_path.read_text().splitlines()]
    candidates = json.loads(cand_path.read_text())
    if len(sys.argv) > 6:
        renamed = {line.split("\t")[0] for line in Path(sys.argv[6]).read_text().splitlines()}
        for pool in candidates.values():
            pool["kept"] = [e for e in pool["kept"] if e["repo"] not in renamed]
    cases, used = cut(mined, candidates)
    print(f"{len(cases)} held-out cases", file=sys.stderr)
    with concurrent.futures.ThreadPoolExecutor(12) as pool:
        rows = list(pool.map(lambda c: evaluate.grade(c, cache), cases))
    out.mkdir(parents=True, exist_ok=True)
    with (out / "cases.jsonl").open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, sort_keys=True) + "\n")
    summary = evaluate.summarise(rows)

    extra = ["", "Wilson 95% intervals (added; not in evaluate.py):"]
    graded = [r for r in rows if r["status"] == "graded"]
    for kind, modes in (
        ("package-lock.json", ("driver",)),
        ("npm-shrinkwrap.json", ("driver",)),
        ("composer.lock", ("driver", "resolve")),
    ):
        group = [r for r in graded if PurePosixPath(r["path"]).name == kind]
        if not group:
            continue
        for mode in modes:
            merged = [r for r in group if r[mode]["merged"]]
            judged = [r for r in merged if r[mode]["valid"] is not None]
            ok = sum(1 for r in judged if r[mode]["valid"])
            same = sum(1 for r in merged if r[mode]["same_set"])
            extra.append(
                f"  {kind} {mode}: merged {len(merged)}/{len(group)} "
                f"[{wilson(len(merged), len(group))}]; "
                f"valid {ok}/{len(judged)} [{wilson(ok, len(judged))}]; "
                f"same packages {same}/{len(merged)} [{wilson(same, len(merged))}]"
            )
            for r in judged:
                if not r[mode]["valid"] and r["maintainer_valid"]:
                    extra.append(
                        f"    INVALID where maintainer valid: {r['repo']} {r['merge']} {r['path']}"
                    )
    extra.append("")
    extra.append("repositories in the cut, cases each:")
    for pool, repos in used.items():
        extra.append(f"  {pool}: " + ", ".join(f"{r['repo']} {len(r['cases'])}" for r in repos))
    summary += "\n".join(extra) + "\n"
    (out / "summary.txt").write_text(summary, encoding="utf-8")
    sys.stdout.write(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
