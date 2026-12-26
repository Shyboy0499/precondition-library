"""Check that no held-out merge commit appears in any earlier study's manifest.

python overlap.py REPO_ROOT CASES_JSONL
"""

from __future__ import annotations

import json
import sys
from pathlib import Path


def main() -> int:
    root, cases = Path(sys.argv[1]), Path(sys.argv[2])
    seen = set()
    for manifest in root.glob("results/**/manifest.json"):
        try:
            data = json.loads(manifest.read_text())
        except ValueError:
            continue
        for case in data.get("cases", []) if isinstance(data, dict) else []:
            seen.add(case.get("merge"))
    for row in (root / "results/lockmerge-2026-11-25/cases.jsonl").read_text().splitlines():
        seen.add(json.loads(row)["merge"])
    rows = [json.loads(line) for line in cases.read_text().splitlines()]
    shared = [r for r in rows if r["merge"] in seen]
    print(f"{len(shared)} of {len(rows)} held-out merges appear in an earlier study")
    for r in shared:
        print(" ", r["repo"], r["merge"])
    return 1 if shared else 0


if __name__ == "__main__":
    raise SystemExit(main())
