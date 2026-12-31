"""`package-lock.json` and `npm-shrinkwrap.json`, lockfile formats 1, 2 and 3.

Format 2 and 3 record every installed copy under `packages`, keyed by its path
(`node_modules/a/node_modules/b`); each such record is one resolution and merges whole. The root
record `""` mirrors `package.json` and merges field by field, as git merged `package.json`
itself. Format 1 (and format 2's legacy copy) nests the tree under `dependencies`; there each
top-level dependency merges whole, nested children included.

After merging, every package's required dependencies must still resolve, by npm's own lookup
(the nearest `node_modules` up the tree), to an installed version inside the required range. A
merge that breaks a requirement neither side broke is refused: that is the case where both
sides changed *different* packages that depend on each other.
"""

from __future__ import annotations

import json
import re
from typing import Any

from lockmerge._merge import MISSING, Divergence, Path, merge_tree
from lockmerge._result import Declined, Merged, Outcome, with_line_endings
from lockmerge._semver import satisfies

FILENAMES = ("package-lock.json", "npm-shrinkwrap.json")

_INDENT = re.compile(r'^\{\s*\n([ \t]+)"', re.MULTILINE)


# The order of the characters npm's keys use under `localeCompare(_, "en")`, which npm sorts
# `packages` and `dependencies` by: punctuation, then digits, then letters, case aside.
_COLLATION = {
    c: i
    for i, c in enumerate("_-,;:!?.'\"()[]{}@*/\\&#%`^+<=>|~$0123456789abcdefghijklmnopqrstuvwxyz")
}


def _collation_key(key: str) -> tuple[tuple[int, ...], str]:
    return tuple(_COLLATION.get(c, 1000 + ord(c)) for c in key.lower()), key


def _atomic(path: Path) -> bool:
    if len(path) == 2 and path[0] == "packages":
        return path[1] != ""
    if len(path) == 2 and path[0] == "dependencies":
        return True
    return False


# Flags npm derives from where a package sits in the tree. `npm ci --omit=dev` skips a package
# marked `dev`, so a flag is kept only when both sides set it: an unsure merge installs more.
_FLAGS = ("dev", "optional", "devOptional", "peer")
_TARBALL = re.compile(r"^https?://[^#]+/(?P<file>[^/#]+\.tgz)$")
_DEPENDENCY_FIELDS = ("dependencies", "optionalDependencies", "peerDependencies")


def _same_resolution(ours: dict[str, Any], theirs: dict[str, Any]) -> bool:
    """Both records install the same thing: one version, from the same place (or the same
    published tarball, from two registry mirrors), with the same requirements."""
    if "version" not in ours or ours.get("version") != theirs.get("version"):
        return False
    if any(ours.get(f) != theirs.get(f) for f in (*_DEPENDENCY_FIELDS, "link", "bundled")):
        return False
    a, b = ours.get("resolved"), theirs.get("resolved")
    if a == b:
        return True
    ta, tb = _TARBALL.match(a or ""), _TARBALL.match(b or "")
    return bool(ta and tb and ta.group("file") == tb.group("file"))


def _digests(integrity: Any) -> dict[str, set[str]]:
    """An SRI string (`sha512-... sha1-...`) as algorithm -> digests."""
    found: dict[str, set[str]] = {}
    if isinstance(integrity, str):
        for token in integrity.split():
            algorithm, sep, digest = token.partition("-")
            if sep:
                found.setdefault(algorithm.lower(), set()).add(digest.split("?", 1)[0])
    return found


def _integrity_disagrees(ours: Any, theirs: Any) -> bool:
    """Both sides hash the tarball with the same algorithm and get different digests: they do
    not describe the same file, whatever the version and URL say."""
    a, b = _digests(ours), _digests(theirs)
    return any(not (a[alg] & b[alg]) for alg in a.keys() & b.keys())


