"""Continue the composer pool (registration §2, with the deviation in the README).

The registration's fallback, the same query with `stars:>50`, returns the same first 300
repositories as `stars:>200` when sorted by stars, so it adds nothing. Its results 301 to 1000
(pages 4 to 10, the search API's limit) continue the pool instead, with the same drops.

    python candidates_more.py EXCLUDED_TXT CANDIDATES_JSON
"""

import json
import sys

sys.path.insert(0, __import__("os").path.dirname(__file__))
from candidates import MAX_KB, gh, has


def main():
    excluded = set(open(sys.argv[1]).read().split())
    data = json.load(open(sys.argv[2]))
    listed = {r["repo"] for r in data["composer"]["kept"]} | {
        r[0] for r in data["composer"]["dropped"]
    }
    q = "language:PHP stars:>50 archived:false pushed:>2026-06-01"
    items = []
    for page in range(4, 11):
        out = gh(
            "-X",
            "GET",
            "search/repositories",
            "-f",
            f"q={q}",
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
            print("search stopped at page", page, out.stderr[:200], file=sys.stderr)
            break
        items += json.loads(out.stdout)["items"]
    kept, dropped = [], []
    for item in items:
        repo = item["full_name"]
        if repo in listed:
            continue
        if repo.lower() in excluded:
            dropped.append((repo, "named by an earlier study"))
        elif item["size"] > MAX_KB:
            dropped.append((repo, "over size limit"))
        elif not has(repo, item["default_branch"], "composer.lock"):
            dropped.append((repo, "no root composer.lock"))
        else:
            kept.append(
                {
                    "repo": repo,
                    "stars": item["stargazers_count"],
                    "default_branch": item["default_branch"],
                    "size_kb": item["size"],
                }
            )
    data["composer"]["kept"] += kept
    data["composer"]["dropped"] += dropped
    data["composer"]["continued"] = {
        "query": q,
        "pages": "4-10",
        "kept": len(kept),
        "read": len(items),
    }
    json.dump(data, open(sys.argv[2], "w"), indent=1)
    print("added", len(kept), "of", len(items), file=sys.stderr)


main()
