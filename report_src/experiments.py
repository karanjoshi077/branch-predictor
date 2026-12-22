#!/usr/bin/env python3
"""Runs every experiment used in the report and writes results.json.

Each experiment builds a private copy of bpsim (unmodified src/) with one
predictor file, so variants never touch bpsim/predictors/.
usage: python3 report_src/experiments.py   (needs bpsim/ and trace1/ next to predictors/)
"""
import json, os, re, shutil, subprocess, tempfile
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SIM = os.path.join(ROOT, "bpsim")
PRED = os.path.join(ROOT, "predictors")
SYN = sorted(os.path.join(SIM, "traces", f) for f in os.listdir(os.path.join(SIM, "traces")))
LU = {d: sorted(os.path.join(ROOT, "trace1", d, f) for f in os.listdir(os.path.join(ROOT, "trace1", d)))
      for d in ("lu_cb", "lu_ncb")}
WORK = os.environ.get("BP_WORK", tempfile.gettempdir())


def variant(src_file, edits):
    s = open(os.path.join(PRED, src_file)).read()
    for old, new in edits:
        if old not in s:
            raise SystemExit(f"edit not found in {src_file}: {old}")
        s = s.replace(old, new)
    return s


def run(name, cls, code, lu=True):
    d = tempfile.mkdtemp(dir=WORK, prefix="bp_")
    try:
        shutil.copytree(os.path.join(SIM, "src"), os.path.join(d, "src"))
        shutil.copy(os.path.join(SIM, "Makefile"), d)
        os.mkdir(os.path.join(d, "predictors"))
        open(os.path.join(d, "predictors", cls + ".cpp"), "w").write(code)
        subprocess.run(["make", "-s", "bpsim"], cwd=d, check=True, capture_output=True)
        st = subprocess.run(["./bpsim", "-s", cls], cwd=d, capture_output=True, text=True).stdout
        bits = int(re.search(r"TOTAL\s+(\d+)", st).group(1))
        out = {"name": name, "bits": bits, "syn": {}}
        txt = subprocess.run(["./bpsim", "-p", cls] + SYN, cwd=d, capture_output=True, text=True).stdout
        for line in txt.splitlines():
            m = re.match(r"(\S+)\.trace\.gz\s+(\d+)\s+(\d+)\s+([\d.]+)%\s+([\d.]+)", line)
            if m:
                out["syn"][m.group(1)] = {"miss": int(m.group(3)), "acc": float(m.group(4)), "mpki": float(m.group(5))}
        out["syn_mpki"] = sum(v["mpki"] for v in out["syn"].values()) / len(out["syn"])
        out["syn_acc"] = sum(v["acc"] for v in out["syn"].values()) / len(out["syn"])
        if lu:
            for k, files in LU.items():
                txt = subprocess.run(["./bpsim", "-p", cls] + files, cwd=d, capture_output=True, text=True).stdout
                accs = [float(x) for x in re.findall(r"\s([\d.]+)%", txt)]
                out[k + "_mpki"] = float(re.search(r"average MPKI:\s*([\d.]+)", txt).group(1))
                out[k + "_acc"] = sum(accs) / len(accs)
        return out
    finally:
        shutil.rmtree(d, ignore_errors=True)


def jobs():
    J = []
    base = {c: open(os.path.join(PRED, c + ".cpp")).read() for c in ("onebit", "twobit", "gshare", "tournament", "mine")}
    # 1. headline: all five predictors at full budget
    for c, code in base.items():
        J.append(("main", c, c, code, True))
    # 2. Part A: accuracy vs storage (table size)
    for b in range(8, 17):
        J.append(("size_onebit", b, "onebit", variant("onebit.cpp", [("INDEX_BITS = 16", f"INDEX_BITS = {b}")]), False))
    for b in range(8, 16):
        J.append(("size_twobit", b, "twobit", variant("twobit.cpp", [("INDEX_BITS = 15", f"INDEX_BITS = {b}")]), False))
    for b in range(8, 16):
        h = min(b, 14) if b < 15 else 14
        e = [("INDEX_BITS = 14", f"INDEX_BITS = {b}"), ("HIST_BITS = 14", f"HIST_BITS = {b if b <= 14 else 14}")]
        if b == 15:  # 32K x 2b + 14b GHR would exceed the budget; skip
            continue
        J.append(("size_gshare", b, "gshare", variant("gshare.cpp", e), False))
    # 3. Part A: accuracy vs history length (gshare, 16K entries)
    for h in (0, 1, 2, 4, 6, 8, 10, 12, 14):
        J.append(("hist_gshare", h, "gshare", variant("gshare.cpp", [("HIST_BITS = 14", f"HIST_BITS = {max(h,1)}")] +
                  ([("^ static_cast<uint64_t>(ghr_.get())", "")] if h == 0 else [])), False))
    # 4. Part B: storage scaling of mine (base table size)
    for lb in (11, 12, 13, 14):
        J.append(("size_mine", lb, "mine", variant("mine.cpp", [("LOG_B = 14,", f"LOG_B = {lb},")]), True))
    # 5. Part B: history length of the longest table
    for h in (16, 32, 48, 72, 100, 140, 180):
        J.append(("hist_mine", h, "mine", variant("mine.cpp", [("{0, 1, 3, 32, 140}", f"{{0, 1, 3, 32, {h}}}")]), True))
    # 6. Part B: ablations (each removes one design choice)
    abl = {
        "no loop predictor": [("r[FINAL] = (r[LVALID] && withLoop_.get() >= 0)", "r[FINAL] = (false && r[LVALID] && withLoop_.get() >= 0)")],
        "uniform allocation (1 in 4)": [("bool doAlloc = r[PROV] < 0 ? ((c ^ (pc >> 2)) & 7) == 0 : (c & 1) == 0;", "bool doAlloc = (c & 3) == 0;")],
        "t0 = 512 entries, 8-bit tag": [("{896, 512, 512, 96, 96}", "{512, 512, 512, 96, 96}"), ("TAG_W[NT] = {6, 8, 9, 10, 10}", "TAG_W[NT] = {8, 8, 9, 10, 10}")],
        "no own-outcome bit in t2": [("    if (i == 2) v ^= lhist_.get(lIdx(pc)) * 0x9E3779B97F4A7C15ULL;", "    if (false) v ^= 0;"),
                                    ("    if (i == 2) v ^= lhist_.get(lIdx(pc)) * 0xD6E8FEB86659FD93ULL;", "    if (false) v ^= 0;")],
        "always use provider (no u==0 fallback)": [("r[TPRED] = (r[PNEW] && useAlt_.get() >= 0) ? r[APRED] : r[PPRED];", "r[TPRED] = r[PPRED];")],
    }
    for k, e in abl.items():
        J.append(("ablation", k, "mine", variant("mine.cpp", e), True))
    return J


def main():
    os.makedirs(WORK, exist_ok=True)
    J = jobs()
    def go(j):
        group, key, cls, code, lu = j
        r = run(str(key), cls, code, lu)
        r["group"], r["key"] = group, key
        print(f"{group:12} {str(key):40} bits={r['bits']:6} syn={r['syn_mpki']:.3f}", flush=True)
        return r
    with ThreadPoolExecutor(max_workers=max(1, (os.cpu_count() or 2) - 2)) as ex:
        res = list(ex.map(go, J))
    json.dump(res, open(os.path.join(HERE, "results.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
