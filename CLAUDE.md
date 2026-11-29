# Notes for Claude

VocalTractLab 2.4, extended to build the voice of Fulkhisa Kanon (降久嘉音) with physical models. Write to the user in Japanese.

## Where things go

- **Surveys, reports and other notes that are not code** go in `local/YYYY-MM-DD/` (the date the work starts), for example `local/2026-11-26/GUI調査/`. `local/` is git-ignored.
- `docs/` is git-ignored too. Never commit anything under `docs/`, and never quote it in commits or pull requests: the repository is public.
- Experiments live in `experiments/<name>/` with a README (Japanese). Large outputs go in each experiment's ignored `out/` or `build/`.
- Speakers live in `speakers/<character>/<character>-vX-Y-Z.speaker`: `fulkhisa-kanon` (降久嘉音, the goal) and `noygmae-*` (音声A, B, ...: characters for building stable control, e.g. `noygmae-a`). A new version gets an entry in `docs/話者の系譜.md` (local only).
- The default speaker (`VTL_SPEAKER` in `build-mac/py.sh`) is `noygmae-a-v1-0-0` (Geometric glottis 2025). TBCM speakers are chosen explicitly.

## How work is run

- Sessions are directed half by the user, half by the session in the main checkout (the GUI, and tasks the user hands to it). Each task of its own runs in its own session and worktree, branched from `main`. Codex takes part too; its rules are in `AGENTS.md`.
- A session commits and pushes its own branch. Merging into `main`, deleting branches and removing worktrees are done by whoever directs that session (the user, or the main-checkout session after the user approves the result), after moving untracked files that matter into `local/`.
- Sessions running at the same time never write the same files: each task says which directories it writes. Port code from another branch by copying it, not by merging that branch.
- Design before building: fix the general units first (for the GUI: the editor, the operation, the data address) in a design note (GUI: `local/2026-11-29/GUI設計方針.md`), then build in one go or in a form that is easy to edit. Survey facts when they are unknown; do not make proposal mocks for each step unless the user asks.
- Write notes and reports with structure and brevity, for a reader with little working memory: short sections, one point per line, tables, terms defined once.
- A worktree session that cannot write the main checkout's `local/` keeps its notes in its worktree's `local/` and says so.
- Commit and push at checkpoints without asking. Ask before a force push or history rewrite.
- Never commit or overwrite the user's hand-made files (`*-manual-edit*.speaker`, `*intuition*`, recording-derived files). Recordings and the JVS corpus stay out of git.

## Running things

- Python: `build-mac/py.sh script.py ...` (venv in `build-mac/venv`; sets `JVS_NPZ`, `VTL_LIB`, `VTL_SPEAKER`). `build-mac/` is git-ignored.
- GUI and API: `cmake -S . -B build-mac/gui && cmake --build build-mac/gui -j8`, then `./build-mac/gui/VocalTractLab2`.
