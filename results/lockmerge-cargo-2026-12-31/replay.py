"""Replay real Cargo.lock merge conflicts through lockmerge, and ask cargo about each merge.

    python results/lockmerge-cargo-2026-12-31/replay.py REPOS_DIR OUT_DIR

REPOS_DIR holds bare, blob-less clones (`git clone --bare --filter=blob:none URL NAME.git`) of
the repositories in `repositories.txt`. lockmerge is imported from `lockmerge/src`.

Cases: every merge commit (latest 3,000 that touch it) whose two parents both changed the root
`Cargo.lock` since their merge base, in different ways, and where `git merge-file` leaves the
file conflicted. Each is merged by lockmerge from the base and the two parents.

Each merge lockmerge makes is graded twice: the same `(name, version, source)` set as the
maintainer's merged file, and whether `cargo metadata --locked` accepts it unchanged on the
merge commit's tree (its `Cargo.toml` files as committed; every other file is created empty,
which is all `cargo metadata` reads of them). That second check reaches the crates.io index and
any git dependency.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "lockmerge" / "src"))

import lockmerge  # noqa: E402
from lockmerge import cargo  # noqa: E402


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    return done.stdout.strip()


def blob(repo: Path, oid: str) -> str:
    done = subprocess.run(["git", "-C", str(repo), "cat-file", "blob", oid], capture_output=True)
    return done.stdout.decode("utf-8")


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
        repo, "log", "--merges", "--format=%H %P", "-n", "3000", "--", "Cargo.lock"
    ).splitlines():
        parts = line.split()
        if len(parts) != 3:
            continue
        merge, ours, theirs = parts
        base = git(repo, "merge-base", ours, theirs)
        if not base:
            continue
        blobs = [git(repo, "rev-parse", f"{c}:Cargo.lock") for c in (base, ours, theirs, merge)]
        if any(len(b) != 40 for b in blobs) or blobs[1] == blobs[0] or blobs[2] == blobs[0]:
            continue
        if blobs[1] == blobs[2]:
            continue
        found.append({"repo": repo.name.removesuffix(".git"), "merge": merge, "blobs": blobs})
    fetch(repo, sorted({b for c in found for b in c["blobs"]}))
    return found


def conflicted(texts: list[str]) -> bool:
    with tempfile.TemporaryDirectory() as d:
        paths = []
        for name, text in zip(("base", "ours", "theirs"), texts):
            Path(d, name).write_text(text, encoding="utf-8")
            paths.append(str(Path(d, name)))
        done = subprocess.run(
            ["git", "merge-file", "-p", "-q", paths[1], paths[0], paths[2]], capture_output=True
        )
    return done.returncode != 0


def keys(text: str) -> set[tuple[str, str, str]]:
    return {(p["name"], p["version"], p.get("source", "")) for p in cargo.parse(text)[2]}


def cargo_accepts(repo: Path, merge: str, lock: str, work: Path) -> tuple[bool, str]:
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    manifests = []
    for line in git(repo, "ls-tree", "-r", "--full-tree", merge).splitlines():
        meta, path = line.split("\t", 1)
        mode, kind, oid = meta.split()
        if kind != "blob" or mode == "120000":
            continue
        target = work / path
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.name == "Cargo.toml" or (
            target.name == "config.toml" and target.parent.name == ".cargo"
        ):
            manifests.append((target, oid))
        elif target.name not in ("rust-toolchain", "rust-toolchain.toml"):
            target.touch()
    fetch(repo, [oid for _, oid in manifests])
    for target, oid in manifests:
        target.write_text(blob(repo, oid), encoding="utf-8")
    (work / "Cargo.lock").write_text(lock, encoding="utf-8")
    done = subprocess.run(
        ["cargo", "metadata", "-q", "--locked", "--format-version", "1"],
        cwd=work,
        capture_output=True,
        text=True,
        timeout=900,
    )
    error = next((line for line in done.stderr.splitlines() if "error" in line.lower()), "")
    return done.returncode == 0, error.replace(str(work), "<tree>")


def _kind(reason: str) -> str:
    if "changed differently on both sides" in reason:
        return "a package changed differently on both sides"
    if "older than format 3" in reason or "[metadata]" in reason or "[root]" in reason:
        return "a format before 3 (cargo rewrites it on its next run)"
    return reason.split(":")[0]


def summarise(rows: list[dict]) -> str:
    merged = [r for r in rows if r["merged"]]
    rejected = [r for r in merged if not r["cargo_accepts"]]
    lines = [
        f"conflicted Cargo.lock merges: {len(rows)} from "
        f"{len({r['repo'] for r in rows})} repositories",
        f"merged: {len(merged)}",
        f"  cargo --locked accepts: {sum(r['cargo_accepts'] for r in merged)}",
        f"  rejected, cargo rejects the maintainer's own file too: "
        f"{sum(not r['maintainer_accepted'] for r in rejected)}",
        f"  rejected, cargo accepts the maintainer's file: "
        f"{sum(r['maintainer_accepted'] for r in rejected)}",
        f"  same packages as the maintainer: {sum(r['same_packages'] for r in merged)}; "
        f"same bytes: {sum(r['same_bytes'] for r in merged)}",
        f"declined: {len(rows) - len(merged)}",
    ]
    reasons = Counter(_kind(r["reason"]) for r in rows if not r["merged"])
    lines += [f"  {n}  {reason}" for reason, n in reasons.most_common()]
    return "\n".join(lines) + "\n"


def main() -> int:
    if sys.argv[1] == "--summarise":
        cases = Path(sys.argv[2]).read_text(encoding="utf-8").splitlines()
        print(summarise([json.loads(line) for line in cases]), end="")
        return 0
    repos_dir, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    for name in (ROOT / "results/lockmerge-cargo-2026-12-31/repositories.txt").read_text().split():
        repo = repos_dir / (name.replace("/", "_") + ".git")
        for case in candidates(repo):
            base, ours, theirs, maintainer = (blob(repo, b) for b in case["blobs"])
            if not conflicted([base, ours, theirs]):
                continue
            row = {"repo": name, "merge": case["merge"]}
            outcome = lockmerge.merge("Cargo.lock", base, ours, theirs)
            if isinstance(outcome, lockmerge.Merged):
                row["merged"] = True
                row["same_packages"] = keys(outcome.text) == keys(maintainer)
                row["same_bytes"] = outcome.text == maintainer
                row["cargo_accepts"], row["cargo_error"] = cargo_accepts(
                    repo, case["merge"], outcome.text, out / "work"
                )
                row["maintainer_accepted"] = (
                    True
                    if row["cargo_accepts"]
                    else cargo_accepts(repo, case["merge"], maintainer, out / "work")[0]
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
