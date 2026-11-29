"""Maps of the labelled parameter space (space.py).

    ./run.sh space_maps.py      -> results/space/*.png and results/space/summary.md

map-<vowel>-ia<IA>-pca<PCA>.png : rows = lung pressure, columns = F0; each cell TA (x) x LCA (y),
                                   colour = label.
grad-<vowel>-ia<IA>-pca<PCA>.png: as map-*, with chest and falsetto as one scale (space.chestness);
                                   circles = the chest paths P1, P2 where their IA and pressure match.
gradf0-<vowel>-ia<IA>-pca<PCA>.png: chestness along F0: rows = pressure, columns = TA, panel F0 x LCA.
All panels draw every measured point of the slice (grid and refined) as nearest-point cells.
comp-*.png                      : share of chest (no break) over two axes, all other axes pooled;
                                   a diagonal ridge = the two axes compensate each other.
"""
import sys
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap, LinearSegmentedColormap
from scipy.spatial import cKDTree
import space as S

HERE = Path(__file__).resolve().parent
RES = HERE / "results/space"
COL = dict(off="#c8c8c8", **{"break": "#d62728"}, breathy="#9ecae1", falsetto="#9467bd", chest="#ff9f1c")
CMAP = ListedColormap([COL[l] for l in S.LABELS])


# axis ranges of the panels: half a coarse step beyond the outer grid values
RANGE = dict(ta=(.2, .8), lca=(.1, .7), f0=(np.log(150) - .08, np.log(460) + .08))
GRAD = LinearSegmentedColormap.from_list("register", [COL["falsetto"], "#f2f2f2", COL["chest"]])
# chest paths drawn on the maps: (pressure, LCA, IA, PCA, TA)
MARKS = {"P1": (1100, .65, .684, 0, .455), "P2": (700, .55, .8, 0, .35)}
RES_PX = 90                       # raster cells per panel side


def coord(d, a, i=None):
    v = d[a] if i is None else d[a][i]
    return np.log(v) if a == "f0" else v


def colours(lab, ch, graded):
    rgb = np.array([matplotlib.colors.to_rgb(COL[l]) for l in lab]) if len(lab) else np.zeros((0, 3))
    if graded:
        reg = np.isin(lab, ["chest", "falsetto"])
        rgb[reg] = GRAD(ch[reg])[:, :3]
    return rgb


def panel(ax, d, lab, ch, sel, x, y, graded):
    """Every measured point of the slice (grid and refined), as nearest-point cells."""
    idx = np.flatnonzero(sel)
    (x0, x1), (y0, y1) = RANGE[x], RANGE[y]
    img = np.ones((RES_PX, RES_PX, 3))
    if len(idx):
        px = (coord(d, x)[idx] - x0) / (x1 - x0)
        py = (coord(d, y)[idx] - y0) / (y1 - y0)
        tree = cKDTree(np.c_[px, py])
        gx, gy = np.meshgrid((np.arange(RES_PX) + .5) / RES_PX, (np.arange(RES_PX) + .5) / RES_PX)
        dist, nn = tree.query(np.c_[gx.ravel(), gy.ravel()])
        img = colours(lab[idx], ch[idx], graded)[nn].reshape(RES_PX, RES_PX, 3)
        img[(dist > .2).reshape(RES_PX, RES_PX)] = 1.0
    ax.imshow(img, origin="lower", extent=(x0, x1, y0, y1), aspect="auto", interpolation="nearest")
    if x == "f0":
        ticks = [150, 200, 250, 300, 400]
        ax.set_xticks(np.log(ticks), [str(v) for v in ticks], fontsize=6)
    else:
        ax.set_xticks(GRID_AX[x], [f"{v:g}" for v in GRID_AX[x]], fontsize=6, rotation=90)
    ax.set_yticks(GRID_AX[y], [f"{v:g}" for v in GRID_AX[y]], fontsize=6)
    return len(idx)


GRID_AX = dict(ta=S.TA, lca=S.LCA)


def legend(fig, graded):
    if graded:
        names = ["off", "break", "breathy"]
        sm = plt.cm.ScalarMappable(cmap=GRAD, norm=plt.Normalize(0, 1))
        cax = fig.add_axes((.35, .965, .25, .012))
        fig.colorbar(sm, cax=cax, orientation="horizontal", ticks=[0, .5, 1])
        cax.set_xticklabels(["falsetto", "threshold", "chest"], fontsize=8)
    else:
        names = S.LABELS
    handles = [plt.Rectangle((0, 0), 1, 1, color=COL[l]) for l in names]
    fig.legend(handles, names, loc="upper right", ncol=len(names), fontsize=9)


def mark(ax, x, y, p, ia, pca, ta=None):
    for name, (mp, ml, mi, mc, mt) in MARKS.items():
        if (mp, mi, mc) == (p, ia, pca) and (ta is None or ta == mt):
            if x == "ta":
                ax.plot(mt, ml, "o", mfc="none", mec="k", ms=9)
                ax.text(mt + .035, ml + .02, name, fontsize=7)
            else:
                ax.axhline(ml, color="k", lw=.8, ls=":")
                ax.text(RANGE["f0"][0] + .02, ml + .01, name, fontsize=7)


