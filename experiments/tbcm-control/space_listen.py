"""Points of each label to listen to, for tuning the label thresholds (space.TH) by ear.

    ./run.sh space_listen.py   -> space.compare.json, build/speakers/space/*.speaker,
                                  build/space/listen/*.wav, results/space/listen.md

Per label, three points whose label is the same on /a/, /i/ and /u/: the most typical one (nearest
the label's median of the measures) and the two nearest a threshold of that label (borderline).
Each becomes a compare condition: v1.4.1 with the high-level glottis whose modal shape has the
point's TA, LCA, IA and PCA, and whose lung pressure is the point's (the ratio to 800 Pa, fixed
fixed_ratio()), spoken at the point's F0 with range 0. Condition R is v1.4.1 at 220 Hz, range 0.
Conditions P1, P2 are the chest paths of space_paths.py (one setting chest at every F0 step on all
vowels) spoken with the learned F0, against R2 = v1.4.1 with the learned F0. The WAVs are the steady vowels of space_probe (1.2 s).
"""
import json, re, subprocess
from pathlib import Path
import numpy as np
import space as S
import make_high_level as H

HERE = Path(__file__).resolve().parent
SPK_DIR = HERE / "build/speakers/space"
WAV_DIR = S.OUT / "listen"
LUNG = 800.0                      # Pa, the lung pressure of the scores
SENTENCES = [("read", "あーーーーー"), ("read", "いーーーーー"), ("read", "うーーーーー"),
             ("read", "コーヒーを飲みながら、本を読むのが好きです。"),
             ("read", "明日の天気は、朝から雨になる見込みです。")]
# measure, threshold key and the side on which the label holds (+1: measure >= threshold)
BORDERS = {"off": [("ac", "ac_off", -1), ("voiced", "voiced_off", -1)],
           "break": [("alt", "alt_break", 1), ("shr", "shr_break", 1)],
           "breathy": [("dcmin", "dc_breathy", 1), ("hnr", "hnr_breathy", -1)],
           "falsetto": [("chestness", "chestness", -1), ("cqf", "cqf_chest", -1)],
           "chest": [("chestness", "chestness", 1), ("cqf", "cqf_chest", -1)]}
TH = dict(S.TH, chestness=0.5)
# (pressure Pa, LCA, IA, PCA, TA): chest at every F0 step, all vowels (space_paths.py)
PATHS = {"P1": (1100, .65, .684, 0, .455), "P2": (700, .55, .8, 0, .35),
         # between: P1 sounded lively, P2 pressed (user); the best of space_dense.MIDDLE
         "P3": (900, .65, .684, 0, .40)}
TYPICAL = ["cq", "cqf", "h1h2", "drop", "dcmin", "hnr", "alt", "shr", "level"]


def consistent(d, lab):
    """Index of the /a/ point for every point label that is the same on all three vowels."""
    by = {}
    for i in range(len(lab)):
        k = tuple(d[a][i] for a in S.AXES[1:])
        by.setdefault(k, {})[d["vowel"][i]] = i
    out = []
    for k, v in by.items():
        if len(v) == 3 and len({lab[j] for j in v.values()}) == 1:
            out.append(v["a"])
    return np.array(sorted(out), dtype=int)


def pick(d, lab):
    ok = consistent(d, lab)
    z = {m: (d[m] - np.median(d[m])) / (np.std(d[m]) + 1e-9) for m in TYPICAL}
    chosen = []
    for l in S.LABELS:
        idx = ok[lab[ok] == l]
        if len(idx) == 0:
            continue
        med = {m: np.median(z[m][idx]) for m in TYPICAL}
        dist = sum((z[m][idx] - med[m]) ** 2 for m in TYPICAL)
        picks = [("typical", idx[np.argmin(dist)])]
        for m, t, side in BORDERS[l]:
            margin = side * (d[m][idx] - TH[t])
            margin = np.where(margin >= 0, margin, np.inf) / (np.std(d[m]) + 1e-9)
            j = idx[np.argmin(margin)]
            if np.isfinite(margin.min()) and j not in [p for _, p in picks]:
                picks.append((f"near {m} {TH[t]:g}", j))
            if len(picks) == 3:
                break
        chosen += [(l, why, i) for why, i in picks]
    return chosen


def fixed_ratio(ratio):
    """Static values for a lung pressure ratio that does not depend on F0: (F0/ref)^4 is pinned
    at the min (ref 1000 Hz, ratio < 1) or the max (ref 50 Hz, ratio >= 1)."""
    if ratio < 1:
        return dict(pressure_f0_exponent=4.0, pressure_reference_f0=1000.0, pressure_min_ratio=ratio,
                    pressure_max_ratio=1.0, consonant_pressure_floor=0.0)
    return dict(pressure_f0_exponent=4.0, pressure_reference_f0=50.0, pressure_min_ratio=1.0,
                pressure_max_ratio=ratio, consonant_pressure_floor=0.0)


