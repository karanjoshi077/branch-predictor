#include "predictor.h"

// mine.cpp — Part B: tagged-table predictor with a loop component, 65,330 / 65,536 bits (synthetic average MPKI 18.932).
//
// The idea of tagged tables with different history lengths comes from TAGE / L-TAGE
// (Seznec & Michaud, JILP 2006; Seznec, JILP 2007). The structure, sizes, hashing and
// update policy below are my own choices, tuned with the course simulator.
//
//  * Base: 16K two-bit counters indexed by PC (prediction bit and hysteresis bit
//    kept in two 1-bit tables). Gives each static branch its own counter where
//    possible, which matters for programs with thousands of branches.
//  * Five tagged tables, each entry = tag | 2-bit useful counter u | 3-bit counter:
//      t0: 896 entries, PC only (no history). It holds branches that collide in
//          the base table and keeps them from interfering with each other.
//      t1: 512 entries, last 1 global outcome (catches "same as previous branch").
//      t2: 512 entries, last 3 global outcomes plus this branch's own last outcome
//          (from a 1408-entry 1-bit local history table), for alternating branches.
//      t3, t4: 96 entries each, 32 and 140 bits of global history plus path history,
//          for longer-range correlation.
//  * Prediction: the matching table with the longest history provides; if its entry
//    has u == 0 (not yet proven useful) the next match / base is used instead,
//    as long as a small signed monitor says that has been the better choice.
//  * Allocation on a misprediction: one new entry in a longer table. When only the
//    base had predicted, allocate 1 time in 8 (most of those misses are noise or
//    random branches); when a tagged entry mispredicted, allocate 1 time in 2.
//    If no free (u == 0) slot exists, the candidates' u counters are decremented.
//  * Loop component: 136 entries (34 sets x 4 ways) with trip count, current
//    iteration, confidence, age and direction. It overrides only after the same trip
//    count repeats, and only while a global counter says it beats the tagged tables.

class MyPredictor : public BranchPredictor {
  // ---------------- configuration ----------------
  static constexpr unsigned NT = 5;                                   // tagged tables
  static constexpr unsigned LOG_T[NT] = {9, 9, 9, 7, 7};             // bits used when folding hashes
  static constexpr unsigned NTAB[NT] = {896, 512, 512, 96, 96};      // entries per tagged table
  static constexpr unsigned TAG_W[NT] = {6, 8, 9, 10, 10};
  static constexpr unsigned HIST[NT] = {0, 1, 3, 32, 140};
  static constexpr unsigned LOG_B = 14, NB = 1u << LOG_B;            // 16K-entry base
  static constexpr unsigned CTR_W = 3, U_W = 2;
  static constexpr unsigned PHIST_W = 14;
  static constexpr unsigned U_RESET_LOG = 20;                         // u aging period 2^20 branches
  // loop predictor: LOOP_SETS x LOOP_WAYS entries
  static constexpr unsigned LOOP_SETS = 34, LOOP_WAYS = 4;
  static constexpr unsigned LTAG_W = 10, LITER_W = 8, LCONF_MAX = 2, LAGE_MAX = 7;
  static constexpr unsigned LOOP_W = LTAG_W + 2 * LITER_W + 2 + 3 + 1;  // tag,past,cur,conf,age,dir

