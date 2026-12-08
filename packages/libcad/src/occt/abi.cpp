// abi.cpp: the C ABI (include/libcad.h). Every call catches what the kernel throws and answers NULL (or 0)
// with cad_last_error set (a call that succeeds leaves it as it was); the only state is the table of open documents and
// each thread's last error.
// Threads (the native library, called from a host's threads at once): the last error is the calling thread's; the
// table has a lock of its own and each document another, so calls on different documents run at once and calls on
// one document one after another; a read and a STEP written take the one exchange lock besides, since OCCT's
// translator parameters (Interface_Static), its STEP controller and the reads' kept failures are the process's.
#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <cstring>
#include <map>
#include <memory>
#include <mutex>
#include <new>
#include <set>
#include <stdexcept>
#include <string>

#include <Standard_Failure.hxx>
#include <Standard_OutOfMemory.hxx>
#include <Standard_Version.hxx>

#include "../../include/libcad.h"
#include "core.hpp"
#include "../base/canonical.hpp"
#include "../dxf/dxf.hpp"
#include "exports.hpp"
#include "../mesh/file.hpp"
#include "../base/profile.hpp"
#include "../render/render.hpp"
#include "../base/text.hpp"

namespace {

// An open document and the lock its calls hold.
struct Open {
  std::mutex lock;
  std::unique_ptr<cad::Document> doc;
  std::unique_ptr<std::string> drawing;  // a DXF's (cad_open_dxf): its payload, made when it was read
};
std::mutex table;  // documents and next_handle
std::map<int32_t, std::shared_ptr<Open>> documents;
int32_t next_handle = 1;
std::mutex exchange;  // a read, or a STEP written
thread_local std::string last_error;

// A document held for one call: its entry kept (a close waits for the call), its lock taken.
class Held {
 public:
  explicit Held(int32_t doc) {
    {
      std::lock_guard<std::mutex> hold(table);
      auto found = documents.find(doc);
      if (found == documents.end()) throw std::invalid_argument("no open document " + std::to_string(doc));
      open_ = found->second;
    }
    lock_ = std::unique_lock<std::mutex>(open_->lock);
    if (!open_->doc && open_->drawing)
      throw std::invalid_argument("the handle is of a DXF drawing (cad_open_dxf): it answers cad_drawing alone");
    if (!open_->doc) throw std::invalid_argument("no open document " + std::to_string(doc));
  }
  cad::Document& operator*() const { return *open_->doc; }

