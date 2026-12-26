"""Re-grade the Composer cases with a changed lockmerge, and compare with the earlier grades.

Run from the root of the checkout whose lockmerge is to be graded. Grading is
`results/lockmerge-2026-11-25/evaluate.py`'s own `grade` and `summarise`, unchanged.

    PYTHONPATH=src:lockmerge/src python rescore_composer.py ROOT SET BEFORE_JSONL CACHE OUT_DIR

SET names the cases: `dev` (evaluate.cases()), or a JSON file of mined cases.
"""

from __future__ import annotations

import concurrent.futures
import json
import sys
from collections import Counter
from pathlib import Path


def main() -> int:
    root, which, before_path, cache, out = sys.argv[1], sys.argv[2], *map(Path, sys.argv[3:6])
    sys.path.insert(0, str(Path(root) / "results/lockmerge-2026-11-25"))
    import evaluate  # noqa: E402

    if which == "dev":
        cases = evaluate.cases()
    else:
        cases = json.loads(Path(which).read_text())
    cases = [c for c in cases if c["path"].rsplit("/", 1)[-1] == "composer.lock"]
    with concurrent.futures.ThreadPoolExecutor(12) as pool:
        rows = list(pool.map(lambda c: evaluate.grade(c, cache), cases))
    out.mkdir(parents=True, exist_ok=True)
    with (out / "cases.jsonl").open("w") as fh:
        for row in rows:
            fh.write(json.dumps(row, sort_keys=True) + "\n")
    summary = evaluate.summarise(rows)
    changes: Counter[str] = Counter()
    detail = []
    if before_path.exists():
        before = {}
        for line in before_path.read_text().splitlines():
            r = json.loads(line)
            before[(r["repo"], r["merge"], r["path"])] = r
        for r in rows:
            b = before.get((r["repo"], r["merge"], r["path"]))
            if not b or r["status"] != "graded" or b["status"] != "graded":
                continue
            for mode in ("driver", "resolve"):
                was, now = b[mode], r[mode]
                if was["merged"] == now["merged"]:
                    continue
                key = f"{mode}: {'merged' if was['merged'] else 'declined'} -> " + (
                    "merged" if now["merged"] else "declined"
                )
                changes[key] += 1
                detail.append(
                    f"  {key}: {r['repo']} {r['merge'][:7]}; before valid={was.get('valid')}, "
                    f"same set={was.get('same_set')}; maintainer valid={r['maintainer_valid']}"
                )
    summary += "\nchanged against the earlier grades:\n"
    summary += "".join(f"  {k}: {v}\n" for k, v in sorted(changes.items())) or "  none\n"
    summary += "\n".join(detail) + "\n"
    (out / "summary.txt").write_text(summary)
    sys.stdout.write(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
