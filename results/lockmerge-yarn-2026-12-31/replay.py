"""Replay real yarn.lock merge conflicts through lockmerge, and ask Yarn about each merge.

    python results/lockmerge-yarn-2026-12-31/replay.py REPOS_DIR OUT_DIR [OWNER/NAME,...]
    python results/lockmerge-yarn-2026-12-31/replay.py --summarise OUT_DIR/cases.jsonl

REPOS_DIR holds bare, blob-less clones (`git clone --bare --filter=blob:none URL NAME.git`) of
the repositories in `repositories.txt`. lockmerge is imported from `lockmerge/src`.

Cases: every merge commit (latest 3,000 that touch it) whose two parents both changed the root
`yarn.lock` since their merge base, in different ways, and where `git merge-file` leaves the
file conflicted. Each is merged by lockmerge from the base and the two parents.

Each merge lockmerge makes is graded against the maintainer's merged file (the same entries,
the same bytes) and, for Yarn 2 and later, by Yarn itself: the merge commit's tree with its
`package.json` files, `.yarnrc.yml` and `.yarn/patches/` as committed and every other file
empty, then `yarn install --mode=update-lockfile`, which must leave the file as it is. Where
the maintainer edited a `package.json` in the merge commit itself, the tree gets what `git
merge-file` makes of the two parents' versions instead, since that is what a lock file merged
from the parents has to fit; where git can't merge it either, the maintainer's stays. Yarn
runs from corepack at the version the repository pins (`packageManager`, or the version in
`.yarnrc.yml`'s `yarnPath`); `yarnPath` and `plugins` are dropped, so no code from the
repository runs. When the version can't be told or corepack can't fetch it, the merge is not
judged. Yarn 1 has no such check, so Yarn 1 merges are graded against the maintainer only.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "lockmerge" / "src"))

import lockmerge  # noqa: E402
from lockmerge import yarn  # noqa: E402

HERE = Path(__file__).resolve().parent


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    return done.stdout.strip()


def blob(repo: Path, oid: str) -> bytes:
    done = subprocess.run(["git", "-C", str(repo), "cat-file", "blob", oid], capture_output=True)
    return done.stdout


def fetch(repo: Path, oids: list[str]) -> None:
    for i in range(0, len(oids), 200):
        subprocess.run(
            [
                "git",
                "-C",
                str(repo),
                "-c",
                "fetch.negotiationAlgorithm=noop",
                "fetch",
                "-q",
                "--no-tags",
                "--filter=blob:none",
                "origin",
                *oids[i : i + 200],
            ],
            capture_output=True,
        )


def candidates(repo: Path) -> list[dict]:
    found = []
    for line in git(
        repo, "log", "--merges", "--format=%H %P", "-n", "3000", "--", "yarn.lock"
    ).splitlines():
        parts = line.split()
        if len(parts) != 3:
            continue
        merge, ours, theirs = parts
        base = git(repo, "merge-base", ours, theirs)
        if not base:
            continue
        blobs = [git(repo, "rev-parse", f"{c}:yarn.lock") for c in (base, ours, theirs, merge)]
        if any(len(b) != 40 for b in blobs) or blobs[0] in blobs[1:3] or blobs[1] == blobs[2]:
            continue
        found.append({"merge": merge, "parents": [ours, theirs], "blobs": blobs})
    fetch(repo, sorted({b for c in found for b in c["blobs"]}))
    return found


def conflicted(texts: list[str]) -> bool:
    with tempfile.TemporaryDirectory() as d:
        paths = []
        for name, text in zip(("base", "ours", "theirs"), texts):
            Path(d, name).write_text(text, encoding="utf-8", newline="")
            paths.append(str(Path(d, name)))
        done = subprocess.run(
            ["git", "merge-file", "-p", "-q", paths[1], paths[0], paths[2]], capture_output=True
        )
    return done.returncode != 0


def manifests_edited_in_merge(repo: Path, case: dict) -> list[str]:
    """`package.json` files where the merge commit has something other than both parents' (or
    one parent's) version: the ones git's own merge might not reproduce. Those that come out
    the same as the committed file are dropped by `git_merged_manifests`."""
    ours, theirs = case["parents"]
    changed = set(git(repo, "diff", "--name-only", ours, theirs).split())
    return sorted(p for p in changed if p.rsplit("/", 1)[-1] == "package.json")


def git_merged_manifests(repo: Path, case: dict, paths: list[str]) -> tuple[dict, list[str]]:
    """What git's own merge makes of each `package.json` the maintainer edited in the merge
    commit: a lock file merged from the two parents has to fit those, not the maintainer's
    later edits. Paths git can't merge cleanly come back as the second value."""
    merged: dict[str, bytes] = {}
    conflicted: list[str] = []
    base = git(repo, "merge-base", *case["parents"])
    for path in paths:
        texts = []
        for commit in (base, *case["parents"]):
            oid = git(repo, "rev-parse", f"{commit}:{path}")
            if len(oid) == 40:
                fetch(repo, [oid])
            texts.append(blob(repo, oid).decode("utf-8") if len(oid) == 40 else "")
        committed = git(repo, "rev-parse", f"{case['merge']}:{path}")
        if len(committed) == 40:
            fetch(repo, [committed])
        if not texts[1] or not texts[2]:
            added = texts[1] or texts[2]
            if not texts[0] and len(committed) == 40 and blob(repo, committed) != added.encode():
                merged[path] = added.encode("utf-8")  # added on one side: git takes it
            continue  # deleted on a side: nothing to put in its place
        with tempfile.TemporaryDirectory() as d:
            files = []
            for name, text in zip(("base", "ours", "theirs"), texts):
                Path(d, name).write_text(text, encoding="utf-8", newline="")
                files.append(str(Path(d, name)))
            done = subprocess.run(
                ["git", "merge-file", "-p", "-q", files[1], files[0], files[2]],
                capture_output=True,
            )
        try:
            json.loads(done.stdout.decode("utf-8"))
            clean = done.returncode == 0
        except ValueError:
            clean = False  # merged line by line into something that isn't JSON
        if clean:
            if len(committed) != 40 or blob(repo, committed) != done.stdout:
                merged[path] = done.stdout  # the maintainer's differs from git's merge
        elif len(committed) == 40:
            conflicted.append(path)
    return merged, conflicted


