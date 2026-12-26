"""Find candidates that are renames of a repository the project already used.

GitHub keeps serving a repository under its old name after a rename or transfer, so the name
check in `candidates.py` misses them. Both names answer `git ls-remote` with the same tip; a
mined repository whose tip equals an excluded name's is that repository under a new name.

    python renames.py EXCLUDED_TXT MINED_REPOSITORIES_JSONL OUT_TXT
"""

from __future__ import annotations

import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor


def tip(repo: str) -> tuple[str, str | None]:
    try:
        out = subprocess.run(
            ["git", "ls-remote", f"https://github.com/{repo}", "HEAD"],
            capture_output=True,
            text=True,
            timeout=60,
            env={"GIT_TERMINAL_PROMPT": "0", "PATH": "/usr/bin:/bin", "HOME": "/root"},
        )
    except subprocess.TimeoutExpired:
        return repo, None
    return repo, (out.stdout.split() or [None])[0]


def main() -> int:
    excluded = open(sys.argv[1]).read().split()
    mined = [json.loads(line)["repo"] for line in open(sys.argv[2])]
    with ThreadPoolExecutor(16) as pool:
        old = dict(pool.map(tip, excluded))
        new = dict(pool.map(tip, mined))
    by_tip: dict[str, list[str]] = {}
    for name, sha in old.items():
        if sha:
            by_tip.setdefault(sha, []).append(name)
    lines = [
        f"{repo}\t{', '.join(by_tip[sha])}" for repo, sha in new.items() if sha and sha in by_tip
    ]
    with open(sys.argv[3], "w") as fh:
        fh.write("".join(line + "\n" for line in sorted(lines)))
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
