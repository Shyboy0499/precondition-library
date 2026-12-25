# lockmerge on 594 held-out lock-file conflicts, 2026-12-25

The held-out test #385 asks for. `results/lockmerge-2026-11-25/` measured lockmerge on 895
conflicts that were also used to set three of its rules. This folder replays conflicts from
**101 repositories none of the studies used** (224 were mined; the rest had no such conflict), with that folder's own grading, imported
unchanged. The sample, the scoring and the expected bounds were fixed in
[`registration.md`](registration.md) and committed before any held-out conflict was mined.

```bash
python scripts/candidates.py excluded.txt candidates.json        # then scripts/candidates_more.py
python scripts/mine.py candidates.json CLONES mined.jsonl
PYTHONPATH=src:lockmerge/src python scripts/score.py . mined.jsonl candidates.json CACHE OUT
```

## Cases

- **Repositories:** GitHub's search by stars on 2026-12-25 (PHP for Composer, JavaScript and
  TypeScript for npm), minus the 397 names the project has used anywhere (`excluded.txt`).
- **Cases:** the studies' mining (one merge base, both sides changed the lock file, `git
  merge-tree` leaves it conflicted, no submodule or binary conflict), at most 20 per repository,
  most recent first, until 300 per format.
- **Mined:** 612 conflicts. 9 maintainers committed conflict markers and 9 deleted the file,
  which leaves **594 graded**: 284 `package-lock.json` from 49 repositories, 7
  `npm-shrinkwrap.json` from 3, and 303 `composer.lock` from 52.

## Result

| | development (Nov 25) | held-out | held-out, 95% interval |
| --- | --- | --- | --- |
| `package-lock.json`, driver, merged | 63 / 374 (0.168) | 50 / 284 (0.176) | 0.136–0.225 |
| valid, among those merges | 60 / 63 | 49 / 50 | 0.895–0.996 |
| same packages as the maintainer | 45 / 63 | 31 / 50 | 0.482–0.741 |
| `composer.lock`, driver, merged | 15 / 521 (0.029) | 7 / 303 (0.023) | 0.011–0.047 |
| `composer.lock`, resolve, merged | 187 / 521 (0.359) | 128 / 303 (0.422) | 0.368–0.479 |
| valid, among those merges | 175 / 187 | 124 / 128 | 0.922–0.988 |
| same packages as the maintainer | 140 / 187 | 101 / 128 | 0.710–0.851 |

The intervals are Wilson intervals over conflicts. Conflicts cluster by repository: resampling
repositories instead gives 0.13–0.23 for npm and 0.30–0.52 for Composer resolve.

**Against the registered bounds:** npm's merge rate (0.08–0.26), Composer's driver rate (at
most 0.10), Composer's resolve rate (0.22–0.50) and validity (at least 0.90) all hold. The last
bound, no invalid merge where the maintainer's own file is valid, **does not hold**: there are
two such cases.

## The two exceptions

- **`pixijs/pixijs` `36f914a`, `package-lock.json`, driver.** The maintainer's merge raised
  `eslint-plugin-jsdoc` in `package.json` to `^48.0.0` and ran npm, so the committed lock has
  48.0.2. Neither side had that version (base and ours 41.1.2, theirs 46.9.1). lockmerge took
  theirs' 46.9.1, which fits both sides' manifests but not the one the maintainer wrote during
  the merge. The driver cannot see a manifest edit made in the merge commit.
- **`HDInnovations/UNIT3D` `c2e66bb`, `composer.lock`, both modes.** Ours removed `laravel/ui`
  from `composer.json` and the lock. Theirs left it alone. lockmerge kept ours' removal, as a
  three-way merge does. The maintainer's `composer.json` kept `laravel/ui ^4.2.2`, so the merged
  lock misses a root requirement. In resolve mode lockmerge had that `composer.json`, yet merged:
  its check refuses only breaks that neither side already has, and ours already lacked the
  package. That is a real gap in `resolve`. A root requirement of the merged `composer.json`
  could be checked outright, not against the sides. Registration §6 sets no rule on these
  results, so that change needs another set to test it.

So the README's claim "in no case did lockmerge produce an invalid file where the maintainer's
was valid" holds on the development set only. On held-out data it held in 176 of 178 merges
(npm driver and Composer resolve together).

## Other differences from the development set

- **The Composer calibration is weaker:** 196 of 299 maintainers' own files pass the check
  (0.66, against 0.76). Most failures are a stale `content-hash`, as before.
- **"Take theirs" matches the maintainer more often for npm:** 111 of 284 (against 69 of 374).
- **`nestjs/nest`** had 389 conflicts excluded as submodule or binary, by the studies' rule.

## Deviations from the registration

1. **The Composer pool's fallback.** The registered continuation (`stars:>50`, sorted by stars)
   returns the same first 300 repositories as `stars:>200`, so it adds none. Its results 301 to
   1000 continued the pool instead (`scripts/candidates_more.py`, 149 more repositories;
   `candidates-original.json` is the list before it). The cut fell at the pool's 111th
   repository.
2. **The mining code is copied, not imported.** `real_merges` needs dependencies (`httpx`) that
   were not installed here, so `scripts/mine.py` carries its `merge_tree` parser unchanged.
3. **The download cache was filled by one early run** of `score.py` while Composer was still
   being mined. No rule or setting changed after it.

## Files

- `registration.md`: the registration, committed first.
- `scripts/`: candidates, mining and scoring.
- `excluded.txt`, `candidates.json`, `candidates-original.json`: the pools.
- `mined-repositories.jsonl`: each mined repository's tip, counts and exclusions.
- `cases.jsonl`, `summary.txt`: the grades and the unchanged summary, with intervals added.