  // ---------------- storage ----------------
  Table bpred_{NB, 1, 1, Unsigned, "base_pred"};
  Table bhyst_{NB, 1, 0, Unsigned, "base_hyst"};
  Table t0_{NTAB[0], TAG_W[0] + CTR_W + U_W, 0, Unsigned, "t0_pc_only"};
  Table t1_{NTAB[1], TAG_W[1] + CTR_W + U_W, 0, Unsigned, "t1_hist1"};
  Table t2_{NTAB[2], TAG_W[2] + CTR_W + U_W, 0, Unsigned, "t2_hist3_local"};
  Table t3_{NTAB[3], TAG_W[3] + CTR_W + U_W, 0, Unsigned, "t3_hist32"};
  Table t4_{NTAB[4], TAG_W[4] + CTR_W + U_W, 0, Unsigned, "t4_hist140"};
  Register g0_{64, 0, Unsigned, "ghist0"};
  Register g1_{64, 0, Unsigned, "ghist1"};
  Register g2_{64, 0, Unsigned, "ghist2"};
  Register phist_{PHIST_W, 0, Unsigned, "phist"};
  Register useAlt_{5, 0, Signed, "use_alt_on_na"};
  Register uTick_{U_RESET_LOG + 1, 0, Unsigned, "u_reset_ctr"};
  Register allocCtr_{3, 0, Unsigned, "alloc_ctr"};
  Table loop_{LOOP_SETS * LOOP_WAYS, LOOP_W, 0, Unsigned, "loop"};
  Table lhist_{1408, 1, 0, Unsigned, "local_hist"};
  Register withLoop_{7, 0, Signed, "with_loop"};

  // ---------------- helpers ----------------
  Table& tab(unsigned i) {
    switch (i) {
      case 0: return t0_;
      case 1: return t1_;
      case 2: return t2_;
      case 3: return t3_;
      default: return t4_;
    }
  }

  // h[0..2] = 192 bits of global direction history (bit 0 = most recent), h[3..4] = 0, h[5] = path history
  void hist(uint64_t* h) const {
    h[0] = uint64_t(g0_.get()); h[1] = uint64_t(g1_.get()); h[2] = uint64_t(g2_.get());
    h[3] = 0; h[4] = 0;
    h[5] = uint64_t(phist_.get());
  }
  // n (<=32) bits of global history starting at bit position s (0 = most recent)
  static uint64_t bits(const uint64_t* h, unsigned s, unsigned n) {
    if (n == 0 || s >= 192) return 0;
    unsigned wi = s >> 6, off = s & 63;
    uint64_t r = h[wi] >> off;
    if (off && wi < 2) r |= h[wi + 1] << (64 - off);
    return r & ((1ULL << n) - 1);
  }
  // XOR-fold the most recent `len` history bits into `out` bits
  static uint64_t fold(const uint64_t* h, unsigned len, unsigned out) {
    uint64_t r = 0;
    for (unsigned s = 0; s < len; s += out) {
      unsigned n = (len - s < out) ? (len - s) : out;
      r ^= bits(h, s, n);
    }
    return r;
  }
  static uint64_t mixPath(uint64_t ph, unsigned len, unsigned logt) {
    unsigned n = len < PHIST_W ? len : PHIST_W;
    ph &= (n >= 64) ? ~0ULL : ((1ULL << n) - 1);
    uint64_t m = (1ULL << logt) - 1;
    uint64_t r = 0;
    while (ph) { r ^= ph & m; ph >>= logt; }
    return r;
  }
  uint64_t lIdx(uint64_t pc) const { return ((pc >> 2) ^ (pc >> 11)) % 1408; }
  uint64_t idx(unsigned i, uint64_t pc, const uint64_t* h) const {
    unsigned lt = LOG_T[i];
    uint64_t v = pc ^ (pc >> lt) ^ (pc >> (2 * lt - i)) ^ fold(h, HIST[i], lt) ^ mixPath(h[5], HIST[i], lt);
    if (i == 2) v ^= lhist_.get(lIdx(pc)) * 0x9E3779B97F4A7C15ULL;   // local table (last outcome)
    return v % NTAB[i];
  }
  uint64_t tag(unsigned i, uint64_t pc, const uint64_t* h) const {
    unsigned tw = TAG_W[i];
    uint64_t v = pc ^ (pc >> 7) ^ fold(h, HIST[i], tw) ^ (fold(h, HIST[i], tw - 1) << 1);
    if (i == 2) v ^= lhist_.get(lIdx(pc)) * 0xD6E8FEB86659FD93ULL;   // local table
    return v & ((1ULL << tw) - 1);
  }
  static uint64_t eTag(int64_t e) { return uint64_t(e) >> (CTR_W + U_W); }
  static int eCtr(int64_t e) { return int(e & 7); }           // 0..7, taken if >= 4
  static int eU(int64_t e) { return int((e >> CTR_W) & 3); }
  static int64_t mk(uint64_t t, int c, int u) { return int64_t((t << (CTR_W + U_W)) | (uint64_t(u) << CTR_W) | uint64_t(c)); }

