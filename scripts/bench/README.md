# Benchmarks

Manual commands that measure the manufacturing checks, a still's whole command, a document held for reading and the edit loop, and lay out the skills' A/B test. None of them runs in CI:
what they write goes under an ignored `tmp/` folder, never into the tree
(`AGENTS.md`), and only their pure helpers and the A/B tasks are tested
(`tests/python/global/test_bench_helpers.py`, `test_skill_ab_tasks.py`). Performance
numbers come from one batch, run once every change it measures is in the branch, on a quiet machine:
numbers taken under other work's load, or by agents benching beside each other,
do not compare.

## Manufacturing checks on real parts

```sh
.venv/bin/python scripts/bench/dfm_bench.py --root models --limit 40                      # every process
.venv/bin/python scripts/bench/dfm_bench.py --root "$KICAD_3DMODELS" --limit 60 --process printing
.venv/bin/python scripts/bench/dfm_bench.py --dry-run --root models                           # the files, smallest first
```

`dfm_bench.py` runs what `cad dfm PART.step` runs for each process (`cnc`, `sheet`, `molding`, `printing`, or the
`--process` given) on every STEP file under each `--root`, smallest first, `--limit` of them, in this
process (the checkout's environment holds both integrations). A worktree holds no built model, so point
`--root` at a checkout whose models are built, or at any folder of STEP files (KiCad's 3D models). It
writes `tmp/bench/dfm-<time>/rows.jsonl` (each check's wall time, `ok`, findings by severity, failing rule
ids, families not measured, faces and parts; a check that raised records its error) and `table.md`, per
process: parts, median, p95 and max seconds, what raised or could not measure, and the most frequent
failing rules. Its table and file order are the pure helpers the global suite tests.

## A still in software, the whole command

```sh
.venv/bin/python scripts/bench/stills_bench.py path/to/model.xbf path/to/model.step --runs 5
```

`stills_bench.py` times `cad snapshot MODEL OUT --json`, the whole command, a fresh process each run, on each model
given (an `.xbf`, a STEP, any file cad draws), at the default size: by turns as a file the cache has read
(`unchanged`) and as one it has not (`changed`: the cache's documents emptied first, which is what a file whose bytes
changed costs), `--runs` times each after one run that reads the file's bytes into the system's cache. It prints the
machine's load before and after, then per model and case the runs, the wall time's median and least, and the median of
each stage the picture's report times and of the command's start before the picture is begun (`startMs`, the wall
time less the report's `totalMs`); then each target (`TARGETS`: at most 0.55 s for any file unchanged, 1.2 s for
an `.xbf` changed) met or not. Its cache, state and engine folders, its pictures and `rows.jsonl` are under `--out`
(else `tmp/bench/stills-<time>`). Its table and verdicts are the pure helpers the global suite tests.

## A document held for reading, across versions

```sh
.venv/bin/python scripts/bench/kept_bench.py before.xbf after.xbf --rounds 4
```

`kept_bench.py` times a document held in memory for reading (`cad._engine.render.kept`), in one long-lived process:
two versions of one model's `.xbf` (built before and after a small edit) put over one path by turns, each taken by the
holder -- what it read, meshed and reused, and its stages (`readMs`, `keyMs`, `meshMs`, `sceneMs`) -- and drawn twice,
each still checked to be the same bytes as `stills.draw_each` draws of the file, whose own time is printed beside;
then a fresh process taking the version on disk with the parts kept on disk warm, its start (`startMs`) with it. It
prints the machine's load before and after. Its copies, cache folder and parts are under `--out` (else
`tmp/bench/kept-<time>`).

## The edit loop: build, edit, rebuild, read

```sh
.venv/bin/python scripts/bench/loop_bench.py path/to/model.py --edit "BORE_R = 4.0" "BORE_R = 4.2" --rounds 3
.venv/bin/python scripts/bench/loop_bench.py path/to/model.py --edit ... --src tmp/before   # another tree's cad
```

`loop_bench.py` copies the model's folder under `--out` (else `tmp/bench/loop-<time>`), builds it (`cad run`), then
round after round makes the small edit (`--edit OLD NEW`, then back), builds again and times each read verb of the
model's `.xbf` (`snapshot`, `inspect`, `inspect-ref`, `export` to a GLB; `--verb` names some), each a fresh `cad` process: its first run
after the rebuild (`first`), then `--repeats` more (`repeat`). It prints the machine's load before and after and per
verb and case the median and least wall time, and writes `rows.jsonl`; its cache, state and engine folders are its
own, and it stops every worker and reader it started. `--src DIR` puts `DIR/packages/cad/src` first on `PYTHONPATH` for the read verbs (the builds stay this tree's),
so an export of an earlier commit is timed by the same loop beside this one.

## The skills, A/B

`skill_ab.py` lays out an A/B test of the skills: the same tasks done once with the skills of a Git
ref and once with the working tree's, each by a fresh agent that reads only its own copy.

```sh
.venv/bin/python scripts/bench/skill_ab.py --base main                    # every task
.venv/bin/python scripts/bench/skill_ab.py --base main --task cad-part    # one; repeat --task for more
```

It writes one folder per task and skill set under `tmp/skill-ab` (`--out` names another): a copy of
the skills, the task's fixtures, an `env.sh` for a server of the run's own, and a `BRIEF.md` to hand
an agent. It runs no agent and grades nothing. `runs.tsv` says which folder had which skills and what
each task expects; keep it from the agents. The tasks are `skill_ab/tasks/*.md` (a request and its
objective answer) and their fixtures `skill_ab/fixtures/`; a STEP a task needs is built from its
model when the runs are laid out, never committed. How to run and grade one is
[Writing a skill](../../docs/contributing/writing-a-skill.md#test-a-large-change-ab).

### The PCB tasks

`pcb-place`, `pcb-route`, `pcb-review`, `pcb-pick-track`, `pcb-pick-area` and `pcb-schematic` ask the
pcb skill to place a part, route a net, review a board before ordering, act on two Quick Edit
messages as the viewer sends them, and add a part to a schematic. Each starts from a sample board in
`models/electronics/` or from the tests' two-sheet schematic, made into the task's starting point
when the runs are laid out: its `seed:` names a function of `skill_ab/seeds.py` that edits the copied
files' text (a part moved, a net's tracks deleted, a fault planted), and a board it changes has KiCad
refill its pours (`cad run`, which fetches `cad[kicad]` the first time). So laying out every PCB task
but `pcb-pick-area` and `pcb-schematic` needs KiCad, and stops with one line where it cannot run.
Each task names its grader, which reads only what a run left in `work/`, against the fixtures laid
out again, all through KiCad: a board through its IPC API (`skill_ab/board_read.py`, KiPy in an edit
that changes nothing), a schematic through its netlist, and `cad kicad drc` and `cad kicad erc`. It
says what it does not establish:

```sh
.venv/bin/python scripts/bench/skill_ab.py --base main --task pcb-place --task pcb-review
.venv/bin/python scripts/bench/skill_ab/grade.py pcb-place tmp/skill-ab/r01/work   # PASS or FAIL per criterion
```
