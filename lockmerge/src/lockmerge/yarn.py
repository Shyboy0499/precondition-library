"""`yarn.lock`: Yarn 1's own format (`# yarn lockfile v1`) and Yarn 2+'s (berry, `__metadata`).

A lock file is a list of entries, one per resolved package. An entry's key lists the descriptors
(`name@range`) that resolve to it; its body records what it resolved to (version, where from,
hash) and what it needs (`dependencies`). lockmerge reads the file as a map from each descriptor
to what it resolved to (berry's `resolution`, or Yarn 1's name and version) and merges that map
descriptor by descriptor; each resolved package's body comes whole from one side or the other. A
workspace's entry (berry) mirrors the workspace's `package.json`, which git merges line by line,
so its dependencies merge key by key.

After merging, every dependency of every entry must still be a descriptor some entry resolves,
and (berry) nothing the merge leaves unneeded may stay: lockmerge drops a descriptor or entry
that one side needed and the merged file no longer does, as Yarn would, and declines when
anything else is left over. Yarn would rewrite the file otherwise, so `yarn install --immutable`
would refuse it.

Entries are written back as the text they came with, so the merged file is the one Yarn
writes when nothing about it changed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from lockmerge._merge import MISSING, merge_value
from lockmerge._result import Declined, Merged, Outcome

FILENAMES = ("yarn.lock",)

_DEPENDENCY_SECTIONS = ("dependencies", "optionalDependencies")
_PROTOCOL = re.compile(r"^[a-z][a-z0-9+.-]*:", re.IGNORECASE)
# Berry's `stringifySyml` writes these keys first, in this order, and the rest alphabetically.
_FIELDS_FIRST = (
    "version",
    "resolution",
    "dependencies",
    "peerDependencies",
    "dependenciesMeta",
    "peerDependenciesMeta",
    "binaries",
)


class UnreadableError(ValueError):
    """Not a `yarn.lock` in the form Yarn writes."""


@dataclass
class Entry:
    descriptors: list[str]
    key_line: str
    body: list[str]
    identity: str
    workspace: bool = False
    needs: set[str] = field(default_factory=set)


@dataclass
class Lock:
    header: str
    berry: bool
    entries: dict[str, Entry]


def _unquote(text: str) -> str:
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] == '"':
        return text[1:-1].replace('\\"', '"')
    return text


def _split_key(line: str) -> list[str]:
    key = line[2:-2] if line.startswith("? ") else line[:-1]
    if key.startswith('"') and key.endswith('"') and key.count('"') == 2:
        return [d.strip() for d in key[1:-1].split(",")]  # berry: one quoted string
    return [_unquote(d) for d in re.findall(r'"(?:[^"\\]|\\.)*"|[^,\s][^,]*', key)]


def _name(descriptor: str) -> str:
    at = descriptor.find("@", 1)
    return descriptor if at < 0 else descriptor[:at]


def _dependency_line(line: str, berry: bool) -> tuple[str, str]:
    """`    name "range"` (Yarn 1) or `    name: range` (berry), as (name, range)."""
    text = line.strip()
    if berry:
        match = re.match(r'^("(?:[^"\\]|\\.)*"|[^:\s]+):\s*(.*)$', text)
    else:
        match = re.match(r'^("(?:[^"\\]|\\.)*"|\S+)\s+(.*)$', text)
    if not match:
        raise UnreadableError(f"not a dependency line: {text[:60]}")
    return _unquote(match.group(1)), _unquote(match.group(2))


def _descriptor(name: str, wanted: str, berry: bool) -> str:
    if berry and not _PROTOCOL.match(wanted):
        wanted = f"npm:{wanted}"  # Yarn 2-3 wrote the default protocol only in the keys
    return f"{name}@{wanted}"


def _sections(body: list[str]) -> dict[str, list[str]]:
    """The body's nested maps, by name, as their lines."""
    found: dict[str, list[str]] = {}
    current: list[str] | None = None
    for line in body:
        if line.startswith("    "):
            if current is None:
                raise UnreadableError(f"an indented line outside a map: {line.strip()[:60]}")
            current.append(line)
        elif line.startswith("  ") and line.rstrip().endswith(":"):
            current = found.setdefault(_unquote(line.strip()[:-1]), [])
        else:
            current = None
    return found


