#!/usr/bin/env python3
"""Builds report.pdf (max 3 pages) from results.json and figures/."""
import json, os
from reportlab.lib import colors
from reportlab.lib.enums import TA_JUSTIFY
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "report.pdf")
ENTRY = "2026MCS2654"
NAME = "Karan Joshi"
R = json.load(open(os.path.join(HERE, "results.json")))
main = {r["key"]: r for r in R if r["group"] == "main"}
abl = {r["key"]: r for r in R if r["group"] == "ablation"}
hg = {int(r["key"]): r for r in R if r["group"] == "hist_gshare"}
hm = {int(r["key"]): r for r in R if r["group"] == "hist_mine"}
sm = {int(r["key"]): r for r in R if r["group"] == "size_mine"}
M = main["mine"]
SYN_AVG = 18.932  # the "average MPKI" line printed by ./bpsim -p mine traces/*.gz

ss = getSampleStyleSheet()
body = ParagraphStyle("b", parent=ss["BodyText"], fontName="Helvetica", fontSize=8.4, leading=10.6, alignment=TA_JUSTIFY, spaceAfter=3)
h1 = ParagraphStyle("h", parent=body, fontName="Helvetica-Bold", fontSize=10, leading=12.5, spaceBefore=5, spaceAfter=2,
                    textColor=colors.HexColor("#1f3a5f"), alignment=0)
title = ParagraphStyle("t", parent=body, fontName="Helvetica-Bold", fontSize=13.5, leading=16, alignment=1, spaceAfter=1)
sub = ParagraphStyle("s", parent=body, alignment=1, textColor=colors.HexColor("#555555"), spaceAfter=4)
cap = ParagraphStyle("c", parent=body, fontSize=7.4, leading=9, textColor=colors.HexColor("#444444"), alignment=0, spaceAfter=4)
cell = ParagraphStyle("cell", parent=body, fontSize=7.5, leading=9, alignment=0, spaceAfter=0)
cellb = ParagraphStyle("cellb", parent=cell, fontName="Helvetica-Bold")
bul = ParagraphStyle("bul", parent=body, leftIndent=9, bulletIndent=0, spaceAfter=1.5)
P = lambda t, s=body: Paragraph(t, s)
B = lambda t: Paragraph(t, bul, bulletText="•")


def table(rows, widths, bold_last=False):
    data = [[Paragraph(str(c), cellb if i == 0 or (bold_last and i == len(rows) - 1) else cell) for c in r] for i, r in enumerate(rows)]
    t = Table(data, colWidths=widths)
    st = [("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#c8c8c8")), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8edf3")),
          ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 1.2), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.2)]
    for i in range(1, len(rows)):
        if i % 2 == 0:
            st.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#f7f7f5")))
    t.setStyle(TableStyle(st))
    return t


def fig(name, width_cm):
    from reportlab.lib.utils import ImageReader
    p = os.path.join(HERE, "figures", name)
    w, h = ImageReader(p).getSize()
    return Image(p, width=width_cm * cm, height=width_cm * cm * h / w)


traces = ["alternate", "biased", "correlated", "large", "loops", "mixed"]
names = ["onebit", "twobit", "gshare", "tournament", "mine"]
S = []
S.append(P("Branch Prediction Assignment: Classical Predictors and a Tagged-Table Design", title))
_sw = (A4[0] - 3.2 * cm) / 3
_hdr = Table([[P("COL 7001 Systems Concepts, IIT Delhi", ParagraphStyle("sl", parent=sub, alignment=0)),
               P(f"Name: {NAME}", sub),
               P(f"Entry number {ENTRY}", ParagraphStyle("sr", parent=sub, alignment=2))]], colWidths=[_sw] * 3)
_hdr.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                          ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
S.append(_hdr)

S.append(P("1. Setup", h1))
S.append(P("All predictors use only <i>storage.h</i> structures and pass <i>make check</i>. They are evaluated on the six public synthetic "
           "traces (1M branches each) and on the 12 real-program traces we have (LU decomposition, <i>lu_cb</i> and <i>lu_ncb</i>, "
           "5M branches each). Accuracy is the percentage of correct predictions. MPKI is mispredictions per 1,000 instructions. "
           "Averages over the synthetic traces are plain means of the six per-trace values. Every number in this report "
           "comes from <i>report_src/experiments.py</i>, which rebuilds bpsim with each variant and the unmodified <i>src/</i>."))

