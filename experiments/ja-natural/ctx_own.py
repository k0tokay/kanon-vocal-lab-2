"""Our own sentences with the contexts the five corpus sentences lack (z, j, r after N; N before vowels),
measured by context as jvs_allophones.py, for ja-1.1.4 and some rules.

    build-mac/py.sh experiments/ja-natural/ctx_own.py      -> results/ctx-own.json
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from compare_allo import synth16      # noqa: E402
from jvs_allophones import measure_utt, summarise  # noqa: E402

TEXTS = ["全然、漢字が読めない。", "全力で、新緑の山を走る。", "三時に、婚約の連絡があった。",
         "単位の原因を、本音で話す。", "金曜に、反応を見る。", "残念ながら、象は全部ずっと座っていた。"]
CONDITIONS = {"v1.1.4": {}, "z_affricate": {"z_affricate": True}, "r_initial": {"r_initial": True},
              "N_place": {"N_place": True}, "N_place+M": {"N_place": True, "N_vowel": "M"}}

if __name__ == "__main__":
    out = {}
    for name, allo in CONDITIONS.items():
        rows = []
        for t in TEXTS:
            rows += measure_utt(*synth16(t, allo))
        out[name] = summarise(rows)
    (HERE / "results/ctx-own.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    J = json.loads((HERE / "results/jvs-allophones.json").read_text())
    for c in ["z|N", "j|N", "r|N", "r|V", "z|V", "N|V", "N|s-h-y-w", "N|tdnr"]:
        ks = ["N_dip_500_4k", "N_low"] if c[0] == "N" else ["closure_ms", "dip_mid", "voice_min", "lenited"]
        print(c, "JVS", {k: round(J[c][k][0], 1) for k in ks if k in J[c]})
        for n, v in out.items():
            if c in v:
                print(f"   {n:12s}", {k: round(v[c][k][0], 1) for k in ks if k in v[c]}, "n", v[c]["dur_ms"][1])