def _field(body: list[str], name: str, berry: bool) -> str | None:
    for line in body:
        if line.startswith("    ") or not line.startswith("  "):
            continue
        key, _, value = line.strip().partition(": " if berry else " ")
        if _unquote(key) == name:
            return _unquote(value)
    return None


def parse(text: str) -> Lock:
    """The header (comments, berry's `__metadata`, and the blank lines after them, as they
    are) and the entries."""
    text = text.replace("\r\n", "\n")
    lines = text.split("\n")
    berry = "__metadata:" in lines
    start = 0
    while start < len(lines):
        line = lines[start]
        if not line or line.startswith("#") or line == "__metadata:" or line.startswith("  "):
            start += 1
            continue
        break
    header = "\n".join(lines[:start]) + ("\n" if start else "")
    entries: dict[str, Entry] = {}
    twice: set[str] = set()
    body_text = "\n".join(lines[start:]).strip("\n")
    for chunk in re.split(r"\n\n+", body_text) if body_text else []:
        key_line, *body = chunk.split("\n")
        if key_line.startswith("? ") and body[:1] == [":"]:
            # YAML's long-key form, which berry writes for a key over 1,024 characters.
            key_line, body = f"{key_line}\n:", body[1:]
        if not key_line.endswith(":") or key_line.startswith((" ", "#")):
            raise UnreadableError(f"not an entry: {key_line[:60]}")
        if any(not line.startswith("  ") for line in body):
            raise UnreadableError(f"{key_line[:60]}: a line that is not part of it")
        descriptors = _split_key(key_line)
        if berry:
            resolution = _field(body, "resolution", berry)
            if resolution is None:
                raise UnreadableError(f"{key_line[:60]}: no resolution")
            identity = resolution
        else:
            version = _field(body, "version", berry)
            if version is None:
                raise UnreadableError(f"{key_line[:60]}: no version")
            identity = f"{_name(descriptors[0])}@{version}"
            if identity in entries or identity in twice:
                # Yarn 1 keeps one version from two places (a registry and a git URL) apart.
                twice.add(identity)
                if identity in entries:
                    first = entries.pop(identity)
                    first.identity = f"{identity} ({_field(first.body, 'resolved', berry)})"
                    entries[first.identity] = first
                identity = f"{identity} ({_field(body, 'resolved', berry)})"
        if identity in entries:
            raise UnreadableError(f"{identity} has two entries")
        entries[identity] = _entry(descriptors, key_line, body, identity, berry)
    return Lock(header, berry, entries)


def _entry(
    descriptors: list[str], key_line: str, body: list[str], identity: str, berry: bool
) -> Entry:
    entry = Entry(descriptors, key_line, body, identity, workspace="@workspace:" in identity)
    sections = _sections(body)
    for section in _DEPENDENCY_SECTIONS:
        for line in sections.get(section, []):
            entry.needs.add(_descriptor(*_dependency_line(line, berry), berry))
    return entry


# --- writing ------------------------------------------------------------------------------


def _wrap_v1(descriptor: str) -> str:
    """Yarn 1's `maybeWrap`: quote what would not read back as a bare key."""
    plain = (
        re.match(r"^[a-zA-Z]", descriptor)
        and not re.search(r'[:\s\n\\",\[\]]', descriptor)
        and not descriptor.startswith(("true", "false"))
    )
    return descriptor if plain else f'"{descriptor}"'


def _key_line(descriptors: list[str], berry: bool) -> str:
    ordered = sorted(descriptors)
    if berry:
        key = '"' + ", ".join(ordered) + '"'
        return f"? {key}\n:" if len(key) > 1024 else f"{key}:"
    return ", ".join(_wrap_v1(d) for d in ordered) + ":"


