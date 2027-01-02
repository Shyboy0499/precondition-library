"""`Cargo.lock`, formats 3 and 4 (Cargo 1.53 and later).

Every `[[package]]` is one resolved package, identified by its name, version and source, and
merges whole. A package's `dependencies` name other packages by the shortest reference that is
unique in that file (`"serde"`, `"serde 1.0.200"`, `"serde 1.0.200 (registry+...)"`), so the
same dependency can be written two ways in two files. lockmerge resolves every reference to the
package it means before merging, compares the resolved records, and writes the references
again as Cargo would for the merged set.

After merging, every dependency must still name a package the merged file locks, and no source
may lock two semver-compatible versions of one package, which Cargo's resolver never does. A
merge that breaks either is refused. `Cargo.lock` records no version requirements (those are
in `Cargo.toml`), so lockmerge cannot check that a locked version is the one a crate asks for;
it checks only that the graph Cargo wrote is still whole.
"""

from __future__ import annotations

import json
import re
from typing import Any

from lockmerge._merge import MISSING, Divergence, Path, merge_tree, merge_value
from lockmerge._result import Declined, Merged, Outcome

FILENAMES = ("Cargo.lock",)
FORMATS = (3, 4)

Key = tuple[str, str, str]
"""A package's identity: name, version, source (`""` for a path dependency)."""

_FIELDS = ("name", "version", "source", "checksum", "dependencies", "replace")
_KEY_VALUE = re.compile(r"^([A-Za-z0-9_-]+)\s*=\s*(.*)$")
_REFERENCE = re.compile(r"^(?P<name>[^\s()]+)(?: (?P<version>[^\s()]+))?(?: \((?P<source>.+)\))?$")


class UnreadableError(ValueError):
    """Not a `Cargo.lock` in the form Cargo writes, so not one to merge by guesswork."""


# --- reading ------------------------------------------------------------------------------


def _string(text: str, line: int) -> str:
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] == "'":
        return text[1:-1]
    if len(text) >= 2 and text[0] == text[-1] == '"':
        try:
            value = json.loads(text)
        except json.JSONDecodeError:
            pass
        else:
            if isinstance(value, str):
                return value
    raise UnreadableError(f"line {line}: not a string Cargo writes: {text[:40]}")


def _array_items(body: str, line: int) -> list[str]:
    items: list[str] = []
    for part in re.findall(r'"(?:[^"\\]|\\.)*"|\'[^\']*\'|[^,\s]+', body):
        items.append(_string(part, line))
    return items


def parse(text: str) -> tuple[list[str], int | None, list[dict[str, Any]]]:
    """The leading comment lines, the format (`version = N`), and the `[[package]]` tables,
    each as a dict of its keys. Anything Cargo does not write is `UnreadableError`."""
    header: list[str] = []
    version: int | None = None
    packages: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    lines = text.splitlines()
    started = False
    i = 0
    while i < len(lines):
        raw = lines[i]
        number = i + 1
        i += 1
        stripped = raw.strip()
        if not stripped:
            started = started or bool(header)
            continue
        if stripped.startswith("#"):
            if not started and current is None and version is None:
                header.append(raw.rstrip())
            continue
        started = True
        if stripped == "[[package]]":
            current = {}
            packages.append(current)
            continue
        if stripped.startswith("["):
            raise UnreadableError(
                f"line {number}: {stripped} is a table lockmerge does not merge yet"
            )
        match = _KEY_VALUE.match(stripped)
        if not match:
            raise UnreadableError(f"line {number}: not a key and a value")
        key, value = match.groups()
        if value.startswith("["):
            body = value[1:]
            while "]" not in body:
                if i >= len(lines):
                    raise UnreadableError(f"line {number}: an array that never closes")
                body += "\n" + lines[i]
                i += 1
            inside, _, rest = body.partition("]")
            if rest.strip() and not rest.strip().startswith("#"):
                raise UnreadableError(f"line {number}: text after an array")
            parsed: Any = _array_items(inside, number)
        elif re.fullmatch(r"-?\d+", value.split("#", 1)[0].strip()):
            parsed = int(value.split("#", 1)[0].strip())
        else:
            parsed = _string(value, number)
        if current is None:
            if key != "version" or not isinstance(parsed, int):
                raise UnreadableError(f"line {number}: {key} outside a [[package]]")
            version = parsed
        else:
            if key in current:
                raise UnreadableError(f"line {number}: {key} twice in one package")
            current[key] = parsed
    for package in packages:
        if not isinstance(package.get("name"), str) or not isinstance(package.get("version"), str):
            raise UnreadableError("a [[package]] without a name or version")
    return header, version, packages


