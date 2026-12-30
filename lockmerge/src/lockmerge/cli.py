"""The `lockmerge` command.

lockmerge install [--global]          set lockmerge up as git's merge driver for lock files
lockmerge driver %O %A %B %P          what git runs during a merge (set up by `install`)
lockmerge resolve [PATH ...]          finish lock-file conflicts already in the working tree
lockmerge check BASE OURS THEIRS      try a merge on three files and print the result
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
import shutil
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

from lockmerge import SUPPORTED, Declined, Merged, __version__, merge, supported

DRIVER = "lockmerge"


def _git(*args: str, cwd: Path | None = None, check: bool = True) -> str:
    done = subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8", check=False
    )
    if check and done.returncode != 0:
        raise SystemExit(f"lockmerge: git {' '.join(args)} failed: {done.stderr.strip()}")
    return done.stdout


def _read(path: Path) -> str:
    """A file's text with its line endings as they are: `read_text` would turn CRLF into LF, and
    the merged file would then show every line as changed."""
    return path.read_bytes().decode("utf-8")


def _say(message: str) -> None:
    print(f"lockmerge: {message}", file=sys.stderr)


def _report(path: str, outcome: Declined) -> None:
    _say(f"left {path} conflicted:")
    for reason in outcome.reasons[:20]:
        print(f"  - {reason}", file=sys.stderr)
    if len(outcome.reasons) > 20:
        print(f"  - ... and {len(outcome.reasons) - 20} more", file=sys.stderr)
    if Path(path).name == "composer.lock":
        print("  Resolve composer.json, then `composer update --lock`.", file=sys.stderr)
    elif Path(path).name == "Cargo.lock":
        print(
            "  Resolve Cargo.toml, keep either side's Cargo.lock, then let cargo update it "
            "(`cargo update --workspace`).",
            file=sys.stderr,
        )
    else:
        print("  Resolve package.json, then `npm install` to regenerate it.", file=sys.stderr)


def _composer_json(lock_path: Path) -> str | None:
    """The merged `composer.json` beside a lock file, if it is readable and conflict-free."""
    candidate = lock_path.with_name("composer.json")
    try:
        text = candidate.read_text(encoding="utf-8")
    except OSError:
        return None
    if "<<<<<<<" in text or ">>>>>>>" in text:
        return None
    return text


# --- driver -------------------------------------------------------------------------------


DECLINED = 3
"""The driver's exit status when it left the file conflicted itself. Any other failure (exit 1
from an exception Python could not report to us, 126 or 127 from a shell that cannot run the
interpreter) leaves the file untouched, so the command `install` writes falls back to git's own
merge then, instead of leaving one side's file looking resolved."""


def driver(base: str, ours: str, theirs: str, path: str) -> int:
    """Git's merge-driver protocol: merge into `ours` in place; 0 when clean, non-zero when the
    file is left with conflict markers, exactly as git's own merge would leave it."""
    try:
        texts = [_read(Path(p)) for p in (base, ours, theirs)]
        outcome = merge(path, *texts)
    except Exception as error:  # noqa: BLE001 - any failure must still leave markers
        outcome = Declined([f"lockmerge could not read the file ({type(error).__name__}: {error})"])
    if isinstance(outcome, Merged):
        Path(ours).write_text(outcome.text, encoding="utf-8", newline="")
        _say(f"merged {path}")
        return 0
    subprocess.run(
        ["git", "merge-file", "-L", "ours", "-L", "base", "-L", "theirs", ours, base, theirs],
        check=False,
    )
    _report(path, outcome)
    return DECLINED


# --- install ------------------------------------------------------------------------------


def _command() -> str:
    """The driver command git runs. If the interpreter it names is gone (a deleted virtualenv, a
    cleaned `uvx` cache, an upgraded Python) or lockmerge fails before it can write markers, the
    shell runs git's own merge, so the file is left with conflict markers, never as ours."""
    run = f"{shlex.quote(sys.executable)} -m lockmerge driver %O %A %B %P"
    fallback = "git merge-file -L ours -L base -L theirs %A %O %B"
    return (
        f"{run}; s=$?; [ $s -eq 0 ] && exit 0; [ $s -eq {DECLINED} ] && exit 1; "
        f"echo 'lockmerge: driver failed (exit '$s'), falling back to a text merge of %P' >&2; "
        f"{fallback}; exit 1"
    )