def speaker(d, i):
    text = H.make(fixed_ratio(d["p"][i] / LUNG))
    m = re.search(rf'<glottis_model type="{H.TYPE}".*?</glottis_model>', text, re.S)
    block = m.group(0)
    s = re.search(r'<shape name="modal">.*?</shape>', block, re.S)
    shape = s.group(0)
    for k, a in [(2, "lca"), (3, "ia"), (4, "pca"), (6, "ta")]:
        shape = re.sub(rf'(<control_param index="{k}" value=")[^"]*(")', rf"\g<1>{d[a][i]:.6f}\2", shape)
    block = block[:s.start()] + shape + block[s.end():]
    return text[:m.start()] + block + text[m.end():]


def condition(cid, path, f0):
    return {"id": cid, "speaker": str(path), "settings": {"f0": "learned", "rate": 1.0, "mean": float(f0), "range": 0.0}}


def main():
    from space_paths import on_grid
    d = on_grid(S.load())
    lab = S.label(d)
    d["chestness"] = S.chestness(d)
    chosen = pick(d, lab)
    SPK_DIR.mkdir(parents=True, exist_ok=True)
    WAV_DIR.mkdir(parents=True, exist_ok=True)
    conds = [condition("R", Path("../../speakers/fulkhisa-kanon/fulkhisa-kanon-v1-4-1.speaker"), 220)]
    rows, pts = [], []
    for n, (l, why, i) in enumerate(chosen):
        cid = "ABCDEFGHIJKLMNOPQSTUVWXYZ"[n]          # R is the reference
        p = SPK_DIR / f"{cid}.speaker"
        p.write_text(speaker(d, i))
        conds.append(condition(cid, p.relative_to(HERE), d["f0"][i]))
        rows.append((cid, l, why, i))
        for v in S.VOWELS:
            pts.append(f"{cid}-{v} {v} {d['f0'][i]} {d['p'][i]} {d['lca'][i]} {d['ia'][i]} {d['pca'][i]} {d['ta'][i]}\n")
    subprocess.run([str(HERE / "build/space_wav"), str(S.SPK), str(WAV_DIR), "1.2"], input="".join(pts),
                   text=True, check=True, capture_output=True)
    # chest paths in sentences, against v1.4.1, with the learned F0
    conds.append({"id": "R2", "speaker": "../../speakers/fulkhisa-kanon/fulkhisa-kanon-v1-4-1.speaker",
                  "settings": {"f0": "learned", "rate": 1.0, "mean": None, "range": 1.0}})
    for cid, (p, lca, ia, pca, ta) in PATHS.items():
        q = dict(p=[p], lca=[lca], ia=[ia], pca=[pca], ta=[ta])
        path = SPK_DIR / f"{cid}.speaker"
        path.write_text(speaker(q, 0))
        conds.append({"id": cid, "speaker": str(path.relative_to(HERE)),
                      "settings": {"f0": "learned", "rate": 1.0, "mean": None, "range": 1.0}})
        rows.append((cid, "chest path", "文(学習 F0)", None))
    sents, k = [], 0
    for g, t in SENTENCES:
        k += 1
        sents.append({"id": f"s{k}", "group": g, "text": t})
    (HERE / "space.compare.json").write_text(json.dumps(
        {"kind": "compare", "version": 1, "app": "noygcoelo-keln", "sentences": sents, "conditions": conds,
         "rounds": []}, ensure_ascii=False, indent=1) + "\n")
    with open(HERE / "results/space/listen.md", "w") as f:
        f.write("| 条件 | ラベル | 選び方 | F0 Hz | 肺圧 Pa | TA | LCA | IA | PCA | cq | cqf | H1−H2 | drop | DC | HNR | alt % | SHR | level |\n")
        f.write("|" + "---|" * 18 + "\n")
        f.write("| R, R2 | (v1.4.1) | 基準(R2 は文，学習 F0) | 220 | 800 | .455 | .359 | .684 | 0 |" + " |" * 9 + "\n")
        for cid, l, why, i in rows:
            if i is None:
                p, lca, ia, pca, ta = PATHS[cid]
                f.write(f"| {cid} | {l} | {why} | 学習 | {p} | {ta:g} | {lca:g} | {ia:g} | {pca:g} |" + " |" * 9 + "\n")
                continue
            f.write(f"| {cid} | {l} | {why} | {d['f0'][i]:g} | {d['p'][i]:g} | {d['ta'][i]:g} | {d['lca'][i]:g} | "
                    f"{d['ia'][i]:g} | {d['pca'][i]:g} | " + " | ".join(
                        f"{d[m][i]:.2f}" for m in ["cq", "cqf", "h1h2", "drop", "dcmin", "hnr", "alt", "shr", "level"]) + " |\n")
    print((HERE / "results/space/listen.md").read_text())


if __name__ == "__main__":
    main()
