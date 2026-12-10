// mesh/read_3mf.cpp: a 3MF (formats/threemf.py, formats/meshes.py's painted and build_of): its model part (the one its
// package relationships name, else 3D/3dmodel.model), its objects, the components and build items that place them,
// each triangle's colour and display properties, and its unit, every number made millimetres.
//
// - Objects: a mesh object is a part; a components object places other objects (a component's transform, and its
//   production-extension path to another model part); a build item places an object. Every placement is the product
//   down the build (3MF's 3x4 row-vector transforms), so an object placed twice is one part placed twice. A part is
//   named by its object's name, else by its place in the build ("Object 1.2").
// - Colours: a triangle's pid/p1 (else its object's pid/pindex) name a base material's displaycolor or a colour
//   group's color (sRGB #RRGGBB[AA]); a base material's display properties (pbmetallic) give its finish. A base
//   material a slicer generated (named "default", in #fafafb or #b6c4ce) is no colour. One paint every triangle wears
//   is the part's look; several are a face each.
// - Units: micron, millimeter (when none is said), centimeter, inch, foot or meter; any other is refused.
// - Bounds: at most 10 000 entries; at most 1 GiB of model parts unpacked in all, and a part past 1 MiB at most 100
//   times its packed size; at most 250 000 occurrences, nested at most 64 deep.
//
// The package's zip and the model's XML are read here: each <mesh> is cut out of the model part first and its
// vertices and triangles read element by element; the rest is parsed as XML.
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <functional>
#include <map>
#include <set>

#include <zlib.h>

#include "../base/numbers.hpp"
#include "../base/text.hpp"
#include "file.hpp"
#include "glb.hpp"

namespace cad {
namespace mesh_file {

namespace {

constexpr size_t MAX_ENTRIES = 10000;
constexpr uint64_t MAX_UNPACKED = 1ull << 30;
constexpr uint64_t MAX_RATIO = 100;
constexpr uint64_t RATIO_FROM = 1ull << 20;
constexpr int MAX_OCCURRENCES = 250000;  // document.MAX_OCCURRENCES
constexpr int MAX_ASSEMBLY_DEPTH = 64;   // document.MAX_ASSEMBLY_DEPTH

// --- the package -----------------------------------------------------------------------------------------------

struct Entry {
  std::string name;
  uint16_t method = 0;
  uint32_t crc = 0;
  uint64_t packed = 0, size = 0, offset = 0;
};

uint32_t u32(const uint8_t* p) { return p[0] | (p[1] << 8) | (p[2] << 16) | ((uint32_t)p[3] << 24); }
uint16_t u16(const uint8_t* p) { return (uint16_t)(p[0] | (p[1] << 8)); }
uint64_t u64(const uint8_t* p) { return u32(p) | ((uint64_t)u32(p + 4) << 32); }

// The package's zip, read as Python's zipfile reads it: the end of its central directory (and, when a ZIP64 locator
// stands before it, the ZIP64 record it points at), then each central directory entry, its sizes and offset taken
// from its ZIP64 extra field (0x0001) where the entry says 0xFFFFFFFF. A local header's own fields, ZIP64 or not, are
// skipped: the central directory's are the entry's, as zipfile has them.
class Package {
 public:
  Package(const uint8_t* data, size_t size, const std::string& name) : data_(data), size_(size), name_(name) {
    // The end of the central directory: its record, at most a comment's 64 KiB from the end.
    size_t end = std::string::npos;
    if (size >= 22)
      for (size_t at = size - 22;; --at) {
        if (u32(data + at) == 0x06054b50) { end = at; break; }
        if (at == 0 || size - at > 22 + 65535) break;
      }
    if (end == std::string::npos) throw Refused(name + " is not a 3MF package: File is not a zip file");
    uint64_t count = u16(data + end + 10);
    uint64_t directory = u32(data + end + 16);
    if (end >= 20 && u32(data + end - 20) == 0x07064b50) {
      // A ZIP64 locator: its record holds the directory's count, size and offset.
      const uint8_t* locator = data + end - 20;
      if (u32(locator + 4) != 0 || u32(locator + 16) > 1)
        throw Refused(not_zip("zipfiles that span multiple disks are not supported"));
      const uint64_t record = u64(locator + 8);
      if (end < 20 + 56 || record > end - 20 - 56)
        throw Refused(not_zip("Corrupt zip64 end of central directory locator"));
      const uint64_t before = end - 20 - 56;  // where the record stands when nothing is between it and the locator
      uint64_t at = record, extensible = before - record;
      if (u32(data + at) != 0x06064b50 && record != before) at = before, extensible = 0;
      if (u32(data + at) != 0x06064b50) throw Refused(not_zip("Zip64 end of central directory record not found"));
      const uint64_t length = u64(data + at + 4), bytes = u64(data + at + 40);
      directory = u64(data + at + 48);
      count = u64(data + at + 32);
      if (directory + bytes != record || length + 12 != 56 + extensible || directory > record)
        throw Refused(not_zip("Corrupt zip64 end of central directory record"));
    }
    if (count > MAX_ENTRIES)
      throw Refused(name + " lists more than " + std::to_string(MAX_ENTRIES) + " entries: more than a 3MF reader opens");
    size_t at = (size_t)std::min<uint64_t>(directory, size);
    std::vector<std::pair<std::string, Entry>> backslashed;  // by the forward-slash names they stand for, in order
    for (size_t k = 0; k < count; ++k) {
      if (size - at < 46 || u32(data + at) != 0x02014b50) throw Refused(not_zip("Bad magic number for central directory"));
      Entry e;
      e.method = u16(data + at + 10);
      e.crc = u32(data + at + 16);
      e.packed = u32(data + at + 20);
      e.size = u32(data + at + 24);
      const size_t length = u16(data + at + 28), extra = u16(data + at + 30), comment = u16(data + at + 32);
      e.offset = u32(data + at + 42);
      if (size - at - 46 < length + extra) throw Refused(not_zip("Truncated central directory"));
      e.name.assign(reinterpret_cast<const char*>(data + at + 46), length);
      widened(e, data + at + 46 + length, extra);
      entries_[e.name] = e;
      if (e.name.find('\\') != std::string::npos) {
        backslashed.emplace_back(e.name, e);
        std::replace(backslashed.back().first.begin(), backslashed.back().first.end(), '\\', '/');
      }
      at += 46 + length + extra;
      at += std::min<size_t>(comment, size - at);
    }
    // A package zipped by hand on Windows can name its entries with backslashes (3D\3dmodel.model): each is found
    // by the forward-slash name it stands for too, and an entry named both ways is read by its forward-slash name
    // (threemf._Unpacked's rule).
    for (const auto& [forward, e] : backslashed) entries_.emplace(forward, e);
  }