  uint64_t bIdx(uint64_t pc) const { return (pc ^ (pc >> LOG_B)) % NB; }
  bool basePred(uint64_t pc) const { return bpred_.get(bIdx(pc)) != 0; }
  void baseUpdate(uint64_t pc, bool t) {
    uint64_t i = bIdx(pc), hi = i;
    int c = int(bpred_.get(i)) * 2 + int(bhyst_.get(hi));
    if (t) { if (c < 3) c++; } else { if (c > 0) c--; }
    bpred_.set(i, c >> 1);
    bhyst_.set(hi, c & 1);
  }

  // loop entry fields
  static uint64_t lTag(int64_t e) { return uint64_t(e) & ((1u << LTAG_W) - 1); }
  static unsigned lPast(int64_t e) { return unsigned(uint64_t(e) >> LTAG_W) & ((1u << LITER_W) - 1); }
  static unsigned lCur(int64_t e) { return unsigned(uint64_t(e) >> (LTAG_W + LITER_W)) & ((1u << LITER_W) - 1); }
  static unsigned lConf(int64_t e) { return unsigned(uint64_t(e) >> (LTAG_W + 2 * LITER_W)) & 3; }
  static unsigned lAge(int64_t e) { return unsigned(uint64_t(e) >> (LTAG_W + 2 * LITER_W + 2)) & 7; }
  static bool lDir(int64_t e) { return (uint64_t(e) >> (LTAG_W + 2 * LITER_W + 5)) & 1; }
  static int64_t lMk(uint64_t t, unsigned past, unsigned cur, unsigned conf, unsigned age, bool dir) {
    return int64_t((t & ((1u << LTAG_W) - 1)) | (uint64_t(past) << LTAG_W) | (uint64_t(cur) << (LTAG_W + LITER_W)) |
                   (uint64_t(conf) << (LTAG_W + 2 * LITER_W)) | (uint64_t(age) << (LTAG_W + 2 * LITER_W + 2)) |
                   (uint64_t(dir) << (LTAG_W + 2 * LITER_W + 5)));
  }
  uint64_t lSet(uint64_t pc) const { return (pc ^ (pc >> 3)) % LOOP_SETS; }
  uint64_t lTagOf(uint64_t pc) const { return (pc >> 3) ^ (pc >> 13); }
  int loopFind(uint64_t pc) const {
    uint64_t s = lSet(pc), t = lTagOf(pc) & ((1u << LTAG_W) - 1);
    for (unsigned w = 0; w < LOOP_WAYS; ++w) {
      int64_t e = loop_.get(s * LOOP_WAYS + w);
      if (e != 0 && lTag(e) == t) return int(s * LOOP_WAYS + w);
    }
    return -1;
  }

