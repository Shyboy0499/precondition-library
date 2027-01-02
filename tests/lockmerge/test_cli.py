"""lockmerge as git uses it: installed as a merge driver, during `git merge`, and `resolve`."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")

ROOT = Path(__file__).resolve().parents[2]


def _env() -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(
        [str(ROOT / "lockmerge" / "src"), env.get("PYTHONPATH", "")]
    )
    env.update(
        GIT_AUTHOR_NAME="t",
        GIT_AUTHOR_EMAIL="t@example.invalid",
        GIT_COMMITTER_NAME="t",
        GIT_COMMITTER_EMAIL="t@example.invalid",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_NOSYSTEM="1",
    )
    return env


def _git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=repo,
        env=_env(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=check,
    )


def _lockmerge(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "lockmerge", *args],
        cwd=repo,
        env=_env(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def _lock(extra: dict[str, str]) -> str:
    packages: dict[str, Any] = {
        "": {
            "name": "app",
            "dependencies": {"left-pad": "^1.0.0", **{k: f"^{v}" for k, v in extra.items()}},
        },
        "node_modules/left-pad": {"version": "1.1.0"},
    }
    for name, version in extra.items():
        packages[f"node_modules/{name}"] = {"version": version}
    packages = {"": packages[""], **dict(sorted((k, v) for k, v in packages.items() if k))}
    packages[""]["dependencies"] = dict(sorted(packages[""]["dependencies"].items()))
    lock = {"name": "app", "lockfileVersion": 3, "requires": True, "packages": packages}
    return json.dumps(lock, indent=2) + "\n"


def _repo(tmp_path: Path, ours: dict[str, str], theirs: dict[str, str]) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    (repo / "package-lock.json").write_text(_lock({}), encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "base")
    _git(repo, "checkout", "-qb", "feature")
    (repo / "package-lock.json").write_text(_lock(theirs), encoding="utf-8")
    _git(repo, "commit", "-qam", "theirs")
    _git(repo, "checkout", "-q", "main")
    (repo / "package-lock.json").write_text(_lock(ours), encoding="utf-8")
    _git(repo, "commit", "-qam", "ours")
    return repo


def test_install_then_merge_resolves_a_lock_file_conflict(tmp_path: Path) -> None:
    repo = _repo(tmp_path, ours={"zod": "3.22.0"}, theirs={"chalk": "5.3.0"})
    installed = _lockmerge(repo, "install")
    assert installed.returncode == 0, installed.stderr
    assert "package-lock.json merge=lockmerge" in (repo / ".gitattributes").read_text()
    merged = _git(repo, "merge", "-q", "--no-edit", "feature", check=False)
    assert merged.returncode == 0, merged.stdout + merged.stderr
    lock = json.loads((repo / "package-lock.json").read_text(encoding="utf-8"))
    assert set(lock["packages"]) == {
        "",
        "node_modules/chalk",
        "node_modules/left-pad",
        "node_modules/zod",
    }


def test_an_unsafe_merge_is_left_conflicted_with_the_reason(tmp_path: Path) -> None:
    repo = _repo(tmp_path, ours={"zod": "3.22.0"}, theirs={"zod": "3.23.0"})
    assert _lockmerge(repo, "install").returncode == 0
    merged = _git(repo, "merge", "--no-edit", "feature", check=False)
    assert merged.returncode != 0
    text = (repo / "package-lock.json").read_text(encoding="utf-8")
    assert "<<<<<<< ours" in text and ">>>>>>> theirs" in text
    assert "zod: base absent, ours 3.22.0, theirs 3.23.0" in merged.stderr


def test_resolve_finishes_a_conflict_git_left_behind(tmp_path: Path) -> None:
    repo = _repo(tmp_path, ours={"zod": "3.22.0"}, theirs={"chalk": "5.3.0"})
    merged = _git(repo, "merge", "--no-edit", "feature", check=False)  # no driver installed
    assert merged.returncode != 0
    resolved = _lockmerge(repo, "resolve")
    assert resolved.returncode == 0, resolved.stderr
    assert "resolved package-lock.json and staged it" in resolved.stderr
    assert _git(repo, "ls-files", "-u").stdout == ""
    lock = json.loads((repo / "package-lock.json").read_text(encoding="utf-8"))
    assert "node_modules/chalk" in lock["packages"] and "node_modules/zod" in lock["packages"]


def test_check_prints_the_merge_without_touching_git(tmp_path: Path) -> None:
    for name, extra in (("base", {}), ("ours", {"zod": "3.22.0"}), ("theirs", {"chalk": "5.3.0"})):
        (tmp_path / f"{name}.json").write_text(_lock(extra), encoding="utf-8")
    done = _lockmerge(
        tmp_path, "check", "base.json", "ours.json", "theirs.json", "--name", "package-lock.json"
    )
    assert done.returncode == 0, done.stderr
    assert "node_modules/chalk" in json.loads(done.stdout)["packages"]


def test_a_driver_that_cannot_run_still_leaves_conflict_markers(tmp_path: Path) -> None:
    # Found in review: with the interpreter `install` recorded gone (a deleted virtualenv, a
    # cleaned `uvx` cache), git reported a conflict but left ours' file as is, without markers,
    # so `git add` dropped theirs. The command now falls back to git's own merge.
    repo = _repo(tmp_path, ours={"zod": "3.22.0"}, theirs={"chalk": "5.3.0"})
    assert _lockmerge(repo, "install").returncode == 0
    command = _git(repo, "config", "merge.lockmerge.driver").stdout.strip()
    gone = command.replace(command.split(" -m ")[0], "'/nonexistent/python'", 1)
    _git(repo, "config", "merge.lockmerge.driver", gone)
    merged = _git(repo, "merge", "--no-edit", "feature", check=False)
    assert merged.returncode != 0
    assert "falling back to a text merge" in merged.stderr
    text = (repo / "package-lock.json").read_text(encoding="utf-8")
    assert "<<<<<<< ours" in text and ">>>>>>> theirs" in text


def test_a_driver_that_fails_on_the_input_still_leaves_conflict_markers(tmp_path: Path) -> None:
    files = {
        "base": '{"packages":[{"name":"a/a","version":"1.0.0"}]}\n',
        "ours": '{"packages":[{"name":"a/a","version":"1.0.1"}]}\n',
        "theirs": '{"packages":[{"name":"a/a","version":"1.0.0"},{"name":7}]}\n',
    }
    for name, text in files.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    done = _lockmerge(tmp_path, "driver", "base", "ours", "theirs", "composer.lock")
    assert done.returncode == 3, done.stderr
    assert "<<<<<<< ours" in (tmp_path / "ours").read_text(encoding="utf-8")
    assert "lockmerge could not read the file" in done.stderr


def test_resolve_finds_a_lock_file_under_a_non_ascii_folder(tmp_path: Path) -> None:
    # Found in review: `git ls-files -u` quotes such paths, so resolve saw no lock file.
    repo = tmp_path / "repo"
    (repo / "前端").mkdir(parents=True)
    lock = repo / "前端" / "package-lock.json"
    _git(repo, "init", "-q", "-b", "main")
    lock.write_text(_lock({}), encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "base")
    _git(repo, "checkout", "-qb", "feature")
    lock.write_text(_lock({"chalk": "5.3.0"}), encoding="utf-8")
    _git(repo, "commit", "-qam", "theirs")
    _git(repo, "checkout", "-q", "main")
    lock.write_text(_lock({"zod": "3.22.0"}), encoding="utf-8")
    _git(repo, "commit", "-qam", "ours")
    assert _git(repo, "merge", "--no-edit", "feature", check=False).returncode != 0
    resolved = _lockmerge(repo, "resolve")
    assert resolved.returncode == 0, resolved.stderr
    assert "resolved 前端/package-lock.json and staged it" in resolved.stderr
    assert _git(repo, "ls-files", "-u").stdout == ""


def _resolve_with_path(repo: Path, path: str) -> subprocess.CompletedProcess[str]:
    env = _env()
    env["PATH"] = path
    return subprocess.run(
        [sys.executable, "-m", "lockmerge", "resolve", "--regenerate"],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def _git_dir() -> str:
    git = shutil.which("git")
    assert git is not None
    return str(Path(git).parent)


def test_regenerate_without_npm_leaves_the_conflict_markers(tmp_path: Path) -> None:
    # It used to write ours' file before finding npm missing, so the file looked resolved and
    # `git add` dropped theirs. On Windows that was every run: `npm` is `npm.cmd`, which a bare
    # name never found.
    repo = _repo(tmp_path, ours={"zod": "3.22.0"}, theirs={"zod": "3.23.0"})
    assert _git(repo, "merge", "--no-edit", "feature", check=False).returncode != 0
    (repo / "package.json").write_text('{"name": "app"}\n', encoding="utf-8")
    before = (repo / "package-lock.json").read_bytes()
    done = _resolve_with_path(repo, _git_dir())
    assert done.returncode == 1, done.stderr
    assert "npm is not installed" in done.stderr
    assert (repo / "package-lock.json").read_bytes() == before
    assert b"<<<<<<< " in before


def test_regenerate_finds_npm_as_a_shell_would(tmp_path: Path) -> None:
    repo = _repo(tmp_path, ours={"zod": "3.22.0"}, theirs={"zod": "3.23.0"})
    assert _git(repo, "merge", "--no-edit", "feature", check=False).returncode != 0
    (repo / "package.json").write_text('{"name": "app"}\n', encoding="utf-8")
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "npm").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    (bin_ / "npm").chmod(0o755)
    (bin_ / "npm.cmd").write_text("@echo off\r\nexit /b 0\r\n", encoding="utf-8")
    done = _resolve_with_path(repo, os.pathsep.join([str(bin_), _git_dir()]))
    assert done.returncode == 0, done.stderr
    assert "regenerated package-lock.json with the package manager" in done.stderr
    assert b"<<<<<<< " not in (repo / "package-lock.json").read_bytes()


def test_regenerate_refuses_a_composer_name_that_is_not_one(tmp_path: Path) -> None:
    # Found by the testing review: the names `composer update` gets come from the other
    # branch's lock file, and on Windows composer.bat hands its arguments to cmd.exe, which
    # would run `calc` from a name like `acme/x&calc`. The tool is never started.
    def lock(packages: list[dict[str, str]]) -> str:
        return json.dumps({"content-hash": "x", "packages": packages}, indent=4) + "\n"

    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    (repo / "composer.json").write_text('{"name": "acme/app"}\n', encoding="utf-8")
    (repo / "composer.lock").write_text(lock([{"name": "a/a", "version": "1.0.0"}]), "utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "base")
    _git(repo, "checkout", "-qb", "feature")
    theirs = [{"name": "a/a", "version": "1.0.2"}, {"name": "acme/x&calc", "version": "1.0.0"}]
    (repo / "composer.lock").write_text(lock(theirs), "utf-8")
    _git(repo, "commit", "-qam", "theirs")
    _git(repo, "checkout", "-q", "main")
    (repo / "composer.lock").write_text(lock([{"name": "a/a", "version": "1.0.1"}]), "utf-8")
    _git(repo, "commit", "-qam", "ours")
    assert _git(repo, "merge", "--no-edit", "feature", check=False).returncode != 0
    before = (repo / "composer.lock").read_bytes()
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    ran = tmp_path / "ran"
    (bin_ / "composer").write_text(f"#!/bin/sh\ntouch '{ran}'\n", encoding="utf-8")
    (bin_ / "composer").chmod(0o755)
    (bin_ / "composer.bat").write_text(f'@echo off\r\ntype nul > "{ran}"\r\n', encoding="utf-8")
    done = _resolve_with_path(repo, os.pathsep.join([str(bin_), _git_dir()]))
    assert done.returncode == 1, done.stderr
    assert "not a Composer package name: 'acme/x&calc'" in done.stderr
    assert not ran.exists()
    assert (repo / "composer.lock").read_bytes() == before


def test_a_crlf_lock_file_merges_with_its_line_endings(tmp_path: Path) -> None:
    # Found in review: the driver read the files with universal newlines, so a lock file
    # committed with CRLF came back LF and the merge showed every line as changed.
    repo = tmp_path / "repo"
    repo.mkdir()
    lock = repo / "package-lock.json"

    def write(extra: dict[str, str]) -> None:
        lock.write_text(_lock(extra).replace("\n", "\r\n"), encoding="utf-8", newline="")

    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "core.autocrlf", "false")
    write({})
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "base")
    _git(repo, "checkout", "-qb", "feature")
    write({"chalk": "5.3.0"})
    _git(repo, "commit", "-qam", "theirs")
    _git(repo, "checkout", "-q", "main")
    write({"zod": "3.22.0"})
    _git(repo, "commit", "-qam", "ours")
    assert _lockmerge(repo, "install").returncode == 0
    merged = _git(repo, "merge", "-q", "--no-edit", "feature", check=False)
    assert merged.returncode == 0, merged.stdout + merged.stderr
    data = lock.read_bytes()
    assert data.count(b"\r\n") == data.count(b"\n") > 0
    assert b"node_modules/chalk" in data and b"node_modules/zod" in data


_YARN_HEADER = (
    "# THIS IS AN AUTOGENERATED FILE. DO NOT EDIT THIS FILE DIRECTLY.\n# yarn lockfile v1\n\n"
)


def _yarn_lock(**packages: str) -> str:
    """A Yarn 1 file locking each package at `name@^version`, as `yarn install` writes it."""
    entries = [
        f'{name}@^{version}:\n  version "{version}"\n'
        f'  resolved "https://registry.yarnpkg.com/{name}/-/{name}-{version}.tgz"\n'
        for name, version in sorted(packages.items())
    ]
    return _YARN_HEADER + "\n" + "\n".join(entries)


def test_install_covers_yarn_lock_and_the_driver_merges_it(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    (repo / "yarn.lock").write_text(_yarn_lock(**{"left-pad": "1.1.0"}), encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "base")
    _git(repo, "checkout", "-qb", "feature")
    (repo / "yarn.lock").write_text(_yarn_lock(**{"left-pad": "1.1.0", "chalk": "5.3.0"}), "utf-8")
    _git(repo, "commit", "-qam", "theirs")
    _git(repo, "checkout", "-q", "main")
    (repo / "yarn.lock").write_text(_yarn_lock(**{"left-pad": "1.1.0", "debug": "4.3.4"}), "utf-8")
    _git(repo, "commit", "-qam", "ours")
    installed = _lockmerge(repo, "install")
    assert installed.returncode == 0, installed.stderr
    assert "yarn.lock merge=lockmerge" in (repo / ".gitattributes").read_text()
    merged = _git(repo, "merge", "-q", "--no-edit", "feature", check=False)
    assert merged.returncode == 0, merged.stdout + merged.stderr
    text = (repo / "yarn.lock").read_text(encoding="utf-8")
    assert text == _yarn_lock(**{"left-pad": "1.1.0", "chalk": "5.3.0", "debug": "4.3.4"})


def test_regenerate_leaves_a_yarn_lock_conflict_as_git_left_it(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    (repo / "yarn.lock").write_text(_yarn_lock(**{"left-pad": "1.1.0"}), encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "base")
    _git(repo, "checkout", "-qb", "feature")
    (repo / "yarn.lock").write_text(
        _yarn_lock(**{"left-pad": "1.1.0"})
        .replace('1.1.0"', '1.2.0"')
        .replace("1.1.0.tgz", "1.2.0.tgz"),
        "utf-8",
    )
    _git(repo, "commit", "-qam", "theirs")
    _git(repo, "checkout", "-q", "main")
    (repo / "yarn.lock").write_text(
        _yarn_lock(**{"left-pad": "1.1.0"})
        .replace('1.1.0"', '1.3.0"')
        .replace("1.1.0.tgz", "1.3.0.tgz"),
        "utf-8",
    )
    _git(repo, "commit", "-qam", "ours")
    # One descriptor, left-pad@^1.1.0, resolved two ways: nothing a merge can settle.
    assert _git(repo, "merge", "--no-edit", "feature", check=False).returncode != 0
    before = (repo / "yarn.lock").read_bytes()
    done = _lockmerge(repo, "resolve", "--regenerate")
    assert done.returncode == 1, done.stderr
    assert "cannot regenerate yarn.lock yet" in done.stderr
    assert (repo / "yarn.lock").read_bytes() == before
    assert b"<<<<<<< " in before
