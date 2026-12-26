# lockmerge held-out test: registration (#385)

Written 2026-12-25, before any held-out conflict is mined or replayed. It is committed before
the results, so its commit is its timestamp. It is lighter than the studies' registrations: it
fixes the sample, the scoring and the expected bounds, and tests no hypothesis.

## 1. Question

`results/lockmerge-2026-11-25/` measured lockmerge on 895 conflicts that were also used to set
three of its rules. On conflicts from repositories none of the studies used, how often does it
merge, and are its merges valid and the same as the maintainer's?

## 2. Repositories

- **Pools** (`scripts/candidates.py`, run once on 2026-12-25): GitHub repository search,
  `language:PHP stars:>200 archived:false pushed:>2026-06-01` sorted by stars (the composer
  pool), and the same query for JavaScript and TypeScript, merged by stars (the npm pool). The
  first 300 results of each query.
- **Dropped before mining:** every repository the project has named before (`excluded.txt`, read
  from `results/`, `docs/`, `datasets/`, `paper/`, `src/` and `tests/`); repositories over
  1,000,000 KB; and those whose default branch has no root `composer.lock` (composer pool) or
  `package-lock.json` (npm pool).
- **Order:** the pools' order, which is by stars. The list is in `candidates.json`.
- **If a pool runs out** before its target, the same query with `stars:>50` continues it, in
  its order, skipping repositories already listed.

## 3. Cases

`scripts/mine.py`, the studies' mining (`real_merges.mine`) restricted to the two supported
formats, on a bare blobless clone of the whole default branch:

- a two-parent merge with exactly one merge base;
- both sides changed the same supported lock file since that base;
- `git merge-tree --write-tree` leaves that file conflicted, and reports no submodule or binary
  conflict;
- one case per (repository, merge, path).

The composer pool contributes `composer.lock` cases and the npm pool `package-lock.json` and
`npm-shrinkwrap.json` cases. At most **20 cases per repository and format**, the most recent
merges first, and at most 400 screened merges per repository. A pool stops adding repositories
once **300 cases** of its format are mined; the repository that crosses the line is kept whole,
and nothing later in the pool is used.

## 4. Scoring

Each case is replayed by `results/lockmerge-2026-11-25/evaluate.py`'s own `grade` and
`summarise`, imported unchanged, at lockmerge's commit `1651b67`. The same table is reported:
merged, valid for the merged manifest, same packages as the maintainer, in driver and resolve
modes, with Wilson 95% intervals added.

## 5. Expected bounds

From the development figures, allowing for some loss on unseen data:

| | development | expected on the held-out set |
| --- | ---: | --- |
| `package-lock.json`, driver, merged | 0.168 | 0.08 to 0.26 |
| `composer.lock`, driver, merged | 0.029 | at most 0.10 |
| `composer.lock`, resolve, merged | 0.359 | 0.22 to 0.50 |
| valid, among merges (each row) | 0.95 to 0.94 | at least 0.90 |
| invalid merge where the maintainer's own file is valid | 0 | 0 |

The last row is the README's strongest claim. A single such case on the held-out set counts
against it and is reported case by case.

## 6. Not done here

No new rule is set on these results. Any change to lockmerge they suggest is tested on yet
another set.
