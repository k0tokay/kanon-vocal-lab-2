"""Where does the TBCM voice flip? Per glottal cycle: measured F0 against the target, the
contact quotient (fraction of the cycle with the folds in contact), the minimum and AC of the
flow, the strain and TA.

    ./run.sh flips.py glide [speaker]        slow F0 glides on steady vowels
    ./run.sh flips.py sentences [speaker]    the diag sentences (rule F0), cycle tables

A flip shows as a jump of the contact quotient (towards 0: no contact, falsetto-like) or of
the measured F0 away from the target within a few cycles.
"""
import sys, re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np
import diag

FS = diag.FS


def cycles(L, a=0.0, b=None, win=.02, hop=.01):
    """One row per 20 ms window (hop 10 ms): the model's own F0 measure (lower-mass crossings),
    the contact quotient (fraction of samples with contact), AC and minimum of the flow."""
    end = b or len(L["flow"]) / FS
    rows = []
    for t in np.arange(a, end - win, hop):
        sl = slice(int(t * FS), int((t + win) * FS))
        fl = L["flow"][sl]
        mf = L["measured_f0"][sl]
        rows.append(dict(t=t, f0=np.median(mf) if np.all(mf > 0) else 0.0, target=np.mean(L["f0"][sl]),
                         cq=np.mean(L["contact"][sl] > 1e-4), ac=np.ptp(fl), dc=fl.min(),
                         strain=np.mean(L["strain"][sl]), ta=np.mean(L["ta"][sl]),
                         natural=np.mean(L["natural_f0"][sl]), pressure=np.mean(L["pressure"][sl]),
                         voiced=np.mean(mf > 0)))
    return rows


def glide_ges(vowel, f_lo, f_hi, speaker, dur=3.0, name="glide"):
    """Up then down: f_lo -> f_hi over dur/2, back over dur/2 (the f0 tier in st re 1 Hz)."""
    g = diag.steady(vowel, f_lo, dict(name=name), speaker)
    t = g.read_text()
    st = lambda f: 12 * np.log2(f)                                  # noqa: E731
    half = dur / 2
    slope = (st(f_hi) - st(f_lo)) / half
    f0 = (f'<gesture value="{st(f_lo):.6f}" slope="0.000000" duration_s="0.150000" time_constant_s="0.005000" neutral="0" />'
          f'<gesture value="{st(f_lo):.6f}" slope="{slope:.6f}" duration_s="{half:.6f}" time_constant_s="0.005000" neutral="0" />'
          f'<gesture value="{st(f_hi):.6f}" slope="{-slope:.6f}" duration_s="{half:.6f}" time_constant_s="0.005000" neutral="0" />'
          f'<gesture value="{st(f_lo):.6f}" slope="0.000000" duration_s="0.200000" time_constant_s="0.005000" neutral="0" />')
    t = re.sub(r'(<gesture_sequence type="f0-gestures" unit="st">).*?(</gesture_sequence>)', r"\g<1>" + f0 + r"\g<2>", t, flags=re.S)
    total = .15 + dur + .2
    # vowel, glottis and pressure long enough
    t = re.sub(r'(<gesture_sequence type="vowel-gestures"[^>]*>)(.*?)(</gesture_sequence>)',
               lambda m: m.group(1) + f'<gesture value="{vowel}" slope="0.000000" duration_s="{total:.6f}" time_constant_s="0.010000" neutral="0" />' + m.group(3), t, flags=re.S)
    t = re.sub(r'(<gesture_sequence type="glottal-shape-gestures"[^>]*>)(.*?)(</gesture_sequence>)',
               lambda m: m.group(1) + f'<gesture value="modal" slope="0.000000" duration_s="{total:.6f}" time_constant_s="0.010000" neutral="0" />' + m.group(3), t, flags=re.S)
    t = re.sub(r'(<gesture_sequence type="lung-pressure-gestures"[^>]*>)(.*?)(</gesture_sequence>)',
               lambda m: m.group(1) + '<gesture value="0.000000" slope="0.000000" duration_s="0.050000" time_constant_s="0.020000" neutral="0" />'
               f'<gesture value="8000.000000" slope="0.000000" duration_s="{total - .05:.6f}" time_constant_s="0.010000" neutral="0" />' + m.group(3), t, flags=re.S)
    out = g.with_name(f"glide-{vowel}-{f_lo}-{f_hi}.ges")
    out.write_text(t)
    return out, .15, .15 + dur