def _reconcile(path: Path, base: Any, ours: Any, theirs: Any) -> Any:
    """One package version recorded two ways (flags, hashes, fields a newer npm writes): keep
    every field, ours first, flags only where both sides agree, the stronger integrity hash."""
    if len(path) != 2 or path[0] not in ("packages", "dependencies"):
        return MISSING
    if not isinstance(ours, dict) or not isinstance(theirs, dict):
        return MISSING
    if not _same_resolution(ours, theirs):
        return MISSING
    if _integrity_disagrees(ours.get("integrity"), theirs.get("integrity")):
        return MISSING
    merged = {**ours, **{k: v for k, v in theirs.items() if k not in ours}}
    for flag in _FLAGS:
        if ours.get(flag) and theirs.get(flag):
            merged[flag] = ours[flag]
        else:
            merged.pop(flag, None)
    integrity = [x.get("integrity") for x in (ours, theirs) if x.get("integrity")]
    strong = [i for i in integrity if str(i).startswith("sha512-")]
    if strong:
        merged["integrity"] = strong[0]
    return merged


def _parent(location: str) -> str | None:
    """The location npm searches next when resolving from `location`, or `None` at the root."""
    if location == "":
        return None
    head, sep, _ = location.rpartition("node_modules/")
    if not sep:
        return ""  # a workspace directory resolves from the root next
    return head.rstrip("/")


def _resolve(packages: dict[str, Any], location: str, name: str) -> dict[str, Any] | None:
    at: str | None = location
    while at is not None:
        candidate = f"{at}/node_modules/{name}" if at else f"node_modules/{name}"
        if candidate in packages:
            entry = packages[candidate]
            if entry.get("link") and isinstance(entry.get("resolved"), str):
                return packages.get(entry["resolved"], entry)
            return entry
        at = _parent(at)
    return None


def _format1_packages(lock: dict[str, Any]) -> dict[str, Any]:
    """Format 1's nested `dependencies` tree as format 3's flat `packages`, keyed by location,
    each record's `requires` as its `dependencies`, so one resolver checks both. Format 1 has
    no record of the project itself, so the project's own requirements are not among them."""
    packages: dict[str, Any] = {}
    todo: list[tuple[str, Any]] = [("", lock.get("dependencies"))]
    while todo:
        prefix, children = todo.pop()
        if not isinstance(children, dict):
            continue
        for name, entry in children.items():
            if not isinstance(entry, dict):
                continue
            location = f"{prefix}node_modules/{name}"
            record = {k: v for k, v in entry.items() if k not in ("requires", "dependencies")}
            requires = entry.get("requires")
            if isinstance(requires, dict):
                record["dependencies"] = requires
            packages[location] = record
            todo.append((f"{location}/", entry.get("dependencies")))
    return packages


def broken_requirements(lock: dict[str, Any]) -> set[str]:
    """`location -> name@range` for every required dependency that does not resolve to a
    version in range. Optional and peer dependencies are not required, and a range this module
    cannot read is not judged. Format 1 is checked through its nested tree."""
    packages = lock.get("packages")
    if not isinstance(packages, dict):
        if not isinstance(lock.get("dependencies"), dict):
            return set()
        packages = _format1_packages(lock)
    broken: set[str] = set()
    for location, entry in packages.items():
        if not isinstance(entry, dict) or entry.get("link") or entry.get("extraneous"):
            continue
        fields = ["dependencies"]
        if "node_modules/" not in f"/{location}":
            fields.append("devDependencies")  # the project and its workspaces install these
        required = {
            name: wanted for field in fields for name, wanted in (entry.get(field) or {}).items()
        }
        for name, wanted in required.items():
            found = _resolve(packages, location, name)
            if found is None:
                broken.add(f"{location or '(root)'} -> {name}@{wanted} (missing)")
                continue
            version = found.get("version")
            if isinstance(version, str) and isinstance(wanted, str):
                if satisfies(version, wanted) is False:
                    broken.add(f"{location or '(root)'} -> {name}@{wanted} (found {version})")
    return broken


_REQUIRED_PEERS = "requiredPeerDependencies"
"""Not a field npm writes: the `peerDependencies` that `peerDependenciesMeta` does not mark
optional. npm treats an optional peer as an optional edge, a required one as a dependency."""