def _key(package: dict[str, Any]) -> Key:
    return package["name"], package["version"], package.get("source", "")


def _unprecise(source: str) -> str:
    """A git source without the commit after `#`, as some references write it."""
    return source.split("#", 1)[0]


def _resolve_reference(
    reference: str, by_name: dict[str, list[Key]], owner: Key
) -> tuple[Key, str | None]:
    match = _REFERENCE.match(reference)
    if not match:
        raise UnreadableError(f"{owner[0]} {owner[1]}: dependency {reference!r} is not a reference")
    name, version, source = match.group("name", "version", "source")
    candidates = by_name.get(name, [])
    if version is not None:
        candidates = [k for k in candidates if k[1] == version]
    if source is not None:
        exact = [k for k in candidates if k[2] == source]
        candidates = exact or [k for k in candidates if _unprecise(k[2]) == _unprecise(source)]
    elif len(candidates) > 1:
        # Cargo writes no source for a path package, so where a path and a registry package
        # share a name and version, the reference without a source is the path one.
        candidates = [k for k in candidates if not k[2]] or candidates
    if len(candidates) != 1:
        problem = "names no package" if not candidates else "names more than one package"
        raise UnreadableError(f"{owner[0]} {owner[1]}: dependency {reference!r} {problem} here")
    return candidates[0], source


def _normalise(
    packages: list[dict[str, Any]], spelled: dict[Key, str]
) -> dict[str, dict[str, Any]]:
    """The packages keyed by identity, each dependency as the identity it resolves to. The
    source text a reference was written with is kept in `spelled`, to write it the same way."""
    by_name: dict[str, list[Key]] = {}
    keyed: dict[str, dict[str, Any]] = {}
    for package in packages:
        key = _key(package)
        id_ = "\0".join(key)
        if id_ in keyed:
            raise UnreadableError(f"{key[0]} {key[1]} is locked twice")
        by_name.setdefault(key[0], []).append(key)
        keyed[id_] = package
    out: dict[str, dict[str, Any]] = {}
    for id_, package in keyed.items():
        record = dict(package)
        if "dependencies" in package:
            if not isinstance(package["dependencies"], list):
                raise UnreadableError(f"{package['name']}: dependencies is not a list")
            resolved = []
            for reference in package["dependencies"]:
                target, source = _resolve_reference(reference, by_name, _key(package))
                if source is not None:
                    spelled.setdefault(target, source)
                resolved.append(list(target))
            record["dependencies"] = sorted(resolved)
        out[id_] = record
    return out


# --- writing ------------------------------------------------------------------------------


def _version_key(version: str) -> tuple[Any, ...]:
    """Semver precedence: numbers, then a release after its prereleases, then the prerelease's
    parts (numbers before words)."""
    core, _, rest = version.partition("+")[0].partition("-")
    numbers = tuple(int(p) if p.isdigit() else 0 for p in core.split("."))
    if not rest:
        return (numbers, 1, ())
    parts = tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in rest.split("."))
    return (numbers, 0, parts)


def _sort_key(id_: str) -> tuple[Any, ...]:
    if "\0" not in id_:
        return (id_,)  # a top-level key
    name, version, source = _split(id_)
    return name, _version_key(version), source


def _compatible(version: str) -> tuple[int, ...]:
    """Cargo's semver-compatibility bucket: the first non-zero of major, minor, patch."""
    numbers = [int(p) if p.isdigit() else 0 for p in version.split("-")[0].split(".")[:3]]
    numbers += [0] * (3 - len(numbers))
    for i, n in enumerate(numbers):
        if n:
            return (i, n)
    return (3, 0)


def _split(id_: str) -> Key:
    name, version, source = id_.split("\0")
    return name, version, source


def _label_order(label: str) -> tuple[Any, ...]:
    return _version_key(label.split(" ", 1)[0]), label


