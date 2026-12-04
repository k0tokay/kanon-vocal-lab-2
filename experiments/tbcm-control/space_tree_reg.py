"""Register map from the "reg" tree (space_tree.py --range reg): F0, LCA and TA free; pressure 900 Pa,
IA .684 and PCA 0 fixed; boxes split only where the label changes.

    python3 space_tree_reg.py   -> build/space_tree-reg/reg-maps.png and a printed table per F0

Rows: vowels /a/ /i/ /u/. Columns: F0. Each panel is LCA x TA, coloured by the label at the centre of
the box that holds the pixel, with the box edges drawn.
"""
import numpy as np
import pandas as pd
import space_tree as T
from space_tree_report import COLORS

F0S = [150, 200, 250, 300, 350, 420, 500]


def main():
    T.use_range("reg")
    d = pd.read_csv(T.OUT / "leaves.csv")
    f0lo, f0hi = np.log(d.f0_lo / T.LO["f0"]), np.log(d.f0_hi / T.LO["f0"])
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    n = 140
    lcas = np.linspace(T.LO["lca"], T.HI["lca"], n)
    tas = np.linspace(T.LO["ta"], T.HI["ta"], n)
    L, A = np.meshgrid(lcas, tas)
    fig, axs = plt.subplots(len(T.VOWELS), len(F0S), figsize=(2.6 * len(F0S), 2.6 * len(T.VOWELS)),
                            sharex=True, sharey=True)
    print("share of the LCA x TA plane per label (box centre)")
    print("vowel F0   " + "  ".join(f"{k:>8}" for k in COLORS))
    for r, v in enumerate(T.VOWELS):
        dv = d[d.vowel == v]
        lo_f, hi_f = f0lo[d.vowel == v].to_numpy(), f0hi[d.vowel == v].to_numpy()
        for k, f0 in enumerate(F0S):
            x = np.log(f0 / T.LO["f0"])
            s = dv[(lo_f <= x + 1e-9) & (x <= hi_f + 1e-9)]
            img = np.ones((n, n, 3))
            cnt = dict.fromkeys(COLORS, 0)
            for _, b in s.iterrows():
                m = (L >= b.lca_lo - 1e-9) & (L <= b.lca_hi + 1e-9) & (A >= b.ta_lo - 1e-9) & (A <= b.ta_hi + 1e-9)
                lab = "brk" if b.label == "break" else b.label
                c = COLORS[lab]
                img[m] = [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]
                cnt[lab] += (b.lca_hi - b.lca_lo) * (b.ta_hi - b.ta_lo)
            ax = axs[r, k]
            ax.imshow(img, origin="lower", extent=[lcas[0], lcas[-1], tas[0], tas[-1]], aspect="auto",
                      interpolation="nearest")
            for _, b in s.iterrows():
                ax.plot([b.lca_lo, b.lca_hi, b.lca_hi, b.lca_lo, b.lca_lo],
                        [b.ta_lo, b.ta_lo, b.ta_hi, b.ta_hi, b.ta_lo], color="k", lw=.2, alpha=.3)
            ax.plot(.65, .40, "k*", ms=7)
            if r == 0:
                ax.set_title(f"F0 {f0} Hz")
            if k == 0:
                ax.set_ylabel(f"/{v}/\nTA")
            if r == len(T.VOWELS) - 1:
                ax.set_xlabel("LCA")
            tot = sum(cnt.values()) or 1
            print(f"/{v}/  {f0:4d}  " + "  ".join(f"{cnt[c] / tot * 100:7.0f}%" for c in COLORS))
    handles = [plt.Rectangle((0, 0), 1, 1, color=c) for c in COLORS.values()]
    fig.legend(handles, ["chest", "falsetto", "breathy", "break", "off"], loc="upper center", ncol=5, frameon=False)
    fig.suptitle("900 Pa, IA .684, PCA 0 (star: P3)", y=.01, fontsize=9)
    fig.tight_layout(rect=(0, .02, 1, .95))
    fig.savefig(T.OUT / "reg-maps.png", dpi=100)
    print(T.OUT / "reg-maps.png")


if __name__ == "__main__":
    main()