def _names(entry: dict[str, Any], field: str) -> list[str]:
    if field != _REQUIRED_PEERS:
        return list(entry.get(field) or {})
    meta = entry.get("peerDependenciesMeta") or {}
    return [
        name
        for name in entry.get("peerDependencies") or {}
        if not (isinstance(meta.get(name), dict) and meta[name].get("optional"))
    ]


def _reachable(
    packages: dict[str, Any], fields: tuple[str, ...], edges: tuple[str, ...]
) -> set[str]:
    """Every location npm installs from the project (and its workspaces) through `fields` of
    the project, then `edges` of each package, by npm's own lookup."""
    roots = [loc for loc, entry in packages.items() if "node_modules/" not in f"/{loc}"]
    todo: list[tuple[str, str]] = [
        (root, name)
        for root in roots
        if isinstance(packages.get(root), dict)
        for field in fields
        for name in _names(packages[root], field)
    ]
    seen: set[str] = set()
    while todo:
        location, name = todo.pop()
        at: str | None = location
        found = None
        while at is not None:
            candidate = f"{at}/node_modules/{name}" if at else f"node_modules/{name}"
            if candidate in packages:
                found = candidate
                break
            at = _parent(at)
        if found is None or found in seen:
            continue
        seen.add(found)
        entry = packages[found]
        if not isinstance(entry, dict):
            continue
        if entry.get("link") and isinstance(entry.get("resolved"), str):
            found = entry["resolved"]
            entry = packages.get(found)
            if not isinstance(entry, dict):
                continue
            seen.add(found)
        todo.extend((found, dep) for edge in edges for dep in _names(entry, edge))
    return seen


def _legacy_entry(lock: dict[str, Any], location: str) -> dict[str, Any] | None:
    """Format 2's legacy copy of `packages[location]`, under the nested `dependencies`."""
    if not location.startswith("node_modules/"):
        return None
    node: Any = lock
    for name in location[len("node_modules/") :].split("/node_modules/"):
        node = (node.get("dependencies") or {}).get(name) if isinstance(node, dict) else None
        if not isinstance(node, dict):
            return None
    return node


def _flag_sets(packages: dict[str, Any]) -> tuple[set[str], set[str], set[str]]:
    """Three readings of the tree, as npm's `calc-dep-flags` makes them:

    - reached from production at all, through dependencies, optional dependencies and peers
      (such a package is not `dev`);
    - reached from production through required edges alone, dependencies and required peers
      (not `devOptional`, which marks what only dev and optional paths reach);
    - reached through required edges from the project, dev dependencies included (not
      `optional`)."""
    production = _reachable(
        packages,
        ("dependencies", "optionalDependencies", "peerDependencies"),
        ("dependencies", "optionalDependencies", "peerDependencies"),
    )
    required_production = _reachable(
        packages, ("dependencies", _REQUIRED_PEERS), ("dependencies", _REQUIRED_PEERS)
    )
    required = _reachable(
        packages,
        ("dependencies", "devDependencies", _REQUIRED_PEERS),
        ("dependencies", _REQUIRED_PEERS),
    )
    return production, required_production, required


