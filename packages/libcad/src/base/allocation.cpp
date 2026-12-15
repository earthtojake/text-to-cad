// allocation.cpp: the core's memory held to bounds, so a damaged file is refused rather than grown into, in a build
// that defines CAD_ALLOCATION_LIMIT. No build of the library does: it has the system's allocator and neither bound,
// and every function below does nothing (cad_set_memory_budget among them) or answers zero (README.md, "Memory").
// Where it is defined, two bounds:
//   - one allocation's: OCCT reads a count from the file and allocates that many before it finds the file short;
//   - the instance's whole budget: the bytes held live by every allocation at once, which a damaged file can also
//     grow in many allocations each under the first bound. The host sets it (cad_set_memory_budget), and each read
//     narrows it by the input's size (abi.cpp's read_budget), so a small file cannot take the machine's whole.
// A refused allocation throws std::bad_alloc from the allocator itself (allow, below), which the ABI's boundary
// refuses in one line; where it meets code that may not throw, the process ends. Such a build links malloc, calloc,
// realloc, the aligned allocations, free and the C++ exception's own allocation through these (the linker's --wrap
// of each), each block counted at its usable size.
#include <cerrno>
#include <new>
#include <cstddef>
#include <cstdint>

#include "allocation.hpp"

#if defined(CAD_ALLOCATION_LIMIT)
#include <malloc.h>

extern "C" {
void* __real_malloc(size_t size);
void* __real_calloc(size_t count, size_t size);
void* __real_realloc(void* ptr, size_t size);
void* __real_memalign(size_t alignment, size_t size);
void* __real_aligned_alloc(size_t alignment, size_t size);
int __real_posix_memalign(void** out, size_t alignment, size_t size);
void __real_free(void* ptr);
void* __real___cxa_allocate_exception(size_t size) noexcept;
void* __real_sbrk(intptr_t increment);
}

namespace {
// No answer of the core allocates a gibibyte in one piece; a read narrows it further (abi.cpp).
size_t limit = size_t(1) << 30;
// The live bytes the instance may hold: the host's budget, narrowed by what is read; 0 for none.
size_t host_budget = 0, read_budget = 0;
size_t live = 0, peak = 0;

size_t budget() {
  if (!host_budget) return read_budget;
  if (!read_budget) return host_budget;
  return host_budget < read_budget ? host_budget : read_budget;
}

// Once an allocation is refused for the budget, what is thrown must still be made: C++ allocates the exception
// itself (always: `exempt`), and OCCT's unwinding a little more. So until the call returns (cad::new_call), blocks of up
// to UNWIND_BLOCK pass, up to UNWIND_RESERVE past the budget.
constexpr size_t UNWIND_BLOCK = size_t(64) << 10, UNWIND_RESERVE = size_t(16) << 20;
bool unwinding = false;
bool exempt = false;

// A refused allocation throws std::bad_alloc from the allocator itself rather than answer NULL: OCCT's STEP lexer
// (C, StepFile) and other C code write through a NULL they are given, which in WebAssembly is no trap but a write
// into the module's own low memory (measured: the bound above overwritten, the module then refusing every
// allocation). Thrown, it unwinds to the ABI's boundary and is refused there in one line; where it meets a frame that
// may not throw (a destructor), the module traps instead, contained to the instance.
void allow(size_t size, size_t freed = 0) {
  if (exempt) return;
  if (size > limit) throw std::bad_alloc();
  const size_t most = budget();
  if (!most) return;
  const size_t after = live - (freed < live ? freed : live) + size;
  if (after <= most) return;
  if (unwinding && size <= UNWIND_BLOCK && after <= most + UNWIND_RESERVE) return;
  unwinding = true;
  throw std::bad_alloc();
}

// The instance's linear memory held to the host's budget itself, not only its live bytes: what a fragmented heap
// leaves free between blocks still counts against the device. The heap grows only through sbrk (dlmalloc's), which
// refuses past the host's number (a refusal's unwinding, and the exception it throws, up to UNWIND_RESERVE past it);
// the allocator then answers that refusal as any other (`out of budget:`, after let_go and one more try).
void* refuse_growth() {
  errno = ENOMEM;
  return reinterpret_cast<void*>(-1);
}

// What the real allocator answered NULL to (the heap could not grow): refused as the budget refuses, unless it is
// the exception being made (exempt), which takes NULL and terminates, contained to the instance.
void* given(void* ptr) {
  if (ptr || exempt) return ptr;
  unwinding = true;
  throw std::bad_alloc();
}

void held(void* ptr) {
  if (!ptr) return;
  live += malloc_usable_size(ptr);
  if (live > peak) peak = live;
}

void released(void* ptr) {
  if (!ptr) return;
  const size_t size = malloc_usable_size(ptr);
  live = size < live ? live - size : 0;
}
}  // namespace