def layout(repo: Path, merge: str, work: Path, manifests: dict[str, bytes]) -> str | None:
    """The merge commit's tree as Yarn needs it, with `manifests` in place of the committed
    files at those paths; the Yarn version it pins, if it says."""
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    real = []
    for line in git(repo, "ls-tree", "-r", "--full-tree", merge).splitlines():
        meta, path = line.split("\t", 1)
        mode, kind, oid = meta.split()
        if kind != "blob" or mode == "120000":
            continue
        target = work / path
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.name in ("package.json", ".yarnrc.yml") or "/.yarn/patches/" in f"/{path}":
            real.append((target, oid, path))
        elif not path.startswith((".yarn/releases/", ".yarn/plugins/")):
            target.touch()
    fetch(repo, [oid for _, oid, _ in real])
    version = None
    for target, oid, path in real:
        data = manifests.get(path) or blob(repo, oid)
        if path == ".yarnrc.yml":
            text = data.decode("utf-8")
            found = re.search(r"(?m)^yarnPath:.*yarn-(?:berry-)?(\d[\w.-]*?)\.c?js", text)
            version = found.group(1) if found else None
            text = re.sub(r"(?m)^yarnPath:.*\n", "", text)
            text = re.sub(r"(?ms)^plugins:\n(?:[ -].*\n)*", "", text)
            data = text.encode("utf-8")
        target.write_bytes(data)
    manager = json.loads((work / "package.json").read_text(encoding="utf-8")).get("packageManager")
    if manager:
        return manager.split("+")[0]
    return f"yarn@{version}" if version else None