def fix_flags(lock: dict[str, Any], sides: tuple[dict[str, Any], ...] = ()) -> list[str]:
    """Take off the `dev`, `devOptional` and `optional` marks the merge made wrong.

    Each side's marks are right for that side's tree, but a merge can join one side's marks to
    the other side's packages: one branch moves a package to `devDependencies` (npm marks it
    `dev`, or `devOptional` where an optional peer also reaches it), the other adds a
    production package that needs it. Kept, the mark makes `npm ci --omit=dev` (or with
    `--omit=optional` too) leave out a package production needs. As npm reads the tree: what
    production reaches is not `dev`; what production reaches through required edges is not
    `devOptional`; what required edges reach is not `optional`. A `dev` mark taken off a
    package that only an optional path reaches becomes `devOptional`, as npm writes it.

    lockmerge's reading of the tree is still simpler than npm's (bundled and overridden
    dependencies), so a mark is taken off only where the merge changed the reading: where
    every side whose record the merged one is (`sides`, ours and theirs) reads the package as
    not reached. Only marks are removed or weakened, so the merge installs more, never less.
    Returns the locations changed."""
    packages = lock.get("packages")
    if not isinstance(packages, dict):
        return []
    merged = _flag_sets(packages)
    readings = []
    for side in sides:
        theirs = side.get("packages")
        if isinstance(theirs, dict):
            readings.append((theirs, _flag_sets(theirs)))
    changed: list[str] = []
    for location, entry in packages.items():
        if not isinstance(entry, dict) or not location:
            continue
        origins = [sets for side, sets in readings if side.get(location) == entry]

        def newly(which: int, location: str = location, origins: list = origins) -> bool:
            return location in merged[which] and not any(location in o[which] for o in origins)

        drop: list[str] = []
        add: list[str] = []
        if entry.get("dev") and newly(0):
            drop.append("dev")
            if location not in merged[1] and not entry.get("optional"):
                add.append("devOptional")
        if entry.get("devOptional") and newly(1):
            drop.append("devOptional")
        if entry.get("optional") and newly(2):
            drop.append("optional")
        if not drop:
            continue
        changed.append(location)
        for target in (entry, _legacy_entry(lock, location)):
            if target is None:
                continue
            if add:  # `devOptional` takes `dev`'s place, where npm writes it
                rebuilt = {("devOptional" if k == "dev" else k): v for k, v in target.items()}
                target.clear()
                target.update(rebuilt)
            for flag in drop:
                if flag != "dev" or not add:
                    target.pop(flag, None)
    return changed


def _describe(divergence: Divergence) -> str:
    def version(value: Any) -> str:
        if value is MISSING:
            return "absent"
        if isinstance(value, dict) and "version" in value:
            return str(value["version"])
        return "changed"

    where = "/".join(divergence.path) or "(file)"
    if len(divergence.path) == 2 and divergence.path[0] in ("packages", "dependencies"):
        where = divergence.path[1].rpartition("node_modules/")[2] or divergence.path[1]
    return (
        f"{where}: base {version(divergence.base)}, ours {version(divergence.ours)}, "
        f"theirs {version(divergence.theirs)}"
    )


def dump(lock: dict[str, Any], like: str) -> str:
    """Write the lock as npm does (`JSON.stringify(lock, null, indent)` and a newline), with the
    indentation of `like`, the file it replaces."""
    found = _INDENT.search(like)
    indent = found.group(1) if found else "  "
    text = json.dumps(lock, indent=indent, ensure_ascii=False)
    text = text + "\n" if like.endswith("\n") or not like else text
    return with_line_endings(text, like)


def merge(base: str, ours: str, theirs: str) -> Outcome:
    try:
        b, o, t = (json.loads(text) if text.strip() else {} for text in (base, ours, theirs))
    except json.JSONDecodeError as error:
        return Declined([f"not JSON: {error.msg} (line {error.lineno})"])
    if not all(isinstance(x, dict) for x in (b, o, t)):
        return Declined(["not a lock file: the top level is not an object"])
    versions = {x.get("lockfileVersion") for x in (o, t)}
    if len(versions) != 1:
        return Declined(
            [f"the two sides use different lockfile formats: {sorted(map(str, versions))}"]
        )
    divergences: list[Divergence] = []
    merged = merge_tree(
        b,
        o,
        t,
        atomic=_atomic,
        divergences=divergences,
        sort_key=_collation_key,
        reconcile=_reconcile,
    )
    if divergences:
        return Declined([_describe(d) for d in divergences], diverged=True)
    fix_flags(merged, (o, t))
    broken = broken_requirements(merged)
    # A break inside the tree that one side already had is that side's, not the merge's. A break
    # at the project's own root is never passed on: the result would fail `npm ci`.
    new = (broken - broken_requirements(o) - broken_requirements(t)) | {
        item for item in broken if item.startswith("(root) ")
    }
    if new:
        return Declined(
            [f"the merge would break a requirement: {item}" for item in sorted(new)],
            inconsistent=True,
        )
    return Merged(dump(merged, ours))