 private:
  std::shared_ptr<Open> open_;
  std::unique_lock<std::mutex> lock_;
};

int32_t opened(std::unique_ptr<cad::Document> doc, std::unique_ptr<std::string> drawing = nullptr) {
  auto entry = std::make_shared<Open>();
  entry->doc = std::move(doc);
  entry->drawing = std::move(drawing);
  std::lock_guard<std::mutex> hold(table);
  const int32_t handle = next_handle++;
  documents[handle] = std::move(entry);
  return handle;
}

uint8_t* result(const std::string& data, uint32_t* out_len) {
  const uint32_t length = cad::size32(data.size(), "the answer");
  uint8_t* out = static_cast<uint8_t*>(std::malloc(data.size() ? data.size() : 1));
  if (!out) throw std::bad_alloc();
  std::memcpy(out, data.data(), data.size());
  if (out_len) *out_len = length;
  return out;
}

// A document of a file: one opened from a part's shape bytes alone (cad_open_shape) has no structure and no exports.
cad::Document& whole(cad::Document& d) {
  if (d.loose) throw std::invalid_argument("the handle is of a part's shape bytes alone (cad_open_shape): it holds no document");
  return d;
}

cad::Part& part(cad::Document& d, int32_t index) {
  if (index < 0 || index >= (int32_t)d.parts.size())
    throw std::out_of_range("the document has no part " + std::to_string(index) + " (it has " +
                            std::to_string(d.parts.size()) + ")");
  return *d.parts[index];
}

// A failed allocation's refusal: "out of memory". Past the instance's budget (cad_set_memory_budget, narrowed by the
// read), which only a build that defines CAD_ALLOCATION_LIMIT holds (allocation.cpp; the native library has none), it
// starts "out of budget:" instead, a fixed first word the host tests to say the document is too large for it.
std::string out_of_memory() {
  const size_t budget = cad::memory_budget();
  if (budget && cad::budget_refused())
    return "out of budget: the document needs more than its budget of " + std::to_string(budget >> 20) + " MB";
  return "out of memory";
}

// What every part's geometry holds that can be made again from its shape bytes: its mesh buffer, its topology and
// the shape made again for a document's further parts of it (the host keeps the answers it was given). Let go of all
// at once; the count of what was let go.
size_t let_go() {
  size_t freed = 0;
  std::lock_guard<std::mutex> hold(table);
  for (auto& [handle, open] : documents) {
    std::unique_lock<std::mutex> busy(open->lock, std::try_to_lock);  // one another thread is in is let be
    if (!busy || !open->doc) continue;
    for (auto& p : open->doc->parts) {
      cad::Geometry& g = *p->geometry;
      std::unique_lock<std::mutex> ours(g.lock, std::try_to_lock);  // likewise, a geometry another document's call is in
      if (!ours) continue;
      if (g.topology) { g.topology.reset(); ++freed; }
      if (g.mesh) {
        g.mesh.reset();
        g.unmeshed.clear();
        g.verdicts.clear();
        ++freed;
      }
      freed += cad::let_go_again(g);
    }
  }
  // Parts given and held by no open document (parts.cpp): theirs too. The pool's lock is taken after the table's here
  // and nowhere before it.
  return freed + cad::let_go_given();
}

// One attempt at a call; any exception becomes `fallback` with the last error said. Only a refused call sets the
// thread's last error, and nothing clears it: the line a host reads after a refusal is that refusal's, whatever
// succeeded on the thread in between (a finalizer's cad_close, a cad_free, another document's answer).
template <typename T, typename F>
T attempt(T fallback, F& call) {
  std::string error;
  try {
    cad::new_call();
    return call();
  } catch (const Standard_OutOfMemory&) {
    error = out_of_memory();
  } catch (const std::bad_alloc&) {
    error = out_of_memory();
  } catch (const Standard_Failure& failure) {
    error = std::string(failure.ExceptionType()) + ": " + failure.what();
  } catch (const std::exception& failure) {
    error = failure.what();
  } catch (...) {
    error = "unknown error";
  }
  // OCCT rethrows a failed allocation as its own failure, naming where: the cause is what the host can act on.
  if (cad::budget_refused() && error.rfind("out of budget", 0) != 0)
    error = out_of_memory() + " (" + error.substr(0, error.find('\n')) + ")";
  if (error.empty()) error = "error";
  // One line, bounded, no control character, whatever text of the file the refusal carries (text.hpp).
  last_error = cad::one_line(error);
  return fallback;
}

// Runs one call. One refused for the budget lets go of every part's mesh and topology (let_go: what the host was
// already given, made again when asked) and runs once more, so a call is refused only where what it needs itself
// does not fit, not for what earlier calls left held.
template <typename T, typename F>
T guarded(T fallback, F&& call) {
  T answer = attempt(fallback, call);
  if (answer == fallback && cad::budget_refused() && let_go()) answer = attempt(fallback, call);
  return answer;
}

// The geometry's topology kept for its picks and, under CAD_SHARED_PART (the default), its whole table and measures:
// its lock held by the caller.
static cad::Topology& kept(cad::Geometry& g) {
  if (!g.topology) g.topology = std::make_unique<cad::Topology>(g.bytes);
  return *g.topology;
}

// A whole-part answer from the part's one topology (CAD_SHARED_PART), or from its own read (CAD_FACTS_V1).
template <typename F>
static uint8_t* with_topology(int32_t doc, int32_t index, uint32_t* out_len, F&& answer) {
  Held held(doc);
  cad::Geometry& g = *part(*held, index).geometry;
  std::lock_guard<std::mutex> busy(g.lock);
  cad::Json out;
#if defined(CAD_SHARED_PART)
  answer(kept(g), out, g);
#else
  cad::Topology topology(g.bytes);
  answer(topology, out, g);
#endif
  return result(out.out, out_len);
}

}  // namespace

