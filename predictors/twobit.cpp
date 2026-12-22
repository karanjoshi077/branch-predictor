#include "predictor.h"

class TwoBitPredictor : public BranchPredictor {
  static constexpr unsigned INDEX_BITS = 15;
  static constexpr uint64_t NUM_ENTRIES = 1ULL << INDEX_BITS;
  static constexpr uint64_t INDEX_MASK = NUM_ENTRIES - 1;

  // 32768 entries of 2-bit counters = 65536 bits (exact 64 Kbit budget).
  // Initialized to 2 (Weakly Taken).
  Table table_{NUM_ENTRIES, 2, 2, Unsigned, "bimodal_table"};

  uint64_t getIndex(uint64_t pc) const {
    return (pc >> 2) & INDEX_MASK;
  }

 public:
  bool predict(uint64_t pc) override {
    return table_.get(getIndex(pc)) >= 2;
  }

  void update(uint64_t pc, bool taken) override {
    uint64_t idx = getIndex(pc);
    if (taken) {
      table_.inc(idx);
    } else {
      table_.dec(idx);
    }
  }
};

REGISTER_PREDICTOR("twobit", TwoBitPredictor);