  bool holds(const std::string& part) const { return entries_.count(part) > 0; }

  // A part's bytes, refused past the bounds (MAX_UNPACKED in all; a part past RATIO_FROM at most MAX_RATIO times
  // its packed size).
  std::string read(const std::string& part) {
    auto found = entries_.find(part);
    if (found == entries_.end()) throw std::out_of_range(part);
    const Entry& e = found->second;
    uint64_t allowed = MAX_UNPACKED - total_;
    if (e.size > RATIO_FROM) allowed = std::min(allowed, std::max<uint64_t>(e.packed, 1) * MAX_RATIO);
    if (e.size > allowed) throw Refused(refusal(part));
    if (size_ < 30 || e.offset > size_ - 30 || u32(data_ + e.offset) != 0x04034b50)
      throw Refused(unpacks(part, "Bad magic number for file header"));
    const size_t start = e.offset + 30 + u16(data_ + e.offset + 26) + u16(data_ + e.offset + 28);
    if (start > size_ || e.packed > size_ - start) throw Refused(unpacks(part, "the entry runs past the file"));
    std::string out;
    if (e.method == 0) {
      out.assign(reinterpret_cast<const char*>(data_ + start), (size_t)std::min<uint64_t>(e.packed, allowed + 1));
    } else if (e.method == 8) {
      // Inflated into a buffer that grows to at most one byte past what is allowed: the declared size is the
      // file's word, so no more is read than the bounds hold.
      z_stream z{};
      if (inflateInit2(&z, -15) != Z_OK) throw Refused(unpacks(part, "inflate failed to start"));
      z.next_in = const_cast<Bytef*>(data_ + start);
      z.avail_in = (uInt)e.packed;
      const uint64_t most = allowed + 1;
      out.resize((size_t)std::min<uint64_t>(std::max<uint64_t>(e.size, 1), most));
      size_t made = 0;
      int status = Z_OK;
      while (true) {
        if (made == out.size()) {
          if (out.size() >= most) break;
          out.resize((size_t)std::min<uint64_t>(out.size() * 2, most));
        }
        z.next_out = reinterpret_cast<Bytef*>(&out[made]);
        z.avail_out = (uInt)(out.size() - made);
        status = inflate(&z, Z_NO_FLUSH);
        made = out.size() - z.avail_out;
        if (status == Z_STREAM_END) break;
        if (status == Z_BUF_ERROR && z.avail_out > 0) break;  // no more input: the entry ends short
        if (status != Z_OK && status != Z_BUF_ERROR) break;
      }
      const char* why = z.msg;
      inflateEnd(&z);
      if (status != Z_STREAM_END && made < most) {
        if (status == Z_BUF_ERROR) throw Refused(unpacks(part, "Compressed file ended before the end-of-stream marker was reached"));
        throw Refused(unpacks(part, std::string("Error ") + std::to_string(status) + " while decompressing data" +
                                        (why ? std::string(": ") + why : std::string())));
      }
      out.resize(made);
    } else {
      throw Refused(unpacks(part, "That compression method is not supported"));
    }
    if (out.size() > allowed) throw Refused(refusal(part));
    if ((uint32_t)crc32(0, reinterpret_cast<const Bytef*>(out.data()), (uInt)out.size()) != e.crc &&
        out.size() == e.size)
      throw Refused(unpacks(part, "Bad CRC-32 for file " + said(part, 256)));
    total_ += out.size();
    return out;
  }

 private:
  const uint8_t* data_;
  size_t size_;
  std::string name_;
  std::map<std::string, Entry> entries_;
  uint64_t total_ = 0;

  std::string not_zip(const std::string& why) const { return name_ + " is not a 3MF package: " + why; }

