#include "predictor.h"

class TournamentPredictor : public BranchPredictor {
  static constexpr unsigned LOCAL_ENTRIES = 2048;
  static constexpr unsigned LOCAL_MASK = LOCAL_ENTRIES - 1;
  static constexpr unsigned LOCAL_HIST_BITS = 11;
  static constexpr uint64_t LOCAL_HIST_MASK = (1ULL << LOCAL_HIST_BITS) - 1;

  static constexpr unsigned GLOBAL_HIST_BITS = 13;
  static constexpr unsigned GLOBAL_ENTRIES = 8192;
  static constexpr unsigned GLOBAL_MASK = GLOBAL_ENTRIES - 1;

  static constexpr unsigned CHOOSER_ENTRIES = 8192;
  static constexpr unsigned CHOOSER_MASK = CHOOSER_ENTRIES - 1;

  Table lht_{LOCAL_ENTRIES, LOCAL_HIST_BITS, 0, Unsigned, "lht"};
  Table lpht_{1ULL << LOCAL_HIST_BITS, 2, 2, Unsigned, "lpht"};

  Register ghr_{GLOBAL_HIST_BITS, 0, Unsigned, "ghr"};
  Table gpht_{GLOBAL_ENTRIES, 2, 2, Unsigned, "gpht"};

  Table chooser_{CHOOSER_ENTRIES, 2, 2, Unsigned, "chooser"};

  uint64_t getLocalHistory(uint64_t pc) const {
    uint64_t idx = (pc >> 2) & LOCAL_MASK;
    return lht_.get(idx);
  }

  uint64_t getGlobalIndex(uint64_t pc) const {
    return ((pc >> 2) ^ static_cast<uint64_t>(ghr_.get())) & GLOBAL_MASK;
  }

  uint64_t getChooserIndex(uint64_t pc) const {
    return (pc >> 2) & CHOOSER_MASK;
  }

 public:
  bool predict(uint64_t pc) override {
    uint64_t lhist = getLocalHistory(pc);
    bool local_pred = lpht_.get(lhist) >= 2;

    uint64_t gidx = getGlobalIndex(pc);
    bool global_pred = gpht_.get(gidx) >= 2;

    uint64_t cidx = getChooserIndex(pc);
    bool choose_global = chooser_.get(cidx) >= 2;

    return choose_global ? global_pred : local_pred;
  }

  void update(uint64_t pc, bool taken) override {
    uint64_t lidx = (pc >> 2) & LOCAL_MASK;
    uint64_t lhist = lht_.get(lidx);
    bool local_pred = lpht_.get(lhist) >= 2;

    uint64_t gidx = getGlobalIndex(pc);
    bool global_pred = gpht_.get(gidx) >= 2;

    uint64_t cidx = getChooserIndex(pc);

    // Update chooser if predictions differed
    if (local_pred != global_pred) {
      if (global_pred == taken) {
        chooser_.inc(cidx); // favor global
      } else {
        chooser_.dec(cidx); // favor local
      }
    }

    // Update predictors
    if (taken) lpht_.inc(lhist); else lpht_.dec(lhist);
    if (taken) gpht_.inc(gidx); else gpht_.dec(gidx);

    // Update histories
    uint64_t new_lhist = ((lhist << 1) | (taken ? 1 : 0)) & LOCAL_HIST_MASK;
    lht_.set(lidx, new_lhist);
    ghr_.shiftIn(taken);
  }
};

REGISTER_PREDICTOR("tournament", TournamentPredictor);
