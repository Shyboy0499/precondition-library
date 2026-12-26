"""Candidate repositories for lockmerge's held-out test (#385), in the order they are mined.

Two pools, read from GitHub's repository search on the day it runs:

- composer: `language:PHP stars:>200 archived:false pushed:>2026-06-01`, by stars, first 300;
- npm: the same query for JavaScript and for TypeScript, first 300 each, merged by stars.

A candidate is dropped when the project has named it anywhere before (excluded.txt), when its
size is over 1,000,000 KB, or when its default branch has no root `composer.lock` (composer pool)
or `package-lock.json` (npm pool). Nothing here reads a merge.

    python candidates.py EXCLUDED_TXT OUT_JSON
"""

from __future__ import annotations

import json
import subprocess
import sys

QUERY = "language:{lang} stars:>200 archived:false pushed:>2026-06-01"
MAX_KB = 1_000_000


def gh(*argv: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["gh", "api", *argv], capture_output=True, text=True)


def search(lang: str) -> list[dict]:
    items = []
    for page in (1, 2, 3):
        out = gh(
            "-X",
            "GET",
            "search/repositories",
            "-f",
            f"q={QUERY.format(lang=lang)}",
            "-f",
            "sort=stars",
            "-f",
            "order=desc",
            "-f",
            "per_page=100",
            "-f",
            f"page={page}",
        )
        if out.returncode:
            raise RuntimeError(out.stderr)
        items += json.loads(out.stdout)["items"]
    return items


def has(repo: str, branch: str, path: str) -> bool:
    """Read from raw.githubusercontent.com, since the API answers only for attached repositories."""
    code = subprocess.run(
        [
            "curl",
            "-s",
            "-o",
            "/dev/null",
            "-I",
            "-w",
            "%{http_code}",
            f"https://raw.githubusercontent.com/{repo}/{branch}/{path}",
        ],
        capture_output=True,
        text=True,
    ).stdout.strip()
    return code == "200"


def main() -> int:
    excluded = set(open(sys.argv[1]).read().split())
    pools = {"composer": search("PHP"), "npm": search("JavaScript") + search("TypeScript")}
    pools["npm"].sort(key=lambda r: -r["stargazers_count"])
    out = {}
    for pool, lock in (("composer", "composer.lock"), ("npm", "package-lock.json")):
        kept, dropped = [], []
        for item in pools[pool]:
            repo = item["full_name"]
            if repo.lower() in excluded:
                dropped.append((repo, "named by an earlier study"))
            elif item["size"] > MAX_KB:
                dropped.append((repo, "over size limit"))
            elif not has(repo, item["default_branch"], lock):
                dropped.append((repo, f"no root {lock}"))
            else:
                kept.append(
                    {
                        "repo": repo,
                        "stars": item["stargazers_count"],
                        "default_branch": item["default_branch"],
                        "size_kb": item["size"],
                    }
                )
        out[pool] = {"kept": kept, "dropped": dropped}
        print(pool, len(kept), "kept of", len(pools[pool]), file=sys.stderr)
    json.dump(out, open(sys.argv[2], "w"), indent=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