def summarize(rows, step=10):
    """Bins of the target F0 (Hz); returns lines."""
    out = []
    for r in rows[::step]:
        if r["f0"] <= 0:
            continue
        out.append(f"{r['t']:6.3f} {r['target']:6.1f} {r['f0']:6.1f} {12*np.log2(r['f0']/r['target']):+5.2f}st "
                   f"cq {r['cq']:.2f} ac {r['ac']:6.0f} dc {r['dc']:5.0f} strain {r['strain']:+.3f} nat {r['natural']:6.1f}")
    return out


def jumps(rows, cq_jump=.15, st_jump=1.0):
    """Windows where the contact quotient or the F0 error changes abruptly (within 30 ms)."""
    out = []
    for k in range(3, len(rows)):
        a, b = rows[k - 3], rows[k]
        if a["f0"] <= 0 or b["f0"] <= 0:
            continue
        e_a, e_b = 12 * np.log2(a["f0"] / a["target"]), 12 * np.log2(b["f0"] / b["target"])
        if abs(b["cq"] - a["cq"]) > cq_jump or abs(e_b - e_a) > st_jump:
            out.append((b["t"], b["target"], a["cq"], b["cq"], e_a, e_b))
    return out


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "glide"
    speaker = Path(sys.argv[2]) if len(sys.argv) > 2 else diag.SPEAKER
    if mode == "glide":
        jobs = [(v, lo, hi) for v in ("a", "i") for lo, hi in ((150, 600),)]
        with ThreadPoolExecutor(4) as ex:
            def one(j):
                g, a, b = glide_ges(*j, speaker, name="glide-" + speaker.stem)
                return j, cycles(diag.probe(g, g.with_suffix(".f32"), speaker), a, b)
            for j, rows in ex.map(one, jobs):
                print(f"\n== glide /{j[0]}/ {j[1]}-{j[2]} Hz ({speaker.stem})")
                print("\n".join(summarize(rows, 5)))
                for t, f, ca, cb, ea, eb in jumps(rows):
                    print(f"  JUMP t {t:.3f} target {f:.0f} Hz: cq {ca:.2f} -> {cb:.2f}, err {ea:+.2f} -> {eb:+.2f} st")
    else:
        variant = sys.argv[3] if len(sys.argv) > 3 else "base"
        for key in diag.SENTENCES:
            L = diag.load(diag.OUT / variant / f"{key}.f32")
            seg = diag.read_seg(diag.OUT / variant / f"{key}.seg")
            print(f"\n== {key} ({variant}): vowels, 20 ms windows inside (edges 25 ms left out)")
            for k, (name, t0, t1) in enumerate(seg):
                if name not in ("a", "i", "M", "e", "o") or t1 - t0 < .07:
                    continue
                rows = cycles(L, t0 + .025, t1 - .025, hop=.005)
                if not rows:
                    continue
                e = np.array([12 * np.log2(r["f0"] / r["target"]) if r["f0"] > 0 else np.nan for r in rows])
                cq = np.array([r["cq"] for r in rows]); ac = np.array([r["ac"] for r in rows])
                prev = seg[k - 1][0] if k else ""
                flag = "  <- unstable" if (np.nanmax(abs(e)) > 1 or cq.min() < .1 or np.isnan(e).any()) else ""
                print(f"  {prev:>3}+{name:<2} {t0:5.2f}-{t1:5.2f} target {rows[0]['target']:4.0f}-{rows[-1]['target']:4.0f} Hz "
                      f"err {np.nanmin(e):+5.2f}..{np.nanmax(e):+5.2f} st  cq {cq.min():.2f}..{cq.max():.2f}  "
                      f"ac {ac.min():4.0f}..{ac.max():4.0f}{flag}")


if __name__ == "__main__":
    main()


# ---------------------------------------------------------------- tables over F0

BINS = np.arange(150, 601, 25)


def with_pressure(ges, k, ref_hz=220.0, p0=8000.0):
    """Lung pressure p0 (F0/ref)^k along the glide (piecewise, 20 ms steps)."""
    import variants
    if k:
        variants.edit_xml(variants.pressure_follows_f0(k, ref_hz))(ges, None)
    return ges


