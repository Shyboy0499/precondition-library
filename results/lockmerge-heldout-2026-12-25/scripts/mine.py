"""Mine held-out `package-lock.json` and `composer.lock` conflicts (registration §3).

The mining is `precondition_library.studies.real_merges.mine` restricted to lockmerge's formats:
its `merge_tree` parser is copied here unchanged, because importing that module needs the
project's full dependency set. A repository is cloned bare, blobless and single-branch, whole;
`git merge-tree` fetches the blobs it needs.

    python mine.py CANDIDATES_JSON CLONES_DIR OUT_JSONL [--jobs N]
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

NPM = ("package-lock.json", "npm-shrinkwrap.json")
COMPOSER = ("composer.lock",)
CAP = 20
SCREEN = 400
TARGET = 300
_SUBMODULE_MODE = "160000"
_SUBMODULE_ADVICE = "Recursive merging with submodules"


def kind_of(path: str) -> str | None:
    name = path.rsplit("/", 1)[-1]
    return "npm" if name in NPM else "composer" if name in COMPOSER else None


def _git(cache: Path, *argv: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-c", "core.hooksPath=/dev/null", "-C", str(cache), *argv],
        capture_output=True,
        text=True,
        check=check,
        encoding="utf-8",
        errors="surrogateescape",
    )


def merge_tree(cache: Path, first: str, second: str) -> tuple[list[str], bool]:
    """`real_merges.merge_tree`: the conflicted paths, and whether a submodule or binary did."""
    result = _git(
        cache, "merge-tree", "--write-tree", "-z", "--messages", first, second, check=False
    )
    if result.returncode not in (0, 1):
        raise RuntimeError(f"merge-tree {first} {second}: {result.stderr.strip()}")
    head, _, messages = result.stdout.partition("\0\0")
    entries = head.split("\0")[1:]
    paths = sorted({entry.split("\t", 1)[1] for entry in entries if "\t" in entry})
    submodule = any(entry.startswith(_SUBMODULE_MODE + " ") for entry in entries)
    fields = messages.split("\0")
    binary = False
    position = 0
    while position < len(fields) and fields[position]:
        if not fields[position].isdigit():
            if not fields[position].startswith(_SUBMODULE_ADVICE):
                raise RuntimeError(f"merge-tree {first} {second}: unexpected message")
            submodule = True
            break
        count = int(fields[position])
        kind = fields[position + 1 + count]
        binary |= kind == "CONFLICT (binary)"
        position += count + 3
    return paths, submodule or binary


def changed(cache: Path, base: str, tip: str, kind: str) -> set[str]:
    names = _git(cache, "diff", "--no-renames", "--name-only", base, tip).stdout.splitlines()
    return {p for p in names if kind_of(p) == kind}


def mine_repo(entry: dict, pool: str, clones: Path) -> dict:
    repo, branch = entry["repo"], entry["default_branch"]
    cache = clones / repo.replace("/", "__")
    record = {"repo": repo, "pool": pool, "cases": [], "excluded": [], "screened": 0}
    if not (cache / "HEAD").exists():
        clone = subprocess.run(
            [
                "git",
                "clone",
                "-q",
                "--bare",
                "--filter=blob:none",
                "--single-branch",
                "--branch",
                branch,
                f"https://github.com/{repo}.git",
                str(cache),
            ],
            capture_output=True,
            text=True,
            timeout=3600,
        )
        if clone.returncode:
            record["error"] = "clone failed: " + clone.stderr.strip()[-200:]
            return record
    tip = _git(cache, "rev-parse", "HEAD").stdout.strip()
    record["tip"] = tip
    listed = _git(cache, "rev-list", "--merges", "--parents", tip).stdout.splitlines()
    two = [line.split() for line in listed if len(line.split()) == 3]
    record["two_parent_merges"] = len(two)
    for merge, first, second in two:
        if len(record["cases"]) >= CAP or record["screened"] >= SCREEN:
            break
        bases = _git(cache, "merge-base", "--all", first, second, check=False).stdout.split()
        if not bases:
            continue
        both = changed(cache, bases[0], first, pool) & changed(cache, bases[0], second, pool)
        if not both:
            continue
        record["screened"] += 1
        try:
            paths, odd = merge_tree(cache, first, second)
        except (RuntimeError, IndexError, ValueError) as error:
            record["excluded"].append(
                {"merge": merge, "reason": f"merge-tree failed: {error}"[:200]}
            )
            continue
        locks = [p for p in paths if kind_of(p) == pool]
        if not locks:
            continue
        if len(bases) > 1:
            record["excluded"].append({"merge": merge, "reason": "criss-cross"})
            continue
        if odd:
            record["excluded"].append({"merge": merge, "reason": "submodule or binary conflict"})
            continue
        for path in locks:
            if len(record["cases"]) < CAP:
                record["cases"].append(
                    {
                        "repo": repo,
                        "merge": merge,
                        "base": bases[0],
                        "ours": first,
                        "theirs": second,
                        "path": path,
                        "study": f"heldout-{pool}",
                    }
                )
    return record


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("candidates", type=Path)
    parser.add_argument("clones", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--jobs", type=int, default=6)
    args = parser.parse_args()
    args.clones.mkdir(parents=True, exist_ok=True)
    pools = json.loads(args.candidates.read_text())
    done: dict[str, dict] = {}
    if args.out.exists():
        for line in args.out.read_text().splitlines():
            row = json.loads(line)
            done[(row["pool"], row["repo"])] = row
    lock = threading.Lock()
    for pool in ("npm", "composer"):
        order = [e for e in pools[pool]["kept"]]
        results: dict[int, dict] = {}

        def enough() -> bool:
            total = 0
            for i in range(len(order)):
                if i not in results:
                    return False
                total += len(results[i]["cases"])
                if total >= TARGET:
                    return True
            return False

        def run(i: int) -> None:
            key = (pool, order[i]["repo"])
            if key in done:
                results[i] = done[key]
                return
            if enough():
                return
            row = mine_repo(order[i], pool, args.clones)
            shutil.rmtree(args.clones / order[i]["repo"].replace("/", "__"), ignore_errors=True)
            with lock:
                results[i] = row
                with args.out.open("a") as fh:
                    fh.write(json.dumps(row) + "\n")
                print(
                    pool,
                    i,
                    row["repo"],
                    len(row["cases"]),
                    row.get("error", ""),
                    file=sys.stderr,
                    flush=True,
                )

        with ThreadPoolExecutor(args.jobs) as ex:
            list(ex.map(run, range(len(order))))
        total = 0
        for i in range(len(order)):
            if i not in results:
                break
            total += len(results[i]["cases"])
            if total >= TARGET:
                break
        print(pool, "cases in the cut:", total, "repos:", i + 1, file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