def install(*, scope_global: bool, repo: Path) -> int:
    scope = ["--global"] if scope_global else []
    name = "lockmerge: merge lock files by package"
    _git("config", *scope, f"merge.{DRIVER}.name", name, cwd=repo)
    _git("config", *scope, f"merge.{DRIVER}.driver", _command(), cwd=repo)
    if scope_global:
        configured = _git("config", "--global", "core.attributesFile", check=False).strip()
        attributes = (
            Path(configured).expanduser()
            if configured
            else (Path.home() / ".config" / "git" / "attributes")
        )
    else:
        top = _git("rev-parse", "--show-toplevel", cwd=repo).strip()
        attributes = Path(top) / ".gitattributes"
    attributes.parent.mkdir(parents=True, exist_ok=True)
    existing = attributes.read_text(encoding="utf-8") if attributes.exists() else ""
    lines = [f"{name} merge={DRIVER}" for name in SUPPORTED]
    missing = [line for line in lines if line not in existing.splitlines()]
    if missing:
        prefix = "" if not existing or existing.endswith("\n") else "\n"
        attributes.write_text(existing + prefix + "\n".join(missing) + "\n", encoding="utf-8")
    where = "for every repository (global)" if scope_global else f"in {repo}"
    _say(f"installed {where}; lock-file attributes in {attributes}")
    if not scope_global:
        _say("commit .gitattributes so your team's merges use it too (each person runs install)")
    return 0


# --- resolve ------------------------------------------------------------------------------


def _stage(number: int, path: str, top: Path) -> str:
    done = subprocess.run(
        ["git", "show", f":{number}:{path}"], cwd=top, capture_output=True, check=False
    )
    return done.stdout.decode("utf-8") if done.returncode == 0 else ""


_COMPOSER_NAME = re.compile(
    r"[a-z0-9](?:[_.-]?[a-z0-9]+)*/[a-z0-9](?:(?:[_.]|-{1,2})?[a-z0-9]+)*", re.IGNORECASE
)
"""A package name as Composer's own schema defines it (`vendor/package`)."""


def _changed_names(base: str, theirs: str) -> list[str]:
    """The Composer packages theirs added or moved since the base: what Composer's own guide
    says to `composer update` again on top of ours."""

    def records(text: str) -> dict[str, object]:
        data = json.loads(text) if text.strip() else {}
        return {
            p["name"]: p
            for section in ("packages", "packages-dev")
            for p in data.get(section) or []
        }

    before, after = records(base), records(theirs)
    return sorted(name for name, record in after.items() if before.get(name) != record)


def regenerate(path: str, stages: list[str], top: Path) -> bool:
    """Ours' lock file, brought in line with the merged manifest by the package manager itself,
    as npm and Composer document for conflicts a merge cannot settle, and as cargo does on its
    next build. Needs the merged
    manifest in the working tree and the package manager on PATH; reaches its registry."""
    lock = top / path
    manifests = {"composer.lock": "composer.json", "Cargo.lock": "Cargo.toml"}
    manifest = lock.with_name(manifests.get(lock.name, "package.json"))
    try:
        text = manifest.read_text(encoding="utf-8")
    except OSError:
        _say(f"cannot regenerate {path}: {manifest.name} is missing")
        return False
    if "<<<<<<<" in text or ">>>>>>>" in text:
        _say(f"cannot regenerate {path}: resolve {manifest.name} first")
        return False
    if lock.name == "composer.lock":
        try:
            names = _changed_names(stages[0], stages[2])
        except (ValueError, TypeError, KeyError, AttributeError):
            _say(f"cannot regenerate {path}: the other side's composer.lock is unreadable")
            return False
        unsafe = [name for name in names if not _COMPOSER_NAME.fullmatch(name)]
        if unsafe:
            # The names come from the other branch's file and go on composer's command line. On
            # Windows that is `composer.bat`, which cmd.exe re-parses, so `a/b&calc` would run
            # `calc`; anywhere, a name starting with `-` would be read as an option.
            _say(f"cannot regenerate {path}: not a Composer package name: {unsafe[0]!r}")
            return False
        command = ["composer", "update", *names, "--no-install", "--no-scripts", "--no-plugins"]
        command.append("--no-interaction")
    elif lock.name == "Cargo.lock":
        # Keeps every version ours locked that the merged Cargo.toml still allows, and resolves
        # only what is new or no longer fits.
        command = ["cargo", "update", "--workspace"]
    else:
        command = ["npm", "install", "--package-lock-only", "--ignore-scripts", "--no-audit"]
        command.append("--no-fund")
    # On Windows npm and composer are `npm.cmd` and `composer.bat`, which CreateProcess does not
    # find from a bare name; `shutil.which` does, as a shell would.
    executable = shutil.which(command[0])
    if executable is None:
        _say(f"cannot regenerate {path}: {command[0]} is not installed")
        return False
    conflicted = lock.read_bytes() if lock.exists() else None
    lock.write_text(stages[1], encoding="utf-8", newline="")
    _say(f"regenerating {path}: {' '.join(command)}")
    try:
        done = subprocess.run([executable, *command[1:]], cwd=lock.parent, check=False)
    except OSError as error:
        done = None
        _say(f"cannot regenerate {path}: {error}")
    if done is not None and done.returncode == 0:
        return True
    # Put the conflicted file back: left as ours, it would look resolved, and `git add` would
    # drop theirs.
    if conflicted is not None:
        lock.write_bytes(conflicted)
    return False


