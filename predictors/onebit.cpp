#include "predictor.h"

class OneBitPredictor : public BranchPredictor {
  static constexpr unsigned INDEX_BITS = 16;
  static constexpr uint64_t NUM_ENTRIES = 1ULL << INDEX_BITS;
  static constexpr uint64_t INDEX_MASK = NUM_ENTRIES - 1;

  Table table_{NUM_ENTRIES, 1, 0, Unsigned, "table"};

  uint64_t getIndex(uint64_t pc) const {
    return (pc >> 2) & INDEX_MASK;
  }

 public:
  bool predict(uint64_t pc) override {
    return table_.get(getIndex(pc)) == 1;
  }

  void update(uint64_t pc, bool taken) override {
    table_.set(getIndex(pc), taken ? 1 : 0);
  }
};

REGISTER_PREDICTOR("onebit", OneBitPredictor);