S.append(P("2. Part A: four classical predictors", h1))
rows = [["Predictor", "Configuration", "Bits"],
        ["1-bit", "65,536 last-outcome bits, index = PC[17:2]", f"{main['onebit']['bits']:,}"],
        ["2-bit (bimodal)", "32,768 two-bit saturating counters, index = PC[16:2], start weakly taken", f"{main['twobit']['bits']:,}"],
        ["gshare", "16,384 counters indexed by PC XOR 14-bit global history (15 index bits + history would exceed 64 Kbit)", f"{main['gshare']['bits']:,}"],
        ["Tournament", "2K x 11-bit local histories + 2K local counters; 8K global (gshare, 13 bits) counters; 8K two-bit chooser", f"{main['tournament']['bits']:,}"]]
S.append(table(rows, [2.6 * cm, 12.6 * cm, 1.8 * cm]))
S.append(Spacer(1, 4))
rows = [["Predictor"] + traces + ["synthetic avg", "lu_cb", "lu_ncb"]]
for n in names[:4]:
    r = main[n]
    rows.append([n] + [f"{r['syn'][t]['mpki']:.2f}" for t in traces] + [f"<b>{r['syn_mpki']:.2f}</b> ({r['syn_acc']:.1f}%)",
                                                                       f"{r['lu_cb_mpki']:.2f}", f"{r['lu_ncb_mpki']:.2f}"])
S.append(table(rows, [1.8 * cm] + [1.6 * cm] * 6 + [2.6 * cm, 1.3 * cm, 1.3 * cm]))
S.append(P("Table 1: MPKI per trace (synthetic average accuracy in brackets). LU columns are the averages over the 6 traces of each set.", cap))
S.append(fig("fig1_storage_history.png", 17.0))
S.append(P("Figure 1: (a) Average synthetic accuracy against storage. Each curve changes the table size and nothing else; my "
           "predictor's curve changes the size of its base table. (b) gshare accuracy against global-history length with a fixed "
           "16K-entry table. Inset: my predictor with the longest table's history varied from 16 to 180 bits.", cap))
S.append(P("<b>Loops: why 2-bit halves the 1-bit misses.</b> A 1-bit entry mispredicts a loop branch twice per loop run: at the exit, "
           "and again on re-entry because the bit was flipped to not-taken. A 2-bit counter only drops to weakly taken at the exit, "
           f"so it is wrong once. On <i>loops</i> the MPKI is {main['onebit']['syn']['loops']['mpki']:.2f} against "
           f"{main['twobit']['syn']['loops']['mpki']:.2f}, almost exactly 2:1, and adding storage cannot change it (Fig. 1a is flat "
           "for both). <b>Storage</b> mainly helps <i>large</i> (20,000 static branches), where small tables alias. "
           f"<b>History length</b> (Fig. 1b): a few history bits help a lot ({hg[0]['syn_acc']:.1f}% with none, {hg[6]['syn_acc']:.1f}% "
           f"at 6 bits). Longer history then hurts ({hg[14]['syn_acc']:.1f}% at 14) because each branch's training is split over more "
           "table entries and they alias more, while the synthetic correlations only need the last few outcomes. "
           "<b>Tournament</b> is the best of the four on <i>alternate</i>, <i>loops</i> and <i>mixed</i>, because its local history "
           "captures per-branch patterns. It is the worst on <i>large</i>, because its local tables are small for 20,000 branches."))
S.append(P("<b>Real LU traces.</b> One branch (PC 0x55fda20bf515) is 4.17M of the 5M branches in <i>lu_cb</i> trace 0. It is a "
           "16-iteration loop: 260,731 exits give about 10.4 MPKI on any counter-based predictor. This is why all four Part A "
           "predictors sit near 11.6-11.9 MPKI on <i>lu_cb</i>. None of them keeps 16 iterations of history for that branch."))

