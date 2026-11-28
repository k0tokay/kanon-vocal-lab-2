"""The consonant check (../consonant-articulation/compare.py) for glottal_control settings.

    ./run.sh compare_ctl.py name ...     names of ctl_eval.CANDS -> results/consonants/compare-ctl-<name>.json
"""
import shutil, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "consonant-articulation"))
import compare                          # noqa: E402
import ctl_eval, diag, glottal_control as gc   # noqa: E402

accent = compare.accent
_patch = accent.patch_score


def main(names):
    for n in names:
        c = ctl_eval.CANDS[n]

        def patch(ges, segments, c=c):
            _patch(ges, segments)
            t = Path(ges).read_text()
            Path(ges).write_text(gc.write_ges(t, gc.control(gc.read_ges(t), c["params"])))
        accent.patch_score = patch
        label = f"ctl-{n}"
        compare.main([f"{label}={c.get('speaker', diag.SPEAKER)}"])
        src = HERE.parent / "consonant-articulation/results" / f"compare-{label}.json"
        shutil.move(src, HERE / "results/consonants" / src.name)


if __name__ == "__main__":
    main(sys.argv[1:])
