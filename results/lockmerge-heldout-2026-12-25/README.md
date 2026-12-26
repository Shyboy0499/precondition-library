# lockmerge on 590 held-out lock-file conflicts, 2026-12-25

The held-out test #385 asks for. `results/lockmerge-2026-11-25/` measured lockmerge on 895
conflicts that were also used to set three of its rules. This folder replays conflicts from
**103 repositories none of the studies used**, with that folder's own grading, imported
unchanged. The sample, the scoring and the expected bounds were fixed in
[`registration.md`](registration.md) and committed before any held-out conflict was mined.

```bash
python scripts/candidates.py excluded.txt candidates.json        # then scripts/candidates_more.py
python scripts/mine.py candidates.json CLONES mined.jsonl
python scripts/renames.py excluded.txt mined-repositories.jsonl excluded-renamed.txt
PYTHONPATH=src:lockmerge/src python scripts/score.py . mined.jsonl candidates.json CACHE OUT \
    excluded-renamed.txt
```

## Cases

- **Repositories:** GitHub's search by stars on 2026-12-25 (PHP for Composer, JavaScript and
  TypeScript for npm), minus the 397 names the project has used anywhere (`excluded.txt`)
  and the repositories it used under an older name (`excluded-renamed.txt`, see deviation 4).
- **Cases:** the studies' mining (one merge base, both sides changed the lock file, `git
  merge-tree` leaves it conflicted, no submodule or binary conflict), at most 20 per repository,
  most recent first, until 300 per format.
- **Mined:** 608 conflicts. 8 maintainers committed conflict markers and 10 deleted the file,
  which leaves **590 graded**: 284 `package-lock.json` from 49 repositories, 7
  `npm-shrinkwrap.json` from 3, and 299 `composer.lock` from 54.
- **No merge is shared with an earlier study.** None of the 608 merge commits appears in any
  study's manifest (`scripts/overlap.py`).

## Result

| | development (Nov 25) | held-out | held-out, 95% interval |
| --- | --- | --- | --- |
| `package-lock.json`, driver, merged | 63 / 374 (0.168) | 50 / 284 (0.176) | 0.136–0.225 |
| valid, among those merges | 60 / 63 | 49 / 50 | 0.895–0.996 |
| same packages as the maintainer | 45 / 63 | 31 / 50 | 0.482–0.741 |
| `composer.lock`, driver, merged | 15 / 521 (0.029) | 5 / 299 (0.017) | 0.007–0.039 |
| `composer.lock`, resolve, merged | 187 / 521 (0.359) | 123 / 299 (0.411) | 0.357–0.468 |
| valid, among those merges | 175 / 187 | 120 / 123 | 0.931–0.992 |
| same packages as the maintainer | 140 / 187 | 106 / 123 | 0.790–0.912 |

The intervals are Wilson intervals over conflicts. Conflicts cluster by repository: resampling
repositories instead gives 0.13–0.23 for npm and 0.29–0.52 for Composer resolve.

**Against the registered bounds:** npm's merge rate (0.08–0.26), Composer's driver rate (at
most 0.10), Composer's resolve rate (0.22–0.50) and validity (at least 0.90) all hold. The last
bound, no invalid merge where the maintainer's own file is valid, **does not hold**: there are
three such cases.

## The three exceptions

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
  could be checked outright, not against the sides.
- **`getkirby/kirby` `9a6562c`, `composer.lock`, resolve.** The same gap: the merged lock has
  `laminas/laminas-escaper` 2.19.0, outside the merged `composer.json`'s `~2.18.0`, and one side
  already had it there.

Registration §6 sets no rule on these results. The fix for the `resolve` gap is in its own pull
request, which reports its effect on this set and on the development set.

So the README's claim "in no case did lockmerge produce an invalid file where the maintainer's
was valid" holds on the development set only. On held-out data it held in 170 of 173 merges
(npm driver and Composer resolve together).

## Other differences from the development set

- **The Composer calibration is weaker:** 202 of 295 maintainers' own files pass the check
  (0.68, against 0.76). Most failures are a stale `content-hash`, as before.
- **"Take theirs" matches the maintainer more often for npm:** 111 of 284 (against 69 of 374).
- **`nestjs/nest`** had 389 conflicts excluded as submodule or binary, by the studies' rule.

## Deviations from the registration

1. **The Composer pool's fallback.** The registered continuation (`stars:>50`, sorted by stars)
   returns the same first 300 repositories as `stars:>200`, so it adds none. Its results 301 to
   1000 continued the pool instead (`scripts/candidates_more.py`, 149 more repositories;
   `candidates-original.json` is the list before it).
2. **The mining code is copied, not imported.** `real_merges` needs dependencies (`httpx`) that
   were not installed here, so `scripts/mine.py` carries its `merge_tree` parser unchanged.
3. **The download cache was filled by one early run** of `score.py` while Composer was still
   being mined. No rule or setting changed after it.
4. **Two Composer repositories were earlier studies' under a new name**, found on 2026-12-26
   after the first version of these results. GitHub serves a renamed repository under both
   names, so the name check missed `grokability/snipe-it` (studies' `snipe/snipe-it`, 20 cases,
   11 of them the same merges) and `pelican/panel` (`pelican-dev/panel`, 10 cases, all the same
   merges). `scripts/renames.py` finds such pairs by their identical tips; it found two more
   with no cases. They are dropped from the pool and the stopping rule is applied again, which
   adds the next repositories in the pool's order. The first version reported 303 Composer
   conflicts, resolve 128 merged (0.422), 124 valid; the npm figures do not change.

## Files

- `registration.md`: the registration, committed first.
- `scripts/`: candidates, mining and scoring.
- `excluded.txt`, `excluded-renamed.txt`, `candidates.json`, `candidates-original.json`: the
  pools.
- `mined-repositories.jsonl`: each mined repository's tip, counts and exclusions.
- `cases.jsonl`, `summary.txt`: the grades and the unchanged summary, with intervals added.
