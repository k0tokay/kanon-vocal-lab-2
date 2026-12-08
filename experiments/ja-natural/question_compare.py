"""A `.compare.json` for the app's compare workspace: the four questions of the user's recording,
against ja-1.1.4, the rules before this change, and ja-1.2.0. All four are audio conditions
(the rules are not speaker settings yet). Everything goes to out/ (git-ignored: recording-derived).

    build-mac/py.sh experiments/ja-natural/question_compare.py <recording.m4a>  -> out/question.compare.json

`app_core.compare_file.write_compare` comes from gui-core (main once merged; until then the
gui-core worktree, or GUI_CORE_APP=<its app/ folder>).
"""
from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import render as R          # noqa: E402
import ja120                # noqa: E402
import f0_rules as F        # noqa: E402
from jvs_allophones import MAIN  # noqa: E402
from question_rec import QUESTIONS, CUTS, read  # noqa: E402


def write_compare():
    try:
        from app_core.compare_file import write_compare as w  # noqa: PLC0415
        return w
    except ImportError:
        pass
    app = Path(os.environ.get("GUI_CORE_APP", MAIN / ".claude/worktrees/gui-core-343c20/app"))
    spec = importlib.util.spec_from_file_location("compare_file", app / "app_core/compare_file.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m.write_compare


def main():
    x, sr = read(Path(sys.argv[1]))
    model, why = R.speak.load_model()
    if model is None:
        raise SystemExit(why)
    before = F.F0_RULES | {"question_stretch": 1.0, "rise_from": .35, "rise_from_no": .35}

    def peak(y, r):  # every file at the same peak (.8), as render.write_wav
        return y / max(1e-9, abs(y).max()) * .8, r

    def synth(b):
        return peak(*R.synth(b))

    conds = [
        ("録音（本人）", [peak(x[int(a * sr):int(b * sr)], sr) for a, b in CUTS]),
        ("ja-1.1.4（今のアプリ）", [synth(R.build(t, {})) for t in QUESTIONS]),
        ("前（提案の異音＋上昇のみ）", [synth(ja120.intermediate(t, model, f0=before)) for t in QUESTIONS]),
        ("ja-1.2.0", [synth(ja120.intermediate(t, model)) for t in QUESTIONS]),
    ]
    sents = [{"group": "talk", "text": t} for t in QUESTIONS]
    p = write_compare()(HERE / "out/question.compare.json", sents,
                        [{"name": n, "audio": audio} for n, audio in conds])
    print(p)


if __name__ == "__main__":
    main()
