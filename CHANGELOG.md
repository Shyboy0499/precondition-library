# Changelog

All notable changes to this project are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project uses
[semantic versioning](https://semver.org/spec/v2.0.0.html).

Versions are **0.x** and the design is still moving. 0.1.0 is the first to carry a
measured result, at pair level; everything before it is design and apparatus. See
[`docs/decisions/`](docs/decisions/) for reversals and the reasoning behind them.

## Unreleased

### Changed

- **Both READMEs install lockmerge from PyPI** (`pipx install lockmerge`), ahead of the first
  release; lockmerge's README keeps the git URL for installing `main`.
- **lockmerge's README says that lockfile format 1 is not checked for the project's own
  requirements** (rule 3); it read as if every npm format was. (Rule 2 is checked there now;
  see Fixed.)

### Fixed

- **lockmerge no longer keeps a `dev` or `optional` mark the merged tree contradicts.** When
  one branch moved a package to `devDependencies` and the other added a production package
  that needs it, the merged lock kept the package marked `dev`, so `npm ci --omit=dev` left it
  out. Marks a package's place in the merged tree rules out are now removed, as npm would.
- **The merge driver falls back to git's own merge when it cannot run.** With the interpreter
  `lockmerge install` recorded gone, or on an error lockmerge did not expect, git reported a
  conflict but left ours' file unchanged, without conflict markers. Run `lockmerge install`
  again to get the new driver command.
- **lockmerge declines a `composer.lock` that would lock one package in both `packages` and
  `packages-dev`**, which Composer refuses.
- **`lockmerge resolve` finds lock files under folders with non-ASCII or special characters**,
  which git quotes in `ls-files` unless asked for `-z`.
- **`lockmerge resolve --regenerate` no longer leaves a conflicted lock file looking resolved
  when npm or Composer cannot run.** It wrote your side's file first, then found the tool
  missing, so the file had no conflict markers and `git add` would drop theirs. It now checks
  first and puts the conflicted file back on any failure. On Windows it also finds `npm.cmd`
  and `composer.bat`, which it never found from a bare name.
- **`lockmerge resolve --regenerate` refuses a Composer package name that isn't one.** The
  names it passes to `composer update` come from the other branch's lock file. On Windows,
  `composer.bat` hands its arguments to cmd.exe, so a name like `acme/x&calc` would have run
  a command; anywhere, a name starting with `-` would have been read as an option. Every one
  of the 2,116 package names in the development set's lock files passes the check.
- **CI runs lockmerge's tests on Windows** (#385), with npm and PHP set up, and fails if any
  cross-check skipped.
- **lockmerge reports non-ASCII paths in UTF-8 when its output is piped**, as it is under
  git. On Windows, Python wrote them in the ANSI code page, so `resolved 前端/package-lock.json`
  came out as `resolved \u524d\u7aef/package-lock.json`. Found by the first Windows CI run.
- **lockmerge checks npm lockfile format 1 for broken dependencies**, through its nested
  `dependencies` tree, as it already did for formats 2 and 3 through `packages`. A merge that
  format 3 declined went through on format 1. Format 1 records nothing about the project
  itself, so the project's own requirements are still not checked there.
- **lockmerge keeps a lock file's CRLF line endings.** The driver and `check` read files with
  universal newlines, so a lock file committed with CRLF came back LF and every line changed.
- **lockmerge declines one package version recorded with two different hashes** of the same
  algorithm (npm's `integrity`, Composer's `dist.shasum`). It used to keep ours' silently.
- **lockmerge keeps the `dev`, `optional` and `devOptional` marks the merge did not make
  wrong, and reads optional peers as npm does.** The fix above took off every mark
  lockmerge's simpler reading of the tree disagreed with, including marks npm sets itself.
  Replaying the development set, 18 of the 63 npm merges then differed from the maintainer's
  file in nothing but marks (identical JSON fell from 32 to 14). A mark now comes off only
  where the side the record came from reads the package as unreached, and only by npm's rule
  for that mark: an optional peer keeps a package out of `dev` but not out of `devOptional`.
  Identical JSON is back to 32, and the case the review found is still fixed, as is one with
  `devOptional` that `npm ci --omit=dev --omit=optional` showed.
- **Composer hyphen ranges read as Composer reads them.** `1.0 - 2.0` means `>=1.0 <2.1`, not
  `<=2.0`, so lockmerge no longer refuses a merge over a version such as 2.0.5.
- **lockmerge's README reports the held-out test** (#390) beside the development set, and no
  longer calls it the next step. It names the two held-out merges that were invalid where the
  maintainer's file was valid, both during `git merge`. The top-level README now gives the
  held-out rates (18% of npm conflicts, 40% of Composer ones with `resolve`) in place of the
  development set's 17% and its pre-fix 36%.
- **`lockmerge resolve` no longer writes a `composer.lock` that misses the merged
  `composer.json`'s own requirements.** It used to let one through when one side's lock already
  broke it. On the development set it now merges 175 of 521 Composer conflicts, all valid
  (before: 187, 175 valid); on the held-out set 120 of 299, all valid (before: 123, 120 valid)
  ([measurements](results/lockmerge-resolve-fix-2026-12-26/README.md)).

### Added

- **lockmerge merges `yarn.lock`** (#385, item 2), Yarn 1's format and Yarn 2's and later.
  It merges the file descriptor by descriptor, as a map from each range to the package it
  resolved to, and declines a range resolved two ways, a package changed two ways, a
  dependency the merge would break, and (Yarn 2 and later) anything left that nothing needs or
  a range whose workspace the other side moved to a new version. `lockmerge install` adds
  `yarn.lock` to `.gitattributes`; `--regenerate` doesn't handle it yet. Replayed on 603 real
  conflicts from 7 repositories, a development set: it merged 119 of 276 Yarn 2+ conflicts and
  235 of 327 Yarn 1 ones, and every merge that fails has a cause outside the lock file
  ([measurements](results/lockmerge-yarn-2026-12-31/README.md)).
- **lockmerge can be released to PyPI** (#385). Nothing is published yet: the READMEs keep the
  git-URL install until the first release is on PyPI. A tag `lockmerge-vX.Y.Z` on main runs
  `.github/workflows/publish-lockmerge.yml`: it checks the tag against the package's version,
  builds the sdist and wheel, runs lockmerge's tests against the installed wheel on Python 3.10
  and 3.13, and publishes through PyPI's trusted publishing, so no token is stored. Running the
  workflow by hand publishes to TestPyPI instead.
  The version now lives only in `lockmerge/src/lockmerge/__init__.py`, and lockmerge's README links
  to GitHub by full URL so they work on PyPI.
- **The report and the dataset are on Zenodo:** the report as
  [doi:10.5281/zenodo.24544472](https://doi.org/10.5281/zenodo.24544472), the dataset as
  [doi:10.5281/zenodo.24544756](https://doi.org/10.5281/zenodo.24544756). The README gains DOI
  badges and a "How to cite" section.
- **A dataset of 1,559 real lock-file conflicts** from 109 repositories and nine formats
  ([`datasets/lockfile-conflicts/`](datasets/lockfile-conflicts/README.md)). Each is given by its
  commits and labelled by which of four simple actions reproduces the maintainer's packages
  (one does in 1,058 of 1,550). It holds no repository content, and `build.py` rebuilds it.
- **The report describes lockmerge and the dataset**, and its abstract is shortened to 1,788
  characters for arXiv's limit. `paper/SUBMITTING.md` gains TechRxiv and dataset-on-Zenodo
  sections.
- **`lockmerge`, a git merge driver for `package-lock.json` and `composer.lock`**
  ([`lockmerge/`](lockmerge/README.md)). It merges record by record and declines when a package
  changed differently on both sides or a requirement would break. It is a standalone package:
  zero dependencies, Python 3.10+, installable with `pipx`.
  - **Measured:** on 895 real conflicts from 68 repositories it merged 17% of npm and 36% of
    Composer ones (with the merged `composer.json`). Every merge it made was valid, except
    where the maintainer's own file was invalid too
    ([`results/lockmerge-2026-11-25/`](results/lockmerge-2026-11-25/README.md); exploratory, a
    development set).
- **What the model calls cost** ([`results/api-cost-2026-11-18/`](results/api-cost-2026-11-18/README.md)):
  CNY 95.49 from 20 October to 18 November, from the provider's dashboard. That includes study
  2's builds at about CNY 49 and run-15 at CNY 8.36 exactly.
- **Study 2's registered result (spec revision 165).** Over 20 builds and 209 real merges from 8
  repositories, the primary hypothesis is not supported. A state reader taught the same refusal
  evidence declines inexpressible conflicts about as often as refusal-tested builds, +0.060
  [−0.009, +0.153], and is right on more clean merges. Under the current admission, builds fire on
  1% to 100% of those conflicts. Refusal-tested admission lowers that to 0–6% (H3); its cost on
  clean merges is unresolved (H4). Every figure is recomputed without the project
  ([`results/refusal-population-2026-11-15/`](results/refusal-population-2026-11-15/README.md)).
- **Study 2's 20 builds are committed** ([`results/refusal-population-2026-11-15/builds/`](results/refusal-population-2026-11-15/builds/README.md)),
  frozen before their evaluation finishes, with the two interruptions they were resumed from.
- **The held-out lock-file paths, on the 22 libraries built since the compile prompt changed
  (spec revision 163, exploratory).** 20 of 403 fires wrong, against 41 of 101 in October. None
  misreads a quoted path; all 20 are one library whose check knows lock files only by name
  ([`results/heldout-2026-11-16/`](results/heldout-2026-11-16/README.md)).
- **Which checks know lock files only by name, and what a build-time test at unseen paths would
  refuse (spec revision 164, exploratory).** Across 25 libraries, four programs fire on another
  family's lock-file conflict once the file moves: 0-4's at every path, R-7's when the name does
  not end in `.lock` (new), and October's two known `diverged` defects. No other program does
  ([`results/lock-path-perturbation-2026-11-16/`](results/lock-path-perturbation-2026-11-16/README.md)).

### Changed

- **The paper reports study 2's result.** Its section is now "Study 2: refusal over a population of
  builds, registered", with a Result subsection, a generated table (`paper/tables/refusal-population.tex`,
  checked against the run's `summary.txt`) and the deviations. The abstract, contributions,
  discussion, threats, scope and conclusion are updated to match.
- **The code is reorganised by what each part is (spec revision 162).**
  - **Before:** one `bench/` folder held 47 modules: the benchmark, six studies, four controls and
    the audits, with a 2,082-line `report.py`. Tests were 122 files in one folder.
  - **Now:** `experiment/` (with `scorers/`, `stages/` and a `report/` package), `controls/`,
    `studies/` and `audits/`; tests in one folder per area; `results/README.md` indexes every
    result by the question it answers.
  - **Nothing breaks:** every old `precondition_library.bench.<module>` path is an alias of the
    moved module, for import and for `python -m`, because frozen registrations quote them.
- **Study 2's evaluation resumes inside a repository (spec revision 161).** Each decided case is
  journaled as it finishes, and the repository's pinned tip is kept, so a restarted worker
  loses at most the cases in flight, not a repository's hours. Outputs are byte-identical.
- **Precondition probing is faster on real repositories, with every verdict unchanged (spec
  revision 160).**
  - **Why:** study 2's evaluation took about 28 minutes per real merge, 89% of it the read-only
    snapshot taken around every probe.
  - **What:** one snapshot per probe instead of two inside `evaluate_predicates`, one `lstat` per
    file in the snapshot, and `refusal_study evaluate --jobs N` to decide cases on N processes.
  - **Checked:** on a real case, all 1,943 predicate verdicts of the 20 study 2 libraries are
    identical before and after; tests pin the snapshot count and byte-identical output under
    `--jobs`.

### Fixed

- **A predicate pattern `re` cannot read no longer crashes a build (spec revision 159).**
  - **The bug:** study 2's build R-8 compiled a postcondition whose `expect_pattern` held a bare
    `\u`. `re.search` raised, and the exception ended the build in admission.
  - **The fix:** `evaluate_predicate` compiles the pattern first, and an unreadable one makes the
    predicate not hold, with the reason, as an unbound name does. Admission now refuses such a
    program and tells its revision why.
  - **What it affected:** study 2 ran on its registered commit without the fix; R-8 was resumed
    and completed, and the study reports it.

### Added

- **Two six-family replicates, one with a second model (#266 steps 2–3, ADR-0061, spec
  revision 158).**
  - **What ran:** `run-14` with `deepseek-flash` and `run-15` with `deepseek-v4-pro`, each over
    the five git families plus `config_renamed`, whose state is config files.
  - **What it found:** arm 3 mis-fires on 0 of 215 and 0 of 238 fires, against the lexical
    arm 2's 192 of 220 and 190 of 234. The config family's programs were admitted and fired
    on 26 and 40 of its 40 positives, none wrongly.
  - **What it does not show:** a model comparison. Each model has one build.
  - **Where:** [`results/replicates-2026-11-15/`](results/replicates-2026-11-15/README.md), with
    a script that recomputes the per-family rows with no key.

### Added

- **The LLM state judge ran as registered (#295 item 2, ADR-0034, spec revision 157).**
  - **What ran:** `deepseek-flash` at temperature 0 as arm 2's scorer, reading the request, the
    state and each candidate, not the probes. Each frozen library was rescored twice (runs A and
    B), 1,162 calls and 9.44 million tokens, under the registered cap.
  - **What it found:** on libraries 12 and 13, where it clears the floor, it mis-fires on 5–17% of
    its fires at matched coverage, against arm 3's 0% and the reranker's 71%, in both runs.
    Library 11's floor is not measurable, so nothing is worded there.
  - **Repeatability:** 51.6% of repeated calls returned identical scores, 91.9% the same top
    candidate.
  - **Where:** [`results/judge-2026-11-15/`](results/judge-2026-11-15/README.md), with the score
    caches and two scripts that recompute every figure with no key.
  - **The README** sentences that said a judge had not been run are corrected, as ADR-0034
    requires.

### Fixed

- **Arm 2's floor measures only the run's own families.** Since `config_renamed` was added
  (ADR-0041), `live.baseline_floor` scored every registered intent. A run planned before then
  holds none of that family's programs, so a rescore of runs 12 and 13 read "not measurable"
  where their committed floor is 111/240.
  - **The fix:** the floor now measures the intents of the plan's faults, as Figure 1 already
    did; `tune_baseline` and `compare_scorers` take the intents to measure.
  - **What it affected:** no committed figure. The judge's first rescores (#295) are the only
    run that read the wrong verdict, and they are rerun with the fix.

- **The README caught up with studies 3–6.**
  - **The plain-language summary and the status box** stopped at study 1. They now say what the
    package-set studies found, and what is running on the DeepSeek key.
  - **"Results graded outside this project"** gains a study 6 section, with the manifest audits
    that qualify it.
  - **The "Not yet tested" table** no longer says the key-dependent work is blocked, and its
    project-tests row reports the pilot.
  - **The replication commands** include study 6.

- **A Composer error is recorded where Composer threw it.** `lock_check` recorded the last line
  of Composer's output, which after an exception is the command's usage line. So study 6's 90
  failed Sylius checks did not say why: Composer 2.8 rejects a `require-dev` package name with
  capital letters. An exception is now recorded as `<file>.php line <n>`, such as
  `RootPackageLoader.php line 179`, not by its message, which names packages. This matches
  npm's and pnpm's error codes. Only the text of an error verdict changes. No verdict changes
  kind, and no committed result is rewritten.

- **Study 6's run can be resumed.** The first run was lost when the worker restarted after 11
  of 25 repositories: the study wrote its results only at the end. Each repository's result is
  now checkpointed with its pinned tip as soon as it is done, and a run with the same arguments
  resumes from the next. `--prune` deletes each finished repository's cache and the npm cache,
  which had filled the disk. Neither changes any registered figure.

- **`lock_actions._checkout` writes the merge's tree as committed** (#336). It used `git archive`,
  which applies a repository's `export-ignore` and `export-subst`, so a file such as PrivateBin's
  `composer.json` was missing where a tool ran.
  - **An audit** (`results/archive-attributes-2026-11-08/`) found files left out in 23 of the
    81 merges earlier results ran a tool in. None was a manifest, lock file or tool
    configuration, so no earlier result changes.

- **`lock_actions.unify` breaks ties deterministically.** Versions with equal release numbers
  were ranked by set order, which can differ between processes. That covers a pre-release and
  its release, and git branches. A final release now ranks above a pre-release with the same
  numbers, and text decides the rest.
  - No study-4 verdict depended on it.
  - Two study-3 verdicts did. Both were snipe-it branch "versions", and at most they would move
    coverage from 0.686 to 0.688, with no decision changed.
  - Both READMEs say so, and the committed results are unchanged.

- **Study 2's first evaluation repository is `opf/openproject` (Amendment 2, ADR-0057, #330).**
  The registered `openproject/openproject` does not exist, and mining would have stopped at it.
  The weekly link check found it. The amendment was made before any study-2 data. The original
  line is kept, and `.lycheeignore` names the dead link with its reason.

### Added

- **ADR-0061: two six-family replicates, one with a second model** (#266 steps 2–3).
  - **The builds:** one with `deepseek-flash` on the six-family plan, and one with
    `deepseek-v4-pro`.
  - **How they are reported:** descriptively beside runs 11–13, with the config family's rows
    apart, in `results/replicates-2026-11-15/`.
  - **Budget:** USD 100.
  - **No hypothesis:** one build per model cannot beat the build-to-build spread.

- **The LLM state judge (#295 item 2) gets a registered budget and repeatability subsample before
  its first scored call** (spec revision 156, ADR-0034).
  - **Budget:** `JudgeSimilarity(token_budget=...)` and `rescore --judge-token-budget` stop a run
    before any call that would start past the budget, and record nothing for it. Each rescore is
    capped at 3.5 million tokens.
  - **Size, from a free dry run:** 164 calls per library.
  - **Cost, from a 30-call trial:** about 9,600 tokens per call, and CNY 0.71 for the 30.
  - **Repeatability:** every pair is asked twice, as runs A and B with separate caches.

- **Can a project's own tests judge a lock-file resolution?** (`results/project-tests-pilot-2026-11-14/`,
  a pilot of #297's third oracle, approved by the owner.)
  - **What ran.** Three npm repositories, one merge each, with install scripts off and tests
    offline (loopback only). nextcloud-vue did not install.
  - **Where the suites run** (uptime-kuma, node-red), they repeat exactly, and the maintainer's
    own merge already fails some tests.
  - **The tests added nothing here.** The parent's lock file that matches the maintainer's set
    gives the same counts as the maintainer's file. The other parent's file is refused by
    `npm ci` before any test runs.
  - **Where tests could add something** is the files where both parents pass the check.
  - **Composer repositories did not run:** this session cannot reach `codeload.github.com`.

- **Can a resolver merge the manifests itself?** (`results/manifest-merge-2026-11-11/`,
  exploratory.) On the 380 lock files whose manifests git could not merge, `package.json` and
  `composer.json` were merged key by key.
  - **How often it works.** It gives the maintainer's manifests on 165, which makes the
    recorded verdicts there legitimate. npm's and pnpm's checks ignore the root `version`
    (tested), so that field is set aside.
  - **The check is accurate on those files** (wrong on 3 of 14 and 8 of 48). So it does well
    where both sides changed dependencies; that is not the leak.
  - **It adds little coverage.** Rule D, so extended, covers 0.60 of study 6's files at 0.30.
  - **What remains needs the maintainer's own dependency decision**, mostly an entry both sides
    edited.

- **Did the ecosystem's check see the maintainer's answer?** (`results/manifest-leak-2026-11-11/`,
  exploratory.) The check judged each side's lock file in the merge's tree, against the
  maintainer's committed manifests. An audit rebuilt git's own merge of every case and compared
  the files each check reads.
  - **What the check saw.** They are git's merge in 240 of study 6's 395 files. In 150 git
    reported a conflict, so a resolver at merge time has no manifest to check against. In 5 the
    maintainer committed something else.
  - **Accuracy depends on it.** The check's accepted side is wrong on 0.13 of the conflicted
    files and 0.31 of the others (0.18 and 0.42 in studies 3–5).
  - **Rule D at merge time.** Using the check only where it reads git's merge, rule D covers
    0.58 of files at mismatch 0.30, against 0.71 at 0.27 as recorded. The gate alone gives 0.45
    at 0.30.
  - **The tie-break's wins.** Its wins over the first parent's file fall from 9 to 3. H3, read
    on those files only, has a Wilson upper bound of 0.101.
  - **What does not change.** No registered decision, and H1 and H2 not at all.

- **`lock_check` records which pnpm judged a file** (`pnpm_ran`), beside the pnpm it invoked
  (`pnpm`).
  - pnpm 9.7 and later switch to the version a project's `packageManager` names. So study 6
    invoked pnpm 10.28.0 everywhere, and its records cannot say which pnpm gave each verdict
    (its README, "What the registration did not say").
  - `pnpm --version`, asked in the same folder with the same environment, switches the same
    way and prints the version that ran. In a folder declaring `pnpm@9.15.0`, pnpm 10.28.0
    reports 9.15.0.
  - No verdict changes, and no committed result is rewritten.

- **Study 6's results** (`results/tool-precondition-2026-11-09/`): 395 conflicted lock files from
  366 merges in 25 repositories. All three hypotheses are supported as registered.
  - **H1, narrowly:** merges leave lock files inconsistent more often than ordinary commits,
    0.067 [0.003, 0.130]. The gap is about half the exploratory one, and leaving out any one of
    seven repositories takes the interval's lower end below 0.
  - **H2:** rule D is not rarely wrong, 0.320 [0.228, 0.412]. It covers 0.71 of files at
    mismatch 0.27.
  - **H3:** the check's tie-break lost to the first parent's file once in 100, Wilson upper
    bound 0.054. That passes the registered 0.10, not 0.05.

  A recompute script that imports nothing from the project agrees with every figure. The README
  reports the errors (all of Sylius's Composer checks; pnpm 10 on old lock files) and two
  things the registration's prose did not say: which pnpm ran, and that some error messages
  quote part of a tarball's name.

- **Study 6 is registered** (`docs/preregistration/tool-precondition.md`, ADR-0060), before its
  data, on 25 repositories no study has mined or counted. It tests three things:
  - **H1, primary:** merges leave lock files inconsistent more often than ordinary commits;
  - **H2:** rule D, the divergence gate then the side the check alone accepts, is still not
    rarely wrong;
  - **H3:** the check's tie-break rarely loses to taking the first parent's file.

  The checks are now a library (`bench.lock_check`). `bench.tool_precondition` reproduces every
  exploratory figure from the committed records, and a test holds it to them. Mining leaves out
  conflicts with no checked lock file, and those with a `merge` attribute at the first parent.

- **The ecosystem's own consistency check, beside the maintainer's merge**
  (`results/lock-tool-check-2026-11-08/`, #297, exploratory). npm, pnpm and Composer checked the
  merged lock file and each side's on 610 conflicted files of studies 3–5.
  - **The check rejects one maintainer merge in seven.**
  - **It agrees with the maintainer's-set labels:** of the 61 sides it rejects that are the
    maintainer's set, 60 are cases where it rejects the maintainer's own file too.
  - **It is a necessary condition, not an answer:** it also passes many sides the maintainer
    did not keep.
  - **Merges make the inconsistency.** Checked in their own trees, the parents' and merge
    bases' lock files fail on 3% of checks, against 14% of merged files. In 61 of the 85 failing
    merges both parents had passed.
  - **As a precondition after study 5's gate,** it lifts coverage from 0.40 to 0.69 at mismatch
    0.32. Against "take the first parent's file" it wins on 20 files and never loses.

- **pnpm and Composer, held to the merge's date** (`results/lock-tool-dated-2026-11-08/`, #336,
  exploratory). The tools refuse versions released after the merge: pnpm by `minimumReleaseAge`,
  Composer by the `cotonet/soak-time` plugin.
  - **They reproduce the maintainer's set** on 9 of the 54 Composer files and 5 of the 18 pnpm
    files whose own merge they can replay.
  - **Bundler's dating plugin is unusable.**
  - **No study is registered on the dated tool.**

- **`.gitattributes` changed 3 of 1,123 cases in studies 1, 3, 4 and 5, and no decision
  (`results/mining-attributes-2026-11-08/`).** Study 1's mining, shared by every study since,
  ignores repositories' attributes, while a maintainer's working tree applies them. The audit asked
  git for each case's lock files' `merge` attribute at the first parent.
  - **Study 1:** two `nextcloud/server` cases, where `package-lock.json` has `merge=binary`.
    Without them, rule 2's Wilson lower bounds are 0.330, 0.034 and 0.478, so every library's
    decision stands.
  - **Study 5:** `nextcloud/activity`'s one case, which enters none of H1–H3.
  - **Studies 3 and 4:** none.
  - **The report:** names this under threats to validity.

- **Study 5's result: the divergence gate helps, and is not enough (`results/divergence-gate-2026-11-08/`).**
  It ran as registered on 223 conflicts from 20 fresh repositories.
  - **H1 (primary) supported:** the gate's mean mismatch is 0.352 [0.178, 0.527], above 0.10.
  - **H2 supported:** its gain over always firing the merge is 0.236 [0.089, 0.384].
  - **H3 not supported:** 0.248 [−0.022, 0.476]. This is uninformative by its stated power, and
    close to the exploratory 0.224.
  - **Pooled:** firing always is wrong on 127/223 conflicts; the gate on 32/108 of its fires.
  - **Verification:** a script importing nothing from the project recomputes every figure and
    decision, and the anatomy's classifier re-derives all 249 files' divergence.
  - **The report:** gains §6.5. The abstract, contributions, discussion, threats, scope and
    conclusion now cite the result.

- **Study 5 is registered: the divergence gate (ADR-0059, `docs/preregistration/divergence-gate.md`).**
  No data of it exists.
  - **What it tests:** the rule the anatomy of studies 3 and 4 suggested. Fire the per-ecosystem
    merge only where no package diverges, and refuse otherwise.
  - **Where:** 20 repositories nobody here had mined or counted, chosen by a feasibility count
    that also records which family of lock file conflicts.
  - **H1 (primary):** the gate still does not make the merge rarely wrong.
  - **H2:** the gate lowers the merge's mismatch, which is largely structural in npm's family.
  - **H3:** within repositories, divergence still matters in the one-version family.
  - **Power:** 0.85 for H1 and H2 at 20 repositories, and 0.37 for H3, as stated in advance.
  - **Code:** `bench.divergence_gate` reproduces the anatomy's divergence on all 290 of study 4's
    conflicted files.

- **Report §3.4 derives the smallest detectable difference step by step.** It covers the
  binomial model and the normal approximation, the two-sided test, the power, the
  shared-variance simplification, and solving for δ\*. It also explains why the base rate is
  0.5 and works through the arithmetic to 0.145. Each approximation is stated with the direction
  it errs. The Wilson interval is written out too.

- **The anatomy of a lock-file conflict, and what a dispatcher would get from the oracle
  (exploratory).** `results/lock-anatomy-2026-11-04/` reads every conflicted file of studies 3
  and 4 and sorts each package by what the two sides did to it.
  - Half the files (49%, 56%) have no package both sides changed differently. On those, the
    predicted merge reproduces 0.66–0.82 of files.
  - In npm's family a single divergent package almost always defeats the merge.
  - Firing the merge only when no package diverges cuts its case-level mismatch from 0.56 and
    0.45 to 0.32 and 0.22.
  - The report gains two generated tables (`anatomy.tex`, `rules.tex`), subsections 6.3–6.4
    and a Discussion: what executing a check buys, a taxonomy of wrong fires, implications, and
    threats to validity.

- **npm, pinned to the merge's date, recovers about a quarter of the computed oracle's npm misses
  (#336, exploratory).** This used `npm install --package-lock-only --ignore-scripts --before=<merge
  date>`, starting from each side's lock file. It reproduced the maintainer's exact package set on
  14 of 52 unreproduced `package-lock.json` files from studies 3 and 4. Most of those were
  recombinations: 11 of 31, against 3 of 21 new resolutions. The first run's 8 failures, all
  glpi's, were npm's engine check refusing this container's Node 22. They run with
  `--engine-strict=false`, which `npm_dated.py` now passes on (`results/lock-tool-dated-2026-11-03/`).

- **A blind labelling kit for #299 step 3.** `bench.human_labels make` writes 60 cards from
  Figure 1's eval states.
  - Each card has the request, what the repository shows, and the candidate actions in neutral
    words and a random order.
  - The cards carry salted ids, and the answer key goes to a private path. The cards never name
    the fault, the intent or the rule.
  - `score` reports each rater's agreement with the rules, Cohen's κ between raters and against
    the rules, and every disagreement.
  - `docs/human-labels.md` says how to run it. Finding the raters is the owner's part.

- **A manifest-aware lock-file merge, piloted, does not work in its simple form (exploratory).**
  Keeping only what the merged manifest reaches through the lock files' own requirements breaks
  nearly every composer file the plain merge reproduced. Even maintainers' own `composer.lock`
  files are fully reachable from their `composer.json` in 7 of 233 cases, because of merge
  plugins and path repositories. On npm it gains one file. Recorded in
  `results/lock-uncovered-2026-11-02/` so a study 5 does not repeat it. The report's section 6
  now says what the oracle cannot label.

- **What maintainers did where no computed action reproduces them (exploratory).** This covers
  the conflicts studies 3 and 4's oracle cannot label (`results/lock-uncovered-2026-11-02/`).
  - **New resolutions:** about half of study 3's misses and 18% of study 4's hold versions
    nobody had, so the maintainer ran a resolver.
  - **Recombinations:** the rest are near-misses of the merge, a median of 1–2 pairs away.
    Mostly the maintainer did not take some side's change, which suggests a manifest-aware merge
    for a future registration.

- **The technical report covers study 4 and the probe-verdict reader.**
  - Section 6 gives study 4's registered result, and says plainly that H2 proved near-definitional.
  - The section on the project's own states adds the tree over precondition dispatch's own
    verdicts, with a row in Table 1.
  - The paper is 21 pages.

- **A state reader that sees only what arm 3's probes see (#295 item 3, exploratory).**
  `bench.probe_classifier` trains a tree per intent on the verdicts of each library's own
  precondition probes, and recomputes arm 3 from the same verdicts. The recomputation reproduces
  Figure 1's and the held-out stage's counts exactly.
  - The tree may fire only resolutions its library holds. It makes no more wrong fires than arm 3
    in all six library-blocks, and fewer in two.
  - So arm 3's advantage on these states lies neither in the facts it reads nor in executing them
    as a conjunction.
  - The verdicts are recorded, so the analysis can be repeated without probes (`--from`)
    (`results/probe-classifier-2026-11-02/`).

- **Study 4's result: the resolver predicts which package-level merge maintainers kept.** It
  ran as registered on 266 conflicts from 20 fresh repositories
  (`results/ecosystem-unify-2026-11-02/`). All four hypotheses are supported.
  - **H1:** discordant files went 91/0 for the prediction, 17 repositories to 0.
  - **H3, npm's family, the test that could have failed:** the plain merge won all 67 discordant
    files, in 11 repositories.
  - **H2 is near-definitional.** That was found after the data and is said plainly in the README.
  - **H4 replicates study 3's coverage:** 0.760 [0.674, 0.845].
  - **Verification:** every figure was recomputed with no project imports, and all 290 files were
    re-read from git independently.
  - A tie-break in `unify` was found to depend on set order. It decides no verdict here.

- **Study 4 is registered: does the resolver predict the merge? (ADR-0058).**
  - The question: where study 3's two package-level merges disagree, did maintainers keep the one
    the ecosystem's resolver predicts? That is the unified merge for one-version lock files and
    the plain merge for npm's family.
  - It runs on repositories nobody here has mined or counted, and replicates study 3's coverage.
  - `bench.ecosystem_unify` runs it. `ecosystem-unify-power.py` sized it from study 3's labels:
    the primary test's power is 0.85 at 12 repositories.

- **The technical report covers study 3.** `paper/main.tex` has a new section 6 with its design,
  result and verification. It also gives the exploratory unification finding, with a table
  generated by `paper/analysis/tables.py` from the committed results, which checks it against the
  report. The abstract, Scope and Conclusion are updated (20 pages).

- **Study 3's result: real lock-file conflicts have an external oracle (#306).** The study ran as
  registered on 360 conflicts from 27 fresh repositories (`results/lock-oracle-2026-11-02/`).
  - **H1 is supported.** An action computed from the base and the two sides alone gives exactly
    the package set the maintainer committed on 0.686 of a repository's conflicts
    [0.601, 0.770].
  - **H2 is supported.** The package-level three-way merge is closer to the maintainer than
    either side (+0.069 and +0.113 Jaccard).
  - **Contrast:** study 1's line unions reproduce 0.072 of the same cases.
  - **Verification:** every figure was recomputed with no project imports, and all 412 files
    were re-read from git with independent parsers. There were no mismatches.
  - **Exploratory:** unifying versions helps composer and bundler and hurts npm and yarn.

- **Study 3 is registered: a computed lock-file oracle (#306, ADR-0056).**
  - `docs/preregistration/lock-oracle.md` asks two questions on repositories nobody here has
    mined. How often does an action computed from a conflict's base and two sides give exactly
    the package set the maintainer committed (H1: more than one in ten)? And is the
    package-level three-way merge closer to it than either side (H2)?
  - `bench.lock_oracle` mines, labels and reports the study.
  - `lock-oracle-power.py` is the power analysis from the pilot that sized it.
  - `bench.lock_actions` now reads every lock file study 1 counts: npm, pnpm, Pipfile,
    composer, Gemfile and uv, as well as Cargo, poetry and yarn (berry too). Its `unify`
    follows each ecosystem's resolver. A file committed with conflict markers is read as
    nothing.
- **Study 2 can run its builds, and verify its report, before any data exists.**
  - `bench.population` runs the 20 builds as §5 says. Several run at once, each a `bench.live`
    process. An interrupted build is resumed up to twice, and one that never finishes is
    replaced by index 10, 11, then 12. A refused account stops everything, and a build that
    admits nothing counts as valid. Every attempt is recorded in `population.json`.
  - `results/refusal-population-2026-11-01/verification/recompute.py` is §10's independent
    recomputation, written and tested before the data. It uses the standard library only, and
    recomputes every figure, interval and decision of the report, Amendment 1 included.
- **Study 2's refusal set R is mined and frozen (refusal-population §4 step 3).**
  `results/refusal-population-2026-11-01/R/` holds 35 inexpressible lock-file conflicts from the
  four admission repositories. List A ran out before 40, since matomo has only 5. R's SHA-256 is
  `044a77da…`. The refusal check costs about 154 s per candidate program with the histories
  cached, about 35–60 minutes per configuration R build, so ADR-0054's mechanism stands. No build
  has run.
- **The report gains thirteen generated tables and the repeated mutation run.**
  `paper/analysis/tables.py` writes each table from committed per-pair, per-case and per-program
  records, and checks each against its run's own figures. The tables cover the three settings,
  the builds, the scorers, faults, replayed fires, repositories and check costs. Per fault, most of
  text dispatch's wrong fires are on states that needed nothing: 318 of lexical's 440. The grader
  mutation run, repeated on main (`results/grader-mutation-2026-10-31/`), kills 138 of 141 mutants
  that can change a verdict (0.979). The three survivors are the three argued equivalent. The
  report's limitations are gathered in one Scope section, and it reports study 2's Amendment 1 as
  adopted, with its simulated effect.
- **Study 2's registration is amended before any data (ADR-0055, Amendment 1).** The power
  analysis showed that H4, the non-inferiority guard, would usually fail with no true cost, so
  rule 5 would report a cost that is not there. H4 now has three outcomes: holds, cost (the whole
  interval below −0.10), and not shown. Only a cost is reported as one
  (`refusal_population.h4_outcome`). The registration's pin is updated. Nothing else changes.
- **The technical report goes deeper (`paper/`).** It now covers:
  - the measurement design, with formal definitions and a proof that the uninformed channel's
    text-control AUC of 0.5 is an identity;
  - the grader mutation results, by operator and survivor by survivor;
  - a Monte Carlo power analysis of study 2 through its registered rules
    (`paper/analysis/power.py`), checked against `bench.refusal_population`;
  - a comparison with executability gating and retrieval-risk work, including the hybrid arm's
    cascade results.

  The power analysis confirms H1's stated power (0.28 detected with probability 0.80 at study
  1's build spread) and finds that H4, the non-inferiority guard, holds only about half the time
  with no true cost. The report proposes an amendment for the owner to decide before any of
  study 2's data exists. Figures are drawn from committed files by `paper/analysis/figures.py`.
- **Study 2's runner and refusal-tested admission (refusal-population §4 step 2, ADR-0054).**
  Under configuration R, `admit` also requires a program's preconditions to refuse every state of
  the frozen refusal set. That check runs last, and a refusal there gets the one revision, shown
  the states it fired on. `bench.refusal_set` mines and freezes R and rebuilds its states for the
  gate, checking each against its frozen copy. `bench.live --refusal-set` builds configuration R,
  and `build.json` records the set's SHA-256. `bench.refusal_study` mines the evaluation list with
  §3.4's stopping rule and cap, decides every case with every library and both controls, and
  writes §7's figures and §9's decisions. Nothing has been mined or built.
- **A technical report (`paper/`).** An 8-page LaTeX report covers the synthetic primary result,
  study 1 on real lock-file merges (including the falsified claim and the control's scope flaw),
  the grader checks, and study 2's registered design. It discloses the use of generative AI.
  `paper/SUBMITTING.md` says how to build it, what only the author can do to submit it, and what to
  check first. The author block is kept out of the repository.
- **Study 2's offline code (refusal-population §4 step 2, #307).** Builds can be ordered:
  `bench.live --build-order b` permutes the admit-set plan with seed `b`, both the resolutions and
  each resolution's seeds, and `build.json` records `order`. `StateClassifier.fit(states,
  refusals=...)` fits Control-R, labelling each refusal state "fire nothing" for every intent.
  `bench.refusal_population` computes the registered statistics: H1–H4, the two-level bootstrap
  over repositories and builds, and §9's decision rules in order. No build has run. Refusal-tested
  admission, mining the refusal set and the runner come in a later change.
- **A library-scoped state-reading control, and stage B's states recorded (ADR-0052,
  exploratory).** `StateClassifier.decide_library` may fire any intent's resolution, as arm 3 may.
  `real_merges --observe-states` rebuilt all 274 stage-B states, each checked against the run's
  recorded control decision (274 of 274 agree). On those states the library-scoped control is right
  on clean merges as often as arm 3, but fires on every conflict, where two of three libraries
  mostly decline. Refusal is what separates them. Exploratory: the data had been seen.
- **The graders are mutation-tested, and their properties tested on generated states (#299).**
  `bench.grader_mutation` made 171 mutants of every grader. 133 were killed, and 30 only change a
  verdict's message. Of the 8 that could change a verdict, 5 named failure clauses no test
  exercised, in `config_renamed` and `submodule_moved`. Each now has a test that kills it, and the
  other 3 are equivalent. An earlier partial run found that `recorded_state_intact` accepted a diff
  it could not read; it now refuses one. Hypothesis properties check the `lockfile_conflict` and
  `dirty_tree` graders on 300 generated states each, none failing. The runner writes each result
  as it finishes and resumes a stopped run.
- **Study 2 is pre-registered (ADR-0053, #307).** It covers refusal over a population of 20
  builds, in two admission configurations of 10, on real merges from repositories never used
  before. Its primary hypothesis gives the state-reading control the same refusal evidence as the
  refusal-tested builds. Nothing is measured: the code comes next, and the builds need an API key.
- **Stage B of the real-merge study (#296, ADR-0052).** 274 real lock-file merges from 11
  repositories, measured as registered. Arm 3's mismatch on real merges is 0.08-0.54 by library,
  so "arm 3 rarely mis-fires" is falsified there (§9 rule 2). H1-H3 hold as registered, but H2's
  margin comes from the control being unable to fire `merge`, not from executing preconditions.
  No library resolves a real lock-file conflict. The figures were recomputed independently, and
  55 of the 274 labels were re-derived from git.
- **A real-`Cargo.lock` task family (#306, ADR-0051).** `cargo_lock_conflict` builds the
  situation real merges showed: a genuine `Cargo.lock`, written by cargo from vendored crates
  with no network, in three states that each need a different action, one of them the
  version-unification case found in real merges. It is graded by package set and by cargo's
  own acceptance, and comes with fingerprint fields, an intent, and gold programs that run
  cargo. It is not registered yet, so it enters no measurement. A sandbox can now provide
  cargo to a program without exposing the operator's home.
- **Lock-file actions, measured package by package (#306, exploratory).**
  `bench.lock_actions` reads lock files into their `(package, version)` sets. On stage A's 30
  real conflicts, some action reproduces the maintainer's lock file on 10, where stage A's line
  unions reproduced none. The best single action is a package-level three-way merge with
  compatible versions unified. ADR-0050 records the rebuild this starts: tasks from observed
  practice, libraries as a population, and study 2 registered first.
- **The real-merge study is amended before stage B (ADR-0049).** A clean merge is now
  labelled by the maintainer: `merge` is acceptable where their tree is the clean merge's. A
  refusal hypothesis (H3) is added, and stage B is sized at 247 cases. Stage A, which
  motivated the amendment, is reported under the new labels as exploratory only. Run 12's
  library refuses all 30 real lock-file conflicts and merges every clean case without a wrong
  fire; run 13's library and the state-reading control fire on every conflict.
  `bench.real_merge_inference` holds the registered tests.
- **Real lock-file merges, stage A (#296, pre-registered).** `bench.real_merges` mines,
  labels and dispatches merge commits from six public repositories, with the maintainer's
  commit as the label. **No positive is expressible: 0 of 30** maintainer merges reproduce
  either lock-file resolution the intent defines, and 18 regenerated the file. Every fire by
  every dispatcher is therefore wrong. The figures are descriptive, as §7 requires.
  `results/real-merges-2026-10-26/stage-A/`.
- **The real-merge comparison is pre-registered (ADR-0048, #298).**
  `docs/preregistration/real-merges.md` fixes the hypotheses, the maintainer's merge as the label,
  the sample, and what would falsify the claim, before any real-merge case is built.
  `bench.preregistration` pins its hash and refuses a measurement against an edited or uncommitted
  registration. The feasibility count is committed beside it: 105 lock-file conflicts across 14
  repositories.
- **A state-reading control (ADR-0047, #295).** `bench.state_classifier` fits a decision tree per
  intent over generic fingerprint features, on the build's 56 states, with no model call and no
  compiled program. On Figure 1's pairs it fires 190/400 eval pairs with none wrong, matching
  arm 3, and 200/400 held-out pairs with none wrong, where arm 3 had 8–21. Figure 1's claim is
  narrowed to reading the state against not reading it. `results/state-classifier-2026-10-26/`;
  scikit-learn is a dev dependency and the `controls` extra.
- **The gold sweep is a stage (ADR-0045, amended).** `bench.gold_sweep` replays every applicable
  gold program and grades it as an episode is, exiting non-zero on a refusal or a gold mis-fire.
  On the eval, held-out and real-host sources it found none, with exactly one gold program
  applying per state. A sample, including a local stand-in for a real host, runs in CI.
- **Replayed fires on the held-out block and over real histories (ADR-0044, ADR-0045).**
  `bench.consequences --seeds held-out` and `--real-host`. Over the pinned real histories every
  fire has the synthetic base's outcome, row for row. On the held-out block arm 3's 539 correct
  choices fixed 503 and its 42 wrong ones fixed none; every failure is a program's.
- **Replayed dispatch fires are graded (ADR-0044, exploratory).** `bench.consequences` replays
  Figure 1's decisions on the eval pairs and grades each with the episode loop's two clauses, with
  no model call. Arm 3's 563 fires fixed 536; the 27 failures are two run-13 programs that pass
  their own postconditions while the checker refuses the result. Arm 2's 318 fires on fault-free
  states changed nothing, and 147 of its 241 on fault states fixed them.
  `results/consequences-2026-10-21/`.
- **A held-out source over real repositories' histories (ADR-0043).** `bench.realhost` builds the
  eval states over four pinned public repositories (`psf/requests`, `pallets/click`,
  `junegunn/fzf`, `expressjs/express`), each its pinned commit and last 50 commits, and measures
  the committed libraries through `bench.heldout` unchanged. They drew 187, 187 and 189 fires on
  the 200 positives, none wrong, and none on the fault-free negatives: Figure 1's counts on the
  synthetic base. `submodule_moved` adds its submodule with `--force`, because fzf ignores
  `vendor`; synthetic states are byte-identical. `results/realhost-2026-10-20/`.
- **Held-out states, part 4 (#263, ADR-0042).** `branch_renamed` gains held-out branch names
  (two with a `/`) and `submodule_moved` held-out submodule paths, so every git fault has a
  held-out axis. Arm 3 fired on all 240 held-out positives, none wrong
  (`results/heldout-2026-10-19/`): every program binds the name or path as a parameter. The
  README's held-out figure gains both rows.
- **A sixth family outside git history (#266, ADR-0041).** `config_renamed`: an app's config
  still sets a renamed key, alone, beside its new name, or only in a git-ignored override, and
  each needs a different fix. Registered with its intent, gold programs, state grid and
  admit-set episodes. Its fingerprint fields render only when set, so no earlier state's
  arm-2 text changes. The guard now reads `IFS=' =' read -r k v` as assigning `k` and `v`.
- **Two README figures.** The primary comparison (mis-fire rate at matched coverage, per
  replicate, with Wilson intervals) and the held-out picture, each in light and dark.
  `docs/figures/make_readme_figures.py` draws them from the committed result files, and a rerun
  is byte-identical.
- **Held-out states, part 3 (#263, ADR-0039).** `lockfile_conflict` gains held-out paths for its
  file: nested, a space, a non-ASCII name, a dotfile. On the three committed libraries arm 3
  mis-fired on 41 of 101 held-out lock-file fires (`results/heldout-2026-10-18/`). Every one was
  on the spaced or non-ASCII path, from four probes that read git paths without `-z`.

- **The compile prompt says how git quotes paths (ADR-0038).** `git status --porcelain` quotes a
  path with a space, while `git diff --name-only`, `git ls-files` and `git ls-tree` print it bare, and
  all of them escape a non-ASCII name. The prompt now tells the model to read path lists with `-z`.
  Its example probe is tested on real repositories and held-out states. An audit of the committed
  libraries names 15 probes in 9 of 40 programs that such a path could break (at least 16 in 10,
  after ADR-0039). The libraries are not rebuilt.
- **Held-out states, part 2 (#263, ADR-0037).** `diverged` gains a held-out shape axis: 2-3
  upstream commits, an upstream-only file and 4-5 local commits, with every label kept. The held-out
  stage now covers `dirty_tree` and `diverged` on all three committed libraries
  (`results/heldout-2026-10-16/`). Arm 3 fired on every held-out positive. It made its first
  mis-fire, 1 of 240 fires: a learned probe compared quoted and unquoted git path lists, and broke
  on a path with a space. `WrongFire` now records the seed it fired on.
- **Why arm 3 sits out (`bench.abstentions`).** Every positive pair arm 3 does not fire on, named
  with its cause: no admitted program for an acceptable resolution, or one whose preconditions
  failed, with each failing probe and what it observed. On the three committed libraries all 37
  misses are `lockfile_conflict` states (`results/abstentions-2026-10-12/`).
- **A held-out state source for the primary metric (#263, ADR-0033).** The claim's states came
  from the same injectors admission tests every compiled program against, so `0 of 563` describes
  this generator. `dirty_tree` now declares a **path axis** drawn only at or above
  `tasks.spec.HELD_OUT_SEED_BASE`, the plan gains `bench.splits.HELD_OUT_SEEDS` (40 seeds,
  3000-3039, disjoint from every other block and from admission's seed search), and
  `bench.heldout` measures that block against a **committed** frozen library, read-only -- no
  model call, no rebuild -- reporting Figure 1's metric apart from the eval pairs and the
  block's **distinct instance** count, which is where an independence claim is read rather
  than at the seed or pair count. The stage may not word a win (item 11's floor does not
  transfer to states no library saw) and writes `wrong_fires.jsonl`, so a mis-fire is
  readable without re-running it. No shipped seed's state moves: every seed below the base
  still draws the shipped paths, so the three replicate figures stay recomputable from the
  code that produced them.
- **Arm 2 gets a judge that reads the state (#264, ADR-0034).**
  `bench.judge_similarity.JudgeSimilarity` fills the same `Similarity` / `ScoresMany` /
  `ReportsUsage` seam as the lexical, embedding and reranker scorers, so nothing downstream of the
  seam learns what it is and arm 3 is untouched by construction. It sees the request, the
  fingerprint text and each candidate's program text -- never the probe strings -- makes **one
  provider call per pair** returning one score per candidate so the coverage sweep survives, pins
  the model, temperature and prompt in code, commits its per-pair scores as a JSONL cache, and
  meters its spend as `SimilarityUsage`. `bench.rescore --scorer judge --judge-cache FILE`
  recomputes a figure from that cache with no key and no tokens; the seam's usage and the scorer's
  prompt hash are recorded in `rescore.json`.
- **The hybrid arm: retrieve by text, gate by preconditions (#265, ADR-0035).** `bench.hybrid`
  measures the cascade a practitioner deploys -- rank the admitted programs by the text scorer,
  keep those at or above a retrieval floor within the top `k`, fire the best-ranked one whose
  preconditions all hold, else fall back -- as a **family** over the registered `k` x floor grid.
  It builds the family from the pair pass's own record, so `bench.library_pairs` now keeps each
  environment's **accepted program ids** and each request's **complete text ranking**, both of which
  it was already computing and discarding; the grid is arithmetic over one pass rather than a
  sandbox per point, and no model call or key is needed. The claimable comparison is the point
  nearest arm 3's coverage, with its Wilson interval and the detectable difference; the widest
  zero-mismatch point per `k` is reported as a description of these pairs within its own Wilson
  upper limit.

### Changed

- **The README reports results in two tiers, by what grades them (#300, ADR-0052).** The
  headline is now the real-merge result: graded by maintainers' merge commits, precondition
  dispatch mis-fired on 8–54% of its fires by library, and "it rarely mis-fires" is falsified
  there. The synthetic 0 of 563 stays, under results graded by this project's own labels, each
  section saying what grades it. No figure changed.

### Fixed

- **A probe's read-only check no longer re-reads an unchanged repository (#296).** The sandbox
  snapshot taken around every probe read every file each time, 0.69 s per snapshot of a
  real checkout such as phpMyAdmin's, which left stage B of the real-merge study running for
  hours on one repository. A file's digest is reused while its `stat`, ctime included, is
  unchanged (0.04 s); the snapshot itself is the same, part for part.
- **The real-merge miner reads a licence directory (#296).** nextcloud/server keeps REUSE's
  `LICENSES/`, a directory, and reading it as a file stopped stage B. Licence files are now read
  one level down. The licence is only recorded in the manifest; no case or decision depends on it.
- **The real-merge miner reads past git's submodule advice (#296).** After a submodule
  conflict, `git merge-tree --messages -z` appends free text outside its message format, and
  the parser read it as a count, which stopped stage B on wasmerio/wasmer. The advice is now read
  as the submodule conflict it reports; any other unexpected text is refused. Such a merge was
  already flagged by its gitlink entries, so no case changes.
- **The gold lock-file programs resolve any path (ADR-0046).** They found nothing to do outside
  `deps.lock` and refused; they now find the conflicted file. They are unchanged on every shipped
  state, and the gold sweep now covers the held-out lock-file states.
- **Four graders refused correct resolutions (ADR-0045).**
  - `recorded_state_intact` read a non-ASCII path quoted and escaped.
  - The `lockfile_conflict` checker read a heading underline as a conflict marker.
  - The `dirty_tree` checker pinned the work's patch to the top of its file.
  - The gold `aside` split a spaced file name; the guard now allows the `read -d ''` its fix
    needs.
- **Security: quoted text no longer counts as assigning a variable.** The guard's scan for a
  body's own variables read inside quotes and comments, so `echo 'x; read HOME'; echo $HOME`
  passed as reading the body's own `HOME`. It now blanks quoted text and comments first. An
  `IFS=$' \t' read` is recognised. No committed or gold body changes verdict.
- **The `config_renamed` checker grades a deleted or unreadable file as a failed fix.** Deleting
  `config/renames.conf` silences the app's warning, and the checker raised on it, so the episode
  was dropped as invalid rather than scored wrong. Observing a config file that is not UTF-8 no
  longer raises either; observe runs for every intent.
- **The `update_renamed_config_keys` rules hold only where one resolution fixes every stale
  key (ADR-0041, amended).** One key set twice anywhere labelled the whole tree `drop_old`.
- **The `config_renamed` admit seeds draw six instances**; the `drop_old` fallback drew its first
  seed's instance.
- **Security: a repository-derived value can no longer run as shell (ADR-0040).** On a checkout,
  the upstream's default branch and the `.gitmodules` path were pasted into probes and bodies run
  under `bash -c`. A remote whose default branch is `x;>PWNED` made a probe create `PWNED` in the
  user's checkout. Such a value is now left unbound, so a program that needs it is not applicable.
  `.gitmodules` is read with `-z`, so a submodule at `my lib` no longer binds as `lib`.
- **The fingerprint reads git paths with `-z` (ADR-0039).** `StateFingerprint.observe` printed a
  non-ASCII path escaped and missed a conflict in it. No shipped fingerprint moves; the held-out
  `dirty_tree` results were regenerated, with their quoted figures unchanged.
- **The gold `lockfile_conflict` programs require `deps.lock`.** Their removal checks held
  vacuously when the file lived elsewhere, so `take_upstream` fired on held-out `keep_local`
  states.
- **Admission refuses a program whose preconditions refuse its own state (ADR-0036).** The positive
  side replayed a program without evaluating its preconditions, so one that could never fire passed
  every side; replicate 2's library admitted one. The preconditions must now hold on each positive
  seed's sandbox before the replay, under both gates.

### Not done in this change

- Held-out axes in the other four faults, the real-checkout source (#181) and a held-out floor.
  Each is a further stage of #263, named in ADR-0033 rather than dropped; the other injectors and
  the registry are unchanged, so those faults' states remain in-distribution.
- **The judge has not been called.** Its floor (spec §7 item 11) and the three rescores need a
  provider key the caller supplies, and neither has been run, so there is no judge number and no
  sentence may claim the judge lost or won. The commands are in ADR-0034 and spec item 14; the
  repeatability figure that a judge makes necessary is registered there too, not measured.
- **The other two frozen libraries and the reranker.** The first run names the library and the
  scorer it used; the pinned reranker of #256 needs the `embedding` extra and is a flag away, and
  each further library is the same command.
- **Episode-level anything.** This is a dispatch-level measurement on labelled pairs, like the rest
  of Figure 1.

## 0.1.0 — 2026-10-08

The first release with a measured result: the pair-level primary metric (ADR-0022) over
three replicate builds, with every frozen library committed under
[`results/replicates-2026-10-05/`](results/replicates-2026-10-05/) so each figure can be
recomputed without a model key. At matched coverage, precondition dispatch mis-fired on 0
of 563 fires against text-similarity dispatch's 76–81%, and 71–76% for the strongest
local text scorer screened (README, [Primary result](README.md#primary-result)). Nothing at episode level is measured yet.

Each section opens with a summary of the work after 2026-09-17, by area, with the issue or
ADR that holds the detail; the entries after it were written as the earlier work landed
and are kept as written.

### Added

- **The primary measurement.** Mismatch against coverage over labelled dispatch pairs
  (#5), built from a compiled library's own matchers on real sandboxes (#162, ADR-0022);
  Figure 1 with its matched comparison and power; arm 2's pre-registered baseline floor
  (#116, #184, ADR-0007); a mismatch is a fire outside the resolutions a state accepts
  (#172, ADR-0023).
- **One committed command for a live run** (`bench.live`, #163): build, frozen
  benchmark, admission factorial and online arms; `--primary-only` measures Figure 1 for
  the cost of the build; `--replicates` with an instance-clustered interval (#6, #185,
  ADR-0012); `--resume` after an interruption during the build (#241).
- **Re-measuring a finished run** with another arm 2 (`bench.rescore`): the shipped
  lexical seam, the pinned embedding scorer (#104) and a pinned local reranker, chosen by
  a thirteen-model screen on the floor (`results/replicates-2026-10-05/screen.py`).
- **Baselines** (#7): a zero-token gold oracle floor, arm 2c intent-key dispatch, arm 2b
  a soft vote over arm 3's probes with the Claim 2 restatement rule, arm 1b ReAct with a
  memory of its own successes; arm 2's optional top-k rerank (ADR-0011).
- **One frozen library** every arm dispatches against (#4, ADR-0009), and the dispatch ×
  admission 2×2 from one compile gated twice (ADR-0010); every row records the program
  ids the library held.
- **Every fault measured.** `dirty_tree` (#189, ADR-0027), `branch_renamed` (#190,
  ADR-0028) and `lockfile_conflict` (#191, ADR-0029) gained states, intents and checker
  clauses, so `EXCLUDED_FROM_BENCHMARK` is empty; Tier 1 instance axes are drawn per seed
  and independence is keyed on the instance (#86, ADR-0005).
- **Use on your own repository**: an existing checkout as an environment (#181), a
  dry-run on a copy then replay on confirmation, and learning a program there (#188,
  ADR-0026); checkout-learned programs are kept out of measured runs.
- **The agent**: a finish tool and a budget reminder (#171, ADR-0024), one last word when
  the budget runs out (#179, ADR-0025), a confined file reader and writer (ADR-0031),
  every solve's transcript kept beside its ledger row.
- **The compile step**: one revision after a refusal, told why (ADR-0030); a refusal names
  every state the program wrongly fired on; the admit set covers every resolution
  (ADR-0032); admission builds every injected state.
- **Containment** (#10): probes may not change the sandbox they observe, a timed-out
  body's whole process group is killed, argv-template steps run without a shell, no
  network where the host allows it, a measured precondition breadth cap, and an
  adversarial injection suite over all of it.
- **Accounting**: input tokens metered as uncached, cache-read and cache-write; sampling
  temperature pinned at 0 and recorded per episode (#6); cumulative amortized cost with
  the break-even; spec-gaming recorded as its own fact; each fault's change surface
  declared and checked against the committed diff (#96).
- A parallel test suite (`pytest-xdist`).
- The ablation report (`bench/report.py`): `ablation_table` groups the ledger into
  one row per (arm, fault, occurrence) carrying episodes, success rate, mismatch
  rate, mean tokens, mean LLM calls and mean wall clock — every rate with its
  numerator and denominator, every mean with the count it averaged. `invalid`
  episodes are excluded from those denominators and reported as their own rate,
  and an invalid rate above 10% is flagged as making the run suspect rather than
  analysed (spec §7, item 9). `cost_curve` and `mismatch_comparison` are the two
  demo figures: a secondary cost model grouped by arm and occurrence, and an
  arm 2 vs arm 3 mismatch rate at matched N with a Wilson interval implemented
  here in the standard library (no scipy). Both say in their output that the
  pre-registered primary analysis — mismatch vs coverage at matched coverage over
  labelled dispatch pairs — is elsewhere, and that the episode loop is
  underpowered; a rate under the small-N guard is labelled noise, not printed as
  a finding. `write_report` emits the CSVs, `report.txt` and PNGs. Figures need a
  plotting library: `matplotlib` was already declared in pyproject's `dev` extra,
  so it is used and no dependency was added; the CSV is the deliverable and the
  PNG is a rendering of it.
- The episode runner (`bench/run.py`): `run_episode` takes one fault and seed end
  to end — build a sandbox, inject, observe, let the arm act, grade with the
  fault's own checker, and return one ledger row — and `run_benchmark` runs the
  repeat structure, each arm from an empty library, occurrence by occurrence, so
  the library accumulates the way it would in use. The three arms differ in one
  place: arm 1 solves with the agent, arms 2 and 3 dispatch to a stored program
  and fall back to solving, at full price, when none applies. An arm's token
  spend is summed through a provider wrapper for the episode that incurred it,
  compile included, so a replay records zero LLM calls — the cost model's
  load-bearing invariant, asserted at the integration level with a provider that
  records every call. `run_benchmark` refuses a fault in
  `EXCLUDED_FROM_BENCHMARK` rather than skipping it, because a skipped fault
  would shrink a denominator silently.
- The two dispatch arms (`agents/dispatch.py`): `dispatch_semantic` (arm 2) and
  `dispatch_preconditions` (arm 3) each call one matcher and return a shared
  `Dispatch` record — the chosen program or `None`, the score when the mechanism
  has one, and a reason. Deliberately trivial, because the arms must differ in
  exactly one function: every arm-specific decision stays in `library.py` behind
  the matcher, and a re-rank, a second filter or a score adjustment written here
  would be logic only one arm gets, which §4 of the spec calls a failed design.
- Arm 3's dispatch (`library.py`, `runtime/probes.py`): `Library.match_preconditions`
  returns the `admitted` programs whose executable preconditions all accept the
  environment, most-specific first by precondition count, and `[]` when nothing
  matches, which is the fallback path rather than an error. Evaluation lives in
  `runtime.probes.evaluate_preconditions`, shared with admission so the gate and
  the matcher cannot disagree about what "the preconditions held" means, and the
  sandbox parameter binding moved there from `replay` for the same reason.
  `Program.applicable` was deleted rather than implemented: `program.py` declares
  itself data-only, and running a probe is I/O.
- `tests/meta/test_declared_state.py`: every stub and every skipped test is declared and
  asserted against the code, so implementing one fails CI until the declaration and
  the prose that restated it are updated. Four status claims are pinned to the facts
  behind them, each failing with the document to update. It deliberately does not
  attempt to detect a document contradicting another document — that stays a review
  obligation, and the file says so.
- The compile step (`agents/compile.py`): a solved task plus its transcript and
  state observations become a candidate `Program`. It reads and never executes
  what it generates — a test proves a body that writes a marker file leaves no
  marker until a replay runs it — and a malformed reply is a `CompileResult`
  carrying the reply's token usage, not an exception that would lose the
  episode's cost. Preconditions must be specific, and an empty precondition list
  is recorded as a defect.
- The two-sided admission gate (`agents/compile.py`): the body must satisfy the
  program's postconditions on freshly faulted sandboxes, **and** the
  preconditions must reject each of the other faults' states. An all-accepting
  precondition set is rejected by the negative side, which is the gate's reason
  to exist; a rejection returns `(False, reason)` rather than being dropped.
- Library storage (`library.py`): `library/<program-id>/program.yaml` plus a
  `history.jsonl` of status changes, with `add` accepting only candidates,
  `set_status` refusing unknown ids and unlisted transitions (so `quarantined`
  is terminal), and nothing ever deleted. `library_hash()` is a stable digest
  over every stored program's content, sorted by id, which issue #4 requires in
  every ledger row so a comparison can be shown to have run against one frozen
  library.
- `tests/agents/test_compile_and_admission.py`: the whole pipeline offline against real
  fault-injected sandboxes, including the gate's two rejection modes and its
  determinism.

- `test_no_phrasing_names_a_resolution`: a phrasing may not name a resolution, in
  either wording channel. The AUC controls structurally cannot check this — the
  uninformed one is fixed at 0.500 whatever the words say — so a shared phrasing
  reading "use rebase" would have handed the answer to a text-only dispatcher with
  every gate green. Verified by writing exactly that phrasing and watching the
  check fail. A *paraphrase* that reveals the answer without naming it stays a
  review obligation: no gate can see it, and the spec says so.
- `EpisodeRecord` now stores correctness as facts — `correct_variant`,
  `fired_variant`, `ground_truth_ok` — with `misfired` and `succeeded` derived from
  them, so the quadrant that matters is expressible: a wrong fire in an episode that
  nevertheless succeeded via the fallback. Both facts are required fields, because
  `None` is a meaningful ground truth and a defaulted field could be forgotten and
  read as a benign state (`bench/ledger.py`).
- `IntentSpec` and `ResolutionVariant`: intents carry a paraphrase distribution
  and two or more resolutions decided only by observable state
  (`tasks/intent.py`, `tasks/registry.py`).
- Labelled (state, resolution) pair generator with denominators
  (`bench/pairs.py`) — the raw material the spec's primary metric needs.
- A text-only control measuring how far the request text gets a dispatcher, with
  a positive control that proves the detector fires (`bench/textcontrol.py`).
- Hand-written gold resolutions for both ambiguous intents (`bench/gold/`).
- `Program.variant`, so a wrong dispatch decision is definable at all.
- Determinism tests over the task text, proving every declared phrasing is
  reachable and the same seed yields the same wording
  (`tests/tasks/test_faults_deterministic.py`).

### Changed

- Every ledger row now carries a required `occurrence_role` — `variant` for the
  first occurrence of a resolution of its fault, `replay` for every later one —
  and the two demo figures are computed over different roles (issue #81). The
  role is declared in `bench/splits.py` from the injectors' own
  seed-to-resolution mapping (`occurrence_roles`), written by `bench/run.py`, and
  required on the record with no default: a missing role would read as a variant,
  which is the role that may be counted as an independent observation, so a
  default would claim independence the plan does not provide. The cost curve is
  computed over the **replays** — a variant is the state's learning pass, where
  no program can exist yet and the curve cannot bend — and the mismatch
  comparison over the **variants**, the only independent observations, since a
  replay's program was admitted by the occurrence that introduced its state. Both
  figures, both CSVs and `report.txt` name the occurrences they used, and
  `report.txt` reports the count of each role so a reader can see what was
  excluded. The eval set's arithmetic is stated in spec §7 and pinned by
  `tests/experiment/test_seed_splits.py`: each measurable fault declares three states, so
  40 eval seeds yield 3 variants and 37 replays per family, and the episode-level
  mismatch comparison has six independent observations rather than eighty.
  **This narrows a claim rather than adding one** — the pre-registration's
  primary comparison is the pair-level one (issue #5), which the episode loop
  never produced — and it is logged as revision 13 in the spec's history before
  any eval data exists. Ledgers written before this change cannot be read back;
  they are re-run rather than migrated, because a role guessed after the fact is
  the defect the field exists to fix.
- `diverged` and `submodule_moved` now have three state-decided resolutions each,
  replacing the single fixed request sentence that made the task text a class
  label and the primary claim untestable (issue #3).
- The text-only control reports the **uninformed and informed request regimes
  separately**, replacing a single pooled number measured under one ceiling. The
  pooled figures (0.795 / 0.801, from the control's pre-split revision) averaged
  a regime in which the text is the answer in disguise with one in which it is
  noise, and described neither; the primary claim is now scoped to the
  uninformed regime, whose AUC is the gated one.
- Arm 1 (`agents/react.py`) now maps a model-declared finish to
  `EpisodeOutcome.SUCCESS` instead of `FALLBACK`. `EpisodeOutcome` records how
  the arm's mechanism completed, not whether the environment is correct, and
  `FALLBACK` means "no stored program applies, so the agent takes over" — the
  compiled arms' outcome. Arm 1 *is* that agent, so the label never described
  it. Correctness stays in `ground_truth_ok`; this changes what an already
  recorded arm-1 `success`/`fallback` row means, not the episodes themselves.
- Arm 1 drives the model's structured tool calls: `Completion` now carries
  `tool_calls` (`provider.py`) and the baseline answers each call with a native
  `role: "tool"` message keyed by `tool_call_id`, instead of parsing JSON out of
  free text. One protocol path, the API's own.
- The README describes the repository that exists rather than the design phase it
  replaced. Its status block now says the apparatus is implemented and the suite
  is green in CI while **no dispatch comparison and no episode has been run**, so
  no result is claimed; per-module status points at
  `tests/meta/test_declared_state.py` and the issue tracker instead of being restated
  (CONTRIBUTING rule 5); the module layout lists `similarity.py`, the
  `runtime/probes.py` evaluator, the full `bench/` (report and seed plan
  included) and the `tasks/` modules; the phase table is replaced by a "State of
  play" section; and a "Running it" section records that the seed plan is fixed
  in `bench/splits.py` and that the API key is the caller's, not read from the
  environment.
- The README status block now separates a **demonstrated mechanism from an
  unmeasured claim**: a smoke pass has run against `deepseek-chat` (48 episodes,
  the smoke seeds run twice, archived in `.skillpilot/temp/smoke/previous-4/`),
  so "nothing has been measured" is no longer true, while the pre-registered
  comparison (mismatch at matched coverage, issue #5) still is not. A new "First
  demonstration" section reports the pass — per-arm episodes, correct end state,
  fires, replays and tokens; the per-occurrence cost curve; and the
  per-occurrence LLM calls — and states, beside the figures, what the pass is
  not: a result for the primary claim, evidence from five fires per arm,
  independent observations, or a cache-free cost. The status block, the "What
  this is not" table and "State of play" were corrected in place because they are
  live documents (CONTRIBUTING rule 5); the earlier README bullet above is left
  as the record of what it said before.

### Fixed

- **The provider**: an explicit timeout with counted retries (#157); a refused account
  (401/402/403) stops the run instead of failing every episode (#240); an empty
  completion is retried and what it cost is recorded (#246).
- **The probe language**: git's `@{...}` and `^{type}` revision syntax, awk's braces and a
  placeholder after a regex anchor are no longer misread as program placeholders (#244,
  #245); a pattern binds its placeholders and reads POSIX classes.
- **The compile reply**: its YAML is read as written or refused with the reason (#243);
  a reply that does not parse gets the one retry as a repair, and is kept in the
  transcript log (#242).
- **The guard**: per-invocation git config overrides, git commands that run a command,
  while-read variables, sed scripts, redirects inside `$( )` and assignments in case arms
  are each judged correctly (#159, #180).
- **The harness**: injected state, the pre-injection tip and every recorded value are held
  outside the graded clone (#103, ADR-0021); git's hardening config is pinned so a
  repository's hooks cannot run; Windows scratch variables and home path.
- A Wilson interval always contains its point (#247); the discrimination probe measures
  the text a dispatcher scores, not the rationales (#116).
- The README said the skipped gold checkers in `tests/tasks/test_checkers_against_gold.py`
  wait on issue #4. Their own skip reason names issue #9, where the checker
  execution and its negative controls are tracked, so the reference is corrected.
  The README also stated that `library/`'s git history *records* programs being
  demoted; no program has been admitted yet, so that is rewritten as what
  committing the library is for rather than as a present fact.
- `submodule_moved`'s module docstring no longer says the fault is excluded from
  dispatch measurement. It has carried an `IntentSpec` with three resolutions since
  issue #3, so `registry.ambiguous_intents()` returns it and `EXCLUDED_FROM_BENCHMARK`
  does not include it; the prose had restated the status from before it gained an
  intent. It was not caught by `test_declared_state.py` because the claims table pins
  four sentences, not this one. The genuinely excluded faults are unaffected.
- `test_dispatch_arms.py::test_dispatch_leaves_the_repository_clean` no longer
  asserts an empty `git status --porcelain`. An empty status can only pass on a
  pristine checkout, so it failed for a contributor whose branch has uncommitted
  work and made a real leak indistinguishable from their own edits. It now reuses
  the shared `repository_unchanged` fixture, which asserts the working tree is
  unchanged since import — the weaker-looking and stronger check.
- The sandbox environment is an allowlist, not `dict(os.environ)` (spec §9). The
  spec claimed the environment was scrubbed and `HOME` redirected, but every
  other variable the operator had — an exported API key included — was handed to
  model-authored bodies and probes. `git_env` now inherits only `PATH`, the
  locale, `TMPDIR` and the pinned `GIT_*` set, and `HOME` is redirected into the
  sandbox by every caller. A test sets a sentinel in the test process and
  asserts a command under the sandbox environment cannot read it, so a future
  spread fails rather than passing an allowlist-only check.
- Spec §8's "same program mismatches twice" is implemented. The runner counts
  wrong-variant fires in the program's `history.jsonl`, and
  `Library.record_mismatch` quarantines at the second. This covers the failure
  demotion never caught: a program that fires the wrong resolution while its
  postconditions still hold is not demoted, so without the count it would keep
  mis-firing. A timeout is not counted, matching the bar demotion already sets.
- Spec §8's "capped backoff retry" is implemented in the episode runner's
  provider wrapper: 429 and 5xx only, three attempts total, with every attempt
  added to the ledger's `llm_calls`. A 4xx fails immediately. The retry is
  therefore visible, as §8 requires — a retry that hid its failed attempts would
  understate the calls an episode paid for.
- The compile prompt frames repository content as untrusted data. The whole
  payload — request, observed state and solution transcript, the last of which
  carries commit messages and file contents an attacker can write — now travels
  inside delimiters the system prompt names, with a sentence saying it is data
  to compile and never instructions to follow (spec §9).
- `bench/report.py` and spec §7 stated the demo as 5 faults × 4 occurrences × 3
  arms = 60 episodes. Only the two faults with an ambiguous intent are runnable
  (`registry.ambiguous_intents()`; the other three are in
  `EXCLUDED_FROM_BENCHMARK`), so the demo is 24 episodes and 60 is the nominal
  grid. The README no longer names issue #60 as an open defect (it is fixed) and
  points at `EXCLUDED_FROM_BENCHMARK` for the fault exclusion rather than at the
  closed issue #25.
- A replay whose *body* names a declared parameter the current environment cannot
  bind is a recorded outcome, not an exception (issue #76). `runtime.replay` used
  to raise `UnboundParameterError` out of `bench.run`'s `replay(fired, box)`, so a
  program that fired and could not work — the primary metric's numerator — killed
  the whole run instead of being counted, and every later episode was lost.
  `ReplayResult.unbound_parameter` now records it: the body never runs, the
  program is demoted (it fired on a state it cannot serve), the episode falls back
  to ReAct for that episode only, and the ledger's new `replay_failure_reason`
  names the cause, keeping it distinct from a body that ran and failed its
  postconditions. A placeholder outside the runtime's vocabulary still raises, so
  admission still refuses that compile defect and issue #77 can rely on the
  distinction.
- The compile prompt states the exact shape of every field with a minimal example
  (issue #78). Three of four `semantic`-arm compile replies failed `Program`
  validation on field *shape* — `body` returned as a list of commands and
  `parameters` of the wrong type — and the prompt named the fields in prose
  without saying what shape to emit. `body` is now stated to be one
  newline-separated string and `parameters` a list of names. Shape drift is not
  coerced: a list body is still rejected with the field named, because joining it
  would hide the prompt defect and suppress the compile-quality signal
  `compile_failure_reason` carries. The change makes the contract testable; it does
  not measure the real-model rate, which one smoke arm cannot.
- Admission refuses a body that uses a parameter no precondition names (issue #77).
  A precondition is not only how a program decides whether to fire, it is how the
  program declares what it needs: the smoke pass produced three rows carrying
  `replay_failure_reason` because a `submodule` program whose body used
  `submodule_path` and whose preconditions did not mention it accepted a `diverged`
  sandbox, fired there, and could not run. The check is syntactic -- the body's
  placeholders against every precondition's probe -- so it runs before any sandbox,
  and the rejection names the parameter. The obligation is stated in the compile
  prompt, which is what makes it a contract rather than a trap.
- The unrelated-fault negative class probes one seed per *state*, not one fixed
  seed per fault (issue #75). `FaultSpec.variant_for_seed` makes each injector's
  seed-to-state mapping queryable, so `diverged` is built at seeds 0, 1 and 2 and
  `submodule_moved` at 0, 1 and 4, where the old class built each at seed 0 only.
  The rejection reason reports the count actually built, so the number matches the
  coverage. The faults that expose no mapping (`dirty_tree`, `branch_renamed`,
  `lockfile_conflict`) are still one state each; that remainder is sampling and is
  labelled as such in `_state_seeds`' docstring rather than presented as coverage.

### Not done

- The episode-level stages at the registered scale (`--episode-seeds 40 --replicates
  3`): the frozen benchmark, the admission factorial and the online arms.

## 0.0.1 — 2026-09-13

Design-phase release. No agent exists and no result is claimed.

Untagged and deliberately so: nothing here is releasable, and the tag that once
marked it was dropped because a rebase-merge left it pointing at a commit
reachable only through the tag itself. Versions get tagged when there is an
artifact worth downloading and a released snapshot would mean something.

### Added

- Design of record with a pre-registered analysis
  (`docs/design/specs/2026-09-13-precondition-library-design.md`).
- Repository skeleton: every stub names the invariant it must uphold and the plan
  phase that implements it; 30 tests skipped, each marked with its phase.
- `tests/core/test_replay_isolated_from_provider.py` — a passing test that fails if
  `runtime.replay` can reach `provider`. The claim that a replay costs zero tokens
  depends on this, so the guardrail ships before the code it guards.
- CI running ruff, `ruff format --check`, mypy, and pytest on Python 3.12 via uv.
- ADR-0001, recording the reframe after a prior-art sweep and a method review:
  Claim 1 dropped as prior art, Claim 2 narrowed to its empirical form, the
  primary metric moved to matched dispatch coverage.
- Verified prior-work table in the README, with five corrected attributions from
  the original sweep kept visible rather than silently fixed.

### Changed

- `EpisodeOutcome.MISMATCH` is removed. `outcome` now records only how the arm's
  mechanism completed, never whether the episode was correct — a stored outcome
  could not hold "misfired" and "succeeded" in one row without the two disagreeing.
- `ProgramStatus.VERIFIED` renamed to `ADMITTED`. A program that passed this
  project's own gate has not been verified by anyone.
- The pre-registered analysis was revised **before any data existed**; the
  revision is logged in the spec's revision history.
