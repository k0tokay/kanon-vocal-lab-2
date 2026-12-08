"""Register map from a register tree (space_tree.py --range reg or regp): F0, LCA and TA free; IA .684
and PCA 0 fixed; pressure 900 Pa (reg) or following F0 (regp).

    python3 space_tree_reg.py [reg|regp]   -> build/space_tree-<range>/reg-maps.png and a table per F0

Rows: vowels /a/ /i/ /u/. Columns: F0. Each panel is LCA x TA. A pixel's colour mixes the labels of the
box that holds it by their shares among the box's measured points; the voiced share (chest + falsetto)
is coloured by c from the box's linear model (red: chest, c = 1; blue: falsetto, c = 0; the mix between).
White contours: c = .25, .5, .75 (the mixed voice lies between .25 and .75).
"""
import sys
import numpy as np
import pandas as pd
import space_tree as T

COLORS = dict(chest="#c8553d", falsetto="#3d7ec8", breathy="#8fb35a", brk="#3a3a3a", off="#cccccc")


def rgb(c):
    return np.array([int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)])

F0S = [150, 200, 250, 300, 350, 420, 500]


def main():
    name = sys.argv[1] if len(sys.argv) > 1 else "regp"
    T.use_range(name)
    d = pd.read_csv(T.OUT / "leaves.csv")
    f0lo, f0hi = np.log(d.f0_lo / T.LO["f0"]), np.log(d.f0_hi / T.LO["f0"])
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    n = 140
    lcas = np.linspace(T.LO["lca"], T.HI["lca"], n)
    tas = np.linspace(T.LO["ta"], T.HI["ta"], n)
    L, A = np.meshgrid(lcas, tas)
    wl, wt = T.HI["lca"] - T.LO["lca"], T.HI["ta"] - T.LO["ta"]
    col = {k: rgb(v) for k, v in COLORS.items()}
    fig, axs = plt.subplots(len(T.VOWELS), len(F0S), figsize=(2.6 * len(F0S), 2.6 * len(T.VOWELS)),
                            sharex=True, sharey=True)
    print("share of the LCA x TA plane (by the label shares of the boxes; mix: voiced with .25 < c < .75)")
    print("vowel F0     chest falsetto  breathy    break      off      mix")
    for r, v in enumerate(T.VOWELS):
        sv = (d.vowel == v).to_numpy()
        dv, lo_f, hi_f = d[sv], f0lo[sv].to_numpy(), f0hi[sv].to_numpy()
        for k, f0 in enumerate(F0S):
            x = np.log(f0 / T.LO["f0"])
            s = dv[(lo_f <= x + 1e-9) & (x <= hi_f + 1e-9)]
            img = np.ones((n, n, 3))
            cimg = np.full((n, n), np.nan)
            share = np.zeros((n, n, 5))
            for _, b in s.iterrows():
                m = (L >= b.lca_lo - 1e-9) & (L <= b.lca_hi + 1e-9) & (A >= b.ta_lo - 1e-9) & (A <= b.ta_hi + 1e-9)
                c = b.c + b.dc_dlca * (L[m] - b.lca) / wl + b.dc_dta * (A[m] - b.ta) / wt
                c = np.clip(c, 0, 1)
                vo = b.share_chest + b.share_falsetto
                px = (vo * (c[:, None] * col["chest"] + (1 - c[:, None]) * col["falsetto"])
                      + b.share_breathy * col["breathy"] + b.share_break * col["brk"] + b.share_off * col["off"])
                img[m] = px
                cimg[m] = np.where(vo > .5, c, np.nan)
                share[m] = [b.share_chest, b.share_falsetto, b.share_breathy, b.share_break, b.share_off]
            ax = axs[r, k]
            ax.imshow(img, origin="lower", extent=[lcas[0], lcas[-1], tas[0], tas[-1]], aspect="auto",
                      interpolation="nearest")
            if np.isfinite(cimg).any():
                ax.contour(L, A, np.nan_to_num(cimg, nan=-1), levels=[.25, .5, .75], colors="w", linewidths=.6)
            ax.plot(.65, .40, "k*", ms=7)
            if r == 0:
                p = T.real(np.array([x / np.log(T.HI["f0"] / T.LO["f0"]), 0, 0, 0, 0, 0]))[1]
                ax.set_title(f"F0 {f0} Hz, {p} Pa", fontsize=9)
            if k == 0:
                ax.set_ylabel(f"/{v}/\nTA")
            if r == len(T.VOWELS) - 1:
                ax.set_xlabel("LCA")
            sh = share.reshape(-1, 5).mean(0) * 100
            mix = np.mean((cimg > .25) & (cimg < .75)) * 100
            print(f"/{v}/  {f0:4d}  " + " ".join(f"{x:7.0f}%" for x in sh) + f" {mix:7.0f}%")
    handles = [plt.Rectangle((0, 0), 1, 1, color=c) for c in COLORS.values()]
    fig.legend(handles, ["chest (c = 1)", "falsetto (c = 0)", "breathy", "break", "off"], loc="upper center",
               ncol=5, frameon=False)
    fig.suptitle(f"IA .684, PCA 0 (star: P3; white: c = .25, .5, .75)", y=.01, fontsize=9)
    fig.tight_layout(rect=(0, .02, 1, .95))
    fig.savefig(T.OUT / "reg-maps.png", dpi=100)
    print(T.OUT / "reg-maps.png")


if __name__ == "__main__":
    main()
