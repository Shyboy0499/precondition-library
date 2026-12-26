# lockmerge `resolve`: the merged composer.json's own requirements, 2026-12-26

The held-out test ([#390](https://github.com/Shyboy0499/precondition-library/pull/390),
`results/lockmerge-heldout-2026-12-25/`) found `lockmerge resolve` writing a `composer.lock`
that does not satisfy the merged `composer.json`. Its requirement check refused only breaks that
neither side already had, so a requirement one side's lock already broke went through:

- **`HDInnovations/UNIT3D` `c2e66bb`:** ours dropped `laravel/ui`, the merged `composer.json`
  still requires `^4.2.2`, and the merge dropped it too.
- **`getkirby/kirby` `9a6562c`:** the merge keeps `laminas/laminas-escaper` 2.19.0 against a
  merged `~2.18.0`.

npm already checked `package.json`'s requirements outright (rule 3 in
[`lockmerge/README.md`](../../lockmerge/README.md)). Composer now does the same when it has the
merged `composer.json`: any `composer.json -> …` break in the merged lock declines the merge.
Driver mode, which has no `composer.json`, is unchanged, and so is npm.

```bash
PYTHONPATH=src:lockmerge/src python results/lockmerge-resolve-fix-2026-12-26/rescore_composer.py \
    . dev results/lockmerge-2026-11-25/cases.jsonl CACHE OUT
```

`rescore_composer.py` grades with `results/lockmerge-2026-11-25/evaluate.py`'s `grade` and
`summarise`, unchanged, and compares each case with the earlier grades.

## Result

| `composer.lock`, resolve | merged | valid | same packages as the maintainer |
| --- | --- | --- | --- |
| development, before | 187 / 521 (0.359) | 175 / 187 | 140 / 187 |
| development, after | 175 / 521 (0.336) | **175 / 175** | 133 / 175 |
| held-out, before | 123 / 299 (0.411) | 120 / 123 | 106 / 123 |
| held-out, after | 120 / 299 (0.401) | **120 / 120** | 106 / 120 |

- **Every merge it now declines was an invalid one:** 12 on the development set and 3 on the
  held-out set. No valid merge is lost.
- **In 13 of the 15 the maintainer's own file was invalid too.** On 7 development cases the
  maintainer committed the same packages lockmerge used to write; lockmerge now declines and
  names the requirement instead.
- **Driver mode and npm are unchanged** (development driver 15 / 521, 14 valid).

## What it does not show

Both sets were seen before this change, so neither is a test of it. The held-out set found the
gap. A third set from repositories neither used would be one.
