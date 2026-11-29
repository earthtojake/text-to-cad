// dxf_read.cpp: a DXF's bytes as its tags, and what its sections hold (dxf.hpp). ASCII (any line ends) or binary
// (R12's one-byte group codes, two bytes from R13); its strings UTF-8 from R2007 (AC1021), else in the code page its
// header names ($DWGCODEPAGE), or UTF-8 where they read as it. A file whose structure does not read is refused in one
// line: no group code where one must be, a section or a table cut short, no ENTITIES section.
#include <algorithm>
#include <cctype>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>

#include "dxf.hpp"

namespace vc::dxf {

int codepage_unicode(int page, unsigned char byte);  // dxf_text.cpp, from dxf_tables.inc; -1 for no such page

namespace {

const char BINARY_SENTINEL[] = "AutoCAD Binary DXF\r\n\x1a";

std::string upper(std::string text) {
  for (char& ch : text) ch = (char)std::toupper((unsigned char)ch);
  return text;
}

std::string trim(const std::string& text) {
  size_t a = 0, b = text.size();
  while (a < b && std::isspace((unsigned char)text[a])) ++a;
  while (b > a && std::isspace((unsigned char)text[b - 1])) --b;
  return text.substr(a, b - a);
}

void append_utf8(std::string& out, uint32_t code) {
  if (code < 0x80) {
    out += (char)code;
  } else if (code < 0x800) {
    out += (char)(0xC0 | (code >> 6));
    out += (char)(0x80 | (code & 0x3F));
  } else if (code < 0x10000) {
    out += (char)(0xE0 | (code >> 12));
    out += (char)(0x80 | ((code >> 6) & 0x3F));
    out += (char)(0x80 | (code & 0x3F));
  } else {
    out += (char)(0xF0 | (code >> 18));
    out += (char)(0x80 | ((code >> 12) & 0x3F));
    out += (char)(0x80 | ((code >> 6) & 0x3F));
    out += (char)(0x80 | (code & 0x3F));
  }
}

bool valid_utf8(const char* p, size_t n) {
  size_t i = 0;
  while (i < n) {
    unsigned char c = (unsigned char)p[i];
    if (c < 0x80) { ++i; continue; }
    int more = c >= 0xF0 && c < 0xF5 ? 3 : c >= 0xE0 ? 2 : c >= 0xC2 && c < 0xE0 ? 1 : -1;
    if (more < 0) return false;
    for (int k = 1; k <= more; ++k)
      if (i + k >= n || ((unsigned char)p[i + k] & 0xC0) != 0x80) return false;
    i += more + 1;
  }
  return true;
}

// How the file's strings are written.
struct Decoder {
  bool utf8 = true;
  int page = 1252;
  bool foreign = false;  // a code page with no table: its bytes past 0x7F read as U+FFFD

