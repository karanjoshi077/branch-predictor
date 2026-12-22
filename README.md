# Branch Predictor

Branch direction predictors written for the branch prediction assignment of
COL7001 (Systems Concepts) at IIT Delhi. Each one must fit in 64 Kbit
(65,536 bits) of state, counted by the course simulator.

- **Part A:** four classical predictors: 1-bit, 2-bit bimodal, gshare and tournament.
- **Part B:** my own predictor (`mine.cpp`). It combines tagged tables with
  different history lengths (the idea behind TAGE/L-TAGE) with a loop predictor,
  in 65,330 bits.

The full write-up, with figures and ablations, is in
[`report_src/report.pdf`](report_src/report.pdf).

## Results

MPKI (mispredictions per 1,000 instructions), lower is better. "Synthetic" is
the mean over the six public synthetic traces (1M branches each). LU is the
mean over six real-program traces each of `lu_cb` and `lu_ncb` (5M branches each).

| Predictor | Bits | Synthetic MPKI | Synthetic accuracy | lu_cb | lu_ncb |
|---|---:|---:|---:|---:|---:|
| 1-bit | 65,536 | 70.68 | 64.7% | 23.82 | 1.99 |
| 2-bit bimodal | 65,536 | 48.03 | 76.0% | 11.94 | 1.11 |
| gshare | 32,782 | 31.88 | 84.1% | 11.72 | 1.03 |
| Tournament | 59,405 | 26.27 | 86.9% | 11.61 | 0.98 |
| **mine** | 65,330 | **18.93** | **90.5%** | **0.128** | **0.106** |

![MPKI per trace](report_src/figures/fig2_mpki_by_trace.png)

## Design of `mine.cpp`

| Component | Purpose | Size | Bits |
|---|---|---|---:|
| Base | 2-bit counter per PC | 16,384 entries | 32,768 |
| T0 (no history) | PC-only tagged entries for branches that collide in the base | 896 × 11 | 9,856 |
| T1 (1 bit of history) | "same as the previous branch" correlation | 512 × 13 | 6,656 |
| T2 (3 bits + own last outcome) | short patterns and alternating branches | 512 × 14 + 1,408 × 1 | 8,576 |
| T3 / T4 (32 / 140 bits) | long-range correlation, global and path history | 96 × 15 each | 2,880 |
| Loop predictor | trip count, iteration, confidence, age, direction | 34 sets × 4 ways × 32 | 4,352 |
| Registers | 192-bit global history, 14-bit path history, counters | | 238 |
| **Total** | | | **65,330** |

**Prediction.** The hitting tagged table with the longest history provides the
prediction. If that entry has not yet proven useful (u = 0), the next hit or the
base table is used instead, as long as a small monitor counter says this has
been the better choice. A confident loop entry overrides both, but only while a
global counter says it beats the tagged tables.

**Update.** On a misprediction, one entry is allocated in a longer table: 1 time
in 8 when only the base predicted, and 1 time in 2 when a tagged entry was wrong.
This keeps random or aliased branches from evicting useful entries.

**What mattered most** (ablations in the report):

- The loop predictor: without it, LU MPKI rises from 0.128 to 0.857.
- The branch's own last outcome in T2: without it, synthetic MPKI rises to 20.71.
- Falling back when u = 0: always trusting the newest provider gives 19.70.

## Repository layout

```
predictors/        onebit, twobit, gshare, tournament (Part A) and mine (Part B)
report_src/        experiments.py, make_plots.py, make_report.py, results.json,
                   figures/ and report.pdf
```

## Reproducing the results

The simulator (`bpsim`, with `storage.h` and the synthetic traces) and the LU
traces belong to the course and are not included here. With the course
simulator in `bpsim/` and the LU traces in `trace1/lu_cb` and `trace1/lu_ncb`:

```
cp predictors/*.cpp bpsim/predictors/
make -C bpsim
./bpsim/bpsim -p mine bpsim/traces/*.gz

python3 report_src/experiments.py   # rebuilds every variant, writes results.json
python3 report_src/make_plots.py    # writes report_src/figures/
python3 report_src/make_report.py   # writes report_src/report.pdf
```