extern "C" {
void* __wrap_sbrk(intptr_t increment) {
  if (host_budget && increment > 0) {
    const uintptr_t top = reinterpret_cast<uintptr_t>(__real_sbrk(0)) + (uintptr_t)increment;
    const uintptr_t most = host_budget + ((unwinding || exempt) ? UNWIND_RESERVE : 0);
    if (top > most) return refuse_growth();
  }
  return __real_sbrk(increment);
}
void* __wrap_malloc(size_t size) {
  allow(size);
  void* ptr = given(__real_malloc(size));
  held(ptr);
  return ptr;
}
void* __wrap_calloc(size_t count, size_t size) {
  if (size && count > SIZE_MAX / size) throw std::bad_alloc();
  allow(count * size);
  void* ptr = given(__real_calloc(count, size));
  held(ptr);
  return ptr;
}
void* __wrap_realloc(void* ptr, size_t size) {
  const size_t before = ptr ? malloc_usable_size(ptr) : 0;
  allow(size, before);
  void* moved = __real_realloc(ptr, size);
  if (!moved && size) given(nullptr);  // the old block stands, counted as it was
  live = before < live ? live - before : 0;
  held(moved);
  return moved;
}
void* __wrap_memalign(size_t alignment, size_t size) {
  allow(size);
  void* ptr = given(__real_memalign(alignment, size));
  held(ptr);
  return ptr;
}
void* __wrap_aligned_alloc(size_t alignment, size_t size) {
  allow(size);
  void* ptr = given(__real_aligned_alloc(alignment, size));
  held(ptr);
  return ptr;
}
int __wrap_posix_memalign(void** out, size_t alignment, size_t size) {
  allow(size);
  const int failed = __real_posix_memalign(out, alignment, size);
  if (failed) {
    given(nullptr);
    return failed;
  }
  held(*out);
  return failed;
}
void* __wrap___cxa_allocate_exception(size_t size) noexcept {
  exempt = true;
  void* thrown = __real___cxa_allocate_exception(size);
  exempt = false;
  return thrown;
}
void __wrap_free(void* ptr) {
  released(ptr);
  __real_free(ptr);
}
}
#endif

namespace cad {

AllocationLimit::AllocationLimit(size_t bound) {
#if defined(CAD_ALLOCATION_LIMIT)
  held = limit;
  limit = bound < limit ? bound : limit;
#else
  (void)bound;
#endif
}

AllocationLimit::~AllocationLimit() {
#if defined(CAD_ALLOCATION_LIMIT)
  limit = held;
#endif
}

void limit_allocations(size_t bound) {
#if defined(CAD_ALLOCATION_LIMIT)
  limit = bound;
#else
  (void)bound;
#endif
}

void new_call() {
#if defined(CAD_ALLOCATION_LIMIT)
  unwinding = false;
#endif
}

bool budget_refused() {
#if defined(CAD_ALLOCATION_LIMIT)
  return unwinding;
#else
  return false;
#endif
}

void set_host_budget(size_t bytes) {
#if defined(CAD_ALLOCATION_LIMIT)
  host_budget = bytes;
#else
  (void)bytes;
#endif
}

void allow_read(size_t bytes) {
#if defined(CAD_ALLOCATION_LIMIT)
  if (bytes > read_budget) read_budget = bytes;
#else
  (void)bytes;
#endif
}

size_t memory_budget() {
#if defined(CAD_ALLOCATION_LIMIT)
  return budget();
#else
  return 0;
#endif
}

size_t live_bytes() {
#if defined(CAD_ALLOCATION_LIMIT)
  return live;
#else
  return 0;
#endif
}

size_t peak_bytes() {
#if defined(CAD_ALLOCATION_LIMIT)
  return peak;
#else
  return 0;
#endif
}

}  // namespace cad