  // full lookup shared by predict() and update(); results go into caller-owned locals:
  // ix/tg: per-table index and tag; r[]: the fields below
  static constexpr int PROV = 0, ALT = 1, PPRED = 2, APRED = 3, TPRED = 4, PNEW = 5,
                       LSLOT = 6, LVALID = 7, LPRED = 8, FINAL = 9, NR = 10;
  void lookup(uint64_t pc, uint64_t* ix, uint64_t* tg, int* r) {
    uint64_t h[6];
    hist(h);
    r[PROV] = r[ALT] = -1;
    for (unsigned i = 0; i < NT; ++i) { ix[i] = idx(i, pc, h); tg[i] = tag(i, pc, h); }
    for (int i = int(NT) - 1; i >= 0; --i) {
      if (eTag(tab(unsigned(i)).get(ix[i])) == tg[i]) {
        if (r[PROV] < 0) r[PROV] = i; else { r[ALT] = i; break; }
      }
    }
    int bp = basePred(pc);
    r[APRED] = r[ALT] >= 0 ? (eCtr(tab(unsigned(r[ALT])).get(ix[r[ALT]])) >= 4) : bp;
    if (r[PROV] >= 0) {
      int64_t e = tab(unsigned(r[PROV])).get(ix[r[PROV]]);
      r[PPRED] = eCtr(e) >= 4;
      r[PNEW] = eU(e) == 0;
      r[TPRED] = (r[PNEW] && useAlt_.get() >= 0) ? r[APRED] : r[PPRED];
    } else {
      r[PPRED] = bp; r[PNEW] = 0; r[TPRED] = bp;
    }
    r[LSLOT] = loopFind(pc);
    r[LVALID] = 0; r[LPRED] = 0;
    if (r[LSLOT] >= 0) {
      int64_t e = loop_.get(uint64_t(r[LSLOT]));
      r[LPRED] = (lCur(e) + 1 == lPast(e)) ? !lDir(e) : lDir(e);
      r[LVALID] = lConf(e) == LCONF_MAX && lPast(e) > 1;
    }
    r[FINAL] = (r[LVALID] && withLoop_.get() >= 0) ? r[LPRED] : r[TPRED];
  }

  void loopUpdate(uint64_t pc, bool taken, const int* r) {
    if (r[LSLOT] >= 0) {
      uint64_t s = uint64_t(r[LSLOT]);
      int64_t e = loop_.get(s);
      unsigned past = lPast(e), cur = lCur(e), conf = lConf(e), age = lAge(e);
      bool dir = lDir(e);
      if (r[LVALID]) {
        if (taken != bool(r[LPRED])) { loop_.set(s, 0); return; }        // wrong: free the entry
        if (bool(r[LPRED]) != bool(r[TPRED]) && age < LAGE_MAX) age++;
      }
      cur++;
      if (cur >= (1u << LITER_W) - 1) { loop_.set(s, 0); return; }  // too long: give up
      if (taken != dir) {                                               // loop exit observed
        if (cur == past) {
          if (conf < LCONF_MAX) conf++;
          if (past < 3) {                     // "exits" every 1-2 iterations: wrong direction,
            dir = taken; past = 0; age = 0; conf = 0;   // flip and relearn (Seznec L-TAGE)
          }
        } else if (past == 0) {
          past = cur;                                                   // first trip learned
        } else {
          past = 0; conf = 0;                                           // not a regular loop
        }
        cur = 0;
      }
      loop_.set(s, lMk(lTagOf(pc), past, cur, conf, age, dir));
    } else if (bool(r[TPRED]) != taken) {                                    // allocate on TAGE miss
      uint64_t st = lSet(pc) * LOOP_WAYS;
      for (unsigned w = 0; w < LOOP_WAYS; ++w) {
        int64_t e = loop_.get(st + w);
        if (lAge(e) == 0) { loop_.set(st + w, lMk(lTagOf(pc), 0, 0, 0, LAGE_MAX, !taken)); return; }
      }
      unsigned w = unsigned(pc ^ (pc >> 5) ^ uint64_t(allocCtr_.get())) % LOOP_WAYS;  // age one victim
      int64_t e = loop_.get(st + w);
      if (lAge(e) > 0) loop_.set(st + w, lMk(lTag(e), lPast(e), lCur(e), lConf(e), lAge(e) - 1, lDir(e)));
    }
  }

 public:
  bool predict(uint64_t pc) override {
    uint64_t ix[NT], tg[NT]; int r[NR];
    lookup(pc, ix, tg, r);
    return r[FINAL] != 0;
  }

