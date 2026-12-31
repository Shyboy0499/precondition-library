"""lockmerge on package-lock.json: what it merges, what it refuses, and that npm accepts it."""

from __future__ import annotations

import copy
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

import lockmerge
from lockmerge import Declined, Merged
from lockmerge._merge import merge_value

BASE: dict[str, Any] = {
    "name": "app",
    "version": "1.0.0",
    "lockfileVersion": 3,
    "requires": True,
    "packages": {
        "": {"name": "app", "version": "1.0.0", "dependencies": {"left-pad": "^1.0.0"}},
        "node_modules/left-pad": {"version": "1.1.0", "license": "MIT"},
    },
}


def _text(lock: dict[str, Any], indent: int | str = 2) -> str:
    return json.dumps(lock, indent=indent) + "\n"


def _add(lock: dict[str, Any], name: str, version: str, wanted: str, **extra: Any) -> None:
    """Add a dependency as npm would, keeping both maps sorted."""
    root = lock["packages"][""]
    root["dependencies"] = dict(sorted({**root["dependencies"], name: wanted}.items()))
    lock["packages"][f"node_modules/{name}"] = {"version": version, **extra}
    lock["packages"] = {"": root, **dict(sorted((k, v) for k, v in lock["packages"].items() if k))}


def _merge(base: dict, ours: dict, theirs: dict) -> lockmerge.Outcome:
    return lockmerge.merge("package-lock.json", _text(base), _text(ours), _text(theirs))


def test_the_three_way_rule() -> None:
    assert merge_value(1, 1, 2) == (2, False)
    assert merge_value(1, 2, 1) == (2, False)
    assert merge_value(1, 2, 2) == (2, False)
    assert merge_value(1, 2, 3) == (2, True)


def test_each_side_adding_a_different_package_merges_sorted() -> None:
    ours, theirs = copy.deepcopy(BASE), copy.deepcopy(BASE)
    _add(ours, "zod", "3.22.0", "^3.22.0")
    _add(theirs, "chalk", "5.3.0", "^5.3.0")
    outcome = _merge(BASE, ours, theirs)
    assert isinstance(outcome, Merged)
    merged = json.loads(outcome.text)
    assert list(merged["packages"]) == [
        "",
        "node_modules/chalk",
        "node_modules/left-pad",
        "node_modules/zod",
    ]
    assert list(merged["packages"][""]["dependencies"]) == ["chalk", "left-pad", "zod"]


def test_one_package_moved_to_two_versions_is_refused_and_named() -> None:
    ours, theirs = copy.deepcopy(BASE), copy.deepcopy(BASE)
    ours["packages"]["node_modules/left-pad"]["version"] = "1.2.0"
    theirs["packages"]["node_modules/left-pad"]["version"] = "1.3.0"
    outcome = _merge(BASE, ours, theirs)
    assert isinstance(outcome, Declined) and outcome.diverged
    assert outcome.reasons == ["left-pad: base 1.1.0, ours 1.2.0, theirs 1.3.0"]


def test_the_same_change_on_both_sides_is_no_conflict() -> None:
    ours, theirs = copy.deepcopy(BASE), copy.deepcopy(BASE)
    for side in (ours, theirs):
        side["packages"]["node_modules/left-pad"]["version"] = "1.3.0"
    outcome = _merge(BASE, ours, theirs)
    assert isinstance(outcome, Merged)
    assert json.loads(outcome.text) == ours


def test_removed_on_one_side_and_changed_on_the_other_is_refused() -> None:
    ours, theirs = copy.deepcopy(BASE), copy.deepcopy(BASE)
    del ours["packages"]["node_modules/left-pad"]
    del ours["packages"][""]["dependencies"]["left-pad"]
    theirs["packages"]["node_modules/left-pad"]["version"] = "1.3.0"
    outcome = _merge(BASE, ours, theirs)
    assert isinstance(outcome, Declined) and outcome.diverged


