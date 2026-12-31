# lockmerge on real `Cargo.lock` conflicts, 2026-12-31

`Cargo.lock` support (#385, item 2) was first checked only against cargo on made-up
workspaces. This replays the real conflicts of 18 Rust repositories through it, and asks cargo
about every merge it makes.

```bash
# bare, blob-less clones of repositories.txt, as OWNER_NAME.git
python results/lockmerge-cargo-2026-12-31/replay.py REPOS_DIR OUT_DIR
python results/lockmerge-cargo-2026-12-31/replay.py --summarise OUT_DIR/cases.jsonl
```

## Cases

Every merge commit (the latest 3,000 that touch it) whose two parents both changed the root
`Cargo.lock` since their merge base, differently, and where `git merge-file` leaves it
conflicted: **53 conflicts from 11 of the 18 repositories** (the other 7 had none). It was
mined once; nothing was registered beforehand, and three bugs were fixed while looking at it,
so this is a development set, not a test.

## Grading

- **cargo:** the merge commit's tree, with its `Cargo.toml` files as committed and every other
  file empty, plus lockmerge's `Cargo.lock`; then `cargo metadata --locked`, which fails if
  cargo would change the lock file in any way (cargo 1.100, crates.io index and git
  dependencies fetched live).
- **The maintainer:** the same `(name, version, source)` set, and the same bytes, as the file
  the maintainer committed.

## Result

From `summary.txt`:

| | count |
| --- | --- |
| conflicts | 53 |
| merged | 8 |
| — cargo accepts it unchanged | 6 |
| — cargo rejects it, and rejects the maintainer's own file too | 1 |
| — cargo rejects it, accepts the maintainer's | 1 |
| — same packages as the maintainer | 6 (4 byte-identical) |
| declined | 45 |
| — a format before 3 (no `version =` line, or a `[metadata]` table) | 21 |
| — a package changed differently on both sides | 12 |
| — the merge would break a dependency | 9 |
| — one package locked at two versions | 2 |
| — the two sides use different formats | 1 |

- **Every merge cargo accepts has the maintainer's packages, and every merge with the
  maintainer's packages is accepted.**
- **The two it rejects:**
  - `lapce/lapce` `e3522eb`: the maintainer moved the `floem` git dependency to a new commit
    in the merge commit itself, a revision neither branch had. A merge driver can't see that,
    as with the npm held-out case where the maintainer edited `package.json` in the merge.
  - `lapce/lapce` `e0739a0`: a git dependency's branch no longer exists, so cargo can't
    resolve the merge commit at all, the maintainer's file included.
- **Most declines are correct, but some refuse more than necessary.** The 9 broken-dependency
  declines are one branch upgrading a crate while the other adds something that needs it at
  the old version. Cargo would usually accept the newer one, but the lock file doesn't record
  the range a crate asks for, so lockmerge can't tell.

## What the replay fixed

Measured with lockmerge as it stood before (`#397`'s first two commits):

- **6 of the 53 crashed lockmerge** (`AttributeError` while describing a package both sides
  added differently). The driver left conflict markers, but `resolve` and `check` stopped
  with a traceback. Fixed.
- **`lapce/lapce` `4f55df2`** merged into a lock file with one git dependency at two commits
  (each branch had moved it to its own commit), which cargo rejects. lockmerge now declines a
  crate locked from one git repository at two revisions, unless one side already had both.
- **rust-analyzer's own lock file could not be read.** It locks a path crate and a crates.io
  crate with the same name and version, and Cargo writes no source for the path crate's
  references. A reference without a source now means the path crate when one exists. All 15
  current `Cargo.lock` files of large projects tried (cargo, ripgrep, uv, ruff, deno, zed,
  nushell, rust-analyzer and others) now merge with themselves byte for byte.
- **A registry crate's dependencies now merge as a set**, like a workspace member's. One
  branch upgrading `memchr` and the other `regex-automata` changes `bstr`'s record on both
  sides, because it lists both, and that used to be declined as a divergence.
