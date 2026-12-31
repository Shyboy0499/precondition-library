# lockmerge

**Stop hand-fixing `package-lock.json`, `composer.lock` and `Cargo.lock` merge conflicts, safely.**

`lockmerge` is a git merge driver. When two branches both change a lock file, it merges the file
**package by package**: whatever both sides kept, plus each side's additions, upgrades and
removals. It merges only when that is safe. If a package was changed differently on both
branches, or the merge would break a dependency, it leaves the conflict to you and names the
packages:

```text
$ git merge feature
lockmerge: merged package-lock.json          ← the usual case: two branches, different packages

$ git merge renovate/all
lockmerge: left package-lock.json conflicted:
  - eslint: base 8.56.0, ours 8.57.0, theirs 9.0.0
  Resolve package.json, then `npm install` to regenerate it.
```

Zero dependencies, Python 3.10+. Supports `package-lock.json` / `npm-shrinkwrap.json` (lockfile
formats 1–3), `composer.lock`, and `Cargo.lock` (formats 3 and 4, Cargo 1.53 and later).

## Install

```bash
pipx install lockmerge
```

Or `pip install lockmerge`. For the latest `main` instead of the latest release:

```bash
pipx install "git+https://github.com/Shyboy0499/precondition-library#subdirectory=lockmerge"
```

Then, inside a repository:

```bash
lockmerge install            # this repository: git config + .gitattributes
lockmerge install --global   # or every repository on this machine
```

`install` registers the driver in git's config and adds four lines to `.gitattributes`:

```text
package-lock.json merge=lockmerge
npm-shrinkwrap.json merge=lockmerge
composer.lock merge=lockmerge
Cargo.lock merge=lockmerge
```

Commit `.gitattributes` so your team gets it. Each person runs `lockmerge install` once, because
git never runs a merge driver it was not told about. Anyone who hasn't installed it just gets
git's normal merge.

## Use

During `git merge`, `git rebase`, `git cherry-pick` or `git pull`, lock files merge on their own
when they safely can. Nothing else to do.

**Already in a conflicted merge?** (for example, before you installed the driver):

```bash
lockmerge resolve                # merge every conflicted lock file that is safe to merge, and stage it
lockmerge resolve --regenerate   # ...and hand the unsafe ones to npm, Composer or cargo (see below)
```

**Try it without git:**

```bash
lockmerge check base.json ours.json theirs.json --name package-lock.json
```

## What it refuses, and why

`lockmerge` would rather leave a conflict than guess. It declines a file when:

1. **One package was changed differently on both sides.** For example, `eslint` was moved to
   8.57.0 on one branch and 9.0.0 on the other. No merge of the files can know which you want,
   or whether either works with the rest. This is the most common case: two dependency-bot
   updates.
2. **The merged file would break a dependency neither side broke.** For example, one branch
   upgrades a shared package to 2.x while the other adds a package that needs 1.x. Each record
   merges cleanly; the tree they form does not install.
3. **The project's own requirements would be unmet.** No package in `package.json`, or in the
   merged `composer.json` under `lockmerge resolve`, may be missing or out of range. This holds
   even when one side's lock file was already out of date.
4. **The two sides use different lockfile formats.** One branch upgraded npm.
5. **For `composer.lock`: both branches changed `composer.json`.** Composer's `content-hash` is
   a fingerprint of `composer.json`, so it can only come from the merged one. Merge
   `composer.json`, then run `lockmerge resolve`, which reads it and computes the hash exactly
   as Composer does.
6. **For `Cargo.lock`: one package would be locked at two versions** that neither side locked
   together, for example `itoa` upgraded to 1.0.11 on one branch and 1.0.12 on the other. Cargo
   never locks two semver-compatible versions from one source.

`Cargo.lock` records no version requirements (those are in `Cargo.toml`), so for it rule 2 means
that every dependency still names a package the file locks, and rule 3 is not checked.

Rules 2 and 3 are not checked yet for npm lockfile format 1 (npm 6 and earlier), which
has no `packages` section to check them against. For those files lockmerge applies rules
1 and 4 only.

A package recorded two ways at **the same version** is not a conflict. Examples: different
`dev`/`optional` flags, a sha1 versus a sha512 hash, or extra fields a newer npm writes.
`lockmerge` keeps every field and the stronger hash. It marks a package dev-only or optional only
if both sides did, so `npm ci --omit=dev` never drops something production needs.

### `--regenerate`

For the files it declines, `lockmerge resolve --regenerate` does what npm's and Composer's own
guides recommend:

- **npm:** start from your side's lock file and run
  `npm install --package-lock-only --ignore-scripts` against the merged `package.json`.