def test_a_record_is_never_stitched_from_both_sides() -> None:
    """Ours changes left-pad's license field, theirs its version: one record, two edits. A
    field-by-field merge would invent a record neither side resolved."""
    ours, theirs = copy.deepcopy(BASE), copy.deepcopy(BASE)
    ours["packages"]["node_modules/left-pad"]["license"] = "ISC"
    theirs["packages"]["node_modules/left-pad"]["version"] = "1.3.0"
    assert isinstance(_merge(BASE, ours, theirs), Declined)


def test_a_merge_that_breaks_a_requirement_neither_side_broke_is_refused() -> None:
    """Ours upgrades a shared dependency; theirs adds a package that needs the old version.
    No record diverges, but the merged tree cannot be installed as locked."""
    base = copy.deepcopy(BASE)
    ours, theirs = copy.deepcopy(base), copy.deepcopy(base)
    ours["packages"]["node_modules/left-pad"]["version"] = "2.0.0"
    ours["packages"][""]["dependencies"]["left-pad"] = "^2.0.0"
    _add(theirs, "padder", "1.0.0", "^1.0.0", dependencies={"left-pad": "^1.0.0"})
    outcome = _merge(base, ours, theirs)
    assert isinstance(outcome, Declined) and outcome.inconsistent
    assert any("padder -> left-pad@^1.0.0 (found 2.0.0)" in r for r in outcome.reasons)


def test_a_requirement_already_broken_on_one_side_does_not_block() -> None:
    base = copy.deepcopy(BASE)
    base["packages"]["node_modules/left-pad"]["dependencies"] = {"ghost": "^1.0.0"}
    ours, theirs = copy.deepcopy(base), copy.deepcopy(base)
    _add(theirs, "chalk", "5.3.0", "^5.3.0")
    assert isinstance(_merge(base, ours, theirs), Merged)


def test_different_lockfile_formats_are_refused() -> None:
    ours, theirs = copy.deepcopy(BASE), copy.deepcopy(BASE)
    theirs["lockfileVersion"] = 2
    outcome = _merge(BASE, ours, theirs)
    assert isinstance(outcome, Declined)
    assert "different lockfile formats" in outcome.reasons[0]


def test_format_1_merges_by_top_level_dependency() -> None:
    base = {
        "name": "app",
        "lockfileVersion": 1,
        "requires": True,
        "dependencies": {"left-pad": {"version": "1.1.0"}},
    }
    ours, theirs = copy.deepcopy(base), copy.deepcopy(base)
    ours["dependencies"]["zod"] = {"version": "3.22.0"}
    theirs["dependencies"] = {"chalk": {"version": "5.3.0"}, **theirs["dependencies"]}
    outcome = _merge(base, ours, theirs)
    assert isinstance(outcome, Merged)
    assert list(json.loads(outcome.text)["dependencies"]) == ["chalk", "left-pad", "zod"]


def test_indentation_and_final_newline_follow_ours() -> None:
    ours, theirs = copy.deepcopy(BASE), copy.deepcopy(BASE)
    _add(theirs, "chalk", "5.3.0", "^5.3.0")
    outcome = lockmerge.merge(
        "package-lock.json", _text(BASE, "\t"), _text(ours, "\t"), _text(theirs, "\t")
    )
    assert isinstance(outcome, Merged)
    assert outcome.text.startswith('{\n\t"name"') and outcome.text.endswith("}\n")


def test_unreadable_input_is_refused_not_guessed() -> None:
    outcome = lockmerge.merge("package-lock.json", "{}", "{ not json", "{}")
    assert isinstance(outcome, Declined) and "not JSON" in outcome.reasons[0]


