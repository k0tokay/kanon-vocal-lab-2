"""Maps of the labelled parameter space (space.py).

    ./run.sh space_maps.py      -> results/space/*.png and results/space/summary.md

map-<vowel>-ia<IA>-pca<PCA>.png : rows = lung pressure, columns = F0; each cell TA (x) x LCA (y),
                                   colour = label.
grad-<vowel>-ia<IA>-pca<PCA>.png: as map-*, with chest and falsetto as one scale (space.chestness);
                                   circles = the chest paths P1, P2 where their IA and pressure match.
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
import space as S

HERE = Path(__file__).resolve().parent
RES = HERE / "results/space"
COL = dict(off="#c8c8c8", **{"break": "#d62728"}, breathy="#9ecae1", falsetto="#9467bd", chest="#ff9f1c")
CMAP = ListedColormap([COL[l] for l in S.LABELS])


def grid(d, lab, sel, x="ta", y="lca", xs=S.TA, ys=S.LCA):
    g = np.full((len(ys), len(xs)), np.nan)
    for i in np.flatnonzero(sel):
        if d[x][i] in xs and d[y][i] in ys:
            g[ys.index(d[y][i]), xs.index(d[x][i])] = S.LABELS.index(lab[i])
    return g


def label_map(d, lab, vowel, ia, pca):
    fig, axs = plt.subplots(len(S.P), len(S.F0), figsize=(2 * len(S.F0), 2 * len(S.P)), sharex=True, sharey=True)
    for r, p in enumerate(S.P[::-1]):
        for c, f0 in enumerate(S.F0):
            sel = (d["vowel"] == vowel) & (d["f0"] == f0) & (d["p"] == p) & (d["ia"] == ia) & (d["pca"] == pca)
            ax = axs[r, c]
            ax.imshow(grid(d, lab, sel), origin="lower", cmap=CMAP, vmin=-.5, vmax=len(S.LABELS) - .5,
                      extent=(-.5, len(S.TA) - .5, -.5, len(S.LCA) - .5))
            ax.set_xticks(range(len(S.TA)), [f"{t:g}" for t in S.TA], fontsize=6, rotation=90)
            ax.set_yticks(range(len(S.LCA)), [f"{t:g}" for t in S.LCA], fontsize=6)
            if r == 0:
                ax.set_title(f"{f0:g} Hz", fontsize=9)
            if c == 0:
                ax.set_ylabel(f"{p} Pa\nLCA", fontsize=8)
            if r == len(S.P) - 1:
                ax.set_xlabel("TA", fontsize=8)
    handles = [plt.Rectangle((0, 0), 1, 1, color=COL[l]) for l in S.LABELS]
    fig.legend(handles, S.LABELS, loc="upper center", ncol=len(S.LABELS), fontsize=9)
    fig.suptitle(f"/{vowel}/  IA {ia:g}  PCA {pca:g}", y=.995, x=.02, ha="left", fontsize=10)
    fig.tight_layout(rect=(0, 0, 1, .96))
    fig.savefig(RES / f"map-{vowel}-ia{ia:g}-pca{pca:g}.png", dpi=90)
    plt.close(fig)


GRAD = LinearSegmentedColormap.from_list("register", [COL["falsetto"], "#f2f2f2", COL["chest"]])
# chest paths drawn on the maps: (pressure, LCA, IA, PCA, TA)
MARKS = {"P1": (1100, .65, .684, 0, .455), "P2": (700, .55, .8, 0, .35)}


def grad_map(d, lab, ch, vowel, ia, pca):
    """As label_map, but chest and falsetto as one scale of chestness (0 falsetto .. 1 chest);
    the other labels keep their colours."""
    fig, axs = plt.subplots(len(S.P), len(S.F0), figsize=(2 * len(S.F0), 2 * len(S.P)), sharex=True, sharey=True)
    for r, p in enumerate(S.P[::-1]):
        for c, f0 in enumerate(S.F0):
            sel = (d["vowel"] == vowel) & (d["f0"] == f0) & (d["p"] == p) & (d["ia"] == ia) & (d["pca"] == pca)
            rgb = np.ones((len(S.LCA), len(S.TA), 3))
            for i in np.flatnonzero(sel):
                y, x = S.LCA.index(d["lca"][i]), S.TA.index(d["ta"][i])
                if lab[i] in ("chest", "falsetto"):
                    rgb[y, x] = GRAD(ch[i])[:3]
                else:
                    rgb[y, x] = matplotlib.colors.to_rgb(COL[lab[i]])
            ax = axs[r, c]
            ax.imshow(rgb, origin="lower", extent=(-.5, len(S.TA) - .5, -.5, len(S.LCA) - .5))
            for name, (mp, ml, mi, mc, mt) in MARKS.items():
                if (mp, mi, mc) == (p, ia, pca):
                    ax.plot(S.TA.index(mt), S.LCA.index(ml), "o", mfc="none", mec="k", ms=9)
                    ax.text(S.TA.index(mt) + .35, S.LCA.index(ml) + .2, name, fontsize=7)
            ax.set_xticks(range(len(S.TA)), [f"{t:g}" for t in S.TA], fontsize=6, rotation=90)
            ax.set_yticks(range(len(S.LCA)), [f"{t:g}" for t in S.LCA], fontsize=6)
            if r == 0:
                ax.set_title(f"{f0:g} Hz", fontsize=9)
            if c == 0:
                ax.set_ylabel(f"{p} Pa\nLCA", fontsize=8)
            if r == len(S.P) - 1:
                ax.set_xlabel("TA", fontsize=8)
    handles = [plt.Rectangle((0, 0), 1, 1, color=COL[l]) for l in ("off", "break", "breathy")]
    fig.legend(handles, ["off", "break", "breathy"], loc="upper right", ncol=3, fontsize=9)
    sm = plt.cm.ScalarMappable(cmap=GRAD, norm=plt.Normalize(0, 1))
    cax = fig.add_axes((.35, .965, .25, .012))
    fig.colorbar(sm, cax=cax, orientation="horizontal", ticks=[0, .5, 1])
    cax.set_xticklabels(["falsetto", "threshold", "chest"], fontsize=8)
    fig.suptitle(f"/{vowel}/  IA {ia:g}  PCA {pca:g}  (chestness)", y=.995, x=.02, ha="left", fontsize=10)
    fig.tight_layout(rect=(0, 0, 1, .95))
    fig.savefig(RES / f"grad-{vowel}-ia{ia:g}-pca{pca:g}.png", dpi=90)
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
    from space_paths import on_grid
    d = on_grid(S.load())          # the fine points (off the grid) are not drawn
    lab = S.label(d)
    for v in S.VOWELS:
        label_map(d, lab, v, .684, 0)
    for ia in (.52, .80):
        for v in S.VOWELS:
            label_map(d, lab, v, ia, 0)
    label_map(d, lab, "a", .684, .05)
    ch = S.chestness(d)
    for v in S.VOWELS:
        for ia in (.684, .80):
            grad_map(d, lab, ch, v, ia, 0)
    for x, y in [("f0", "p"), ("p", "lca"), ("pca", "lca"), ("ta", "lca"), ("ia", "lca"), ("f0", "ta")]:
        comp_map(d, lab, x, y, f"{x}-{y}")
    print(len(lab), "points")


if __name__ == "__main__":
    main()