def _order(entry: Entry, berry: bool) -> str:
    ordered = sorted(entry.descriptors)
    return ", ".join(ordered) if berry else ordered[0]


def dump(lock: Lock, like: str) -> str:
    entries = sorted(lock.entries.values(), key=lambda e: _order(e, lock.berry))
    text = lock.header + "\n\n".join("\n".join([e.key_line, *e.body]) for e in entries)
    text = text + "\n" if entries else text
    if "\r\n" in like and like.count("\r\n") == like.count("\n"):
        text = text.replace("\n", "\r\n")
    return text


# --- merging ------------------------------------------------------------------------------


def _merge_map(base: dict[str, str], ours: dict[str, str], theirs: dict[str, str]) -> Any:
    merged: dict[str, str] = {}
    for key in sorted({*ours, *theirs}, key=_unquote):
        value, diverged = merge_value(
            base.get(key, MISSING), ours.get(key, MISSING), theirs.get(key, MISSING)
        )
        if diverged:
            return MISSING
        if value is not MISSING:
            merged[key] = value
    return merged


def _body_parts(body: list[str]) -> tuple[dict[str, str], dict[str, dict[str, str]]]:
    """A workspace entry's body as its single-line fields and its maps, each keyed by name,
    with each item's own text as the value (an item of a map can span lines, as
    `peerDependenciesMeta`'s `optional: true` under each name does)."""
    fields: dict[str, str] = {}
    maps: dict[str, dict[str, str]] = {}
    current: dict[str, str] | None = None
    item: str | None = None
    for line in body:
        if line.startswith("      ") and current is not None and item is not None:
            current[item] += "\n" + line
        elif line.startswith("    ") and current is not None:
            item = line.strip().split(":", 1)[0]
            current[item] = line
        elif line.rstrip().endswith(":"):
            current, item = maps.setdefault(line.strip()[:-1], {}), None
        else:
            current, item = None, None
            fields[line.strip().split(":", 1)[0]] = line
    return fields, maps


def _merge_workspace(base: Entry | None, ours: Entry, theirs: Entry) -> list[str] | None:
    """A workspace entry both sides changed: merge each field and each dependency line."""
    parts = [_body_parts(e.body) if e is not None else ({}, {}) for e in (base, ours, theirs)]
    fields = _merge_map(*(p[0] for p in parts))
    if fields is MISSING:
        return None
    names = [*parts[1][1], *(n for n in parts[2][1] if n not in parts[1][1])]
    maps: dict[str, dict[str, str]] = {}
    for name in names:
        merged = _merge_map(*(p[1].get(name, {}) for p in parts))
        if merged is MISSING:
            return None
        if merged:
            maps[name] = merged
    body: list[str] = []
    for key in sorted([*fields, *maps], key=_field_order):
        if key in fields:
            body.append(fields[key])
        else:
            body.append(f"  {key}:")
            body.extend(maps[key].values())
    return body


def _field_order(key: str) -> tuple[int, str]:
    return (_FIELDS_FIRST.index(key), "") if key in _FIELDS_FIRST else (len(_FIELDS_FIRST), key)


def _canonical(descriptor: str) -> str:
    """A descriptor as needs and keys both spell it. Berry writes a range that resolves to a
    workspace without `npm:` in the key, and a `portal:` or `link:` key with the workspace
    that asked for it after `::locator=`; a dependency line has neither."""
    name = _name(descriptor)
    wanted = descriptor[len(name) + 1 :]
    if wanted.startswith("npm:") and not _PROTOCOL.match(wanted[4:]):
        wanted = wanted[4:]
    return f"{name}@{wanted.split('::locator=', 1)[0]}"


def _needed(lock: Lock) -> set[str]:
    return {_canonical(need) for entry in lock.entries.values() for need in entry.needs}


def _overridden(lock: Lock) -> set[str]:
    """Names some entry needs at a range the file doesn't resolve as such. Yarn does that when
    the project's `resolutions` (or a patch) replace a range, which this file doesn't record,
    so for these names what is needed can't be told from the lock file alone."""
    provided = {_canonical(d) for entry in lock.entries.values() for d in entry.descriptors}
    return {
        _name(need)
        for entry in lock.entries.values()
        for need in entry.needs
        if _canonical(need) not in provided
    }