  // An entry's extra fields (zipfile's ZipInfo._decodeExtra): in ZIP64's (0x0001), the size, the packed size and
  // the local header's offset, each in turn when the entry's own field is 0xFFFFFFFF.
  void widened(Entry& e, const uint8_t* extra, size_t length) const {
    while (length >= 4) {
      const uint16_t kind = u16(extra), bytes = u16(extra + 2);
      if ((size_t)bytes + 4 > length) {
        char said_kind[8];
        std::snprintf(said_kind, sizeof said_kind, "%04x", kind);
        throw Refused(not_zip(std::string("Corrupt extra field ") + said_kind + " (size=" + std::to_string(bytes) + ")"));
      }
      if (kind == 0x0001) {
        const uint8_t* field = extra + 4;
        size_t left = bytes;
        for (auto [value, what] : {std::pair<uint64_t*, const char*>{&e.size, "File size"},
                                   {&e.packed, "Compress size"}, {&e.offset, "Header offset"}}) {
          if (*value != 0xFFFFFFFF) continue;
          if (left < 8) throw Refused(not_zip(std::string("Corrupt zip64 extra field. ") + what + " not found."));
          *value = u64(field);
          field += 8, left -= 8;
        }
      }
      extra += bytes + 4, length -= bytes + 4;
    }
  }

  std::string refusal(const std::string& part) const {
    return name_ + ": " + said(part, 256) + " unpacks to more than a 3MF reader holds (" +
           std::to_string(MAX_UNPACKED >> 20) + " MB in all, " + std::to_string(MAX_RATIO) + " times its packed size)";
  }
  std::string unpacks(const std::string& part, const std::string& why) const {
    return name_ + ": " + said(part, 256) + " does not unpack (" + why + ")";
  }
};

// --- the XML ----------------------------------------------------------------------------------------------------

struct Element {
  std::string tag;  // its local name
  std::vector<std::pair<std::string, std::string>> attributes;  // as written (a prefix kept), values unescaped
  std::vector<Element> children;

  // element.get(name): an attribute in no namespace.
  const std::string* get(const std::string& name) const {
    for (const auto& [key, value] : attributes)
      if (key == name) return &value;
    return nullptr;
  }
  std::string value(const std::string& name) const {
    const std::string* found = get(name);
    return found ? *found : "";
  }
  // threemf._attribute: by its local name, whatever namespace it is in (p:path).
  std::string attribute(const std::string& name) const {
    if (const std::string* found = get(name)) return *found;
    for (const auto& [key, value] : attributes) {
      const size_t colon = key.rfind(':');
      if (colon != std::string::npos && key.compare(colon + 1, std::string::npos, name) == 0 &&
          key.compare(0, colon, "xmlns") != 0)
        return value;
    }
    return "";
  }
  std::vector<const Element*> named(const std::string& name) const {
    std::vector<const Element*> found;
    for (const Element& child : children)
      if (child.tag == name) found.push_back(&child);
    return found;
  }
};

// XML read well enough for a 3MF's model and relationships: elements, attributes, the five entities and character
// references; comments, processing instructions, a document type and CDATA passed over. What is not well formed is
// refused (std::runtime_error, its reason).
class Xml {
 public:
  explicit Xml(const std::string& text) : s_(text) {}

  Element document() {
    skip_misc();
    if (at_ >= s_.size() || s_[at_] != '<') fail("no element found");
    Element root = element(0);
    skip_misc();
    if (at_ != s_.size()) fail("junk after document element");
    return root;
  }

 private:
  const std::string& s_;
  size_t at_ = 0;

