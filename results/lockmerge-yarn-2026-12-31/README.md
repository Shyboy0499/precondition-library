# lockmerge on `yarn.lock`: real conflicts replayed, 2026-12-31 to 2027-01-02

`yarn.lock` support (#385, item 2) was built against these conflicts, so this is a
**development set**: its rules were refined on what it found, as for the npm and Composer
development set (`results/lockmerge-2026-11-25/`). A held-out set would test them.

```bash
git clone --bare --filter=blob:none https://github.com/OWNER/NAME REPOS/OWNER_NAME.git  # each repository
python results/lockmerge-yarn-2026-12-31/replay.py REPOS OUT
python results/lockmerge-yarn-2026-12-31/replay.py --summarise OUT/cases.jsonl
```

`replay.py`'s docstring gives the cases and the grading. In short:

- **Cases:** every merge commit (the latest 3,000 that touch the root `yarn.lock`) whose two
  parents changed `yarn.lock` in different ways since their merge base, where `git merge-file`
  leaves the file conflicted. lockmerge merges each from the base and the two parents.
- **Yarn 2 and later** are graded by Yarn itself. The merge commit's tree, with its
  `package.json` files, `.yarnrc.yml` and `.yarn/patches/` and every other file empty, gets
  lockmerge's file, then `yarn install --mode=update-lockfile` runs at the version the
  repository pins. The merge passes when Yarn leaves the file as it is. No code from the
  repository runs: `yarnPath` and `plugins` are dropped.
- **Yarn 1** has no such offline check. A merge passes when every range the merged
  `package.json` files ask for is in the file. Yarn 1's `--frozen-lockfile` fails on a missing
  range and accepts an entry nothing uses.
- Where the maintainer edited a `package.json` in the merge commit itself, the tree gets what
  `git merge-file` makes of the two parents' versions, since a lock file merged from the
  parents has to fit those. Where git can't merge it either, no merge driver could have seen
  the maintainer's, and the row says so.

`cases.jsonl` has one row per conflict and `summary.txt` the totals.
`repositories.txt` lists the 10 repositories mined. Jest, Mastodon and Babel had no conflicted
merge in that window.

## Result

603 conflicts from 7 repositories. Storybook has 475 of them, so the totals lean on it.

| | conflicts | merged | passes |
| --- | --- | --- | --- |
| Yarn 2 and later | 276 | 119 (43%) | 76 of the 93 that Yarn could judge |
| Yarn 1 | 327 | 235 (72%) | 210 of 235 |

- **Every merge that fails has a cause outside the lock file.**
  - **Yarn 2 and later:** of the 17 merges Yarn rewrites, 16 come from commits where git can't
    merge a `package.json` either. The other one is a commit where Yarn rewrites the
    maintainer's file too, so that project's manifests and lock disagree already.
  - **Yarn 1:** of the 25 merges missing a range, 16 come from commits where git can't merge a
    `package.json` either. In the other 9, a parent's own file lacked the same range.
- **26 Yarn 2 merges are not judged.** They are all Storybook's: 24 run a Yarn the repository
  builds from its own sources (`.yarn/releases/yarn-sources.cjs`), so no version can be told,
  and for 2, corepack can't fetch the Yarn version the repository pins.
- **Yarn 1 merges rarely match the maintainer's file** (5 of 235 have the same entries). The
  maintainer ran `yarn install`, which drops what nothing uses. lockmerge keeps a range one side
  dropped while the other kept it unchanged, because Yarn 1's file can't show whether the
  keeping side's `package.json` still asks for it. Yarn 2 merges have the same entries as the
  maintainer's in 97 of 119.
- **Most declines are conflicts a merge can't settle:** a range both sides resolved to different
  versions, one package changed two ways, or a side's file that Yarn didn't write (conflict
  markers committed, an entry twice). 30 Yarn 2 conflicts are between two lock-file formats,
  such as after a Yarn upgrade.

| repository | format | conflicts | merged |
| --- | --- | --- | --- |
| storybookjs/storybook | Yarn 2+ | 199 | 89 |
| storybookjs/storybook | Yarn 1 | 276 | 201 |
| backstage/backstage | Yarn 2+ | 36 | 21 |
| redwoodjs/redwood | Yarn 2+ | 17 | 4 |
| redwoodjs/redwood | Yarn 1 | 27 | 19 |
| prettier/prettier | Yarn 2+ | 24 | 5 |
| prettier/prettier | Yarn 1 | 5 | 2 |
| grafana/grafana | Yarn 1 | 16 | 11 |
| facebook/react | Yarn 1 | 2 | 2 |
| webpack/webpack-cli | Yarn 1 | 1 | 0 |

## What the replay changed in lockmerge

Each was a merge Yarn or the ranges check failed where the maintainer's file passed. Each is now
declined or fixed, with a unit test in `tests/lockmerge/test_yarn.py`:

- **A descriptor a merge left stale.** One branch moved an entry to a new version and the other
  changed the range that asked for it. Yarn drops a descriptor nothing needs, and so does
  lockmerge now.
- **A range that resolves to a workspace.** Yarn 2 writes such a range without `npm:` in the
  key and a dependency line with it, so the two now read as one.
- **A range replaced by the project's `resolutions`.** The file doesn't record the
  replacement, so lockmerge no longer guesses what those names need.
- **Yarn 1 ranges a `package.json` asks for.** A range one side dropped and the other kept
  unchanged is kept (see above).
- **A range pointing at a workspace the other side moved to a new version**
  (`backstage/backstage` `d218d5c`). The file writes every workspace's version as
  `0.0.0-use.local`, so the merge can't tell that Yarn would now send the range to the
  registry. When a side moved a range of a name onto or off its workspace, lockmerge declines
  any other range of that name whose resolution came from the other side. This declines 4
  conflicts. Two were merges that Yarn failed, this one and Storybook's `3c2858a`; the other 2
  were already declined for another reason. No merge that passed is lost.