def _broken(lock: Lock) -> set[str]:
    provided = {_canonical(d) for entry in lock.entries.values() for d in entry.descriptors}
    return {
        f"{_name(entry.descriptors[0])} -> {need} (missing)"
        for entry in lock.entries.values()
        for need in entry.needs
        if _canonical(need) not in provided
    }


def _unneeded(lock: Lock) -> set[str]:
    """Berry entries nothing needs: Yarn drops them, so the file would change on install."""
    if not lock.berry:
        return set()
    needed = _needed(lock)
    return {
        entry.identity
        for entry in lock.entries.values()
        if not entry.workspace and not any(_canonical(d) in needed for d in entry.descriptors)
    }


def _prune(merged: dict[str, Entry], sides: list[Lock]) -> None:
    """Berry: drop what Yarn would drop on install, because the merge, not either side, left
    nothing needing it. A descriptor goes when a side needed it and nothing in the merged file
    does (one branch moved an entry to a new version, the other changed the range that asked
    for it), and an entry goes with its last descriptor. What neither side's file shows a
    need for (as `resolutions` and patches make) stays, for the checks to judge."""
    once_needed = set().union(*(_needed(side) for side in sides))
    overridden = set().union(*(_overridden(side) for side in sides))
    while True:
        needed = _needed(Lock("", True, merged))
        changed = False
        for identity, entry in list(merged.items()):
            stale = [
                d
                for d in entry.descriptors
                if d != identity
                and _canonical(d) in once_needed - needed
                and _name(d) not in overridden
            ]
            if not stale:
                continue
            kept = [d for d in entry.descriptors if d not in stale]
            if not kept and entry.workspace:
                continue
            changed = True
            if not kept:
                del merged[identity]
            else:
                merged[identity] = _entry(kept, _key_line(kept, True), entry.body, identity, True)
        if not changed:
            return


def merge(base: str, ours: str, theirs: str) -> Outcome:
    try:
        b, o, t = (parse(text) for text in (base, ours, theirs))
    except UnreadableError as error:
        return Declined([str(error)])
    if ours.strip() and theirs.strip() and (o.berry, _metadata(o)) != (t.berry, _metadata(t)):
        return Declined(["the two sides use different yarn.lock formats"])
    berry = o.berry if ours.strip() else t.berry
    # The lock file maps each descriptor to what it resolved to, and records each resolved
    # package once. Merge the map descriptor by descriptor; a package stays if a descriptor
    # still points to it.
    resolved: dict[str, str] = {}
    twice: list[str] = []
    maps = [_resolutions(lock) for lock in (b, o, t)]
    overridden = _overridden(b) | _overridden(o) | _overridden(t)
    # Yarn 1's file doesn't say what the project's package.json files ask for, so a range one
    # side dropped and the other kept unchanged may be one the keeping side's package.json now
    # asks for (a new dependency on a range already there), whatever the rest of the file
    # says. Keep it. Yarn 1 accepts an entry nothing uses (`--frozen-lockfile` too) and drops
    # it on the next install; a missing one fails the install.
    for descriptor in sorted(set().union(*maps)):
        was, mine, yours = (m.get(descriptor) for m in maps)
        if not berry and was is not None and None in (mine, yours) and was in (mine, yours):
            resolved[descriptor] = was
            continue
        if mine == yours or yours == was:
            value = mine
        elif mine == was:
            value = yours
        elif (mine is None or yours is None) and _name(descriptor) not in overridden:
            # Removed on one side, moved on the other: keep the move. If nothing needs the
            # descriptor any more, berry's pruning below drops it, as Yarn would. Not where a
            # `resolutions` entry may be why it went.
            value = mine or yours
        else:
            ways = sorted(way or "(removed)" for way in {mine, yours})
            twice.append(f"{descriptor} resolves two ways: {', '.join(ways)}")
            continue
        if value is not None:
            resolved[descriptor] = value
    if twice:
        return Declined(twice, diverged=True)
    if berry:
        unsure = _workspace_ranges_unsure(maps, resolved)
        if unsure:
            return Declined(unsure, diverged=True)
    by_identity: dict[str, list[str]] = {}
    for descriptor, identity in resolved.items():
        by_identity.setdefault(identity, []).append(descriptor)
    reasons: list[str] = []
    merged: dict[str, Entry] = {}
    for identity, descriptors in sorted(by_identity.items()):
        old, mine_entry, yours_entry = (x.entries.get(identity) for x in (b, o, t))
        if mine_entry is None or yours_entry is None:
            present = mine_entry or yours_entry
            assert present is not None
            body = present.body
        else:
            body_or_none = _merge_body(old, mine_entry, yours_entry)
            if body_or_none is None:
                reasons.append(f"{identity}: changed differently on both sides")
                continue
            body = body_or_none
        key_line = next(
            (
                e.key_line
                for e in (mine_entry, yours_entry)
                if e is not None and sorted(e.descriptors) == sorted(descriptors)
            ),
            _key_line(descriptors, berry),
        )
        merged[identity] = _entry(descriptors, key_line, body, identity, berry)
    if reasons:
        return Declined(reasons, diverged=True)
    if berry:
        _prune(merged, [o, t])
    lock = Lock(o.header if ours.strip() else t.header, berry, merged)
    broken = _broken(lock) - _broken(o) - _broken(t)
    unneeded = _unneeded(lock) - _unneeded(o) - _unneeded(t)
    if broken or unneeded:
        return Declined(
            [f"the merge would break a dependency: {item}" for item in sorted(broken)]
            + [f"the merge would leave {item}, which nothing needs" for item in sorted(unneeded)],
            inconsistent=True,
        )
    return Merged(dump(lock, ours or theirs))