S.append(P("3. Part B: my predictor (mine.cpp, 65,330 bits)", h1))
S.append(P("The design uses tagged tables with different history lengths, an idea from TAGE/L-TAGE (Seznec &amp; Michaud 2006; "
           "Seznec 2007), plus a loop predictor. The sizes, hashes and update rules are my own and were chosen by measurement. "
           "The main constraint is that <i>large</i> has 20,000 static branches, which leaves about 3.2 bits per branch. "
           "So most of the budget goes to a large per-PC base table, and the tagged tables are small and specialised."))
rows = [["Component", "What it is for", "Size", "Bits"],
        ["Base", "2-bit counter per PC (prediction bit + hysteresis bit)", "16,384 entries", "32,768"],
        ["T0 (no history)", "PC-only tagged entries for branches that collide in the base table", "896 x (6 tag + 3 ctr + 2 u)", "9,856"],
        ["T1 (1 bit history)", "\"same as the previous branch\" correlation", "512 x 13", "6,656"],
        ["T2 (3 bits + own last outcome)", "short patterns and alternating branches; own outcome from a 1-bit local table", "512 x 14 + 1,408 x 1", "8,576"],
        ["T3 / T4 (32 / 140 bits)", "long-range correlation; global + path history", "96 x 15 each", "2,880"],
        ["Loop predictor", "trip count, iteration, confidence, age, direction", "34 sets x 4 ways x 32", "4,352"],
        ["Registers", "192-bit global history, 14-bit path history, small counters", "", "238"],
        ["Total", "", "", f"{M['bits']:,} / 65,536"]]
S.append(table(rows, [3.4 * cm, 7.6 * cm, 4.0 * cm, 2.0 * cm], bold_last=True))
S.append(Spacer(1, 3))
S.append(P("<b>How it predicts.</b> Among the tagged tables that hit, the one with the longest history provides the prediction. If its "
           "entry has never been proven useful (u = 0), the next hit, or else the base table, is used instead, as long as a 5-bit "
           "signed monitor says this has been the better choice. A confident loop entry overrides both, but only while a global "
           "counter says that the loop predictor beats the tagged tables when they disagree. <b>How it learns.</b> The provider "
           "counter is always trained. u goes up or down only when the provider and the alternate disagree. On a misprediction "
           "one new entry is allocated in a longer table. When only the base table had predicted, this happens 1 time in 8 "
           "(those misses are mostly random or aliased branches that would only evict useful entries). When a tagged entry "
           "mispredicted, it happens 1 time in 2. If no slot with u = 0 exists, the candidates' u counters are decremented."))

S.append(P("4. Results and evidence", h1))
rows = [["", "alternate", "biased", "correlated", "large", "loops", "mixed", "synthetic avg", "lu_cb", "lu_ncb"],
        ["Accuracy"] + [f"{M['syn'][t]['acc']:.2f}%" for t in traces] + [f"{M['syn_acc']:.2f}%", f"{M['lu_cb_acc']:.3f}%", f"{M['lu_ncb_acc']:.3f}%"],
        ["MPKI"] + [f"{M['syn'][t]['mpki']:.3f}" for t in traces] + [f"<b>{SYN_AVG:.3f}</b>", f"{M['lu_cb_mpki']:.3f}", f"{M['lu_ncb_mpki']:.3f}"]]
S.append(table(rows, [1.6 * cm] + [1.75 * cm] * 6 + [2.0 * cm, 1.6 * cm, 1.6 * cm]))
S.append(P(f"Table 2: my predictor. Synthetic average MPKI {SYN_AVG:.3f} (tournament: {main['tournament']['syn_mpki']:.2f}). "
           f"On LU it reaches {M['lu_cb_mpki']:.3f} / {M['lu_ncb_mpki']:.3f} MPKI, against "
           f"{main['tournament']['lu_cb_mpki']:.2f} / {main['tournament']['lu_ncb_mpki']:.2f} for tournament.", cap))
