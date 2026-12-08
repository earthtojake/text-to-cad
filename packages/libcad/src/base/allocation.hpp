// allocation.hpp: the bounds on what the core allocates (allocation.cpp), kernel-free.
#pragma once

#include <cstddef>

namespace cad {

// allocation.cpp: the most any one allocation may take (in a build that defines CAD_ALLOCATION_LIMIT; none in the
// library, which no build defines it for): what a read of a damaged file allocates past it is refused. A scope
// narrows it while it lasts.
void limit_allocations(size_t bound);
// The instance's memory budget (allocation.cpp): the host's (0 for none), a read's (the larger of those allowed so
// far), the one in effect (the smaller of the two that are set; 0 for none), and the live and peak heap bytes.
void set_host_budget(size_t bytes);
void new_call();  // each ABI call's start: the unwinding reserve closed again
bool budget_refused();  // whether this call had an allocation refused for the budget
void allow_read(size_t bytes);
size_t memory_budget();
size_t live_bytes();
size_t peak_bytes();
struct AllocationLimit {
  explicit AllocationLimit(size_t bound);
  ~AllocationLimit();
  size_t held = 0;
};

}  // namespace cad