def glide_table(vowels=("a", "i", "u", "e", "o"), speaker=diag.SPEAKER, k=0.0, tag="", lo=150, hi=600, static=()):
    """Up-sweep only. Per F0 bin: median error (st), spread of the error, AC of the flow."""
    made = {}
    for v in vowels:                       # the API is not thread safe: scores one by one
        g, a, b = glide_ges(v, lo, hi, speaker, name=f"glide-{speaker.stem}{tag}")
        made[v] = (with_pressure(g, k), a, b)

    def one(v):
        g, a, b = made[v]
        return v, cycles(diag.probe(g, g.with_suffix(".f32"), speaker, static), a, a + (b - a) / 2)
    with ThreadPoolExecutor(5) as ex:
        res = dict(ex.map(one, vowels))
    out = {}
    for v, rows in res.items():
        for c in BINS:
            r = [x for x in rows if abs(x["target"] - c) < 12.5]
            if not r:
                continue
            e = np.array([12 * np.log2(x["f0"] / x["target"]) if x["f0"] > 0 else -24 for x in r])
            out[(v, c)] = dict(err=float(np.median(e)), spread=float(np.ptp(e)),
                               ac=float(np.median([x["ac"] for x in r])), cq=float(np.median([x["cq"] for x in r])))
    return out


def print_table(out, vowels, title):
    print(f"\n== {title}: median F0 error (st) / AC of the flow; * = unstable (error spread > 1 st or |error| > .5)")
    print("F0  " + "".join(f"{v:>14}" for v in vowels))
    for c in BINS:
        cells = []
        for v in vowels:
            d = out.get((v, c))
            if d is None:
                cells.append(" " * 14)
                continue
            bad = "*" if d["spread"] > 1 or abs(d["err"]) > .5 else " "
            cells.append(f"{d['err']:+6.2f}/{d['ac']:5.0f}{bad} ")
        print(f"{c:<4}" + "".join(cells))


# ---------------------------------------------------------------- learned F0, more sentences

MORE = {
    "tenki": "今日はいい天気ですね。",
    "ame": "雨が降っていますが、私は傘を持っていません。",
    "kanon": "私の名前は嘉音です。よろしくお願いします。",
    "iku": "明日、一緒に行きませんか？",
    "suki": "えっ、本当にそれが好きなの？",
    "hikui": "いいえ、違います。",
    "sugoi": "すごい！きれいな月が見えるよ！",
}


def render_learned(key, speaker=diag.SPEAKER, tag="learned"):
    stem = diag.OUT / f"{tag}-{speaker.stem}" / key
    stem.parent.mkdir(parents=True, exist_ok=True)
    diag.accent.render(MORE[key], stem, speaker=speaker, f0_model="auto")
    return stem


def vowel_report(L, seg, label):
    print(f"\n== {label}")
    bad = 0
    for k, (name, t0, t1) in enumerate(seg):
        if name not in ("a", "i", "M", "e", "o") or t1 - t0 < .06:
            continue
        rows = cycles(L, t0 + .02, t1 - .02, hop=.005)
        if not rows:
            continue
        e = np.array([12 * np.log2(r["f0"] / r["target"]) if r["f0"] > 0 else np.nan for r in rows])
        cq = np.array([r["cq"] for r in rows]); ac = np.array([r["ac"] for r in rows])
        prev = seg[k - 1][0] if k else ""
        unstable = np.nanmax(abs(e)) > 1 or cq.min() < .1 or np.isnan(e).any()
        bad += unstable
        print(f"  {prev:>3}+{name:<2} {t0:5.2f}-{t1:5.2f} target {min(r['target'] for r in rows):4.0f}-{max(r['target'] for r in rows):4.0f} Hz "
              f"err {np.nanmin(e):+5.2f}..{np.nanmax(e):+5.2f} st  cq {cq.min():.2f}..{cq.max():.2f}  "
              f"ac {ac.min():4.0f}..{ac.max():4.0f}{'  <- unstable' if unstable else ''}")
    return bad


def learned(speaker=diag.SPEAKER, keys=tuple(MORE), tag="learned", edit=None):
    stems = []
    for k in keys:
        st = render_learned(k, speaker, tag)
        if edit:
            edit(st.with_suffix(".ges"))
        stems.append(st)
    with ThreadPoolExecutor(7) as ex:
        logs = list(ex.map(lambda s: diag.probe(s.with_suffix(".ges"), s.with_suffix(".f32"), speaker), stems))
    return sum(vowel_report(L, diag.read_seg(s.with_suffix(".seg")), f"{s.stem} ({tag})") for s, L in zip(stems, logs))