def _bare(descriptor: str) -> bool:
    """A plain range, such as `name@npm:^1.2.0` or `name@^1.2.0`, which berry resolves to a
    workspace of that name when the workspace's version is in the range."""
    wanted = _canonical(descriptor)[len(_name(descriptor)) + 1 :]
    return not _PROTOCOL.match(wanted)


def _workspace_ranges_unsure(maps: list[dict[str, str]], resolved: dict[str, str]) -> list[str]:
    """Berry resolves a plain range to a workspace whose version is in it, and the file doesn't
    record a workspace's version (it writes `0.0.0-use.local`). A side that moved a plain range
    onto a workspace, or off one, changed that workspace's version. Any other plain range of
    that name whose resolution came from the other side may then resolve differently: Yarn
    would have to decide it, so the merge can't."""
    was, *sides = ({_canonical(d): i for d, i in m.items()} for m in maps)
    merged = {_canonical(d): i for d, i in resolved.items()}
    reasons = []
    for side in sides:
        moved = {
            _name(d)
            for d, identity in side.items()
            if _bare(d)
            and d in was
            and was[d] != identity
            and "@workspace:" in f"{was[d]} {identity}"
        }
        for descriptor in sorted(merged):
            if (
                _name(descriptor) in moved
                and _bare(descriptor)
                and merged[descriptor] != side.get(descriptor)
            ):
                reasons.append(
                    f"{descriptor}: one side moved a range of {_name(descriptor)} onto or off its"
                    f" workspace (a new version), so what this range resolves to is Yarn's call"
                )
    return reasons


def _resolutions(lock: Lock) -> dict[str, str]:
    return {d: entry.identity for entry in lock.entries.values() for d in entry.descriptors}


def _merge_body(old: Entry | None, mine: Entry, yours: Entry) -> list[str] | None:
    if mine.body == yours.body:
        return mine.body
    if old is not None and mine.body == old.body:
        return yours.body
    if old is not None and yours.body == old.body:
        return mine.body
    if mine.workspace:
        return _merge_workspace(old, mine, yours)
    return None


def _metadata(lock: Lock) -> str:
    return lock.header.split("__metadata:", 1)[-1] if lock.berry else "v1"