- **Composer:** start from your side's `composer.lock` and run `composer update <the packages
  the other branch changed> --no-install`.
- **Cargo:** start from your side's `Cargo.lock` and run `cargo update --workspace` against the
  merged `Cargo.toml`.

These reach the registry and may pick newer versions than either branch had, which is why they
are opt-in.

## How well it works

We replayed real lock-file conflicts from open-source repositories and graded each against what
the project's maintainer actually committed. The **development set** is 895 conflicts from 68
repositories, which were also used to refine lockmerge's rules
([measurements](https://github.com/Shyboy0499/precondition-library/blob/main/results/lockmerge-2026-11-25/README.md)). The **held-out set** is 590 conflicts from
103 repositories that none of the studies used, with the same grading and bounds registered
before any was mined
([measurements](https://github.com/Shyboy0499/precondition-library/blob/main/results/lockmerge-heldout-2026-12-25/README.md)).

| | merged automatically | valid for the merged manifest | same packages as the maintainer |
| --- | --- | --- | --- |
| `package-lock.json`, during `git merge`, development | 63 of 374 (17%) | 60 of 63 | 45 of 63 |
| `package-lock.json`, during `git merge`, held-out | 50 of 284 (18%) | 49 of 50 | 31 of 50 |
| `composer.lock`, during `git merge`, development | 15 of 521 (3%) | 14 of 15 | 12 of 15 |
| `composer.lock`, during `git merge`, held-out | 5 of 299 (2%) | 3 of 5 | 3 of 5 |
| `composer.lock`, with `lockmerge resolve`, development | 175 of 521 (34%) | 175 of 175 | 133 of 175 |
| `composer.lock`, with `lockmerge resolve`, held-out | 120 of 299 (40%) | 120 of 120 | 106 of 120 |

The held-out set also has 7 `npm-shrinkwrap.json` conflicts, which the development set had none of:
lockmerge merged 2, and the 1 invalid merge came from a conflict whose maintainer's file was
invalid too.

- **When it merges, the result is almost always valid.** "Valid" means it passes npm's (`npm
  ci`'s) or Composer's lock-file consistency rules for the merged manifest, checked offline. On
  the development set, every merge that failed came from a conflict whose maintainer had
  committed an invalid file too. On the held-out set that held with two exceptions, both during
  `git merge`: an npm merge where the maintainer edited `package.json` in the merge commit
  itself, which a merge driver cannot see, and a Composer merge where one branch removed a
  package that the merged `composer.json` still requires. `lockmerge resolve`, which reads the
  merged `composer.json`, declines the second.
- **The `resolve` rows are after the fix of 2026-12-26**
  ([measurements](https://github.com/Shyboy0499/precondition-library/blob/main/results/lockmerge-resolve-fix-2026-12-26/README.md)). Before it, 187 development
  conflicts merged and 175 were valid; on the held-out set, 123 merged and 120 were valid.
- **On the development set, when it differed from the maintainer, it was because it kept both
  sides' changes.** The maintainer either dropped one side's change or re-ran the package
  manager and picked up newer versions.
- **It merges a minority of conflicts.** Most real conflicts move the same package two ways, and
  for those it tells you which packages, instead of guessing.

**Caveat:** the `resolve` fix was made after both sets had been seen, so neither tests it. A set
from repositories neither used would.

**`Cargo.lock` is not in this table.** On 53 real conflicts from 11 Rust repositories it
merged 8, and cargo accepts 6 of them unchanged (`cargo metadata --locked`), each with the
same packages as the maintainer. Of the other two, one maintainer moved a git dependency in
the merge commit itself, and in the other cargo rejects the maintainer's own file too. Those
conflicts were also used to fix three bugs, so they are a development set
([measurements](https://github.com/Shyboy0499/precondition-library/blob/main/results/lockmerge-cargo-2026-12-31/README.md)).

## How it differs from the alternatives

| tool | what it does on a lock-file conflict |
| --- | --- |
| git's default | conflict markers in a generated file |
| `npm install` / `npm-merge-driver` / `pnpm install` | re-resolves from `package.json`: always "resolves", may change versions you didn't touch |
| Composer's guide | take one side, re-run `composer update` for the other side's packages |
| **lockmerge** | merges exactly what each branch changed, when that's provably safe; otherwise says which packages conflict, and can fall back to the package manager |

## Where it comes from

`lockmerge` is the practical result of a research project on a broader question: when an agent
or tool reuses a saved fix, should it decide by description or by checking the current state?
Its registered studies of real lock-file conflicts found the following.

- Merging lock files as **sets of packages** reproduces the maintainer on about two conflicts in
  three, where line-based merging manages about one in fourteen.
- Firing the merge **only when no package diverges** roughly halves its error.
- The ecosystem's own consistency check catches what remains.

`lockmerge` is that gate made into a tool. The studies, the data and the paper are in this
repository ([README](https://github.com/Shyboy0499/precondition-library/blob/main/README.md)).

## Uninstall

```bash
git config --unset-all merge.lockmerge.driver   # add --global if you installed globally
git config --unset-all merge.lockmerge.name
```

Then delete the three `merge=lockmerge` lines from `.gitattributes`, and `pipx uninstall
lockmerge`.

MIT licensed.