def yarn1_ranges_missing(
    repo: Path, merge: str, lock: str, manifests: dict[str, bytes]
) -> list[str] | None:
    """Yarn 1: the ranges the root's and its workspaces' `package.json` files ask for that the
    file has no entry for, which is what makes `yarn install --frozen-lockfile` fail. Checked
    here, not by Yarn: Yarn 1 has no way to check a lock file without installing it."""
    files = {}
    for line in git(repo, "ls-tree", "-r", "--full-tree", merge).splitlines():
        meta, path = line.split("\t", 1)
        if path.rsplit("/", 1)[-1] == "package.json" and "node_modules/" not in path:
            files[path] = meta.split()[2]

    def read(path: str) -> dict:
        data = manifests.get(path)
        if data is None:
            fetch(repo, [files[path]])
            data = blob(repo, files[path])
        try:
            found = json.loads(data.decode("utf-8"))
        except ValueError:
            return {}
        return found if isinstance(found, dict) else {}

    if "package.json" not in files:
        return None
    root = read("package.json")
    patterns = root.get("workspaces", [])
    if isinstance(patterns, dict):
        patterns = patterns.get("packages", [])
    globs = [
        re.compile(re.escape(p.rstrip("/")).replace(r"\*\*", ".*").replace(r"\*", "[^/]*") + "$")
        for p in patterns
        if isinstance(p, str)
    ]
    chosen = ["package.json"] + [
        path
        for path in files
        if "/" in path and any(g.match(path.rsplit("/", 1)[0]) for g in globs)
    ]
    manifests_read = {path: read(path) for path in chosen}
    workspaces = {m.get("name") for m in manifests_read.values()}
    try:
        entries = yarn.parse(lock).entries.values()
    except yarn.UnreadableError:
        return None
    provided = {d for entry in entries for d in entry.descriptors}
    missing = []
    for path, manifest in manifests_read.items():
        for section in ("dependencies", "devDependencies", "optionalDependencies"):
            for name, wanted in (manifest.get(section) or {}).items():
                if name in workspaces or not isinstance(wanted, str):
                    continue
                if f"{name}@{wanted}" not in provided:
                    missing.append(f"{path}: {name}@{wanted}")
    return missing


CACHE: dict[str, list] = {}