def _flag_tree() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """npm 10's own lock files for: base requires is-odd; ours moves is-odd to devDependencies
    (npm marks it and what it needs `dev`); theirs adds is-even, which needs is-odd."""

    def lock(root: dict[str, Any], packages: dict[str, dict[str, Any]]) -> dict[str, Any]:
        return {
            "name": "app",
            "version": "1.0.0",
            "lockfileVersion": 3,
            "requires": True,
            "packages": {"": {"name": "app", "version": "1.0.0", **root}, **packages},
        }

    def tree(dev: bool) -> dict[str, dict[str, Any]]:
        flag = {"dev": True} if dev else {}
        return {
            "node_modules/is-number": {
                "version": "3.0.0",
                "dependencies": {"kind-of": "^3.0.2"},
                **flag,
            },
            "node_modules/is-odd": {
                "version": "0.1.2",
                "dependencies": {"is-number": "^3.0.0"},
                **flag,
            },
            "node_modules/kind-of": {"version": "3.2.2", **flag},
            "node_modules/left-pad": {"version": "1.3.0"},
        }

    base = lock({"dependencies": {"is-odd": "0.1.2", "left-pad": "1.3.0"}}, tree(dev=False))
    ours = lock(
        {"dependencies": {"left-pad": "1.3.0"}, "devDependencies": {"is-odd": "0.1.2"}},
        tree(dev=True),
    )
    theirs = lock(
        {"dependencies": {"is-even": "1.0.0", "is-odd": "0.1.2", "left-pad": "1.3.0"}},
        {
            "node_modules/is-even": {"version": "1.0.0", "dependencies": {"is-odd": "^0.1.2"}},
            **tree(dev=False),
        },
    )
    theirs["packages"] = {
        "": theirs["packages"][""],
        **dict(sorted(list(theirs["packages"].items())[1:])),
    }
    return base, ours, theirs


def test_a_package_production_needs_never_keeps_a_dev_mark() -> None:
    # Found in review: the merged lock kept is-odd (and what it needs) `dev`, so
    # `npm ci --omit=dev` left out a package the production dependency is-even needs.
    outcome = _merge(*_flag_tree())
    assert isinstance(outcome, Merged), outcome
    packages = json.loads(outcome.text)["packages"]
    assert packages[""]["dependencies"] == {"is-even": "1.0.0", "left-pad": "1.3.0"}
    assert packages[""]["devDependencies"] == {"is-odd": "0.1.2"}
    marked = [k for k, v in packages.items() if v.get("dev") or v.get("devOptional")]
    assert marked == []


def test_a_dev_mark_the_merged_tree_agrees_with_is_kept() -> None:
    base, ours, _ = _flag_tree()
    theirs = copy.deepcopy(base)
    _add(theirs, "zod", "3.22.0", "^3.22.0")
    outcome = _merge(base, ours, theirs)
    assert isinstance(outcome, Merged)
    packages = json.loads(outcome.text)["packages"]
    assert packages["node_modules/is-odd"]["dev"] is True
    assert packages["node_modules/kind-of"]["dev"] is True


def test_a_required_package_never_keeps_an_optional_mark() -> None:
    base = copy.deepcopy(BASE)
    _add(base, "bindings", "1.5.0", "^1.5.0", dependencies={"nan": "^2.0.0"})
    base["packages"]["node_modules/nan"] = {"version": "2.20.0"}
    # ours drops bindings and adds chokidar, whose optional fsevents needs nan: npm marks nan
    # optional. theirs adds ref-napi, which requires nan as it stands.
    ours, theirs = copy.deepcopy(base), copy.deepcopy(base)
    del ours["packages"]["node_modules/bindings"], ours["packages"][""]["dependencies"]["bindings"]
    _add(ours, "chokidar", "3.6.0", "^3.6.0", optionalDependencies={"fsevents": "~2.3.2"})
    ours["packages"]["node_modules/fsevents"] = {
        "version": "2.3.3",
        "optional": True,
        "dependencies": {"nan": "^2.0.0"},
    }
    ours["packages"]["node_modules/nan"] = {"version": "2.20.0", "optional": True}
    _add(theirs, "ref-napi", "3.0.3", "^3.0.3", dependencies={"nan": "^2.0.0"})
    outcome = _merge(base, ours, theirs)
    assert isinstance(outcome, Merged), outcome
    packages = json.loads(outcome.text)["packages"]
    assert "optional" not in packages["node_modules/nan"]
    assert packages["node_modules/fsevents"]["optional"] is True