extern "C" {

uint32_t cad_abi_version(void) { return CAD_ABI_VERSION; }

const char* cad_occt_version(void) { return OCC_VERSION_COMPLETE; }

const char* cad_last_error(void) { return last_error.c_str(); }

void* cad_alloc(uint32_t size) {
  // The allocator throws where it refuses (allocation.cpp): to the host, as NULL.
  cad::new_call();
  try {
    return std::malloc(size ? size : 1);
  } catch (...) {
    last_error = out_of_memory();
    return nullptr;
  }
}

void cad_free(void* ptr) { std::free(ptr); }

void cad_set_memory_budget(uint64_t bytes) {
  cad::set_host_budget(size_t(std::min<uint64_t>(bytes, uint64_t(SIZE_MAX))));
}

uint8_t* cad_memory(uint32_t* out_len) {
  return guarded<uint8_t*>(nullptr, [&] {
    std::string out = "{\"budget\":" + std::to_string(cad::memory_budget()) + ",\"live\":" +
                      std::to_string(cad::live_bytes()) + ",\"peak\":" + std::to_string(cad::peak_bytes()) + "}";
    return result(out, out_len);
  });
}

namespace {
// What a read may hold live, by its input's size: a floor every small honest document stays far under (the 27
// measured peak at 13 MB or less, every part meshed, tabled, grouped, measured and exported), and a multiple of the
// size past the largest honest reads measured, about 1.8 and 2.2 times theirs (the robot's .xbf peaked at 13.2 times
// its size, its STEP at 7.4 times). The instance's budget is the smaller of this and the host's.
// This and each open's bound on one allocation (cad::AllocationLimit) hold only in a build that defines
// CAD_ALLOCATION_LIMIT (allocation.cpp); in the native library, which none does, both do nothing.
constexpr uint64_t READ_FLOOR = uint64_t(256) << 20;
constexpr uint64_t XBF_TIMES = 24, STEP_TIMES = 16, DXF_TIMES = 32, MESH_TIMES = 64;
size_t read_budget(uint32_t size, uint64_t times) {
  const uint64_t bytes = READ_FLOOR + uint64_t(size) * times;
  return size_t(std::min<uint64_t>(bytes, uint64_t(SIZE_MAX)));
}
}  // namespace

int32_t cad_open_xbf(const uint8_t* data, uint32_t size, const char* stem, uint32_t stem_len) {
  return guarded<int32_t>(0, [&] {
    CAD_SCOPE(open_rest);
    if (!data && size) throw std::invalid_argument("no data");
    // A read allocates what its file's counts say: no one piece past 64 times the file (256 MB at least), so a count
    // a damaged file made huge is refused, not grown into.
    cad::AllocationLimit bound(std::max<size_t>(size_t(256) << 20, size_t(std::min<uint64_t>(uint64_t(size) * 64, uint64_t(1) << 30))));
    cad::allow_read(read_budget(size, XBF_TIMES));
    std::unique_lock<std::mutex> reading(exchange);
    auto doc = cad::open_xbf(data, size, stem && stem_len ? std::string(stem, stem_len) : std::string());
    reading.unlock();
    return opened(std::move(doc));
  });
}

int32_t cad_open_step(const uint8_t* data, uint32_t size, const char* stem, uint32_t stem_len) {
  return guarded<int32_t>(0, [&] {
    if (!data || !size) throw std::invalid_argument("no data");
    // A STEP's read takes about five times its size (its entities parsed, then its shapes): past this one it would
    // hold more than 3 GiB at once, so it is refused before it is read.
    constexpr uint32_t MAX_STEP = 640u << 20;
    if (size > MAX_STEP)
      throw std::length_error("the STEP is " + std::to_string(size >> 20) + " MB: more than libcad reads (" +
                              std::to_string(MAX_STEP >> 20) + " MB at most)");
    cad::AllocationLimit bound(std::max<size_t>(size_t(256) << 20, size_t(std::min<uint64_t>(uint64_t(size) * 8, uint64_t(1) << 30))));
    cad::allow_read(read_budget(size, STEP_TIMES));
    std::unique_lock<std::mutex> reading(exchange);
    auto doc = cad::open_step(data, size, stem && stem_len ? std::string(stem, stem_len) : std::string());
    reading.unlock();
    return opened(std::move(doc));
  });
}

int32_t cad_open_shape(const uint8_t* data, uint32_t size) {
  return guarded<int32_t>(0, [&] {
    if (!data || !size) throw std::invalid_argument("no data");
    // A part's bytes are read as an .xbf holding them alone would be: the same bound on one allocation and budget.
    cad::AllocationLimit bound(std::max<size_t>(size_t(256) << 20, size_t(std::min<uint64_t>(uint64_t(size) * 64, uint64_t(1) << 30))));
    cad::allow_read(read_budget(size, XBF_TIMES));
    return opened(cad::open_shape(data, size));
  });
}

uint8_t* cad_canonical(const uint8_t* data, uint32_t size, uint32_t* out_len) {
  return guarded<uint8_t*>(nullptr, [&] {
    if (!data || !size) throw std::invalid_argument("no data");
    // No kernel reads them: the bytes are walked as bytes, each read held to their end (base/canonical.cpp).
    std::string bytes(reinterpret_cast<const char*>(data), size);
    cad::make_canonical(bytes);
    return result(bytes, out_len);
  });
}

namespace {
char* part_given(const uint8_t* data, uint32_t size, bool canonical, uint32_t* out_len) {
  return guarded<char*>(nullptr, [&] {
    if (!data || !size) throw std::invalid_argument("no data");
    // A part given is read as cad_open_shape reads one: the same bound on one allocation, and a read by its budget.
    cad::AllocationLimit bound(std::max<size_t>(size_t(256) << 20, size_t(std::min<uint64_t>(uint64_t(size) * 64, uint64_t(1) << 30))));
    cad::allow_read(read_budget(size, XBF_TIMES));
    return reinterpret_cast<char*>(result(cad::give_part(data, size, canonical), out_len));
  });
}

char* parts_lacked(const char* keys, uint32_t keys_len, bool canonical, uint32_t* out_len) {
  return guarded<char*>(nullptr, [&] {
    std::string out = "[";
    for (const std::string& key : cad::parts_lacking(cad::keys_of(keys, keys_len), canonical))
      out += (out.size() > 1 ? ",\"" : "\"") + key + "\"";
    return reinterpret_cast<char*>(result(out + "]", out_len));
  });
}

uint32_t parts_kept(const char* keys, uint32_t keys_len, bool canonical) {
  return guarded<uint32_t>(0, [&] {
    const std::vector<std::string> named = cad::keys_of(keys, keys_len);
    if (canonical) {
      // A model's document kept to be patched (cad_xbf_parts) goes with a part it names: under the lock it is saved in.
      std::lock_guard<std::mutex> making(exchange);
      cad::let_go_kept(named);
    }
    return cad::size32(cad::keep_parts(named, canonical), "the parts");
  });
}
}  // namespace

char* cad_part_give(const uint8_t* data, uint32_t size, uint32_t* out_len) { return part_given(data, size, false, out_len); }
char* cad_parts_lacking(const char* keys, uint32_t keys_len, uint32_t* out_len) { return parts_lacked(keys, keys_len, false, out_len); }
uint32_t cad_parts_keep(const char* keys, uint32_t keys_len) { return parts_kept(keys, keys_len, false); }

char* cad_part_give_canonical(const uint8_t* data, uint32_t size, uint32_t* out_len) { return part_given(data, size, true, out_len); }
char* cad_parts_lacking_canonical(const char* keys, uint32_t keys_len, uint32_t* out_len) { return parts_lacked(keys, keys_len, true, out_len); }
uint32_t cad_parts_keep_canonical(const char* keys, uint32_t keys_len) { return parts_kept(keys, keys_len, true); }

int32_t cad_open_parts(const char* description, uint32_t description_len) {
  return guarded<int32_t>(0, [&] {
    if (!description || !description_len) throw std::invalid_argument("no description");
    cad::allow_read(read_budget(description_len, XBF_TIMES));
    // The document is made of shapes other documents hold too, by a shape tool whose naming is the process's: under
    // the lock a read and a STEP written take.
    std::unique_lock<std::mutex> making(exchange);
    auto doc = cad::open_parts(description, description_len);
    making.unlock();
    return opened(std::move(doc));
  });
}

int32_t cad_open_dxf(const uint8_t* data, uint32_t size) {
  return guarded<int32_t>(0, [&] {
    if (!data || !size) throw std::invalid_argument("no data");
    // A drawing is read whole when it is opened, its payload made then: whatever refuses it refuses the open.
    cad::AllocationLimit bound(std::max<size_t>(size_t(256) << 20, size_t(std::min<uint64_t>(uint64_t(size) * 64, uint64_t(1) << 30))));
    cad::allow_read(read_budget(size, DXF_TIMES));
    std::string made;
    made = cad::dxf::payload(data, size);
    return opened(nullptr, std::make_unique<std::string>(std::move(made)));
  });
}

uint8_t* cad_drawing(int32_t doc, uint32_t* out_len) {
  return guarded<uint8_t*>(nullptr, [&] {
    std::shared_ptr<Open> open;
    {
      std::lock_guard<std::mutex> hold(table);
      auto found = documents.find(doc);
      if (found == documents.end()) throw std::invalid_argument("no open document " + std::to_string(doc));
      open = found->second;
    }
    std::lock_guard<std::mutex> busy(open->lock);
    if (!open->drawing)
      throw std::invalid_argument("the handle is of a document, not a drawing: cad_drawing answers a DXF's (cad_open_dxf)");
    return result(*open->drawing, out_len);
  });
}

// A still asks no document: its scene and payloads are the caller's, read while it draws.
uint8_t* cad_render(const char* scene, uint32_t scene_len, const uint8_t* blob, uint32_t blob_len, uint32_t* out_len) {
  return guarded<uint8_t*>(nullptr, [&] {
    if (!scene) throw std::invalid_argument("no scene");
    if (!blob && blob_len) throw std::invalid_argument("no payloads");
    return result(cad::render(std::string(scene, scene_len), blob, blob_len), out_len);
  });
}

// A close answers nothing and is never refused, so it leaves the thread's last error as it was: a host may close a
// document between a refused call and its cad_last_error (Python's finalizer does, on the same thread).
void cad_close(int32_t doc) {
  try {
    std::shared_ptr<Open> entry;
    {
      std::lock_guard<std::mutex> hold(table);
      auto found = documents.find(doc);
      if (found == documents.end()) return;
      entry = std::move(found->second);
      documents.erase(found);
    }
    std::lock_guard<std::mutex> busy(entry->lock);  // after a call in flight on it
    entry->doc.reset();
    entry->drawing.reset();
  } catch (...) {
    // Letting go allocates nothing; a lock that fails to be taken leaves the document to the process's end.
  }
}

uint8_t* cad_structure(int32_t doc, uint32_t* out_len) {
  return guarded<uint8_t*>(nullptr, [&] { Held held(doc);
    return result(cad::structure(whole(*held)), out_len); });
}

uint8_t* cad_shape_bytes(int32_t doc, int32_t index, uint32_t* out_len) {
  return guarded<uint8_t*>(nullptr, [&] { Held held(doc);
    return result(part(*held, index).geometry->bytes, out_len); });
}

uint8_t* cad_mesh(int32_t doc, int32_t index, uint32_t* out_len) {
  return guarded<uint8_t*>(nullptr, [&] {
    CAD_SCOPE(mesh_rest);
    // Kept on the part's geometry: its exports read it again, and its whole table checks the faces it left unmeshed.
    Held held(doc);
    cad::Geometry& g = *part(*held, index).geometry;
    std::lock_guard<std::mutex> busy(g.lock);
    return result(*cad::part_mesh(g), out_len);
  });
}

uint8_t* cad_mesh_within(int32_t doc, int32_t index, double tolerance, double angle, uint32_t* out_len) {
  return guarded<uint8_t*>(nullptr, [&] {
    CAD_SCOPE(mesh_rest);
    if (!(tolerance >= 0) || !(angle >= 0) || std::isinf(tolerance) || std::isinf(angle))
      throw std::invalid_argument("a tolerance and an angle are each a finite number, 0 for cad's own");
    // Of the part's shape bytes, for this call alone: the part's own mesh is neither made nor replaced.
    Held held(doc);
    cad::Geometry& g = *part(*held, index).geometry;
    std::lock_guard<std::mutex> busy(g.lock);
    return result(cad::mesh_bytes(g.bytes, nullptr, nullptr, tolerance, angle), out_len);
  });
}

int32_t cad_give_mesh(int32_t doc, int32_t index, const uint8_t* data, uint32_t size, const char* unmeshed,
                     uint32_t unmeshed_len) {
  return guarded<int32_t>(0, [&] {
    if (!data || size < 80 || std::memcmp(data, "XBM2", 4) != 0) throw std::invalid_argument("not a mesh buffer");
    // The writers read its arrays where its header says they are (mesh_arrays): each held to the buffer, every index
    // to its nodes and every face's range to its indices, so a buffer of another's is refused, never read past.
    uint32_t header[20];
    std::memcpy(header, data, 80);
    const uint64_t nodes = header[2], nindices = header[3], nfaces = header[4];
    const uint64_t spans[4][2] = {{header[8], nodes * 12}, {header[9], nodes * 12}, {header[10], nindices * 4},
                                  {header[11], nfaces * 12}};
    for (const auto& [at, length] : spans)
      if (at % 4 || at + length > size) throw std::invalid_argument("the mesh buffer is cut short");
    const uint8_t* indices = data + header[10];
    for (uint64_t i = 0; i < nindices; ++i) {
      uint32_t found;
      std::memcpy(&found, indices + i * 4, 4);
      if (found >= nodes) throw std::invalid_argument("the mesh buffer indexes past its nodes");
    }
    const uint8_t* faces = data + header[11];
    for (uint64_t f = 0; f < nfaces; ++f) {
      uint32_t range[3];
      std::memcpy(range, faces + f * 12, 12);
      if (uint64_t(range[1]) + range[2] > nindices) throw std::invalid_argument("the mesh buffer's faces run past it");
    }
    std::map<int, std::string> verdicts;
    std::set<int> faced;
    const cad::Value said = cad::Value::parse(unmeshed && unmeshed_len ? std::string(unmeshed, unmeshed_len) : "{}");
    if (said.kind != cad::Value::OBJECT) throw std::invalid_argument("the unmeshed faces are no JSON object");
    for (const auto& [ordinal, verdict] : said.keys) {
      if (verdict.kind != cad::Value::STRING || ordinal.empty() || ordinal.size() > 9 ||
          ordinal.find_first_not_of("0123456789") != std::string::npos)
        throw std::invalid_argument("the unmeshed faces are not each an ordinal and what is said of it");
      verdicts[std::stoi(ordinal)] = verdict.text;
      faced.insert(std::stoi(ordinal));
    }
    Held held(doc);
    cad::Geometry& g = *part(*held, index).geometry;
    std::lock_guard<std::mutex> busy(g.lock);
    g.mesh = std::make_shared<const std::string>(reinterpret_cast<const char*>(data), size);
    g.unmeshed = std::move(faced);
    g.verdicts = std::move(verdicts);
    return int32_t(1);
  });
}

uint8_t* cad_unmeshed(int32_t doc, int32_t index, uint32_t* out_len) {
  return guarded<uint8_t*>(nullptr, [&] {
    CAD_SCOPE(mesh_rest);
    // Of the part's one mesh: meshed first where it is not (or was let go since), so the answer never depends on
    // what was asked before.
    Held held(doc);
    cad::Geometry& g = *part(*held, index).geometry;
    std::lock_guard<std::mutex> busy(g.lock);
    cad::part_mesh(g);
    cad::Json out;
    out.open();
    for (const auto& [ordinal, said] : g.verdicts) out.key(ordinal).str(said);
    out.close();
    return result(out.out, out_len);
  });
}

uint8_t* cad_fact(int32_t doc, int32_t index, int32_t kind, int32_t ordinal, uint32_t* out_len) {
  return guarded<uint8_t*>(nullptr, [&] {
    CAD_SCOPE(fact_rest);
    Held held(doc);
    cad::Geometry& g = *part(*held, index).geometry;
    std::lock_guard<std::mutex> busy(g.lock);
    cad::Topology& topology = kept(g);
    cad::Json out;
    switch (kind) {
      case CAD_FACE: topology.face(out, ordinal); break;
      case CAD_EDGE: topology.edge(out, ordinal); break;
      case CAD_VERTEX: topology.vertex(out, ordinal); break;
      default: throw std::invalid_argument("no element kind " + std::to_string(kind));
    }
    return result(out.out, out_len);
  });
}

uint8_t* cad_elements(int32_t doc, int32_t index, uint32_t* out_len) {
  return guarded<uint8_t*>(nullptr, [&] {
    CAD_SCOPE(elements_rest);
    return with_topology(doc, index, out_len,
                         [](cad::Topology& t, cad::Json& out, cad::Geometry& g) {
                           // The faces its mesh leaves without triangles are marked: a part not meshed yet, or let go
                           // since (let_go), is meshed first, so the table never depends on what was asked before.
                           cad::part_mesh(g);
                           t.elements(out, g.unmeshed);
                         });
  });
}

uint8_t* cad_measure(int32_t doc, int32_t index, uint32_t* out_len) {
  return guarded<uint8_t*>(nullptr, [&] {
    CAD_SCOPE(measure_rest);
    Held held(doc);
    cad::Geometry& g = *part(*held, index).geometry;
    std::lock_guard<std::mutex> busy(g.lock);
    cad::Json out;
#if defined(CAD_SHARED_PART)
    cad::measured(out, g.bytes, &kept(g));
#else
    cad::measured(out, g.bytes);
#endif
    return result(out.out, out_len);
  });
}

uint8_t* cad_step(int32_t doc, uint32_t* out_len) {
  return guarded<uint8_t*>(nullptr, [&] {
    Held held(doc);
    std::lock_guard<std::mutex> writing(exchange);
    // A document of the canonical rule read from a file is written from its parts' canonical shapes (core.hpp).
    cad::settle(whole(*held));
    return result(cad::step_bytes(whole(*held)), out_len);
  });
}

uint8_t* cad_stl(int32_t doc, uint32_t* out_len) {
  return guarded<uint8_t*>(nullptr, [&] { Held held(doc);
    return result(cad::stl_bytes(whole(*held)), out_len); });
}

uint8_t* cad_3mf(int32_t doc, uint32_t* out_len) {
  return guarded<uint8_t*>(nullptr, [&] { Held held(doc);
    return result(cad::threemf_bytes(whole(*held)), out_len); });
}

uint8_t* cad_glb(int32_t doc, uint32_t* out_len) {
  return guarded<uint8_t*>(nullptr, [&] { Held held(doc);
    return result(cad::glb_bytes(whole(*held)), out_len); });
}

uint8_t* cad_xbf(int32_t doc, const char* release, uint32_t release_len, uint32_t* out_len) {
  return guarded<uint8_t*>(nullptr, [&] {
    Held held(doc);
    std::lock_guard<std::mutex> writing(exchange);
    const std::string given = release && release_len ? std::string(release, release_len) : std::string();
    return result(cad::xbf_bytes(whole(*held), given), out_len);
  });
}

uint8_t* cad_xbf_parts(const char* description, uint32_t description_len, uint32_t* out_len, uint32_t* out_remade) {
  return guarded<uint8_t*>(nullptr, [&] {
    if (!description || !description_len) throw std::invalid_argument("no description");
    cad::allow_read(read_budget(description_len, XBF_TIMES));
    // Made of shapes other documents hold too, by a shape tool whose naming is the process's, and saved through the
    // application a read and a STEP written use: under their lock, as cad_open_parts and cad_xbf are.
    std::lock_guard<std::mutex> making(exchange);
    size_t remade = 0;
    uint8_t* data = result(cad::xbf_of_parts(description, description_len, &remade), out_len);
    if (out_remade) *out_remade = uint32_t(remade);
    return data;
  });
}

uint8_t* cad_convert_mesh(const uint8_t* data, uint32_t size, const char* from, const char* to, const char* name,
                         uint32_t name_len, uint32_t* out_len) {
  return guarded<uint8_t*>(nullptr, [&] {
    if ((!data && size) || !from || !to) throw std::invalid_argument("no data");
    // A mesh file's read holds its numbers as doubles and its arrays as the writers read them: no one piece past 64
    // times the file (256 MB at least), and live at most MESH_TIMES times it over the floor.
    cad::AllocationLimit bound(std::max<size_t>(size_t(256) << 20, size_t(std::min<uint64_t>(uint64_t(size) * 64, uint64_t(1) << 30))));
    cad::allow_read(read_budget(size, MESH_TIMES));
    const std::string file = name && name_len ? std::string(name, name_len) : std::string("mesh");
    return result(cad::mesh_file::convert(data, size, from, to, file), out_len);
  });
}

uint8_t* cad_zip(const uint8_t* entries, uint32_t size, uint32_t* out_len) {
  return guarded<uint8_t*>(nullptr, [&] {
    if (!entries && size) throw std::invalid_argument("no entries");
    // Each entry end to end: its name's length (u32, little-endian), its name, its text's length, its text.
    std::vector<std::pair<std::string, std::string>> named;
    size_t at = 0;
    auto piece = [&](const char* what) {
      if (size - at < 4) throw std::invalid_argument(std::string("a zip's entries end inside ") + what + "'s length");
      const uint32_t length = uint32_t(entries[at]) | uint32_t(entries[at + 1]) << 8 | uint32_t(entries[at + 2]) << 16 |
                              uint32_t(entries[at + 3]) << 24;
      at += 4;
      if (size - at < length) throw std::invalid_argument(std::string("a zip's entries end inside ") + what);
      std::string text(reinterpret_cast<const char*>(entries + at), length);
      at += length;
      return text;
    };
    while (at < size) {
      std::string name = piece("a name");
      if (name.empty() || name.size() > 0xFFFF) throw std::invalid_argument("a zip entry's name is empty or too long");
      named.emplace_back(std::move(name), piece("a text"));
    }
    if (named.empty() || named.size() > 0xFFFF) throw std::invalid_argument("a zip holds 1 to 65535 entries");
    return result(cad::zip_file(named), out_len);
  });
}

}  // extern "C"