def yarn_accepts(
    repo: Path, merge: str, lock: str, work: Path, manifests: dict[str, bytes] | None = None
) -> tuple[bool | None, str]:
    """Cached by the merge commit, the file's hash and the manifests swapped in, in
    OUT_DIR/yarn-cache.jsonl, so a re-run asks Yarn only about what it hasn't seen."""
    manifests = manifests or {}
    digest = hashlib.sha256(lock.encode("utf-8"))
    for path in sorted(manifests):
        digest.update(path.encode("utf-8") + b"\0" + manifests[path])
    key = f"{merge} {digest.hexdigest()}"
    if key not in CACHE:
        CACHE[key] = list(_yarn_accepts(repo, merge, lock, work, manifests))
        with (work.parent / "yarn-cache.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"key": key, "result": CACHE[key]}) + "\n")
    accepted, error = CACHE[key]
    return accepted, error


def _yarn_accepts(
    repo: Path, merge: str, lock: str, work: Path, manifests: dict[str, bytes]
) -> tuple[bool | None, str]:
    manager = layout(repo, merge, work, manifests)
    if manager is None or not manager.startswith("yarn@") or manager.startswith("yarn@1"):
        return None, f"no Yarn 2+ version pinned ({manager})"
    (work / "yarn.lock").write_text(lock, encoding="utf-8", newline="")
    env = dict(
        os.environ,
        NODE_USE_ENV_PROXY="1",
        COREPACK_ENABLE_DOWNLOAD_PROMPT="0",
        COREPACK_ENABLE_STRICT="0",
        YARN_ENABLE_GLOBAL_CACHE="1",
        YARN_ENABLE_TELEMETRY="0",
    )
    done = subprocess.run(
        ["corepack", manager, "install", "--mode=update-lockfile"],
        cwd=work,
        capture_output=True,
        text=True,
        env=env,
        timeout=1800,
    )
    output = (done.stdout + done.stderr).replace(str(work), "<tree>")
    if ("cli-dist" in output and "404" in output) or "Usage Error" in output:
        return None, f"corepack can't run {manager}"
    after = (work / "yarn.lock").read_text(encoding="utf-8")
    if done.returncode != 0:
        errors = [line for line in output.splitlines() if "YN0028" in line or "rror" in line]
        return False, " | ".join(errors[:3])[:300]
    if after != lock:
        changed = [
            line
            for line in difflib.unified_diff(
                lock.splitlines(), after.splitlines(), lineterm="", n=0
            )
            if line[:1] in "+-" and line[:3] not in ("+++", "---")
        ]
        return False, f"Yarn rewrites {len(changed)} lines: " + " / ".join(changed[:4])[:300]
    return True, ""


def _kind(reason: str) -> str:
    if "changed differently on both sides" in reason:
        return "a package changed differently on both sides"
    if "removed on one side, changed on the other" in reason:
        return "a package removed on one side, changed on the other"
    if "resolves two ways" in reason:
        return "a descriptor resolves two ways"
    if "which nothing needs" in reason:
        return "the merge would leave a package nothing needs"
    if "onto or off its workspace" in reason:
        return "a side changed a workspace's version, so a range's resolution is Yarn's call"
    if "has two entries" in reason or "not an entry" in reason or "not part of it" in reason:
        return "a side's file is not one Yarn wrote (conflict markers, duplicates)"
    return reason.split(":")[0]


def summarise(rows: list[dict]) -> str:
    lines = [
        f"conflicted yarn.lock merges: {len(rows)} from "
        f"{len({r['repo'] for r in rows})} repositories"
    ]
    for fmt in ("berry", "v1"):
        rs = [r for r in rows if r["format"] == fmt]
        if not rs:
            continue
        merged = [r for r in rs if r["merged"]]
        lines += [
            f"{'Yarn 2+' if fmt == 'berry' else 'Yarn 1'}: {len(rs)}",
            f"  merged: {len(merged)}",
            f"    same entries as the maintainer: {sum(bool(r['same_entries']) for r in merged)}; "
            f"same bytes: {sum(r['same_bytes'] for r in merged)}",
        ]
        if fmt == "berry":
            judged = [r for r in merged if r["yarn_accepts"] is not None]
            rejected = [r for r in judged if not r["yarn_accepts"]]
            unmergeable = [r for r in rejected if r["manifests_git_could_not_merge"]]
            plain = [r for r in rejected if not r["manifests_git_could_not_merge"]]
            lines += [
                f"    Yarn accepts it unchanged: {len(judged) - len(rejected)}",
                f"    Yarn rewrites it, but git can't merge a package.json there either "
                f"(graded on the maintainer's): {len(unmergeable)}",
                f"    Yarn rewrites it, and rejects the maintainer's own file too: "
                f"{sum(r['maintainer_accepted'] is False for r in plain)}",
                f"    Yarn rewrites it, accepts the maintainer's: "
                f"{sum(r['maintainer_accepted'] is True for r in plain)}",
                f"    not judged (no Yarn version to run): {len(merged) - len(judged)}",
            ]
        if fmt == "v1":
            short = [r for r in merged if r["ranges_missing"]]
            unmergeable = [r for r in short if r["manifests_git_could_not_merge"]]
            stale = [
                r
                for r in short
                if not r["manifests_git_could_not_merge"] and r.get("missing_from_a_parent_too")
            ]
            plain = [
                r
                for r in short
                if not r["manifests_git_could_not_merge"] and not r.get("missing_from_a_parent_too")
            ]
            lines += [
                f"    every range the merged package.json files ask for is in it: "
                f"{sum(r['ranges_missing'] == [] for r in merged)}",
                f"    a range is missing, but git can't merge a package.json there either: "
                f"{len(unmergeable)}",
                f"    a range is missing, and a parent's own file lacks it too: {len(stale)}",
                f"    a range is missing, and missing from the maintainer's file too: "
                f"{sum((r['maintainer_ranges_missing'] or 0) > 0 for r in plain)}",
                f"    a range is missing, and the maintainer's file has it: "
                f"{sum(r['maintainer_ranges_missing'] == 0 for r in plain)}",
                f"    a range is missing, and the maintainer's file isn't a yarn.lock: "
                f"{sum(r['maintainer_ranges_missing'] is None for r in plain)}",
            ]
        lines.append(f"  declined: {len(rs) - len(merged)}")
        reasons = Counter(_kind(r["reason"]) for r in rs if not r["merged"])
        lines += [f"    {n}  {reason}" for reason, n in reasons.most_common()]
    return "\n".join(lines) + "\n"


def main() -> int:
    if sys.argv[1] == "--summarise":
        cases = Path(sys.argv[2]).read_text(encoding="utf-8").splitlines()
        print(summarise([json.loads(line) for line in cases]), end="")
        return 0
    repos_dir, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    cache = out / "yarn-cache.jsonl"
    if cache.exists():
        for line in cache.read_text(encoding="utf-8").splitlines():
            CACHE[json.loads(line)["key"]] = json.loads(line)["result"]
    rows = []
    names = (HERE / "repositories.txt").read_text().split()
    if len(sys.argv) > 3:  # a comma-separated subset, to run repositories side by side
        names = [n for n in names if n in sys.argv[3].split(",")]
    for name in names:
        repo = repos_dir / (name.replace("/", "_") + ".git")
        listed = out / f"candidates-{name.replace('/', '_')}.json"
        if not listed.exists():
            listed.write_text(json.dumps(candidates(repo)), encoding="utf-8")
        for case in json.loads(listed.read_text(encoding="utf-8")):
            base, ours, theirs, maintainer = (blob(repo, b).decode("utf-8") for b in case["blobs"])
            if not conflicted([base, ours, theirs]):
                continue
            row: dict = {
                "repo": name,
                "merge": case["merge"],
                "format": "berry" if "\n__metadata:" in f"\n{ours}" else "v1",
            }
            outcome = lockmerge.merge("yarn.lock", base, ours, theirs)
            if isinstance(outcome, lockmerge.Merged):
                row["merged"] = True
                try:
                    row["same_entries"] = set(yarn.parse(outcome.text).entries) == set(
                        yarn.parse(maintainer).entries
                    )
                except yarn.UnreadableError:  # a maintainer's file Yarn didn't write
                    row["same_entries"] = None
                row["same_bytes"] = outcome.text == maintainer
                swapped, kept = git_merged_manifests(
                    repo, case, manifests_edited_in_merge(repo, case)
                )
                row["manifests_edited_in_merge"] = sorted([*swapped, *kept])
                row["manifests_git_could_not_merge"] = kept
                if row["format"] == "v1":
                    missing = yarn1_ranges_missing(repo, case["merge"], outcome.text, swapped)
                    row["ranges_missing"] = missing if missing is None else missing[:5]
                    if missing:
                        parents_missing: set[str] = set()
                        for parent in case["parents"]:
                            own = blob(repo, git(repo, "rev-parse", f"{parent}:yarn.lock"))
                            parents_missing |= set(
                                yarn1_ranges_missing(repo, parent, own.decode("utf-8"), {}) or []
                            )
                        row["missing_from_a_parent_too"] = all(
                            m in parents_missing for m in missing
                        )
                        theirs_missing = yarn1_ranges_missing(repo, case["merge"], maintainer, {})
                        row["maintainer_ranges_missing"] = (
                            None if theirs_missing is None else len(theirs_missing)
                        )
                if row["format"] == "berry":
                    row["yarn_accepts"], row["yarn_error"] = yarn_accepts(
                        repo, case["merge"], outcome.text, out / "work", swapped
                    )
                    row["maintainer_accepted"] = (
                        row["yarn_accepts"]
                        if row["yarn_accepts"] is not False
                        else yarn_accepts(repo, case["merge"], maintainer, out / "work")[0]
                    )
            else:
                row["merged"] = False
                row["reason"] = outcome.reasons[0]
            rows.append(row)
            print(json.dumps(row), flush=True)
    shutil.rmtree(out / "work", ignore_errors=True)
    with (out / "cases.jsonl").open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, sort_keys=True) + "\n")
    summary = summarise(rows)
    (out / "summary.txt").write_text(summary, encoding="utf-8")
    print(summary, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