@pytest.mark.skipif(shutil.which("npm") is None, reason="npm is not installed (#385)")
def test_npm_accepts_the_merged_lock_file(tmp_path: Path) -> None:
    """`npm ls --package-lock-only` reads package.json and the lock file without installing or
    reaching a registry, and exits non-zero on a lock that does not satisfy package.json."""
    ours, theirs = copy.deepcopy(BASE), copy.deepcopy(BASE)
    _add(ours, "zod", "3.22.0", "^3.22.0")
    _add(theirs, "chalk", "5.3.0", "^5.3.0")
    outcome = _merge(BASE, ours, theirs)
    assert isinstance(outcome, Merged)
    root = json.loads(outcome.text)["packages"][""]
    manifest = {"name": "app", "version": "1.0.0", "dependencies": root["dependencies"]}
    (tmp_path / "package.json").write_text(json.dumps(manifest), encoding="utf-8")
    (tmp_path / "package-lock.json").write_text(outcome.text, encoding="utf-8")
    npm = shutil.which("npm")
    assert npm is not None
    done = subprocess.run(
        [npm, "ls", "--package-lock-only", "--all", "--offline"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert "chalk@5.3.0" in done.stdout and "zod@3.22.0" in done.stdout


def _format1(dependencies: dict[str, Any]) -> dict[str, Any]:
    return {"name": "app", "lockfileVersion": 1, "requires": True, "dependencies": dependencies}


FORMAT1_BASE = _format1(
    {
        "a": {"version": "1.0.0", "requires": {"b": "^1.0.0"}},
        "b": {"version": "1.0.0"},
    }
)


def test_format_1_refuses_a_merge_that_breaks_a_requirement() -> None:
    # Found in review: format 3 refused this merge, format 1 let it through. Ours moves a and b
    # to 2.0.0 together; theirs adds c, which needs b 1.x. Each side is consistent; the merge
    # is not.
    ours, theirs = copy.deepcopy(FORMAT1_BASE), copy.deepcopy(FORMAT1_BASE)
    ours["dependencies"]["a"] = {"version": "2.0.0", "requires": {"b": "^2.0.0"}}
    ours["dependencies"]["b"] = {"version": "2.0.0"}
    theirs["dependencies"]["c"] = {"version": "1.0.0", "requires": {"b": "^1.0.0"}}
    outcome = _merge(FORMAT1_BASE, ours, theirs)
    assert isinstance(outcome, Declined) and outcome.inconsistent
    assert outcome.reasons == [
        "the merge would break a requirement: node_modules/c -> b@^1.0.0 (found 2.0.0)"
    ]


def test_format_1_resolves_through_the_nested_tree() -> None:
    # The same change, but theirs' c carries its own nested b 1.x, as npm 6 writes it.
    ours, theirs = copy.deepcopy(FORMAT1_BASE), copy.deepcopy(FORMAT1_BASE)
    ours["dependencies"]["a"] = {"version": "2.0.0", "requires": {"b": "^2.0.0"}}
    ours["dependencies"]["b"] = {"version": "2.0.0"}
    theirs["dependencies"]["c"] = {
        "version": "1.0.0",
        "requires": {"b": "^1.0.0"},
        "dependencies": {"b": {"version": "1.0.0"}},
    }
    outcome = _merge(FORMAT1_BASE, ours, theirs)
    assert isinstance(outcome, Merged), outcome
    merged = json.loads(outcome.text)["dependencies"]
    assert merged["b"]["version"] == "2.0.0"
    assert merged["c"]["dependencies"]["b"]["version"] == "1.0.0"


def test_format_1_still_merges_what_it_merged_before() -> None:
    ours, theirs = copy.deepcopy(FORMAT1_BASE), copy.deepcopy(FORMAT1_BASE)
    ours["dependencies"]["zod"] = {"version": "3.22.0"}
    theirs["dependencies"]["c"] = {"version": "1.0.0", "requires": {"b": "^1.0.0"}}
    outcome = _merge(FORMAT1_BASE, ours, theirs)
    assert isinstance(outcome, Merged), outcome
    assert list(json.loads(outcome.text)["dependencies"]) == ["a", "b", "c", "zod"]


def _hashed(integrity: str) -> dict[str, Any]:
    lock = copy.deepcopy(BASE)
    lock["packages"]["node_modules/left-pad"].update(
        resolved="https://registry.npmjs.org/left-pad/-/left-pad-1.1.0.tgz",
        integrity=integrity,
    )
    return lock


def test_two_different_hashes_of_one_tarball_are_refused() -> None:
    # Found in review: the same version and URL with two different sha512 digests merged,
    # keeping ours'. They cannot both be the file; npm ci would fail on one of them.
    base = _hashed("sha512-AAAA")
    ours, theirs = _hashed("sha512-BBBB"), _hashed("sha512-CCCC")
    ours["packages"]["node_modules/left-pad"]["dev"] = True  # so the records differ
    outcome = _merge(base, ours, theirs)
    assert isinstance(outcome, Declined) and outcome.diverged
    assert outcome.reasons == ["left-pad: base 1.1.0, ours 1.1.0, theirs 1.1.0"]


def test_a_sha1_and_a_sha512_of_one_tarball_still_merge() -> None:
    base = _hashed("sha1-AAAA")
    ours, theirs = _hashed("sha1-AAAA"), _hashed("sha512-BBBB")
    ours["packages"]["node_modules/left-pad"]["dev"] = True
    outcome = _merge(base, ours, theirs)
    assert isinstance(outcome, Merged), outcome
    assert json.loads(outcome.text)["packages"]["node_modules/left-pad"]["integrity"] == (
        "sha512-BBBB"
    )


def test_crlf_line_endings_are_kept() -> None:
    # Found in review: a CRLF lock file came back with LF endings, so every line changed.
    ours, theirs = copy.deepcopy(BASE), copy.deepcopy(BASE)
    _add(ours, "zod", "3.22.0", "^3.22.0")
    _add(theirs, "chalk", "5.3.0", "^5.3.0")
    texts = [_text(x).replace("\n", "\r\n") for x in (BASE, ours, theirs)]
    outcome = lockmerge.merge("package-lock.json", *texts)
    assert isinstance(outcome, Merged)
    assert outcome.text.endswith("}\r\n")
    assert outcome.text.count("\r\n") == outcome.text.count("\n")
    assert "node_modules/chalk" in json.loads(outcome.text)["packages"]


def test_marks_neither_side_changed_are_kept() -> None:
    # Found replaying the development set: taking off every mark lockmerge's reading of the
    # tree disagreed with also took off marks npm sets itself. Here npm marks typescript
    # `devOptional`: a devDependency, and an *optional* peer of a production package.
    base = copy.deepcopy(BASE)
    base["packages"][""]["devDependencies"] = {"typescript": "^5.0.0"}
    _add(
        base,
        "react-query",
        "3.39.3",
        "^3.39.3",
        peerDependencies={"typescript": "*"},
        peerDependenciesMeta={"typescript": {"optional": True}},
    )
    base["packages"]["node_modules/typescript"] = {"version": "5.4.5", "devOptional": True}
    ours, theirs = copy.deepcopy(base), copy.deepcopy(base)
    _add(ours, "zod", "3.22.0", "^3.22.0")
    _add(theirs, "chalk", "5.3.0", "^5.3.0")
    outcome = _merge(base, ours, theirs)
    assert isinstance(outcome, Merged), outcome
    packages = json.loads(outcome.text)["packages"]
    assert packages["node_modules/typescript"].get("devOptional") is True


def test_a_devoptional_mark_the_merge_made_wrong_comes_off() -> None:
    # Found by the testing review of the narrower mark fix, reproduced with npm 10: ours moves
    # utf-8-validate to devDependencies, and because ws names it as an optional peer, npm
    # marks it devOptional rather than dev. Theirs adds websocket, which requires it. Kept,
    # the mark made `npm ci --omit=dev --omit=optional` leave utf-8-validate out.
    def lock(root: dict[str, Any], flag: dict[str, Any], websocket: bool) -> dict[str, Any]:
        packages: dict[str, Any] = {
            "": {"name": "app", "version": "1.0.0", **root},
            "node_modules/node-gyp-build": {"version": "4.8.4", **flag},
            "node_modules/utf-8-validate": {
                "version": "5.0.10",
                "dependencies": {"node-gyp-build": "^4.3.0"},
                **flag,
            },
            "node_modules/ws": {
                "version": "8.18.3",
                "peerDependencies": {"utf-8-validate": ">=5.0.2"},
                "peerDependenciesMeta": {"utf-8-validate": {"optional": True}},
            },
        }
        if websocket:
            packages["node_modules/websocket"] = {
                "version": "1.0.35",
                "dependencies": {"utf-8-validate": "^5.0.2"},
            }
        packages = {"": packages[""], **dict(sorted((k, v) for k, v in packages.items() if k))}
        return {"name": "app", "version": "1.0.0", "lockfileVersion": 3, "packages": packages}

    both = {"ws": "^8.18.0", "utf-8-validate": "^5.0.10"}
    base = lock({"dependencies": both}, {}, websocket=False)
    ours = lock(
        {"dependencies": {"ws": "^8.18.0"}, "devDependencies": {"utf-8-validate": "^5.0.10"}},
        {"devOptional": True},
        websocket=False,
    )
    theirs = lock({"dependencies": {**both, "websocket": "1.0.35"}}, {}, websocket=True)
    outcome = _merge(base, ours, theirs)
    assert isinstance(outcome, Merged), outcome
    packages = json.loads(outcome.text)["packages"]
    for location in ("node_modules/utf-8-validate", "node_modules/node-gyp-build"):
        assert "devOptional" not in packages[location], location


def test_a_dev_mark_that_only_an_optional_path_now_reaches_becomes_devoptional() -> None:
    # npm 10: ours moves utf-8-validate to devDependencies (npm marks it dev); theirs adds ws,
    # which names it as an optional peer. npm marks it devOptional in the merged tree, and so
    # does lockmerge, byte for byte with npm's own file in the reproduction.
    def lock(root: dict[str, Any], flag: dict[str, Any], ws: bool) -> dict[str, Any]:
        packages: dict[str, Any] = {
            "": {"name": "app", "version": "1.0.0", **root},
            "node_modules/is-number": {"version": "7.0.0"},
            "node_modules/node-gyp-build": {"version": "4.8.4", **flag},
            "node_modules/utf-8-validate": {
                "version": "5.0.10",
                **flag,
                "dependencies": {"node-gyp-build": "^4.3.0"},
            },
        }
        if ws:
            packages["node_modules/ws"] = {
                "version": "8.18.3",
                "peerDependencies": {"utf-8-validate": ">=5.0.2"},
                "peerDependenciesMeta": {"utf-8-validate": {"optional": True}},
            }
        return {"name": "app", "version": "1.0.0", "lockfileVersion": 3, "packages": packages}

    keep = {"is-number": "^7.0.0"}
    base = lock({"dependencies": {**keep, "utf-8-validate": "^5.0.10"}}, {}, ws=False)
    ours = lock(
        {"dependencies": keep, "devDependencies": {"utf-8-validate": "^5.0.10"}},
        {"dev": True},
        ws=False,
    )
    theirs = lock(
        {"dependencies": {**keep, "utf-8-validate": "^5.0.10", "ws": "^8.18.0"}}, {}, ws=True
    )
    outcome = _merge(base, ours, theirs)
    assert isinstance(outcome, Merged), outcome
    packages = json.loads(outcome.text)["packages"]
    assert list(packages["node_modules/utf-8-validate"]) == [
        "version",
        "devOptional",
        "dependencies",
    ]