  void update(uint64_t pc, bool taken) override {
    uint64_t ix[NT], tg[NT]; int r[NR];
    lookup(pc, ix, tg, r);

    // loop predictor + its global usefulness counter
    if (r[LVALID] && bool(r[LPRED]) != bool(r[TPRED])) {
      if (bool(r[LPRED]) == taken) withLoop_.inc(); else withLoop_.dec();
    }
    loopUpdate(pc, taken, r);

    // USE_ALT_ON_NA training
    if (r[PROV] >= 0 && r[PNEW] && bool(r[PPRED]) != bool(r[APRED])) {
      if (bool(r[APRED]) == taken) useAlt_.inc(); else useAlt_.dec();
    }

    // allocation on TAGE misprediction
    if (bool(r[TPRED]) != taken && r[PROV] < int(NT) - 1) {
      unsigned c = unsigned(allocCtr_.get());
      allocCtr_.set((c + 1) & 7);
      int start = r[PROV] + 1;
      // base-only miss: allocate 1 in 8 (mixed with PC bits); tagged miss: 1 in 2
      bool doAlloc = r[PROV] < 0 ? ((c ^ (pc >> 2)) & 7) == 0 : (c & 1) == 0;
      if (doAlloc) {
        if (start > int(NT) - 1) start = int(NT) - 1;
        bool done = false;
        for (int i = start; i < int(NT) && !done; ++i) {
          int64_t e = tab(unsigned(i)).get(ix[i]);
          if (eU(e) == 0) {
            tab(unsigned(i)).set(ix[i], mk(tg[i], taken ? 4 : 3, 0));
            done = true;
          }
        }
        if (!done) {
          for (int i = r[PROV] + 1; i < int(NT); ++i) {
            int64_t e = tab(unsigned(i)).get(ix[i]);
            if (eU(e) > 0) tab(unsigned(i)).set(ix[i], mk(eTag(e), eCtr(e), eU(e) - 1));
          }
        }
      }
    }

    // provider / alternate counter updates
    if (r[PROV] >= 0) {
      Table& T = tab(unsigned(r[PROV]));
      int64_t e = T.get(ix[r[PROV]]);
      int c = eCtr(e), u = eU(e);
      if (u == 0) {                                   // also train the alternate
        if (r[ALT] >= 0) {
          Table& A = tab(unsigned(r[ALT]));
          int64_t a = A.get(ix[r[ALT]]);
          int ac = eCtr(a);
          ac = taken ? (ac < 7 ? ac + 1 : ac) : (ac > 0 ? ac - 1 : ac);
          A.set(ix[r[ALT]], mk(eTag(a), ac, eU(a)));
        } else {
          baseUpdate(pc, taken);
        }
      }
      c = taken ? (c < 7 ? c + 1 : c) : (c > 0 ? c - 1 : c);
      if (bool(r[PPRED]) != bool(r[APRED])) {
        if (bool(r[PPRED]) == taken) { if (u < 3) u++; } else { if (u > 0) u--; }
      }
      T.set(ix[r[PROV]], mk(eTag(e), c, u));
    } else {
      baseUpdate(pc, taken);
    }

    // graceful aging of useful counters: alternately clear the high and low bit
    uint64_t tick = uint64_t(uTick_.get()) + 1;
    if ((tick & ((1ULL << U_RESET_LOG) - 1)) == 0) {
      int keep = (tick >> U_RESET_LOG) & 1 ? 1 : 2;   // clear MSB, then LSB
      for (unsigned i = 0; i < NT; ++i) {
        Table& T = tab(i);
        for (uint64_t k = 0; k < T.size(); ++k) {
          int64_t e = T.get(k);
          T.set(k, mk(eTag(e), eCtr(e), eU(e) & keep));
        }
      }
    }
    uTick_.set(tick & ((1ULL << (U_RESET_LOG + 1)) - 1));

    // histories
    bool c0 = (uint64_t(g0_.get()) >> 63) & 1, c1 = (uint64_t(g1_.get()) >> 63) & 1;
    g2_.shiftIn(c1);
    g1_.shiftIn(c0);
    g0_.shiftIn(taken);
    lhist_.set(lIdx(pc), taken ? 1 : 0);
    uint64_t pm = (1ULL << PHIST_W) - 1;
    phist_.set(int64_t(((uint64_t(phist_.get()) << 1) ^ (pc ^ (pc >> 4))) & pm));
  }
};

REGISTER_PREDICTOR("mine", MyPredictor);