def _origin(source: str) -> str:
    """Where a source's packages come from, whatever revision: a git source without its
    `?rev=`/`?branch=` and `#commit`, a registry as it is, a path source as `a path`."""
    if source.startswith("git+"):
        return source.split("#", 1)[0].split("?", 1)[0]
    return source or "a path"


def _duplicates(keys: set[Key]) -> set[str]:
    """Each package locked twice where Cargo's resolver, or a single branch, would lock it
    once: two semver-compatible versions from one registry; one crate from one git repository
    at two revisions (both branches moved the same git dependency, each to its own commit); a
    path crate at two versions (both branches moved it). The last two are possible on purpose
    (two directories, two pinned revisions), so the merge declines only a duplicate that
    neither side had."""
    seen: dict[tuple[str, str, tuple[int, ...]], list[str]] = {}
    for name, version, source in keys:
        origin = _origin(source)
        bucket = _compatible(version) if source.startswith(("registry+", "sparse+")) else ()
        label = version if not source.startswith("git+") else f"{version} ({source.split('#')[0]})"
        seen.setdefault((name, origin, bucket), []).append(label)
    return {
        f"{name}: {', '.join(sorted(versions, key=_label_order))} from {origin}"
        for (name, origin, _), versions in seen.items()
        if len(versions) > 1
    }


def _reference(target: Key, counts: dict[str, dict[str, int]], spelled: dict[Key, str]) -> str:
    """Cargo's `encodable_package_id`: the name alone when one version of it is locked, the
    version too when several are, the source too when one version comes from several."""
    name, version, source = target
    versions = counts[name]
    if versions[version] > 1:
        if not source:
            return f"{name} {version}"  # a path package: Cargo has no source to write for it
        return f"{name} {version} ({spelled.get(target) or source})"
    if len(versions) > 1:
        return f"{name} {version}"
    return name


def _dependency_order(reference: str) -> tuple[Any, ...]:
    """Cargo sorts each package's references as values: name, then version text, then source,
    a missing part first."""
    match = _REFERENCE.match(reference)
    assert match is not None
    name, version, source = match.group("name", "version", "source")
    return name, (version is not None, version or ""), (source is not None, source or "")


def _toml_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def dump(
    header: list[str],
    version: int | None,
    records: list[dict[str, Any]],
    spelled: dict[Key, str],
    like: str,
) -> str:
    """Write the packages as Cargo does: its header, `version = N`, one `[[package]]` per
    package in order, its keys in Cargo's order, each reference spelled for the merged set.
    Line endings follow `like`, the file it replaces."""
    counts: dict[str, dict[str, int]] = {}
    for record in records:
        versions = counts.setdefault(record["name"], {})
        versions[record["version"]] = versions.get(record["version"], 0) + 1
    out = [*header]
    if version is not None:
        out.append(f"version = {version}")
    for record in records:
        out.append("")
        out.append("[[package]]")
        keys = [k for k in _FIELDS if k in record] + [k for k in record if k not in _FIELDS]
        for key in keys:
            value = record[key]
            if key == "dependencies":
                references = sorted(
                    (_reference((d[0], d[1], d[2]), counts, spelled) for d in value),
                    key=_dependency_order,
                )
                out.append("dependencies = [")
                out.extend(f" {_toml_string(r)}," for r in references)
                out.append("]")
            elif isinstance(value, list):
                out.append(f"{key} = [")
                out.extend(f" {_toml_string(str(v))}," for v in value)
                out.append("]")
            elif isinstance(value, int):
                out.append(f"{key} = {value}")
            else:
                out.append(f"{key} = {_toml_string(str(value))}")
    text = "\n".join(out) + "\n"
    if "\r\n" in like and like.count("\r\n") == like.count("\n"):
        text = text.replace("\n", "\r\n")
    return text


# --- merging ------------------------------------------------------------------------------