  std::string operator()(const char* p, size_t n) const {
    bool plain = true;
    for (size_t i = 0; i < n; ++i)
      if ((unsigned char)p[i] >= 0x80) { plain = false; break; }
    if (plain) return std::string(p, n);
    std::string out;
    if (utf8) {
      if (valid_utf8(p, n)) return std::string(p, n);
      // Not UTF-8 after all: each byte that is no part of a sequence as U+FFFD.
      for (size_t i = 0; i < n; ++i) {
        unsigned char c = (unsigned char)p[i];
        if (c < 0x80) out += (char)c; else append_utf8(out, 0xFFFD);
      }
      return out;
    }
    for (size_t i = 0; i < n; ++i) {
      unsigned char c = (unsigned char)p[i];
      if (c < 0x80) { out += (char)c; continue; }
      int code = codepage_unicode(page, c);
      append_utf8(out, code > 0 ? (uint32_t)code : 0xFFFD);
    }
    return out;
  }
};

// The value of a header variable read from the raw bytes, before the tags are: its first value line after the name.
std::string raw_variable(const uint8_t* data, size_t size, const char* name) {
  const size_t scan = std::min<size_t>(size, 1 << 20);
  const char* begin = (const char*)data;
  const char* found = nullptr;
  size_t length = std::strlen(name);
  for (size_t i = 0; i + length <= scan; ++i)
    if (std::memcmp(begin + i, name, length) == 0) { found = begin + i + length; break; }
  if (!found) return "";
  // Skip the rest of its line and the next (the value's group code), then read a line.
  const char* end = begin + scan;
  const char* p = found;
  for (int lines = 0; lines < 2 && p < end; ++p)
    if (*p == '\n') ++lines;
  const char* q = p;
  while (q < end && *q != '\n' && *q != '\r') ++q;
  return trim(std::string(p, q));
}

Decoder decoder_for(const std::string& version, const std::string& codepage, const uint8_t* data, size_t size) {
  Decoder d;
  if (version >= "AC1021") return d;  // UTF-8
  // Before R2007 the header's code page, unless the whole file reads as UTF-8 (what many writers mean); a binary
  // file (no bytes to guess from) by its code page alone.
  if (data && valid_utf8((const char*)data, size)) return d;
  d.utf8 = false;
  std::string page = upper(codepage);
  size_t digits = page.find_first_of("0123456789");
  d.page = digits == std::string::npos ? 1252 : std::atoi(page.c_str() + digits);
  if (page.empty()) d.page = 1252;
  if (codepage_unicode(d.page, 0x80) < 0) {
    if (d.page == 932 || d.page == 936 || d.page == 949 || d.page == 950) d.foreign = true;
    else if (!(d.page >= 437 && d.page <= 1258)) d.page = 1252;
    if (codepage_unicode(d.page, 0x80) < 0) d.foreign = true;
  }
  return d;
}

void read_ascii(const uint8_t* data, size_t size, std::vector<Tag>& tags, bool& foreign) {
  const char* text = (const char*)data;
  size_t at = 0;
  if (size >= 3 && (unsigned char)text[0] == 0xEF && (unsigned char)text[1] == 0xBB && (unsigned char)text[2] == 0xBF)
    at = 3;
  // Lines end in \n, \r\n, or (old Macs) a lone \r.
  const bool lone_cr = std::memchr(text, '\n', size) == nullptr;
  const char breaker = lone_cr ? '\r' : '\n';
  std::string version = raw_variable(data, size, "$ACADVER");
  std::string codepage = raw_variable(data, size, "$DWGCODEPAGE");
  Decoder decode = decoder_for(version, codepage, data, size);
  foreign = decode.foreign;
  size_t line = 0;
  tags.reserve(size / 12);
  auto next = [&](const char*& p, size_t& n) -> bool {
    if (at >= size) return false;
    const char* start = text + at;
    const void* found = std::memchr(start, breaker, size - at);
    size_t length = found ? (size_t)((const char*)found - start) : size - at;
    at += length + (found ? 1 : 0);
    if (length && start[length - 1] == '\r') --length;
    p = start;
    n = length;
    ++line;
    return true;
  };
  for (;;) {
    const char* p;
    size_t n;
    if (!next(p, n)) break;
    std::string code_text = trim(std::string(p, n));
    if (code_text.empty()) {
      // Blank lines at the very end are no tag.
      bool rest_blank = true;
      for (size_t i = at; i < size; ++i)
        if (!std::isspace((unsigned char)text[i]) && text[i] != 0) { rest_blank = false; break; }
      if (rest_blank) break;
    }
    char* end = nullptr;
    long code = std::strtol(code_text.c_str(), &end, 10);
    if (code_text.empty() || *end != 0 || code < -9999 || code > 9999) {
      if (code_text.size() > 24) code_text = code_text.substr(0, 24) + "...";
      throw Refused("line " + std::to_string(line) + " is no group code (\"" + code_text + "\"): it does not read as a DXF");
    }
    const char* vp;
    size_t vn;
    if (!next(vp, vn)) {
      if (code == 0) break;  // a last 0 with no value
      throw Refused("the file ends after a group code, with no value: it is cut short");
    }
    tags.push_back(Tag{(int)code, decode(vp, vn)});
  }
}

// A binary DXF's value types, by group code (ezdxf's table).
enum class Kind { STRING, DOUBLE, INT16, INT32, INT64, BYTE, BINARY };
Kind kind_of(int code) {
  if (code >= 310 && code <= 319) return Kind::BINARY;
  if (code == 1004) return Kind::BINARY;
  if ((code >= 10 && code < 60) || (code >= 110 && code < 150) || (code >= 210 && code < 240) ||
      (code >= 460 && code < 470) || (code >= 1010 && code < 1060))
    return Kind::DOUBLE;
  if ((code >= 60 && code < 80) || (code >= 170 && code < 180) || (code >= 270 && code < 290) ||
      (code >= 370 && code < 390) || (code >= 400 && code < 410) || (code >= 1060 && code < 1071))
    return Kind::INT16;
  if ((code >= 90 && code < 100) || (code >= 420 && code < 430) || (code >= 440 && code < 460) || code == 1071)
    return Kind::INT32;
  if (code >= 160 && code < 170) return Kind::INT64;
  if (code >= 290 && code < 300) return Kind::BYTE;
  return Kind::STRING;
}

std::string number_text(double value) {
  char buf[40];
  std::snprintf(buf, sizeof buf, "%.17g", value);
  return buf;
}

void read_binary(const uint8_t* data, size_t size, std::vector<Tag>& tags, bool& foreign) {
  const size_t start = 22;
  auto find = [&](const char* name) -> size_t {
    size_t length = std::strlen(name);
    size_t scan = std::min<size_t>(size, 4096);
    for (size_t i = start; i + length < scan; ++i)
      if (std::memcmp(data + i, name, length) == 0) return i + length + 2;  // past its NUL and a code's first byte
    return 0;
  };
  std::string version = "AC1009";
  if (size_t at = find("$ACADVER")) {
    if (at + 1 < size && data[at] != 'A') ++at;
    if (at + 6 <= size) version = std::string((const char*)data + at, 6);
  }
  std::string codepage;
  if (version < "AC1021") {
    if (size_t at = find("$DWGCODEPAGE")) {
      if (at + 1 < size && data[at] != 'A') ++at;
      size_t end = at;
      while (end < size && data[end]) ++end;
      codepage = std::string((const char*)data + at, end - at);
    }
  }
  Decoder decode = decoder_for(version, codepage, nullptr, 0);
  foreign = decode.foreign;
  const bool r12 = version <= "AC1009";
  size_t at = start;
  auto need = [&](size_t n) {
    if (at + n > size) throw Refused("the binary DXF ends inside a tag: it is cut short");
  };
  while (at < size) {
    int code;
    if (r12) {
      need(1);
      code = data[at];
      if (code == 255) {
        need(3);
        code = data[at + 1] | (data[at + 2] << 8);
        at += 3;
      } else {
        at += 1;
      }
    } else {
      need(2);
      code = (int16_t)(uint16_t)(data[at] | (data[at + 1] << 8));
      at += 2;
    }
    Tag tag{code, std::string()};
    switch (kind_of(code)) {
      case Kind::BINARY: {
        need(1);
        size_t length = data[at++];
        need(length);
        at += length;  // binary chunks (previews, proxies) carry nothing drawn
        break;
      }
      case Kind::DOUBLE: {
        need(8);
        double value;
        std::memcpy(&value, data + at, 8);  // little-endian, as every platform built for
        at += 8;
        tag.value = number_text(value);
        break;
      }
      case Kind::INT16: {
        need(2);
        tag.value = std::to_string((int16_t)(uint16_t)(data[at] | (data[at + 1] << 8)));
        at += 2;
        break;
      }
      case Kind::INT32: {
        need(4);
        uint32_t v = (uint32_t)data[at] | ((uint32_t)data[at + 1] << 8) | ((uint32_t)data[at + 2] << 16) |
                     ((uint32_t)data[at + 3] << 24);
        tag.value = std::to_string((int32_t)v);
        at += 4;
        break;
      }
      case Kind::INT64: {
        need(8);
        uint64_t v = 0;
        for (int k = 7; k >= 0; --k) v = (v << 8) | data[at + k];
        tag.value = std::to_string((int64_t)v);
        at += 8;
        break;
      }
      case Kind::BYTE:
        need(1);
        tag.value = std::to_string((int)data[at]);
        at += 1;
        break;
      case Kind::STRING: {
        const void* zero = std::memchr(data + at, 0, size - at);
        if (!zero) throw Refused("the binary DXF ends inside a string: it is cut short");
        size_t length = (size_t)((const uint8_t*)zero - (data + at));
        tag.value = decode((const char*)data + at, length);
        at += length + 1;
        break;
      }
    }
    tags.push_back(std::move(tag));
    if (code == 0 && tags.back().value == "EOF") break;
  }
}

// A section's records: each starts at a code 0, its codes after it.
struct Span {
  size_t begin, end;  // tag indices: the 0 tag, and one past its last code
};

std::vector<Span> records(const std::vector<Tag>& tags, size_t begin, size_t end) {
  std::vector<Span> out;
  for (size_t i = begin; i < end;) {
    if (tags[i].code != 0) { ++i; continue; }
    size_t j = i + 1;
    while (j < end && tags[j].code != 0) ++j;
    out.push_back({i, j});
    i = j;
  }
  return out;
}

Entity make(const std::vector<Tag>& tags, Span s) {
  Entity e;
  e.kind = upper(trim(tags[s.begin].value));
  e.tags = tags.data() + s.begin + 1;
  e.whole = s.end - s.begin - 1;
  e.count = e.whole;
  for (size_t i = 0; i < e.whole; ++i)
    if (e.tags[i].code == 101 || e.tags[i].code == 1001) { e.count = i; break; }
  return e;
}

// Records as entities: a POLYLINE gathers its VERTEXes, an INSERT (66 = 1) its ATTRIBs, up to their SEQEND.
std::vector<Entity> group(const std::vector<Tag>& tags, const std::vector<Span>& spans, size_t from, size_t to) {
  std::vector<Entity> out;
  for (size_t i = from; i < to; ++i) {
    Entity e = make(tags, spans[i]);
    if (e.kind == "SEQEND" || e.kind == "VERTEX" || e.kind == "ATTRIB") {
      // A child with no parent before it: a damaged file's. VERTEX and SEQEND alone draw nothing; an ATTRIB stands.
      if (e.kind == "ATTRIB") out.push_back(std::move(e));
      continue;
    }
    bool gathers = e.kind == "POLYLINE" || (e.kind == "INSERT" && e.has(66) && std::atol(e.get(66)->c_str()) == 1);
    if (gathers) {
      const std::string child = e.kind == "POLYLINE" ? "VERTEX" : "ATTRIB";
      size_t j = i + 1;
      while (j < to) {
        Entity c = make(tags, spans[j]);
        if (c.kind == child) {
          e.children.push_back(std::move(c));
          ++j;
        } else {
          if (c.kind == "SEQEND") ++j;
          break;
        }
      }
      i = j - 1;
    }
    out.push_back(std::move(e));
  }
  return out;
}

}  // namespace

// --- an entity's codes --------------------------------------------------------------------------------------------

double number(const std::string& value, const std::string& where) {
  const char* p = value.c_str();
  while (*p == ' ' || *p == '\t') ++p;
  char* end = nullptr;
  double out = std::strtod(p, &end);
  if (end == p) throw Unreadable(where + " is no number (\"" + value.substr(0, 24) + "\")");
  while (*end == ' ' || *end == '\t') ++end;
  if (*end) throw Unreadable(where + " is no number (\"" + value.substr(0, 24) + "\")");
  return out;
}

const std::string* Entity::get(int code) const {
  for (size_t i = 0; i < count; ++i)
    if (tags[i].code == code) return &tags[i].value;
  return nullptr;
}

double Entity::num(int code, double fallback) const {
  const std::string* v = get(code);
  return v ? number(*v, kind + "'s code " + std::to_string(code)) : fallback;
}

long Entity::integer(int code, long fallback) const {
  const std::string* v = get(code);
  if (!v) return fallback;
  double d = number(*v, kind + "'s code " + std::to_string(code));
  if (!std::isfinite(d) || std::fabs(d) > 2147483647.0) throw Unreadable(kind + "'s code " + std::to_string(code) + " is out of range");
  return (long)d;
}

std::string Entity::text(int code, const std::string& fallback) const {
  const std::string* v = get(code);
  return v ? *v : fallback;
}

std::vector<double> Entity::nums(int code) const {
  std::vector<double> out;
  for (size_t i = 0; i < count; ++i)
    if (tags[i].code == code) out.push_back(number(tags[i].value, kind + "'s code " + std::to_string(code)));
  return out;
}

std::string Entity::handle() const {
  const std::string* v = get(kind == "DIMSTYLE" ? 105 : 5);
  return v ? upper(trim(*v)) : std::string();
}

std::vector<const Tag*> Entity::xdata(const std::string& application) const {
  std::vector<const Tag*> out;
  bool in = false;
  for (size_t i = count; i < whole; ++i) {
    if (tags[i].code == 1001) {
      in = upper(trim(tags[i].value)) == application;
      continue;
    }
    if (in) out.push_back(&tags[i]);
  }
  return out;
}

std::string Entity::group(const std::string& name, int code) const {
  for (size_t i = 0; i < count; ++i) {
    if (tags[i].code == 102 && upper(trim(tags[i].value)) == "{" + name) {
      for (size_t j = i + 1; j < count && tags[j].code != 102; ++j)
        if (tags[j].code == code) return upper(trim(tags[j].value));
    }
  }
  return "";
}

double File::header_number(const std::string& name, double fallback) const {
  auto found = header.find(name);
  if (found == header.end() || found->second.empty()) return fallback;
  try {
    double v = number(found->second.front().value, name);
    return std::isfinite(v) ? v : fallback;
  } catch (const Unreadable&) {
    return fallback;
  }
}

std::string File::header_text(const std::string& name) const {
  auto found = header.find(name);
  return found == header.end() || found->second.empty() ? std::string() : trim(found->second.front().value);
}

std::vector<double> compile_linetype(const Entity& ltype, bool& complex);  // dxf_pens.cpp

File read(const uint8_t* data, size_t size) {
  File f;
  if (!data || !size) throw Refused("the file is empty: it does not read as a DXF");
  bool foreign = false;
  if (size >= 22 && std::memcmp(data, BINARY_SENTINEL, 21) == 0 && data[21] == 0)
    read_binary(data, size, f.tags, foreign);
  else
    read_ascii(data, size, f.tags, foreign);
  f.foreign_codepage = foreign;
  const std::vector<Tag>& tags = f.tags;
  // The sections.
  std::map<std::string, std::pair<size_t, size_t>> sections;
  for (size_t i = 0; i < tags.size(); ++i) {
    if (tags[i].code == 0 && upper(trim(tags[i].value)) == "SECTION") {
      if (i + 1 >= tags.size() || tags[i + 1].code != 2)
        throw Refused("a SECTION names no section (no code 2 after it): it does not read as a DXF");
      std::string name = upper(trim(tags[i + 1].value));
      size_t j = i + 2;
      while (j < tags.size() && !(tags[j].code == 0 && upper(trim(tags[j].value)) == "ENDSEC")) {
        if (tags[j].code == 0 && upper(trim(tags[j].value)) == "SECTION")
          throw Refused("the " + name + " section never ends (a SECTION opens inside it): it does not read as a DXF");
        ++j;
      }
      if (j >= tags.size())
        throw Refused("the file ends inside its " + name + " section: it is cut short");
      if (!sections.count(name)) sections[name] = {i + 2, j};
      i = j;
    }
  }
  if (!sections.count("ENTITIES")) throw Refused("it has no ENTITIES section: it does not read as a DXF");

  // HEADER: $NAME and its value tags.
  if (sections.count("HEADER")) {
    auto [b, e] = sections["HEADER"];
    std::string current;
    for (size_t i = b; i < e; ++i) {
      if (tags[i].code == 9) {
        current = upper(trim(tags[i].value));
        f.header[current];
      } else if (!current.empty()) {
        f.header[current].push_back(tags[i]);
      }
    }
  }
  f.version = f.header_text("$ACADVER");

  // TABLES: each table's records.
  if (sections.count("TABLES")) {
    auto [b, e] = sections["TABLES"];
    std::vector<Span> spans = records(tags, b, e);
    for (const Span& s : spans) {
      Entity r = make(tags, s);
      try {
        if (r.kind == "LAYER") {
          Layer layer;
          layer.name = trim(r.text(2));
          long aci = r.integer(62, 7);
          layer.off = aci < 0;
          layer.aci = (int)std::labs(aci);
          if (r.has(420)) layer.rgb = (uint32_t)r.integer(420, 0) & 0xFFFFFFu;
          layer.frozen = (r.integer(70, 0) & 1) != 0;
          layer.linetype = upper(trim(r.text(6, "CONTINUOUS")));
          if (!layer.name.empty()) f.layers[upper(layer.name)] = layer;
        } else if (r.kind == "LTYPE") {
          bool complex = false;
          std::vector<double> pattern = compile_linetype(r, complex);
          std::string name = upper(trim(r.text(2)));
          f.linetypes[name] = pattern;
          if (complex) f.complex_linetypes.insert(name);
          f.linetype_names[r.handle()] = name;
        } else if (r.kind == "STYLE") {
          Style style;
          style.name = trim(r.text(2));
          style.font = trim(r.text(3));
          style.width = r.num(41, 1);
          style.oblique = r.num(50, 0);
          style.generation = (int)r.integer(71, 0);
          for (size_t i = 0; i < r.whole; ++i) {
            if (r.tags[i].code == 1001 && upper(trim(r.tags[i].value)) == "ACAD") {
              for (size_t j = i + 1; j < r.whole && r.tags[j].code != 1001; ++j) {
                if (r.tags[j].code == 1000 && style.family.empty()) style.family = trim(r.tags[j].value);
                if (r.tags[j].code == 1071) {
                  long flags = std::atol(r.tags[j].value.c_str());
                  style.italic = (flags & 0x1000000) != 0;
                  style.bold = (flags & 0x2000000) != 0;
                }
              }
            }
          }
          f.styles[upper(style.name)] = style;
          f.style_names[r.handle()] = style.name;
        } else if (r.kind == "DIMSTYLE") {
          f.dimstyles[upper(trim(r.text(2)))] = r;
          f.records["DIMSTYLE:" + r.handle()] = trim(r.text(2));
        } else if (r.kind == "BLOCK_RECORD") {
          f.records[r.handle()] = trim(r.text(2));
        }
      } catch (const Unreadable&) {
        // A table record that does not read is left out: an entity naming it draws as one naming no record.
      }
    }
  }

  // BLOCKS: each BLOCK's members up to its ENDBLK.
  if (sections.count("BLOCKS")) {
    auto [b, e] = sections["BLOCKS"];
    std::vector<Span> spans = records(tags, b, e);
    for (size_t i = 0; i < spans.size(); ++i) {
      Entity head = make(tags, spans[i]);
      if (head.kind != "BLOCK") continue;
      Block block;
      block.name = trim(head.text(2));
      try {
        block.base[0] = head.num(10, 0);
        block.base[1] = head.num(20, 0);
        block.base[2] = head.num(30, 0);
        block.flags = (int)head.integer(70, 0);
      } catch (const Unreadable&) {
      }
      size_t j = i + 1;
      while (j < spans.size() && make(tags, spans[j]).kind != "ENDBLK" && make(tags, spans[j]).kind != "BLOCK") ++j;
      block.entities = group(tags, spans, i + 1, j);
      std::string key = upper(block.name);
      if (key.rfind("*PAPER_SPACE", 0) == 0) f.paper_blocks += block.entities.size();
      if (!key.empty() && !f.blocks.count(key)) f.blocks[key] = std::move(block);
      i = j < spans.size() && make(tags, spans[j]).kind == "ENDBLK" ? j : j - 1;
    }
  }

  // ENTITIES.
  {
    auto [b, e] = sections["ENTITIES"];
    std::vector<Span> spans = records(tags, b, e);
    f.entities = group(tags, spans, 0, spans.size());
  }

  // OBJECTS: by handle.
  if (sections.count("OBJECTS")) {
    auto [b, e] = sections["OBJECTS"];
    for (const Span& s : records(tags, b, e)) {
      Entity o = make(tags, s);
      std::string h = o.handle();
      if (!h.empty()) f.objects[h] = o;
    }
  }
  return f;
}

}  // namespace vc::dxf