def ta_lca_map(d, lab, ch, vowel, ia, pca, graded):
    """Rows = lung pressure, columns = F0; each panel TA (x) x LCA (y)."""
    fig, axs = plt.subplots(len(S.P), len(S.F0), figsize=(2 * len(S.F0), 2 * len(S.P)), sharex=True, sharey=True)
    for r, p in enumerate(S.P[::-1]):
        for c, f0 in enumerate(S.F0):
            sel = (d["vowel"] == vowel) & (d["f0"] == f0) & (d["p"] == p) & (d["ia"] == ia) & (d["pca"] == pca)
            ax = axs[r, c]
            n = panel(ax, d, lab, ch, sel, "ta", "lca", graded)
            if graded:
                mark(ax, "ta", "lca", p, ia, pca)
            ax.text(.79, .11, str(n), fontsize=6, ha="right", va="bottom")
            if r == 0:
                ax.set_title(f"{f0:g} Hz", fontsize=9)
            if c == 0:
                ax.set_ylabel(f"{p} Pa\nLCA", fontsize=8)
            if r == len(S.P) - 1:
                ax.set_xlabel("TA", fontsize=8)
    legend(fig, graded)
    fig.suptitle(f"/{vowel}/  IA {ia:g}  PCA {pca:g}" + ("  (chestness)" if graded else "") + "   number = points",
                 y=.995, x=.02, ha="left", fontsize=10)
    fig.subplots_adjust(left=.05, right=.99, bottom=.07, top=.9, wspace=.08, hspace=.12)
    fig.savefig(RES / f"{'grad' if graded else 'map'}-{vowel}-ia{ia:g}-pca{pca:g}.png", dpi=90)
    plt.close(fig)


def f0_lca_map(d, lab, ch, vowel, ia, pca):
    """Chestness along F0: rows = lung pressure, columns = TA; each panel F0 (x, log) x LCA (y)."""
    fig, axs = plt.subplots(len(S.P), len(S.TA), figsize=(2.4 * len(S.TA), 2 * len(S.P)), sharex=True, sharey=True)
    for r, p in enumerate(S.P[::-1]):
        for c, ta in enumerate(S.TA):
            sel = (d["vowel"] == vowel) & (d["ta"] == ta) & (d["p"] == p) & (d["ia"] == ia) & (d["pca"] == pca)
            ax = axs[r, c]
            n = panel(ax, d, lab, ch, sel, "f0", "lca", True)
            mark(ax, "f0", "lca", p, ia, pca, ta)
            ax.text(RANGE["f0"][1] - .02, .11, str(n), fontsize=6, ha="right", va="bottom")
            if r == 0:
                ax.set_title(f"TA {ta:g}", fontsize=9)
            if c == 0:
                ax.set_ylabel(f"{p} Pa\nLCA", fontsize=8)
            if r == len(S.P) - 1:
                ax.set_xlabel("F0 Hz", fontsize=8)
    legend(fig, True)
    fig.suptitle(f"/{vowel}/  IA {ia:g}  PCA {pca:g}  (chestness along F0)   number = points",
                 y=.995, x=.02, ha="left", fontsize=10)
    fig.subplots_adjust(left=.05, right=.99, bottom=.07, top=.9, wspace=.08, hspace=.12)
    fig.savefig(RES / f"gradf0-{vowel}-ia{ia:g}-pca{pca:g}.png", dpi=90)
    plt.close(fig)

def share(d, lab, x, y, xs, ys, what="chest", sel=None):
    sel = np.ones(len(lab), bool) if sel is None else sel
    g = np.full((len(ys), len(xs)), np.nan)
    for a, xv in enumerate(xs):
        for b, yv in enumerate(ys):
            m = sel & (d[x] == xv) & (d[y] == yv)
            if m.any():
                g[b, a] = np.mean(lab[m] == what)
    return g


def comp_map(d, lab, x, y, name):
    axes = dict(f0=S.F0, p=S.P, lca=S.LCA, ia=S.IA, pca=S.PCA, ta=S.TA)
    fig, axs = plt.subplots(1, 3, figsize=(12, 3.6))
    for ax, what in zip(axs, ["chest", "break", "breathy"]):
        g = share(d, lab, x, y, axes[x], axes[y], what)
        im = ax.imshow(g, origin="lower", cmap="magma", vmin=0, vmax=1, aspect="auto")
        ax.set_xticks(range(len(axes[x])), [f"{v:g}" for v in axes[x]], fontsize=7)
        ax.set_yticks(range(len(axes[y])), [f"{v:g}" for v in axes[y]], fontsize=7)
        ax.set_xlabel(x)
        ax.set_ylabel(y)
        ax.set_title(f"share {what}")
        for b in range(g.shape[0]):
            for a in range(g.shape[1]):
                ax.text(a, b, f"{g[b, a] * 100:.0f}", ha="center", va="center", fontsize=6,
                        color="w" if g[b, a] < .6 else "k")
    fig.colorbar(im, ax=axs, shrink=.8)
    fig.savefig(RES / f"comp-{name}.png", dpi=90)
    plt.close(fig)


def main():
    RES.mkdir(parents=True, exist_ok=True)
    d = S.load()                   # grid and refined points; the share tables (comp-*) use the grid only
    lab = S.label(d)
    ch = S.chestness(d)
    for v in S.VOWELS:
        for ia in (.684, .80):
            ta_lca_map(d, lab, ch, v, ia, 0, False)
            ta_lca_map(d, lab, ch, v, ia, 0, True)
            f0_lca_map(d, lab, ch, v, ia, 0)
    for ia in (.52,):
        for v in S.VOWELS:
            ta_lca_map(d, lab, ch, v, ia, 0, False)
    ta_lca_map(d, lab, ch, "a", .684, .05, False)
    from space_paths import on_grid
    g = on_grid(d)
    gl = S.label(g)
    for x, y in [("f0", "p"), ("p", "lca"), ("pca", "lca"), ("ta", "lca"), ("ia", "lca"), ("f0", "ta")]:
        comp_map(g, gl, x, y, f"{x}-{y}")
    print(len(lab), "points")


if __name__ == "__main__":
    main()
