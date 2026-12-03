// parts.cpp: the parts the library is given by geometry key and keeps for the documents opened from them
// (cad_part_give, cad_parts_lacking, cad_parts_keep): one geometry a key, for the process, whichever documents name it.
#include <map>
#include <memory>
#include <mutex>
#include <stdexcept>
#include <string>
#include <vector>

#include <TopLoc_Location.hxx>

#include "../base/blake2b.hpp"
#include "core.hpp"

namespace cad {

namespace {

// The lock of both tables, taken alone or before a geometry's (never the other way round).
std::mutex pool;
// What was given and not let go of since, by key.
std::map<std::string, std::shared_ptr<Geometry>> given;
// Every geometry given that still lives, kept or held by an open document alone: a part given again while a document
// holds it is that one, with its mesh, not a second read of the same bytes.
std::map<std::string, std::weak_ptr<Geometry>> living;

}  // namespace

std::string give_part(const uint8_t* data, size_t size) {
  if (!data || !size) throw std::invalid_argument("no data");
  auto made = std::make_shared<Geometry>();
  // The one read of what the maker wrote: what a document read from the file holding this part holds of it. At the
  // identity, as its bytes and its key are: a location the bytes give their root is none of the part's, which a
  // document places by its components alone.
  made->shape = read_shape(data, size).Located(TopLoc_Location());
  if (made->shape.IsNull()) throw std::runtime_error("the bytes hold no shape");
  made->bytes = shape_bytes(made->shape);
  made->key = blake2b_hex(made->bytes.data(), made->bytes.size());
  std::lock_guard<std::mutex> hold(pool);
  auto found = given.find(made->key);
  if (found != given.end()) return made->key;
  auto lives = living.find(made->key);
  if (lives != living.end()) {
    if (std::shared_ptr<Geometry> held = lives->second.lock()) {
      given[made->key] = std::move(held);
      return made->key;
    }
  }
  living[made->key] = made;
  given[made->key] = made;
  return made->key;
}

std::vector<std::string> keys_of(const char* text, size_t size) {
  if (!text && size) throw std::invalid_argument("no keys");
  if (size % 32) throw std::invalid_argument("the keys are not 32 hexadecimal characters each, end to end");
  for (size_t at = 0; at < size; ++at) {
    const char c = text[at];
    if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f')))
      throw std::invalid_argument("the keys are not 32 hexadecimal characters each, end to end");
  }
  std::vector<std::string> keys;
  keys.reserve(size / 32);
  for (size_t at = 0; at < size; at += 32) keys.emplace_back(text + at, 32);
  return keys;
}

std::vector<std::string> parts_lacking(const std::vector<std::string>& keys) {
  std::vector<std::string> lacking;
  std::lock_guard<std::mutex> hold(pool);
  for (const std::string& key : keys)
    if (!given.count(key)) lacking.push_back(key);
  return lacking;
}

size_t keep_parts(const std::vector<std::string>& keys) {
  const std::set<std::string> named(keys.begin(), keys.end());
  // Let go of outside the lock: a geometry no document holds is destroyed here, its shape with it.
  std::vector<std::shared_ptr<Geometry>> dropped;
  {
    std::lock_guard<std::mutex> hold(pool);
    for (auto at = given.begin(); at != given.end();) {
      if (named.count(at->first)) {
        ++at;
        continue;
      }
      dropped.push_back(std::move(at->second));
      at = given.erase(at);
    }
  }
  const size_t count = dropped.size();
  dropped.clear();
  std::lock_guard<std::mutex> hold(pool);
  for (auto at = living.begin(); at != living.end();) at = at->second.expired() ? living.erase(at) : std::next(at);
  return count;
}

std::shared_ptr<Geometry> given_part(const std::string& key) {
  std::lock_guard<std::mutex> hold(pool);
  auto found = given.find(key);
  return found == given.end() ? nullptr : found->second;
}

size_t let_go_again(Geometry& geometry) {
  std::vector<TopoDS_Shape> dropped;  // destroyed outside the lock
  {
    std::lock_guard<std::mutex> ours(geometry.copying);
    dropped.swap(geometry.again);
  }
  return dropped.empty() ? 0 : 1;
}

size_t let_go_given() {
  size_t freed = 0;
  std::lock_guard<std::mutex> hold(pool);
  for (auto& [key, geometry] : given) {
    std::unique_lock<std::mutex> ours(geometry->lock, std::try_to_lock);  // one a call is in is let be
    if (!ours) continue;
    if (geometry->topology) {
      geometry->topology.reset();
      ++freed;
    }
    if (geometry->mesh) {
      geometry->mesh.reset();
      geometry->unmeshed.clear();
      geometry->verdicts.clear();
      ++freed;
    }
    freed += let_go_again(*geometry);
  }
  return freed;
}

}  // namespace cad
