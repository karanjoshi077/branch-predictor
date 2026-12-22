#!/usr/bin/env python3
"""Draws the report figures from results.json into figures/."""
import json, os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "figures")
os.makedirs(OUT, exist_ok=True)
R = json.load(open(os.path.join(HERE, "results.json")))

# validated categorical order (fixed): onebit, twobit, gshare, tournament, mine
COL = {"onebit": "#2a78d6", "twobit": "#eb6834", "gshare": "#1baf7a", "tournament": "#eda100", "mine": "#e87ba4"}
MARK = {"onebit": "o", "twobit": "s", "gshare": "^", "tournament": "D", "mine": "*"}
INK, INK2, GRID = "#1f1f1e", "#5c5b55", "#e4e3dd"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 8, "axes.edgecolor": INK2, "axes.labelcolor": INK,
                     "xtick.color": INK2, "ytick.color": INK2, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6, "legend.frameon": False})


def group(g):
    return sorted([r for r in R if r["group"] == g], key=lambda r: float(r["key"]) if str(r["key"]).replace(".", "").isdigit() else 0)


main = {r["key"]: r for r in R if r["group"] == "main"}

# Figure 1: accuracy vs storage (a) and vs history length (b)
fig, ax = plt.subplots(1, 2, figsize=(7.2, 2.6))
a = ax[0]
for name, g in (("onebit", "size_onebit"), ("twobit", "size_twobit"), ("gshare", "size_gshare"), ("mine", "size_mine")):
    rs = group(g)
    a.plot([r["bits"] / 1024 for r in rs], [r["syn_acc"] for r in rs], color=COL[name], lw=2, marker=MARK[name],
           ms=6 if name != "mine" else 9, label=name)
t = main["tournament"]
a.plot([t["bits"] / 1024], [t["syn_acc"]], color=COL["tournament"], marker=MARK["tournament"], ms=7, ls="none", label="tournament")
a.set_xscale("log", base=2)
a.set_xticks([0.25, 1, 4, 16, 64]); a.set_xticklabels(["0.25", "1", "4", "16", "64"])
a.set_xlabel("storage (Kbit, log scale)"); a.set_ylabel("avg accuracy, 6 synthetic traces (%)")
a.set_title("(a) accuracy vs storage", fontsize=8.5, color=INK, loc="left")
a.legend(fontsize=7, loc="upper left", ncol=2)

b = ax[1]
rs = group("hist_gshare")
b.plot([int(r["key"]) for r in rs], [r["syn_acc"] for r in rs], color=COL["gshare"], lw=2, marker=MARK["gshare"], ms=6,
       label="gshare, 16K counters (global history bits)")
best = max(rs, key=lambda r: r["syn_acc"])
b.annotate(f"best H={best['key']}: {best['syn_acc']:.2f}%", (int(best["key"]), best["syn_acc"]), textcoords="offset points",
           xytext=(-20, -16), fontsize=7, color=INK)
b.set_xlabel("history length (bits)"); b.set_ylabel("avg accuracy, synthetic (%)")
b.set_title("(b) accuracy vs history length (gshare, 16K counters)", fontsize=8.5, color=INK, loc="left")
b2 = b.inset_axes([0.50, 0.14, 0.46, 0.40])
rm = group("hist_mine")
b2.plot([int(r["key"]) for r in rm], [r["syn_acc"] for r in rm], color=COL["mine"], lw=2, marker=MARK["mine"], ms=7)
b2.set_title("mine: longest table's history", fontsize=6.5, color=INK)
b2.tick_params(labelsize=6); b2.grid(True)
fig.tight_layout()
fig.savefig(os.path.join(OUT, "fig1_storage_history.png"), dpi=220)
plt.close(fig)

# Figure 2: per-trace MPKI for the five predictors (log scale), synthetic + LU averages
traces = ["alternate", "biased", "correlated", "large", "loops", "mixed"]
cols = traces + ["lu_cb", "lu_ncb"]
names = ["onebit", "twobit", "gshare", "tournament", "mine"]
fig, a = plt.subplots(figsize=(7.2, 2.4))
w = 0.16
for i, n in enumerate(names):
    vals = [main[n]["syn"][t]["mpki"] for t in traces] + [main[n]["lu_cb_mpki"], main[n]["lu_ncb_mpki"]]
    xs = [j + (i - 2) * w for j in range(len(cols))]
    a.bar(xs, vals, width=w - 0.02, color=COL[n], label=n, edgecolor="white", linewidth=0.6)
a.set_yscale("log")
a.set_xticks(range(len(cols))); a.set_xticklabels(cols)
a.set_ylabel("MPKI (log scale, lower is better)")
a.axvline(5.5, color=INK2, lw=0.8, ls=":")
a.text(6.5, a.get_ylim()[1] * 0.6, "real LU traces (avg of 6 each)", ha="center", fontsize=7, color=INK2)
a.legend(ncol=5, fontsize=7, loc="upper left", bbox_to_anchor=(0, 1.18))
fig.tight_layout()
fig.savefig(os.path.join(OUT, "fig2_mpki_by_trace.png"), dpi=220)
plt.close(fig)

# Figure 3: ablations (synthetic avg MPKI and LU MPKI as two separate panels, no dual axis)
abl = [r for r in R if r["group"] == "ablation"]
rows = [("full design", main["mine"])] + [(r["key"], r) for r in abl]
fig, ax = plt.subplots(1, 2, figsize=(7.2, 2.2), sharey=True)
labels = [k for k, _ in rows]
for a, key, title in ((ax[0], "syn_mpki", "synthetic average MPKI"), (ax[1], None, "LU MPKI (lu_cb / lu_ncb)")):
    ys = range(len(rows))
    if key:
        v = [r[key] for _, r in rows]
        a.barh(ys, v, color=[COL["mine"] if i == 0 else "#b9b8b0" for i in ys], height=0.6)
        for y, x in zip(ys, v):
            a.text(x + 0.1, y, f"{x:.2f}", va="center", fontsize=7, color=INK)
        a.set_xlim(17, max(v) + 1.2)
    else:
        cb = [r["lu_cb_mpki"] for _, r in rows]; ncb = [r["lu_ncb_mpki"] for _, r in rows]
        a.barh([y - 0.16 for y in ys], cb, height=0.3, color="#1c5cab", label="lu_cb")
        a.barh([y + 0.16 for y in ys], ncb, height=0.3, color="#86b6ef", label="lu_ncb")
        for y, x1, x2 in zip(ys, cb, ncb):
            a.text(max(x1, x2) + 0.02, y, f"{x1:.3f} / {x2:.3f}", va="center", fontsize=6.5, color=INK)
        a.set_xlim(0, max(cb + ncb) + 0.35)
        a.legend(fontsize=7, loc="lower right")
    a.set_title(title, fontsize=8.5, color=INK, loc="left")
    a.grid(axis="y", visible=False)
ax[0].set_yticks(range(len(rows))); ax[0].set_yticklabels(labels, fontsize=7)
ax[0].invert_yaxis()
fig.tight_layout()
fig.savefig(os.path.join(OUT, "fig3_ablations.png"), dpi=220)
plt.close(fig)
print("figures written to", OUT)