def _reconcile(path: Path, base: Any, ours: Any, theirs: Any) -> Any:
    """One package whose record both sides changed, at one version from one source.

    Its name, version, source and checksum must merge by the usual rule: one version from one
    source is one archive. Its `dependencies` merge as a set (what both kept, plus each side's
    additions, minus each side's removals), because they name what that package resolves to,
    and each side resolves them on its own: one branch upgrades memchr, the other
    regex-automata, and bstr, which needs both, lists both upgrades. For a path package (a
    workspace member) they mirror its `Cargo.toml`, which git merges the same way. If the two
    sides moved one dependency to two versions, the set holds both, and the check for one
    package locked at two versions declines the merge."""
    if len(path) != 2 or path[0] != "package":
        return MISSING
    if not isinstance(ours, dict) or not isinstance(theirs, dict):
        return MISSING
    old = base if isinstance(base, dict) else {}
    merged: dict[str, Any] = {}
    for key in [*ours, *(k for k in theirs if k not in ours)]:
        if key == "dependencies":
            continue
        value, diverged = merge_value(
            old.get(key, MISSING), ours.get(key, MISSING), theirs.get(key, MISSING)
        )
        if diverged:
            return MISSING
        if value is not MISSING:
            merged[key] = value
    before, a, b = ({tuple(d) for d in x.get("dependencies", [])} for x in (old, ours, theirs))
    dependencies = (before & a & b) | (a - before) | (b - before)
    if dependencies:
        merged["dependencies"] = sorted(list(d) for d in dependencies)
    return merged


def _atomic(path: Path) -> bool:
    return len(path) == 2 and path[0] == "package" or path == ("version",)


def _describe(divergence: Divergence) -> str:
    path = divergence.path
    if len(path) != 2:
        return f"{'/'.join(path)} was changed differently on both sides"
    name, version, _ = path[1].split("\0")

    def added(side: Any) -> str:
        if side is MISSING:
            return "removed"
        old = divergence.base if isinstance(divergence.base, dict) else {}
        before = {tuple(d) for d in old.get("dependencies", [])}
        new = [f"{d[0]} {d[1]}" for d in side.get("dependencies", []) if tuple(d) not in before]
        return ("now needs " + ", ".join(new)) if new else "changed"

    return (
        f"{name} {version}: changed differently on both sides (ours {added(divergence.ours)}; "
        f"theirs {added(divergence.theirs)})"
    )


def merge(base: str, ours: str, theirs: str) -> Outcome:
    spelled: dict[Key, str] = {}
    try:
        parsed = [parse(text) for text in (base, ours, theirs)]
        formats = {p[1] for p, text in zip(parsed[1:], (ours, theirs)) if text.strip()}
        for _, version, _ in parsed:
            if version is not None and version not in FORMATS:
                raise UnreadableError(f"Cargo.lock format {version}, which lockmerge does not read")
        if None in formats:
            raise UnreadableError(
                "a Cargo.lock older than format 3 (no `version = ` line); "
                "any cargo command since 1.53 rewrites it"
            )
        trees: list[dict[str, Any]] = [
            {"version": p[1], "package": _normalise(p[2], spelled)} if text.strip() else {}
            for p, text in zip(parsed, (base, ours, theirs))
        ]
    except UnreadableError as error:
        return Declined([str(error)])
    if len(formats) > 1:
        return Declined(
            [f"the two sides use different Cargo.lock formats: {sorted(map(str, formats))}"]
        )
    divergences: list[Divergence] = []
    merged = merge_tree(
        *trees,
        atomic=_atomic,
        divergences=divergences,
        sort_key=_sort_key,
        reconcile=_reconcile,
    )
    if divergences:
        return Declined([_describe(d) for d in divergences], diverged=True)
    packages: dict[str, dict[str, Any]] = merged.get("package") or {}
    keys = {_split(id_) for id_ in packages}
    broken = sorted(
        f"{record['name']} {record['version']} -> {d[0]} {d[1]} (missing)"
        for record in packages.values()
        for d in record.get("dependencies", [])
        if (d[0], d[1], d[2]) not in keys
    )
    if broken:
        return Declined(
            [f"the merge would break a dependency: {item}" for item in broken],
            inconsistent=True,
        )
    twice = _duplicates(keys)
    for tree in trees[1:]:  # a duplicate one side already locked is that side's, not the merge's
        twice -= _duplicates({_split(id_) for id_ in tree.get("package") or {}})
    if twice:
        return Declined(
            [f"one package locked at two versions: {item}" for item in sorted(twice)],
            diverged=True,
        )
    records = list(packages.values())
    header = parsed[1][0] if ours.strip() else parsed[2][0]
    try:
        text = dump(header, merged.get("version"), records, spelled, ours or theirs)
    except UnreadableError as error:
        return Declined([str(error)])
    return Merged(text)