  [[noreturn]] void fail(const std::string& why) {
    throw std::runtime_error(why + ": at byte " + std::to_string(at_));
  }
  static bool name_char(char c) {
    return ascii_alnum(c) || c == '_' || c == ':' || c == '-' || c == '.' || (unsigned char)c >= 0x80;
  }
  void skip_space() { while (at_ < s_.size() && (s_[at_] == ' ' || s_[at_] == '\t' || s_[at_] == '\n' || s_[at_] == '\r')) ++at_; }
  bool skip_markup() {
    if (s_.compare(at_, 4, "<!--") == 0) {
      size_t end = s_.find("-->", at_ + 4);
      if (end == std::string::npos) fail("unclosed comment");
      at_ = end + 3;
      return true;
    }
    if (s_.compare(at_, 2, "<?") == 0) {
      size_t end = s_.find("?>", at_ + 2);
      if (end == std::string::npos) fail("unclosed processing instruction");
      at_ = end + 2;
      return true;
    }
    if (s_.compare(at_, 9, "<!DOCTYPE") == 0) {
      int depth = 0;
      for (; at_ < s_.size(); ++at_) {
        if (s_[at_] == '[') ++depth;
        else if (s_[at_] == ']') --depth;
        else if (s_[at_] == '>' && depth <= 0) { ++at_; return true; }
      }
      fail("unclosed document type");
    }
    return false;
  }
  void skip_misc() {
    while (true) {
      skip_space();
      if (at_ < s_.size() && s_[at_] == '<' && skip_markup()) continue;
      return;
    }
  }
  std::string name() {
    size_t from = at_;
    while (at_ < s_.size() && name_char(s_[at_])) ++at_;
    if (at_ == from) fail("not well-formed (invalid token)");
    return s_.substr(from, at_ - from);
  }
  std::string unescaped(size_t from, size_t to) {
    std::string out;
    for (size_t k = from; k < to; ++k) {
      char c = s_[k];
      if (c == '<') fail("not well-formed (invalid token)");
      if (c != '&') { out += c; continue; }
      size_t end = s_.find(';', k);
      if (end == std::string::npos || end >= to) fail("not well-formed (invalid token)");
      std::string entity = s_.substr(k + 1, end - k - 1);
      if (entity == "lt") out += '<';
      else if (entity == "gt") out += '>';
      else if (entity == "amp") out += '&';
      else if (entity == "quot") out += '"';
      else if (entity == "apos") out += '\'';
      else if (entity.size() > 1 && entity[0] == '#') {
        unsigned long code = entity[1] == 'x' ? std::strtoul(entity.c_str() + 2, nullptr, 16)
                                              : std::strtoul(entity.c_str() + 1, nullptr, 10);
        if (code == 0 || code > 0x10FFFF) fail("reference to invalid character number");
        if (code < 0x80) out += (char)code;
        else if (code < 0x800) { out += (char)(0xC0 | (code >> 6)); out += (char)(0x80 | (code & 63)); }
        else if (code < 0x10000) { out += (char)(0xE0 | (code >> 12)); out += (char)(0x80 | ((code >> 6) & 63)); out += (char)(0x80 | (code & 63)); }
        else { out += (char)(0xF0 | (code >> 18)); out += (char)(0x80 | ((code >> 12) & 63)); out += (char)(0x80 | ((code >> 6) & 63)); out += (char)(0x80 | (code & 63)); }
      } else {
        fail("undefined entity");
      }
      k = end;
    }
    return out;
  }
  Element element(int depth) {
    if (depth > 4096) fail("too deep");
    ++at_;  // '<'
    Element e;
    std::string qualified = name();
    const size_t colon = qualified.rfind(':');
    e.tag = colon == std::string::npos ? qualified : qualified.substr(colon + 1);
    while (true) {
      skip_space();
      if (at_ >= s_.size()) fail("unclosed token");
      if (s_[at_] == '/') {
        if (s_.compare(at_, 2, "/>") != 0) fail("not well-formed (invalid token)");
        at_ += 2;
        return e;
      }
      if (s_[at_] == '>') { ++at_; break; }
      std::string key = name();
      skip_space();
      if (at_ >= s_.size() || s_[at_] != '=') fail("not well-formed (invalid token)");
      ++at_;
      skip_space();
      if (at_ >= s_.size() || (s_[at_] != '"' && s_[at_] != '\'')) fail("not well-formed (invalid token)");
      const char quote = s_[at_++];
      size_t end = s_.find(quote, at_);
      if (end == std::string::npos) fail("unclosed token");
      std::string value = unescaped(at_, end);
      for (const auto& [held, _] : e.attributes)
        if (held == key) fail("duplicate attribute");
      e.attributes.emplace_back(key, value);
      at_ = end + 1;
    }
    while (true) {
      size_t lt = s_.find('<', at_);
      if (lt == std::string::npos) fail("unclosed token");
      at_ = lt;
      if (s_.compare(at_, 2, "</") == 0) {
        at_ += 2;
        if (name() != qualified) fail("mismatched tag");
        skip_space();
        if (at_ >= s_.size() || s_[at_] != '>') fail("not well-formed (invalid token)");
        ++at_;
        return e;
      }
      if (s_.compare(at_, 9, "<![CDATA[") == 0) {
        size_t end = s_.find("]]>", at_);
        if (end == std::string::npos) fail("unclosed CDATA section");
        at_ = end + 3;
        continue;
      }
      if (skip_markup()) continue;
      e.children.push_back(element(depth + 1));
    }
  }
};

// threemf._cut: the model part with each <mesh>'s body cut out (<mesh cadgen-block="N"/> in its place), and the bodies.
std::string cut(const std::string& data, std::vector<std::string>& bodies) {
  std::string out;
  size_t at = 0;
  while (true) {
    size_t start = data.find("<mesh", at);
    if (start == std::string::npos) break;
    const char next = start + 5 < data.size() ? data[start + 5] : '\0';
    if (!(next == '>' || next == ' ' || next == '/' || next == '\t' || next == '\n' || next == '\r')) {
      out.append(data, at, start + 5 - at);
      at = start + 5;
      continue;
    }
    size_t close = data.find('>', start);
    if (close == std::string::npos) throw std::runtime_error("a <mesh> tag never closes");
    std::string body;
    size_t end;
    if (data[close - 1] == '/') {
      end = close + 1;
    } else {
      size_t stop = data.find("</mesh", close);
      if (stop == std::string::npos) throw std::runtime_error("a <mesh> never ends");
      body = data.substr(close + 1, stop - close - 1);
      size_t gt = data.find('>', stop);
      if (gt == std::string::npos) throw std::runtime_error("a </mesh> tag never closes");
      end = gt + 1;
    }
    out.append(data, at, start - at);
    out += "<mesh cadgen-block=\"" + std::to_string(bodies.size()) + "\"/>";
    bodies.push_back(std::move(body));
    at = end;
  }
  out.append(data, at, std::string::npos);
  return out;
}

// A bytes pattern's \w and \s: ASCII alone.
bool word(char c) { return ascii_alnum(c) || c == '_'; }
bool white(char c) { return c == ' ' || c == '\t' || c == '\n' || c == '\r' || c == '\f' || c == '\v'; }

// Each element `name` of `body` (<name or <prefix:name, then no word character), as the text of its tag up to '>'.
std::vector<std::pair<size_t, size_t>> tags(const std::string& body, const std::string& name) {
  std::vector<std::pair<size_t, size_t>> found;
  for (size_t at = body.find('<'); at != std::string::npos; at = body.find('<', at + 1)) {
    size_t p = at + 1;
    size_t q = p;
    while (q < body.size() && (word(body[q]) || body[q] == '.' || body[q] == '-')) ++q;
    if (q < body.size() && body[q] == ':' && q > p) p = q + 1;
    if (body.compare(p, name.size(), name) != 0) continue;
    const size_t after = p + name.size();
    if (after < body.size() && word(body[after])) continue;
    size_t end = body.find('>', after);
    if (end == std::string::npos) end = body.size();
    found.emplace_back(after, end);
  }
  return found;
}

// threemf._values: the attribute `key` within a tag's text (whitespace, the name, '=', a quoted value), the first.
bool tag_value(const std::string& body, size_t from, size_t to, const std::string& key, std::string& value) {
  for (size_t at = from; at < to; ++at) {
    if (!white(body[at]) || body.compare(at + 1, key.size(), key) != 0) continue;
    size_t p = at + 1 + key.size();
    while (p < to && white(body[p])) ++p;
    if (p >= to || body[p] != '=') continue;
    ++p;
    while (p < to && white(body[p])) ++p;
    if (p >= to || (body[p] != '"' && body[p] != '\'')) continue;
    size_t q = p + 1;
    while (q < to && body[q] != '"' && body[q] != '\'') ++q;
    if (q >= to) continue;
    value = body.substr(p + 1, q - p - 1);
    return true;
  }
  return false;
}

// threemf._ATTRIBUTE over a tag's text: every name="value" (or 'value'), a later one of a name over an earlier.
std::map<std::string, std::string> tag_attributes(const std::string& body, size_t from, size_t to) {
  std::map<std::string, std::string> found;
  size_t at = from;
  while (at < to) {
    if (!(word(body[at]) || body[at] == ':' || body[at] == '.' || body[at] == '-')) { ++at; continue; }
    size_t start = at;
    while (at < to && (word(body[at]) || body[at] == ':' || body[at] == '.' || body[at] == '-')) ++at;
    size_t p = at;
    while (p < to && white(body[p])) ++p;
    if (p >= to || body[p] != '=') continue;
    ++p;
    while (p < to && white(body[p])) ++p;
    if (p >= to || (body[p] != '"' && body[p] != '\'')) continue;
    size_t q = body.find(body[p], p + 1);
    if (q == std::string::npos || q >= to) continue;
    found[body.substr(start, at - start)] = body.substr(p + 1, q - p - 1);
    at = q + 1;
  }
  return found;
}

// formats/threemf._linear: sRGB #RRGGBB[AA] as linear RGBA, each rounded to 6 places; none for a text of no colour.
std::optional<Rgba> linear(const std::string& text) {
  size_t first = 0, last = text.size();
  while (first < last && white(text[first])) ++first;
  while (last > first && white(text[last - 1])) --last;
  while (first < last && text[first] == '#') ++first;
  const std::string value = text.substr(first, last - first);
  if (value.size() != 6 && value.size() != 8) return std::nullopt;
  double channels[4] = {0, 0, 0, 1.0};
  for (size_t at = 0; at < value.size(); at += 2) {
    if (!ascii_xdigit(value[at]) || !ascii_xdigit(value[at + 1])) return std::nullopt;
    channels[at / 2] = (double)std::strtol(value.substr(at, 2).c_str(), nullptr, 16) / 255;
  }
  Rgba found;
  for (int k = 0; k < 3; ++k) {
    const double c = channels[k];
    found[k] = round_places(c <= 0.04045 ? c / 12.92 : std::pow((c + 0.055) / 1.055, 2.4), 6);
  }
  found[3] = round_places(channels[3], 6);
  return found;
}

std::string lower_stripped(const std::string& text) {
  size_t first = 0, last = text.size();
  while (first < last && white(text[first])) ++first;
  while (last > first && white(text[last - 1])) --last;
  std::string out;
  for (size_t k = first; k < last; ++k) out += ascii_lower(text[k]);
  return out;
}

using Matrix = std::array<double, 16>;  // row-major

Matrix eye() { return {1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1}; }

Matrix product(const Matrix& a, const Matrix& b) {
  Matrix found;
  for (int i = 0; i < 4; ++i)
    for (int j = 0; j < 4; ++j) {
      double s = a[i * 4] * b[j];
      for (int k = 1; k < 4; ++k) s = s + a[i * 4 + k] * b[k * 4 + j];
      found[i * 4 + j] = s;
    }
  return found;
}

// threemf._transform: m00 m01 m02 m10 ... m32 (row vectors times it) as a 4x4 acting on columns; anything but
// twelve numbers the identity.
Matrix transform(const std::string& text, const std::string& name) {
  Matrix m = eye();
  std::vector<double> values;
  size_t at = 0;
  while (at < text.size()) {
    while (at < text.size() && white(text[at])) ++at;
    size_t from = at;
    while (at < text.size() && !white(text[at])) ++at;
    if (at == from) break;
    double v;
    if (!python_float(text.substr(from, at - from), v))
      throw Refused(name + ": a transform is not twelve numbers (\"" + said(text, 64) + "\")");
    values.push_back(v);
  }
  if (values.size() == 12) {
    for (int r = 0; r < 3; ++r)
      for (int c = 0; c < 3; ++c) m[r * 4 + c] = values[c * 3 + r];
    for (int r = 0; r < 3; ++r) m[r * 4 + 3] = values[9 + r];
  }
  return m;
}

// posixpath.normpath(posixpath.join(posixpath.dirname("/" + name), target)).lstrip("/")
std::string part_path(const std::string& name, const std::string& target) {
  std::string joined;
  if (!target.empty() && target[0] == '/') {
    joined = target;
  } else {
    std::string from = "/" + name;
    std::string folder = from.substr(0, from.rfind('/') + 1);
    joined = folder + target;
  }
  std::vector<std::string> parts;
  size_t at = 0;
  while (at <= joined.size()) {
    size_t slash = joined.find('/', at);
    if (slash == std::string::npos) slash = joined.size();
    std::string piece = joined.substr(at, slash - at);
    if (piece == "..") { if (!parts.empty()) parts.pop_back(); }
    else if (!piece.empty() && piece != ".") parts.push_back(piece);
    at = slash + 1;
  }
  std::string out;
  for (const std::string& piece : parts) out += (out.empty() ? "" : "/") + piece;
  return out;
}

struct Paint {
  Rgba rgba;
  std::optional<std::pair<double, double>> finish;  // metallic, roughness
};

}  // namespace

File read_3mf(const uint8_t* data, size_t size, const std::string& given_name) {
  const std::string name = said(given_name, 256);
  Package package(data, size, name);
  std::map<std::string, Element> documents;
  std::map<std::string, std::vector<std::string>> blocks;
  auto document = [&](std::string part) -> const Element& {
    while (!part.empty() && part[0] == '/') part.erase(0, 1);
    auto found = documents.find(part);
    if (found != documents.end()) return found->second;
    if (!package.holds(part)) throw Refused(name + " names a model part '" + said(part, 64) + "' it does not hold");
    const std::string text = package.read(part);
    std::vector<std::string> bodies;
    try {
      std::string stripped = cut(text, bodies);
      documents.emplace(part, Xml(stripped).document());
    } catch (const Refused&) {
      throw;
    } catch (const std::exception& error) {
      throw Refused(name + ": " + said(part, 256) + " is not XML (" + error.what() + ")");
    }
    blocks[part] = std::move(bodies);
    return documents.at(part);
  };
  // The model part the package's relationships name.
  std::string start = "3D/3dmodel.model";
  if (package.holds("_rels/.rels")) {
    try {
      const std::string text = package.read("_rels/.rels");
      Element root = Xml(text).document();
      for (const Element& relationship : root.children) {
        const std::string type = relationship.value("Type");
        if (type.size() >= 8 && type.compare(type.size() - 8, 8, "/3dmodel") == 0) {
          start = relationship.value("Target");
          while (!start.empty() && start[0] == '/') start.erase(0, 1);
          break;
        }
      }
    } catch (const Refused&) {
      throw;
    } catch (const std::exception&) {
    }
  }
  const Element& root = document(start);
  const std::string* declared = root.get("unit");
  const std::string unit_name = declared && !declared->empty() ? *declared : "millimeter";
  static const std::map<std::string, double> UNITS = {{"micron", 0.001}, {"millimeter", 1.0}, {"centimeter", 10.0},
                                                      {"inch", 25.4},    {"foot", 304.8},     {"meter", 1000.0}};
  auto unit_found = UNITS.find(lower_stripped(unit_name));
  if (unit_found == UNITS.end())
    throw Refused(name + ": its model unit \"" + said(unit_name, 64) +
                  "\" is not one the 3MF specification defines (micron, millimeter, centimeter, inch, foot, meter)");
  const double unit = unit_found->second;

  std::vector<Paint> paints;
  auto paint = [&](const std::optional<Rgba>& rgba, const std::optional<std::pair<double, double>>& finish) -> int {
    if (!rgba) return -1;
    for (size_t k = 0; k < paints.size(); ++k)
      if (paints[k].rgba == *rgba && paints[k].finish == finish) return (int)k;
    paints.push_back({*rgba, finish});
    return (int)paints.size() - 1;
  };
  std::map<std::pair<std::string, std::string>, std::vector<int>> properties;
  std::map<std::pair<std::string, std::string>, const Element*> objects;
  std::set<std::string> loaded;
  auto resources = [&](const std::string& part) {
    if (loaded.count(part)) return;
    loaded.insert(part);
    auto found = document(part).named("resources");
    if (found.empty()) return;
    const Element& holder = *found[0];
    std::map<std::string, std::vector<std::pair<double, double>>> finishes;
    for (const Element* group : holder.named("pbmetallicdisplayproperties")) {
      auto& row = finishes[group->value("id")];
      row.clear();
      for (const Element* item : group->named("pbmetallic")) {
        double metallic = 0, roughness = 1;
        const std::string m = item->attribute("metallicness"), r = item->attribute("roughness");
        if (!m.empty() && !python_float(m, metallic)) throw Refused(name + ": a metallicness is no number");
        if (!r.empty() && !python_float(r, roughness)) throw Refused(name + ": a roughness is no number");
        row.emplace_back(metallic, roughness);
      }
    }
    for (const Element* group : holder.named("basematerials")) {
      auto display = finishes.find(group->attribute("displaypropertiesid"));
      std::vector<int> row;
      size_t index = 0;
      for (const Element* base : group->named("base")) {
        const std::string colour = base->value("displaycolor");
        const std::string lowered = lower_stripped(base->value("name"));
        std::string hex;
        for (char c : colour) hex += ascii_lower(c);
        hex = hex.substr(0, 7);
        const bool generated = lowered == "default" && (hex == "#fafafb" || hex == "#b6c4ce");
        std::optional<std::pair<double, double>> finish;
        if (display != finishes.end() && index < display->second.size()) finish = display->second[index];
        row.push_back(generated ? -1 : paint(linear(colour), finish));
        ++index;
      }
      properties[{part, group->value("id")}] = row;
    }
    for (const Element* group : holder.named("colorgroup")) {
      std::vector<int> row;
      for (const Element* item : group->named("color")) row.push_back(paint(linear(item->attribute("color")), std::nullopt));
      properties[{part, group->value("id")}] = row;
    }
    for (const Element* item : holder.named("object")) objects[{part, item->value("id")}] = item;
  };

  struct Raw {
    std::string name;
    std::vector<double> points;
    std::vector<int64_t> triangles;
    std::vector<int> paints;
  };
  std::vector<Raw> parts;
  std::map<std::pair<std::string, std::string>, int> made;
  auto property = [&](const std::string& part, const std::string& group, const std::string& index) {
    auto row = properties.find({part, group});
    int64_t at;
    if (row == properties.end() || index.empty() || !std::all_of(index.begin(), index.end(), ascii_digit) ||
        !python_int(index, at) || at >= (int64_t)row->second.size())
      return -1;
    return row->second[(size_t)at];
  };
  auto mesh_part = [&](const std::string& part, const Element& element, const std::string& label) -> int {
    const std::pair<std::string, std::string> key = {part, element.value("id")};
    auto found = made.find(key);
    if (found != made.end()) return found->second;
    const std::string ident = said(element.value("id"), 64);
    const std::string& body = blocks[part][std::stoul(element.named("mesh")[0]->value("cadgen-block"))];
    const size_t begin = body.find("<triangles"), stop = body.rfind("</triangles");
    const std::string vertices_body = begin != std::string::npos ? body.substr(0, begin) : body;
    const std::string triangles_body =
        begin != std::string::npos ? body.substr(begin, (stop == std::string::npos ? body.size() - 1 : stop) - begin) : "";
    Raw raw;
    auto unreadable = [&](const std::string& why) {
      return Refused(name + ": object " + ident + "'s mesh does not read (" + why + ")");
    };
    for (const auto& [from, to] : tags(vertices_body, "vertex")) {
      for (const char* axis : {"x", "y", "z"}) {
        std::string text;
        double v;
        if (!tag_value(vertices_body, from - 1, to, axis, text)) throw unreadable("a vertex lacks one of x, y, z");
        if (!python_float(text, v)) throw unreadable("could not convert string to float: '" + said(text, 64) + "'");
        raw.points.push_back(v);
      }
    }
    const auto triangle_tags = tags(triangles_body, "triangle");
    for (const auto& [from, to] : triangle_tags) {
      for (const char* corner : {"v1", "v2", "v3"}) {
        std::string text;
        int64_t v;
        if (!tag_value(triangles_body, from - 1, to, corner, text)) throw unreadable("a triangle lacks one of v1, v2, v3");
        if (!python_int(text, v)) throw unreadable("invalid literal for int() with base 10: '" + said(text, 64) + "'");
        raw.triangles.push_back(v);
      }
    }
    const std::string default_group = element.value("pid"), default_index = element.value("pindex");
    const int fallback = property(part, default_group, default_index);
    raw.paints.assign(triangle_tags.size(), fallback);
    if (triangles_body.find("p1") != std::string::npos || triangles_body.find("pid") != std::string::npos) {
      for (size_t at = 0; at < triangle_tags.size(); ++at) {
        auto attributes = tag_attributes(triangles_body, triangle_tags[at].first, triangle_tags[at].second);
        auto pid = attributes.find("pid"), p1 = attributes.find("p1");
        if (pid == attributes.end() && p1 == attributes.end()) continue;
        const std::string group = pid != attributes.end() && !pid->second.empty() ? pid->second : default_group;
        const std::string index = p1 != attributes.end() && !p1->second.empty() ? p1->second
                                  : group == default_group                     ? default_index
                                                                               : "";
        raw.paints[at] = property(part, group, index);
      }
    }
    const int64_t points = (int64_t)(raw.points.size() / 3);
    if (points && !raw.triangles.empty())
      for (int64_t v : raw.triangles)
        if (v < 0 || v >= points) throw Refused(name + ": object " + ident + " has a triangle naming a vertex it lacks");
    std::string named = element.value("name");
    size_t first = 0, last = named.size();
    while (first < last && white(named[first])) ++first;
    while (last > first && white(named[last - 1])) --last;
    raw.name = last > first ? named.substr(first, last - first) : label;
    made[key] = (int)parts.size();
    parts.push_back(std::move(raw));
    return made[key];
  };

  struct Placed {
    int part;
    Matrix matrix;
    std::vector<int> at;
  };
  std::vector<Placed> placed;
  int visited = 0;
  std::function<void(const std::string&, const std::string&, const Matrix&, const std::vector<int>&,
                     std::vector<std::pair<std::string, std::string>>)>
      place = [&](const std::string& part, const std::string& ident, const Matrix& matrix, const std::vector<int>& at,
                  std::vector<std::pair<std::string, std::string>> trail) {
        if (++visited > MAX_OCCURRENCES)
          throw Refused(name + ": its build names more than " + std::to_string(MAX_OCCURRENCES) + " occurrences");
        if ((int)trail.size() >= MAX_ASSEMBLY_DEPTH)
          throw Refused(name + ": its components nest deeper than " + std::to_string(MAX_ASSEMBLY_DEPTH) + " levels");
        resources(part);
        auto found = objects.find({part, ident});
        if (found == objects.end())
          throw Refused(name + ": the build names object " + said(ident, 64) + ", which " + said(part, 256) +
                        " does not hold");
        for (const auto& held : trail)
          if (held == std::make_pair(part, ident)) throw Refused(name + ": object " + said(ident, 64) + " holds itself");
        const Element& element = *found->second;
        if (!element.named("mesh").empty()) {
          std::string label = "Object ";
          for (size_t k = 0; k < at.size(); ++k) label += (k ? "." : "") + std::to_string(at[k]);
          placed.push_back({mesh_part(part, element, label), matrix, at});
        }
        auto components = element.named("components");
        if (components.empty()) return;
        trail.emplace_back(part, ident);
        int index = 0;
        for (const Element* component : components[0]->named("component")) {
          ++index;
          const std::string target = component->attribute("path");
          const std::string inner = target.empty() ? part : part_path(part, target);
          std::vector<int> deeper = at;
          deeper.push_back(index);
          place(inner, component->value("objectid"), product(matrix, transform(component->value("transform"), name)),
                deeper, trail);
        }
      };
  resources(start);
  auto build = root.named("build");
  if (!build.empty()) {
    int index = 0;
    for (const Element* item : build[0]->named("item")) {
      ++index;
      std::string target = item->attribute("path");
      while (!target.empty() && target[0] == '/') target.erase(0, 1);
      place(target.empty() ? start : target, item->value("objectid"), transform(item->value("transform"), name), {index}, {});
    }
  }
  if (placed.empty()) throw Refused(name + " builds nothing: its <build> places no object");

  // The parts, each painted (formats/meshes.painted) and in millimetres.
  const std::string stem = stem_of(given_name);
  File file;
  file.kind = "threemf";
  file.name = stem;
  for (Raw& raw : parts) {
    Part part;
    part.name = raw.name;
    part.points.resize(raw.points.size());
    for (size_t k = 0; k < raw.points.size(); ++k) part.points[k] = raw.points[k] * unit;
    part.triangles = std::move(raw.triangles);
    const size_t count = part.triangles.size() / 3;
    std::set<int> used(raw.paints.begin(), raw.paints.end());
    auto material = [&](const Paint& p) -> std::optional<Value> {
      if (!p.finish) return std::nullopt;
      Value entry = glb::object();
      glb::put(entry, "name", glb::string("3MF display properties"));
      glb::put(entry, "alphaMode", glb::string(p.rgba[3] < 1 ? "BLEND" : "OPAQUE"));
      Value pbr = glb::object();
      glb::put(pbr, "baseColorFactor", glb::reals(p.rgba.data(), 4));
      glb::put(pbr, "metallicFactor", glb::real(p.finish->first));
      glb::put(pbr, "roughnessFactor", glb::real(p.finish->second));
      glb::put(entry, "pbrMetallicRoughness", pbr);
      return material_of(entry);
    };
    if (!paints.empty() && count && !(used.size() == 1 && *used.begin() == -1)) {
      if (used.size() == 1) {
        part.color = paints[*used.begin()].rgba;
        part.material = material(paints[*used.begin()]);
      } else {
        std::map<int, int> ordinal;
        int at = 0;
        for (int p : used) ordinal[p] = ++at;
        part.faces.resize(count);
        for (size_t t = 0; t < count; ++t) part.faces[t] = ordinal[raw.paints[t]];
        for (const auto& [p, o] : ordinal) {
          if (p < 0) continue;
          part.face_colors[o] = paints[p].rgba;
          if (paints[p].finish) part.face_materials[o] = *material(paints[p]);
        }
      }
    }
    file.parts.push_back(std::move(part));
  }
  // The build's placements, their numbers made millimetres, and the tree of them (formats/meshes.build_of, _tree).
  Value root_node = glb::object();
  glb::put(root_node, "name", glb::string(stem));
  glb::put(root_node, "children", glb::list());
  std::map<std::vector<int>, std::vector<int>> node_at;  // a build place -> the path of child indices to its node
  node_at[{}] = {};
  auto node_of = [&](const std::vector<int>& path) -> Value& {
    Value* node = &root_node;
    for (int k : path) node = &glb::at(*node, "children")->items[k];
    return *node;
  };
  for (size_t index = 0; index < placed.size(); ++index) {
    const Placed& p = placed[index];
    Instance instance;
    instance.prototype = p.part;
    instance.path = stem + "/" + file.parts[p.part].name;
    Matrix m = p.matrix;
    for (int r = 0; r < 3; ++r) m[r * 4 + 3] *= unit;
    for (int r = 0; r < 4; ++r)
      for (int c = 0; c < 4; ++c) instance.matrix[c * 4 + r] = m[r * 4 + c];
    file.instances.push_back(instance);
    for (size_t depth = 1; depth < p.at.size(); ++depth) {
      std::vector<int> key(p.at.begin(), p.at.begin() + depth);
      if (node_at.count(key)) continue;
      std::string label = "Object ";
      for (size_t k = 0; k < key.size(); ++k) label += (k ? "." : "") + std::to_string(key[k]);
      Value node = glb::object();
      glb::put(node, "name", glb::string(label));
      glb::put(node, "children", glb::list());
      std::vector<int> parent_path = node_at.at(std::vector<int>(key.begin(), key.end() - 1));
      Value& parent = node_of(parent_path);
      glb::at(parent, "children")->items.push_back(node);
      parent_path.push_back((int)glb::at(parent, "children")->items.size() - 1);
      node_at[key] = parent_path;
    }
    Value leaf = glb::object();
    glb::put(leaf, "name", glb::string(file.parts[p.part].name));
    glb::put(leaf, "prototype", glb::integer(p.part));
    glb::put(leaf, "instance", glb::integer((long long)index));
    Value& parent = node_of(node_at.at(std::vector<int>(p.at.begin(), p.at.end() - 1)));
    glb::at(parent, "children")->items.push_back(leaf);
  }
  if (placed.size() == 1 && placed[0].at.size() == 1) file.tree = glb::at(root_node, "children")->items[0];
  else file.tree = root_node;
  return file;
}

}  // namespace mesh_file
}  // namespace cad