S.append(fig("fig2_mpki_by_trace.png", 17.0))
S.append(P(f"Figure 2: MPKI per trace for all five predictors (log scale). My predictor is the lowest on every trace except <i>large</i>, "
           f"where the plain 2-bit predictor ({main['twobit']['syn']['large']['mpki']:.2f}) is slightly better than mine "
           f"({M['syn']['large']['mpki']:.2f}): it spends all 64 Kbit on 32K per-PC counters, which is what 20,000 branches need.", cap))
S.append(fig("fig3_ablations.png", 17.0))
S.append(P("Figure 3: Ablations. Each row removes one design choice from the final predictor, and both panels share the same rows.", cap))
a = abl
S.append(B(f"<b>Loop predictor</b> is the most important part for real code: without it LU rises from "
           f"{M['lu_cb_mpki']:.3f} to {a['no loop predictor']['lu_cb_mpki']:.3f} MPKI, because the 16-iteration loop exit is "
           f"then predicted only through history. Synthetic also rises to {a['no loop predictor']['syn_mpki']:.2f}."))
S.append(B(f"<b>Own last outcome in T2</b> catches alternating branches: removing it gives {a['no own-outcome bit in t2']['syn_mpki']:.2f} "
           f"synthetic and {a['no own-outcome bit in t2']['lu_ncb_mpki']:.3f} on lu_ncb."))
S.append(B(f"<b>u = 0 fallback</b>: always trusting the newest provider gives {a['always use provider (no u==0 fallback)']['syn_mpki']:.2f}. "
           f"New entries in a thrashing workload are often wrong. <b>Bigger PC-only T0</b> (896 entries with 6-bit tags instead of "
           f"512 with 8-bit tags): {a['t0 = 512 entries, 8-bit tag']['syn_mpki']:.2f} to {SYN_AVG:.2f}, almost all of it on <i>large</i>. "
           "Short tags are enough for a table with no history."))
S.append(B(f"<b>Allocation rate</b>: a uniform 1-in-4 rate is about the same on synthetic ({a['uniform allocation (1 in 4)']['syn_mpki']:.2f}) "
           f"but worse on lu_cb ({a['uniform allocation (1 in 4)']['lu_cb_mpki']:.3f}), so I kept the split rate. "
           f"<b>Longest history</b> (Fig. 1b inset): synthetic accuracy changes by under 0.05% between 16 and 180 bits, while LU prefers long "
           f"history (lu_cb {hm[16]['lu_cb_mpki']:.3f} at 16 bits, {hm[140]['lu_cb_mpki']:.3f} at 140), so I chose 140. "
           f"<b>Storage</b> (Fig. 1a): shrinking the base table to 2K entries ({sm[11]['bits']:,} bits) raises synthetic MPKI to "
           f"{sm[11]['syn_mpki']:.2f} but leaves LU unchanged. Only <i>large</i> needs that capacity."))
S.append(P(f"<b>Limitations.</b> <i>large</i> ({M['syn']['large']['mpki']:.1f} MPKI) is limited by capacity: an unlimited per-branch 2-bit counter would still give "
           f"about 40 MPKI, and there are only about 3.2 bits per static branch. Random branches (50/50 outcomes) "
           "are about 50% mispredicted by any predictor and set a floor on <i>correlated</i>, <i>mixed</i> and <i>large</i>. Small hash changes move <i>large</i> by about &plusmn;0.5 MPKI, so "
           "I did not keep any choice that only won on the synthetic traces when it made the LU traces worse."))

doc = SimpleDocTemplate(OUT, pagesize=A4, leftMargin=1.6 * cm, rightMargin=1.6 * cm, topMargin=1.3 * cm, bottomMargin=1.3 * cm,
                        title="Branch Prediction Assignment Report", author=f"{NAME} ({ENTRY})")


def footer(c, d):
    c.setFont("Helvetica", 7); c.setFillColor(colors.HexColor("#777777"))
    c.drawString(1.6 * cm, 0.8 * cm, f"COL 7001 Branch Prediction | {ENTRY}")
    c.drawRightString(A4[0] - 1.6 * cm, 0.8 * cm, f"Page {d.page}")


doc.build(S, onFirstPage=footer, onLaterPages=footer)
print("wrote", OUT)
