# Notes for Codex

Read `CLAUDE.md` first: its rules apply to Codex in full (where things go, design first, concise notes, protected files, `docs/` never committed, running things). This file adds only what differs for Codex.

## Role

- Codex takes tasks the user gives it directly. Claude sessions work on other tasks at the same time.
- Good fits: a self-contained experiment, a measurement or analysis script, tests, a port with a clear spec, a long training run.
- `app/` (the GUI) belongs to the Claude GUI session. Do not write there unless the task says so.

## Branches and files

- Work on a branch `codex/<task>` from `main`, in its own git worktree outside the main checkout (for example `git worktree add ../vtl2-codex-<task> -b codex/<task> main`). Do not work in the main checkout.
- The task names the directories Codex may write. Write nowhere else. If the task does not name them, use `experiments/<task>/` and ask before touching anything outside it.
- Never create files at the repository root (no `AGENTS.md`, notes or scratch files there). Notes go in `local/YYYY-MM-DD/` of the main checkout; scratch goes in the experiment's ignored `out/`.
- Commit and push your own branch at checkpoints. Never merge into `main`, never delete branches, never force push.
- Port code from another branch by copying it, not by merging that branch.

## Reports

- In Japanese, short: what was done, the numbers, what was not checked, what the user must decide.
- Name the branch, the commits and the files to listen to or open.
