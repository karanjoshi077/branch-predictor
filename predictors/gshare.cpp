#include "predictor.h"

class GsharePredictor : public BranchPredictor {
  // 14-bit index gives 16384 entries.
  // 16384 * 2 bits = 32768 bits for table + 14 bits for GHR = 32782 bits (< 64 Kbit).
  static constexpr unsigned INDEX_BITS = 14;
  static constexpr unsigned HIST_BITS = 14;
  static constexpr uint64_t NUM_ENTRIES = 1ULL << INDEX_BITS;
  static constexpr uint64_t INDEX_MASK = NUM_ENTRIES - 1;

  Register ghr_{HIST_BITS, 0, Unsigned, "ghr"};
  Table pht_{NUM_ENTRIES, 2, 2, Unsigned, "pht"};

  uint64_t getIndex(uint64_t pc) const {
    return ((pc >> 2) ^ static_cast<uint64_t>(ghr_.get())) & INDEX_MASK;
  }

 public:
  bool predict(uint64_t pc) override {
    return pht_.get(getIndex(pc)) >= 2;
  }

  void update(uint64_t pc, bool taken) override {
    uint64_t idx = getIndex(pc);
    if (taken) {
      pht_.inc(idx);
    } else {
      pht_.dec(idx);
    }
    ghr_.shiftIn(taken);
  }
};

REGISTER_PREDICTOR("gshare", GsharePredictor);