def resolve(
    paths: Sequence[str], *, add: bool, repo: Path, regenerate_declined: bool = False
) -> int:
    top = Path(_git("rev-parse", "--show-toplevel", cwd=repo).strip())
    # `-z`: without it git quotes a path with special or non-ASCII characters
    # (`"\346\226\207/package-lock.json"`), and the quoted name is not a lock file's name.
    unmerged = sorted(
        {
            entry.split("\t", 1)[1]
            for entry in _git("ls-files", "-u", "-z", cwd=top).split("\0")
            if entry
        }
    )
    targets = [p for p in unmerged if supported(p) and (not paths or p in paths)]
    if not targets:
        _say("no conflicted lock files")
        return 0
    failed = 0
    for path in targets:
        stages = [_stage(n, path, top) for n in (1, 2, 3)]
        composer_json = _composer_json(top / path) if Path(path).name == "composer.lock" else None
        outcome = merge(path, *stages, composer_json=composer_json)
        if isinstance(outcome, Merged):
            (top / path).write_text(outcome.text, encoding="utf-8", newline="")
            if add:
                _git("add", "--", path, cwd=top)
            _say(f"resolved {path}" + (" and staged it" if add else ""))
        elif regenerate_declined and regenerate(path, stages, top):
            if add:
                _git("add", "--", path, cwd=top)
            _say(
                f"regenerated {path} with the package manager (not merged: "
                f"{outcome.reasons[0] if outcome.reasons else 'declined'})"
            )
        else:
            failed += 1
            _report(path, outcome)
    return 1 if failed else 0


# --- check --------------------------------------------------------------------------------


def check(
    base: Path, ours: Path, theirs: Path, *, name: str, composer_json: Path | None, out: Path | None
) -> int:
    texts = [_read(p) if p.exists() else "" for p in (base, ours, theirs)]
    project = composer_json.read_text(encoding="utf-8") if composer_json else None
    outcome = merge(name, *texts, composer_json=project)
    if isinstance(outcome, Merged):
        if out:
            out.write_text(outcome.text, encoding="utf-8", newline="")
        else:
            sys.stdout.write(outcome.text)
        _say(f"would merge {name}")
        return 0
    _report(name, outcome)
    return 1


def _utf8_stderr() -> None:
    """Report paths in UTF-8 when stderr is a pipe, as git does. On Windows, Python writes a
    pipe in the ANSI code page, so `resolved 前端/package-lock.json` reached git (which runs the
    driver with its stderr piped) as `resolved \\u524d\\u7aef/...`. A console keeps its own
    encoding, which already shows every character."""
    stream = sys.stderr
    encoding = (getattr(stream, "encoding", None) or "").replace("-", "").lower()
    if encoding != "utf8" and not stream.isatty() and hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")


def main(argv: Sequence[str] | None = None) -> int:
    _utf8_stderr()
    parser = argparse.ArgumentParser(
        prog="lockmerge", description="Merge lock files by package; refuse when unsafe."
    )
    parser.add_argument("--version", action="version", version=f"lockmerge {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    p_install = commands.add_parser("install", help="set lockmerge up as git's merge driver")
    p_install.add_argument("--global", dest="scope_global", action="store_true")
    p_install.add_argument("--repo", type=Path, default=Path.cwd())

    p_driver = commands.add_parser("driver", help="the merge driver git runs (%%O %%A %%B %%P)")
    for name in ("base", "ours", "theirs", "path"):
        p_driver.add_argument(name)

    p_resolve = commands.add_parser("resolve", help="resolve conflicted lock files in place")
    p_resolve.add_argument("paths", nargs="*")
    p_resolve.add_argument("--no-add", dest="add", action="store_false")
    p_resolve.add_argument("--repo", type=Path, default=Path.cwd())
    p_resolve.add_argument(
        "--regenerate",
        action="store_true",
        help="when a file cannot be merged safely, start from ours and let npm, Composer or cargo "
        "bring it in line with the merged manifest (needs the registry)",
    )

    p_check = commands.add_parser("check", help="try a merge on three files")
    p_check.add_argument("base", type=Path)
    p_check.add_argument("ours", type=Path)
    p_check.add_argument("theirs", type=Path)
    p_check.add_argument("--name", help="the lock file's name (default: OURS's file name)")
    p_check.add_argument("--composer-json", type=Path)
    p_check.add_argument("-o", "--out", type=Path)

    args = parser.parse_args(argv)
    if args.command == "install":
        return install(scope_global=args.scope_global, repo=args.repo)
    if args.command == "driver":
        return driver(args.base, args.ours, args.theirs, args.path)
    if args.command == "resolve":
        return resolve(
            args.paths, add=args.add, repo=args.repo, regenerate_declined=args.regenerate
        )
    return check(
        args.base,
        args.ours,
        args.theirs,
        name=args.name or args.ours.name,
        composer_json=args.composer_json,
        out=args.out,
    )
