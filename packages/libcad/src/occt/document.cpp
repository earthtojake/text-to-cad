// document.cpp: an .xbf read as document.Loaded reads it (its prototypes, instances, names, colours and keys),
// and a part's shape bytes (mesh.shape_bytes, mesh.read_shape).
#include <algorithm>
#include <cctype>
#include <cmath>
#include <cstring>
#include <functional>
#include <set>
#include <sstream>
#include <stdexcept>

#include <BRepBndLib.hxx>
#include <BRepTools.hxx>
#include <Bnd_Box.hxx>
#include <BRep_Tool.hxx>
#include <BinTools.hxx>
#include <Geom2d_Curve.hxx>
#include <Geom_Curve.hxx>
#include <Geom_Surface.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS.hxx>
#include <BinXCAFDrivers.hxx>
#include <BinXCAFDrivers_DocumentRetrievalDriver.hxx>
#include <TDocStd_Application.hxx>
#include <Message.hxx>
#include <Message_Messenger.hxx>
#include <Message_ProgressRange.hxx>
#include <PCDM_ReadWriter.hxx>
#include <Quantity_ColorRGBA.hxx>
#include <Standard_GUID.hxx>
#include <Storage_Data.hxx>
#include <TCollection_AsciiString.hxx>
#include <TCollection_ExtendedString.hxx>
#include <TDF_Label.hxx>
#include <TDF_Tool.hxx>
#include <TDataStd_AsciiString.hxx>
#include <TDataStd_Name.hxx>
#include <TDataStd_NamedData.hxx>
#include <TDataStd_TreeNode.hxx>
#include <XCAFDoc.hxx>
#include <XCAFDoc_Material.hxx>
#include <TDocStd_Document.hxx>
#include <TopAbs_ShapeEnum.hxx>
#include <TopExp.hxx>
#include <TopLoc_Datum3D.hxx>
#include <TopLoc_Location.hxx>
#include <TopoDS_TShape.hxx>
#include <XCAFDoc_ColorTool.hxx>
#include <XCAFDoc_DocumentTool.hxx>
#include <XCAFDoc_ShapeTool.hxx>
#include <XCAFDoc_VisMaterial.hxx>
#include <XCAFDoc_VisMaterialTool.hxx>
#include <Graphic3d_MaterialAspect.hxx>
#include <gp_Mat.hxx>
#include <gp_Trsf.hxx>
#include <gp_XYZ.hxx>

#include "../base/blake2b.hpp"
#include "../base/canonical.hpp"
#include "core.hpp"
#include "../base/json.hpp"

namespace cad {

// --- shape bytes ------------------------------------------------------------------------------

std::string write_shape(const TopoDS_Shape& shape) {
  std::ostringstream stream(std::ios::out | std::ios::binary);
  classic(stream);
  BinTools::Write(shape.Located(TopLoc_Location()), stream, false, false, BinTools_FormatVersion_VERSION_4);
  return stream.str();
}

std::string shape_bytes(const TopoDS_Shape& shape) {
  // mesh._settled: every sub-shape's bookkeeping flags at (Free, Modified, Checked, Locked) = (1, 1, 0, 0) while
  // written, set back after.
  ShapeMap mapped;
  TopExp::MapShapes(shape, mapped);
  struct Held { occ::handle<TopoDS_TShape> tshape; bool free, modified, checked, locked; };
  std::vector<Held> changed;
  for (int at = 1; at <= mapped.Extent(); ++at) {
    const occ::handle<TopoDS_TShape>& t = mapped.FindKey(at).TShape();
    Held held{t, t->Free(), t->Modified(), t->Checked(), t->Locked()};
    if (!(held.free && held.modified && !held.checked && !held.locked)) {
      changed.push_back(held);
      t->Free(true);
      t->Modified(true);
      t->Checked(false);
      t->Locked(false);
    }
  }
  auto restore = [&]() {
    for (const Held& held : changed) {
      held.tshape->Free(held.free);
      held.tshape->Modified(held.modified);
      held.tshape->Checked(held.checked);
      held.tshape->Locked(held.locked);
    }
  };
  try {
    std::string data = write_shape(shape);
    restore();
    return data;
  } catch (...) {
    restore();
    throw;
  }
}

// The largest coordinate a STEP's transferred part may reach, in mm (1000 km): past about 4.5e8 a double's spacing
// passes OCCT's own confusion tolerance (1e-7 mm), so no geometry there can meet the tolerances OCCT's algorithms
// assume. No part measured comes near (the largest honest one, a robot, spans 2 m); a damaged one that reaches
// 1e100 mm, which the engine serves as such, does. A geometry's own numbers are not judged: a NaN in a curve the
// engine reads, measures and meshes around is read here as there (README.md, "Damaged files").
constexpr double SANE = 1e9;

void refuse_insane(const TopoDS_Shape& shape) {
  Bnd_Box box;
  BRepBndLib::Add(shape, box, false);
  if (box.IsVoid()) return;
  double b[6];
  box.Get(b[0], b[1], b[2], b[3], b[4], b[5]);
  for (double v : b)
    if (!std::isfinite(v) || std::abs(v) > SANE || box.IsOpen())
      throw std::runtime_error("the STEP is damaged: a part it makes reaches past 1000 km");
}

TopoDS_Shape read_shape(const std::string& data) {
  std::istringstream stream(data, std::ios::in | std::ios::binary);
  classic(stream);
  TopoDS_Shape shape;
  BinTools::Read(shape, stream);
  return shape;
}

TopoDS_Shape read_shape(const uint8_t* data, size_t size) {
  Bytes bytes(reinterpret_cast<const char*>(data), size);
  std::istream stream(&bytes);
  classic(stream);
  TopoDS_Shape shape;
  BinTools::Read(shape, stream);
  return shape;
}

// --- labels -----------------------------------------------------------------------------------

std::string utf8(const TCollection_ExtendedString& text) {
  std::string out;
  const char16_t* s = text.ToExtString();
  for (int i = 0; i < text.Length(); ++i) {
    uint32_t c = s[i];
    if (c >= 0xD800 && c < 0xDC00 && i + 1 < text.Length() && s[i + 1] >= 0xDC00 && s[i + 1] < 0xE000) {
      c = 0x10000 + ((c - 0xD800) << 10) + (s[i + 1] - 0xDC00);
      ++i;
    }
    if (c < 0x80) {
      out += (char)c;
    } else if (c < 0x800) {
      out += (char)(0xC0 | (c >> 6));
      out += (char)(0x80 | (c & 63));
    } else if (c < 0x10000) {
      out += (char)(0xE0 | (c >> 12));
      out += (char)(0x80 | ((c >> 6) & 63));
      out += (char)(0x80 | (c & 63));
    } else {
      out += (char)(0xF0 | (c >> 18));
      out += (char)(0x80 | ((c >> 12) & 63));
      out += (char)(0x80 | ((c >> 6) & 63));
      out += (char)(0x80 | (c & 63));
    }
  }
  return out;
}

namespace {

const char* KEY_GUID = "c8f2d4a6-1b3e-4f5a-9c7d-2e8b6a4f0d13";
const char* CLOSURE_GUID = "2f6c9d1e-8a43-4b7e-b5d0-7e1a3c9f4b62";
const char* ANIMATIONS_GUID = "196117b9-7763-467d-8c37-7f838602e8a5";
const char* DECLARATIONS_GUID = "8d3b6f2a-4c71-4e9b-a5d8-1f0c7e2b9a64";
const char* PARAMETERS_GUID = "5b0e7c93-2f4d-4a68-9d31-c6a8e04f7b25";
// document.WRITER_GUID: what wrote a document, on its main label ("cadgen.engine xbf/10 (cadgen 0.12.0)").
const char* WRITER_GUID = "c49e4620-5730-422f-808f-c1e84d7bd163";
// The format before the canonical one (core.hpp's CANONICAL_FORMAT, previous.FORMAT: the one the engine writes and
// reads): read too, its keys by the read-once rule, so a file an earlier release wrote opens as it did.
const int FORMAT = 9;
// document.DECLARED: what a part declares beside its frames, in the structure's order.
const char* DECLARED[] = {"body", "drives", "mass", "pointMasses", "free", "link"};
// parameters._RECORDED: what a recorded parameter says.
const char* RECORDED[] = {"name", "value", "kind", "min", "max", "step", "unit"};

std::string entry_of(const TDF_Label& label) {
  TCollection_AsciiString text;
  TDF_Tool::Entry(label, text);
  return text.ToCString();
}

std::string label_name(const TDF_Label& label) {
  occ::handle<TDataStd_Name> found;
  if (label.FindAttribute(TDataStd_Name::GetID(), found)) return utf8(found->Get());
  return "";
}

// document.step_name: a name as a STEP file means it -- its \\X2\\ / \\X4\\ (UTF-16, UTF-32), \\X\\ (ISO 8859-1) and
// \\S\\ escapes decoded, each backslash of them once or twice -- and OCCT's placeholder for an unnamed occurrence
// (=>[0:1:1:2]) no name at all.
void put_utf8(std::string& out, uint32_t c) {
  if (c < 0x80) {
    out += (char)c;
  } else if (c < 0x800) {
    out += (char)(0xC0 | (c >> 6));
    out += (char)(0x80 | (c & 63));
  } else if (c < 0x10000) {
    out += (char)(0xE0 | (c >> 12));
    out += (char)(0x80 | ((c >> 6) & 63));
    out += (char)(0x80 | (c & 63));
  } else {
    out += (char)(0xF0 | (c >> 18));
    out += (char)(0x80 | ((c >> 12) & 63));
    out += (char)(0x80 | ((c >> 6) & 63));
    out += (char)(0x80 | (c & 63));
  }
}

std::string step_name(const std::string& text) {
  if (text.size() >= 4 && text.compare(0, 3, "=>[") == 0 && text.back() == ']' &&
      text.find_first_not_of("0123456789:", 3) == text.size() - 1)
    return "";
  if (text.find('\\') == std::string::npos) return text;
  auto hex = [](char c) { return ascii_xdigit(c) != 0; };
  // One or two backslashes at `at`: how many, or 0.
  auto slashes = [&](size_t at) -> size_t {
    if (at < text.size() && text[at] == '\\') return at + 1 < text.size() && text[at + 1] == '\\' ? 2 : 1;
    return 0;
  };
  std::string out;
  size_t at = 0;
  while (at < text.size()) {
    size_t a = slashes(at);
    if (a) {
      // \\{1,2}X2\\{1,2}(hex4)+\\{1,2}X0\\{1,2}, \\{1,2}X4\\{1,2}(hex8)+\\{1,2}X0\\{1,2}, \\{1,2}X\\{1,2}hh, \\{1,2}S\\{1,2}.
      // As the regex tries them: one backslash or two is greedy, then backs off to one.
      bool matched = false;
      for (size_t first = a; first >= 1 && !matched; --first) {
        size_t p = at + first;
        auto try_wide = [&](char digit, size_t width) -> bool {
          if (p + 1 >= text.size() || text[p] != 'X' || text[p + 1] != digit) return false;
          for (size_t second = slashes(p + 2); second >= 1; --second) {
            size_t q = p + 2 + second, r = q;
            while (r + width <= text.size() && std::all_of(text.begin() + r, text.begin() + r + width, hex)) r += width;
            for (size_t units = (r - q) / width; units >= 1; --units) {
              size_t e = q + units * width;
              size_t c = slashes(e);
              for (size_t third = c; third >= 1; --third) {
                if (e + third + 1 < text.size() + 0 && text[e + third] == 'X' && e + third + 1 < text.size() &&
                    text[e + third + 1] == '0') {
                  size_t f = e + third + 2;
                  size_t d = slashes(f);
                  if (!d) continue;
                  // the closing backslashes: as many as the regex takes (greedy, two where two are there)
                  for (size_t u = q; u < e; u += width) {
                    uint32_t code = (uint32_t)std::stoul(text.substr(u, width), nullptr, 16);
                    if (width == 4 && code >= 0xD800 && code < 0xDC00 && u + width < e) {
                      uint32_t low = (uint32_t)std::stoul(text.substr(u + width, width), nullptr, 16);
                      if (low >= 0xDC00 && low < 0xE000) {
                        put_utf8(out, 0x10000 + ((code - 0xD800) << 10) + (low - 0xDC00));
                        u += width;
                        continue;
                      }
                    }
                    if ((width == 4 && code >= 0xD800 && code < 0xE000) || code > 0x10FFFF) code = 0xFFFD;
                    put_utf8(out, code);
                  }
                  at = f + d;
                  return true;
                }
              }
              if (units == 1) break;
            }
            if (second == 1) break;
          }
          return false;
        };
        if (try_wide('2', 4) || try_wide('4', 8)) { matched = true; break; }
        if (p < text.size() && text[p] == 'X') {
          for (size_t second = slashes(p + 1); second >= 1; --second) {
            size_t q = p + 1 + second;
            if (q + 1 < text.size() && hex(text[q]) && hex(text[q + 1])) {
              put_utf8(out, (uint32_t)std::stoul(text.substr(q, 2), nullptr, 16));
              at = q + 2;
              matched = true;
              break;
            }
            if (second == 1) break;
          }
          if (matched) break;
        }
        if (p < text.size() && text[p] == 'S') {
          for (size_t second = slashes(p + 1); second >= 1; --second) {
            size_t q = p + 1 + second;
            if (q < text.size()) {
              // `.`: one character of the (UTF-8) text, shifted up by 128.
              unsigned char lead = (unsigned char)text[q];
              size_t len = lead < 0x80 ? 1 : lead < 0xE0 ? 2 : lead < 0xF0 ? 3 : 4;
              uint32_t code = lead < 0x80 ? lead : lead < 0xE0 ? (lead & 31) : lead < 0xF0 ? (lead & 15) : (lead & 7);
              for (size_t k = 1; k < len && q + k < text.size(); ++k) code = (code << 6) | ((unsigned char)text[q + k] & 63);
              if (code != '\n') {
                put_utf8(out, code + 128);
                at = q + len;
                matched = true;
                break;
              }
            }
            if (second == 1) break;
          }
          if (matched) break;
        }
        if (first == 1) break;
      }
      if (matched) continue;
    }
    out += text[at++];
  }
  return out;
}

std::optional<std::string> label_text(const TDF_Label& label, const char* guid) {
  occ::handle<TDataStd_AsciiString> found;
  if (label.FindAttribute(Standard_GUID(guid), found)) return std::string(found->Get().ToCString());
  return std::nullopt;
}

// document.check_format: a document cad wrote in another format than FORMAT, an earlier one or a later one, is refused
// in document.unsupported's words (serve._unread puts the file's name before them, as the engine's reader does); one
// another program wrote (no writer record, or another's) is read as it is. The record is read by document.WRITER's
// grammar alone, "cadgen.engine xbf/<format> (cadgen <release>)": a format of at most FORMAT_DIGITS digits and a
// release of at most RELEASE_CHARS of [0-9A-Za-z.+-]; what else the record holds is never said, since a file's text in
// a refusal could end its line or carry anything (an unreadable format or release is said to be one).
// A document of CANONICAL_FORMAT is read, by the canonical rule (canonical_writer), and one of FORMAT by the read-once
// rule; the words of a refusal are the engine's, which reads CANONICAL_FORMAT alone (document.unsupported).
// The record's format, its digits as written; none where the record is not of the grammar (another program's).
std::optional<std::string> written_format(const std::string& writer, size_t* after = nullptr) {
  static const std::string head = "cadgen.engine xbf/", by = " (cadgen ";
  if (writer.rfind(head, 0) != 0) return std::nullopt;
  auto digit = [](char c) { return c >= '0' && c <= '9'; };
  size_t end = head.size();
  while (end < writer.size() && digit(writer[end])) ++end;
  if (end == head.size() || writer.compare(end, by.size(), by) != 0) return std::nullopt;
  if (after) *after = end + by.size();
  return writer.substr(head.size(), end - head.size());
}

void refuse_other_format(const TDF_Label& main) {
  std::optional<std::string> writer = label_text(main, WRITER_GUID);
  constexpr size_t FORMAT_DIGITS = 6, RELEASE_CHARS = 64;
  if (!writer) return;
  size_t from = 0;
  const std::optional<std::string> found = written_format(*writer, &from);
  if (!found) return;
  const std::string& digits = *found;
  auto digit = [](char c) { return c >= '0' && c <= '9'; };
  const std::string current = "xbf/" + std::to_string(CANONICAL_FORMAT);
  const std::string ours = std::to_string(CANONICAL_FORMAT);
  const std::string tail = ", and this cad reads " + current + " alone: ";
  const std::string again = "run its model's script again to write it in " + current;
  if (digits.size() > FORMAT_DIGITS)
    throw std::runtime_error("cannot read the xbf: it was written in an unknown format (an unreadable writer record)" +
                             tail + again);
  const std::string version = "xbf/" + digits;
  if (version == current || digits == std::to_string(FORMAT)) return;
  // Later or earlier by number, whatever its digits (int(), as the engine compares them).
  std::string number = digits.substr(std::min(digits.find_first_not_of('0'), digits.size()));
  const bool later = number.size() != ours.size() ? number.size() > ours.size() : number > ours;
  auto release_char = [&](char c) {
    return digit(c) || (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || c == '.' || c == '+' || c == '-';
  };
  size_t to = from;
  while (to < writer->size() && to - from <= RELEASE_CHARS && release_char((*writer)[to])) ++to;
  const bool readable = to > from && to - from <= RELEASE_CHARS && to < writer->size() && (*writer)[to] == ')';
  const std::string release = readable ? " by cadgen " + writer->substr(from, to - from)
                                       : " by an unnamed release (an unreadable writer record)";
  std::string remedy;
  if (later) {
    remedy = "update cad (`cad update`) to read it";
  } else {
    remedy = again;
    if (version == "xbf/8") remedy += ", or convert the file with cad 0.11 (`cad xbf export OLD.xbf NEW.xbf`)";
  }
  throw std::runtime_error("cannot read the xbf: it was written in " + version + release + tail + remedy);
}

// document._label_color: linear RGBA, surface colour first, each channel rounded to 6 places.
std::optional<Rgba> label_color(const TDF_Label& label) {
  Quantity_ColorRGBA rgba;
  for (XCAFDoc_ColorType kind : {XCAFDoc_ColorSurf, XCAFDoc_ColorGen}) {
    if (XCAFDoc_ColorTool::GetColor(label, kind, rgba)) {
      const Quantity_Color& rgb = rgba.GetRGB();
      return Rgba{round6(rgb.Red()), round6(rgb.Green()), round6(rgb.Blue()), round6(rgba.Alpha())};
    }
  }
  return std::nullopt;
}

// document._held_colors: faces coloured through the solids or shells that hold them.
std::optional<Rgba> held_colors(const ShapeMap& faces, const std::vector<std::pair<TopoDS_Shape, Rgba>>& holding,
                                std::optional<Rgba> color, std::map<int, Rgba>& face_colors) {
  struct Held { ShapeMap inner; int kind; Rgba rgba; };
  std::vector<Held> held;
  for (const auto& [shape, rgba] : holding) {
    Held h;
    TopExp::MapShapes(shape, TopAbs_FACE, h.inner);
    h.kind = (int)shape.ShapeType();
    h.rgba = rgba;
    held.push_back(std::move(h));
  }
  std::vector<size_t> order(held.size());
  for (size_t i = 0; i < order.size(); ++i) order[i] = i;
  std::stable_sort(order.begin(), order.end(), [&](size_t a, size_t b) {
    int ea = -held[a].inner.Extent(), eb = -held[b].inner.Extent();
    return ea != eb ? ea < eb : held[a].kind < held[b].kind;
  });
  std::vector<std::pair<int, Rgba>> given;  // insertion order, as a dict keeps it
  std::map<int, size_t> where;
  for (size_t i : order) {
    for (int at = 1; at <= held[i].inner.Extent(); ++at) {
      int ordinal = faces.FindIndex(held[i].inner.FindKey(at));
      if (!ordinal) continue;
      auto found = where.find(ordinal);
      if (found == where.end()) {
        where[ordinal] = given.size();
        given.emplace_back(ordinal, held[i].rgba);
      } else {
        given[found->second].second = held[i].rgba;
      }
    }
  }
  if ((int)given.size() == faces.Extent() && !given.empty()) {
    bool one = true;
    for (const auto& g : given) one = one && g.second == given[0].second;
    if (one) return given[0].second;
  }
  for (const auto& [ordinal, rgba] : given) {
    if (!face_colors.count(ordinal) && (!color || rgba != *color)) face_colors[ordinal] = rgba;
  }
  return color;
}

// colors.linear_to_srgb: one 0-1 linear channel as sRGB.
double linear_to_srgb(double channel) {
  if (channel <= 0.0031308) return channel * 12.92;
  return 1.055 * std::pow(channel, 1.0 / 2.4) - 0.055;
}

// document._f32: a value as the document keeps it, a 32-bit float, rounded as colours read back.
double f32(double value) { return round6((double)(float)value); }

// What document.material_from_json refuses, and with it the engine's read of the whole document, checked as cheaply
// before any geometry: a record that is no object, a "type" that is none of the classes it rebuilds, no "material"
// object or no "pbr", a field named by no identifier (no dataclass takes it: Python's TypeError), a range with no
// "min" or "max". Each is a refusal the engine makes on the same bytes; a record the engine rebuilds passes them all.
void refuse_unreadable_material(const Value& record) {
  static const std::set<std::string> classes = {
      "RangeMaterial", "SolidMaterial", "PolymerMaterial", "ArealMaterial", "MetalMaterial", "PlasticMaterial",
      "GlassMaterial", "WoodMaterial", "PaperMaterial", "TextileMaterial", "ResinMaterial"};
  const std::runtime_error refused("cannot read the xbf: a material record in it is damaged (the engine refuses it)");
  if (record.kind != Value::OBJECT) throw refused;
  const Value* type = record.get("type");
  const Value* material = record.get("material");
  if (!type || type->kind != Value::STRING || !classes.count(type->text)) throw refused;
  if (!material || material->kind != Value::OBJECT || !record.get("pbr")) throw refused;
  for (const auto& [name, item] : material->keys) {
    bool identifier = !name.empty() && !ascii_digit(name[0]);
    for (unsigned char c : name) identifier = identifier && (ascii_alnum(c) || c == '_');
    if (!identifier) throw refused;
    if (item.kind == Value::OBJECT && (!item.get("min") || !item.get("max"))) throw refused;
  }
}

// document._label_material: the material a label refers to (XCAF's material reference tree node). A document cad
// wrote keeps the bd_materials record beside XCAF's subset on the material's label (convert.cpp), read back as
// material_json writes it; any other (a STEP's) is made of what XCAF holds, as the engine makes it: the physical
// material's name and density, the label's visual material's PBR (its colour as sRGB), else, for a physical
// material alone, the label's colour, unlit -- FinishedMaterial(RangeMaterial(...), pbr=PbrProperties.create(...))
// as material_json writes it.
std::optional<Value> label_material(const TDF_Label& label) {
  std::string name;
  std::optional<double> density;
  bool physical_found = false;
  occ::handle<TDataStd_TreeNode> node;
  if (label.FindAttribute(XCAFDoc::MaterialRefGUID(), node) && node->HasFather()) {
    TDF_Label held = node->Father()->Label();
    occ::handle<XCAFDoc_Material> physical;
    if (held.FindAttribute(XCAFDoc_Material::GetID(), physical)) {
      physical_found = true;
      occ::handle<TDataStd_NamedData> data;
      TCollection_ExtendedString key("bd_materials");
      if (held.FindAttribute(TDataStd_NamedData::GetID(), data)) {
        data->LoadDeferredData();
        if (data->HasString(key)) {
          Value record = Value::parse(utf8(data->GetString(key)));
          refuse_unreadable_material(record);
          return record;
        }
      }
      if (!physical->GetName().IsNull()) name = physical->GetName()->ToCString();
      double rounded = round6(physical->GetDensity() * 1000.0);
      if (rounded != 0) density = rounded;
    }
  }
  (void)physical_found;
  occ::handle<XCAFDoc_VisMaterial> visual = XCAFDoc_VisMaterialTool::GetShapeMaterial(label);
  Rgba rgba;
  std::array<double, 3> emissive{0.0, 0.0, 0.0};
  double metallic = 0.0, roughness = 0.5, ior = 1.5;
  if (!visual.IsNull() && visual->HasPbrMaterial()) {
    const XCAFDoc_VisMaterialPBR& pbr = visual->PbrMaterial();
    if (name.empty() && !visual->RawName().IsNull()) name = visual->RawName()->ToCString();
    const Quantity_Color& rgb = pbr.BaseColor.GetRGB();
    rgba = {round6(rgb.Red()), round6(rgb.Green()), round6(rgb.Blue()), round6(pbr.BaseColor.Alpha())};
    const Quantity_Color glow = visual->ConvertToCommonMaterial().EmissiveColor;
    emissive = {f32(glow.Red()), f32(glow.Green()), f32(glow.Blue())};
    metallic = f32(pbr.Metallic);
    roughness = f32(pbr.Roughness);
    ior = f32(pbr.RefractionIndex);
  } else if (!name.empty()) {
    std::optional<Rgba> own = label_color(label);
    rgba = own ? *own : Rgba{0.8, 0.8, 0.8, 1.0};
  } else {
    return std::nullopt;
  }
  const std::string called = name.empty() ? "material" : name;
  Json j;
  j.open().key("type").str("RangeMaterial").key("material").open().key("name").str(called).key("density");
  if (density) j.num(*density); else j.null();
  j.key("family").null().key("transparent").raw("false").close();
  j.key("pbr").open().key("id").str(called).key("name").str(called).key("source").str("custom").key("url").str("")
      .key("license").str("").key("values").open().key("color").open_list();
  for (int c = 0; c < 3; ++c) j.num(linear_to_srgb(rgba[c]));
  j.close_list().key("metalness").num(metallic).key("roughness").num(roughness).key("ior").num(ior)
      .key("emissive").open_list();
  for (double e : emissive) j.num(e);
  j.close_list().key("opacity").num(rgba[3]).close().key("textures").open().close().close().close();
  return Value::parse(j.out);
}

// document._held_materials: faces given a material through the solids or shells that hold them.
std::optional<Value> held_materials(const ShapeMap& faces, const std::vector<std::pair<TopoDS_Shape, Value>>& holding,
                                    std::optional<Value> material, std::map<int, Value>& face_materials) {
  struct Held { ShapeMap inner; int kind; const Value* given; };
  std::vector<Held> held;
  for (const auto& [shape, given] : holding) {
    Held h;
    TopExp::MapShapes(shape, TopAbs_FACE, h.inner);
    h.kind = (int)shape.ShapeType();
    h.given = &given;
    held.push_back(std::move(h));
  }
  std::vector<size_t> order(held.size());
  for (size_t i = 0; i < order.size(); ++i) order[i] = i;
  std::stable_sort(order.begin(), order.end(), [&](size_t a, size_t b) {
    int ea = -held[a].inner.Extent(), eb = -held[b].inner.Extent();
    return ea != eb ? ea < eb : held[a].kind < held[b].kind;
  });
  std::vector<std::pair<int, const Value*>> by_face;  // insertion order, as a dict keeps it
  std::map<int, size_t> where;
  for (size_t i : order) {
    for (int at = 1; at <= held[i].inner.Extent(); ++at) {
      int ordinal = faces.FindIndex(held[i].inner.FindKey(at));
      if (!ordinal) continue;
      auto found = where.find(ordinal);
      if (found == where.end()) {
        where[ordinal] = by_face.size();
        by_face.emplace_back(ordinal, held[i].given);
      } else {
        by_face[found->second].second = held[i].given;
      }
    }
  }
  if ((int)by_face.size() == faces.Extent() && !by_face.empty()) {
    bool one = true;
    for (const auto& b : by_face) one = one && *b.second == *by_face[0].second;
    if (one) {
      const Value& appearance = *by_face[0].second;
      if (!material) return appearance;
      // FinishedMaterial(material.material, pbr=appearance.pbr): the part's physics in the held look, no process.
      Value made;
      made.kind = Value::OBJECT;
      for (const char* name : {"type", "material"})
        if (const Value* v = material->get(name)) made.keys.emplace_back(name, *v);
      if (const Value* v = appearance.get("pbr")) made.keys.emplace_back("pbr", *v);
      return made;
    }
  }
  for (const auto& [ordinal, given] : by_face) {
    if (!face_materials.count(ordinal) && (!material || *given != *material)) face_materials[ordinal] = *given;
  }
  return material;
}

// document.declarations_from: a part's frames (16 floats each) and the rest it declares (DECLARED).
void read_declarations(Part& part, const std::optional<std::string>& text) {
  if (!text || text->empty()) return;
  Value value = Value::parse(*text);
  if (const Value* frames = value.get("frames")) {
    for (const auto& [name, values] : frames->keys) {
      std::vector<double> found;
      for (const Value& item : values.items) found.push_back(item.number());
      part.frames.emplace_back(name, found);
    }
    std::sort(part.frames.begin(), part.frames.end(),
              [](const auto& a, const auto& b) { return a.first < b.first; });
  }
  for (const char* name : DECLARED)
    if (const Value* v = value.get(name)) part.declared.emplace_back(name, *v);
}

// document._prototype.
std::unique_ptr<Part> make_part(int index, const TDF_Label& label, const TopoDS_Shape& shape, bool step,
                                const std::shared_ptr<Geometry>& pooled, bool canonical) {
  auto part = std::make_unique<Part>();
  part->index = index;
  part->label = label;
  if (pooled) {
    // A part given by key (Reading::pooled): its geometry is the one kept, its bytes and key made when it was given.
    part->geometry = pooled;
  } else {
    part->geometry = std::make_shared<Geometry>();
    Geometry& geometry = *part->geometry;
    geometry.shape = shape.Located(TopLoc_Location());
    // A STEP's transfer is judged by what came out of it, as the engine's measure of it would: a part whose box (its
    // faces', and its edges' and vertices' where it has none) is no finite number within SANE is garbage the engine
    // serves as such, so the file is refused.
    if (step) refuse_insane(geometry.shape);
    geometry.bytes = shape_bytes(geometry.shape);
    // The canonical rule: the part's bytes are the canonical form of the bytes its shape is written in as read,
    // whatever read it before and however often; what is answered of the part is made of them.
    if (canonical) {
      make_canonical(geometry.bytes);
      geometry.canonical = true;
    }
    geometry.key = blake2b_hex(geometry.bytes.data(), geometry.bytes.size());
  }
  part->key = part->geometry->key;
  part->color = label_color(label);
  part->material = label_material(label);
  NCollection_Sequence<TDF_Label> subs;
  XCAFDoc_ShapeTool::GetSubShapes(label, subs);
  if (subs.Length()) {
    ShapeMap faces, edges, vertices;
    bool vertices_mapped = false;
    TopExp::MapShapes(shape, TopAbs_FACE, faces);
    TopExp::MapShapes(shape, TopAbs_EDGE, edges);
    std::vector<std::pair<TopoDS_Shape, Rgba>> holding;
    std::vector<std::pair<TopoDS_Shape, Value>> held_material;
    for (int at = 1; at <= subs.Length(); ++at) {
      const TDF_Label& sub = subs.Value(at);
      TopoDS_Shape held = XCAFDoc_ShapeTool::GetShape(sub);
      if (held.IsNull()) continue;
      TopAbs_ShapeEnum kind = held.ShapeType();
      if (kind != TopAbs_FACE && kind != TopAbs_EDGE && kind != TopAbs_VERTEX) {
        if (auto rgba = label_color(sub)) holding.emplace_back(held, *rgba);
        if (auto material = label_material(sub)) held_material.emplace_back(held, *material);
      } else if (kind == TopAbs_FACE) {
        int ordinal = faces.FindIndex(held);
        if (ordinal) {
          std::string name = label_name(sub);
          if (!name.empty()) part->face_names[ordinal] = name;
          if (auto rgba = label_color(sub)) part->face_colors[ordinal] = *rgba;
          if (auto material = label_material(sub)) part->face_materials[ordinal] = *material;
        }
      } else if (kind == TopAbs_EDGE) {
        int ordinal = edges.FindIndex(held);
        std::string name = ordinal ? label_name(sub) : "";
        if (!name.empty()) part->edge_names[ordinal] = name;
      } else {
        if (!vertices_mapped) {
          TopExp::MapShapes(shape, TopAbs_VERTEX, vertices);
          vertices_mapped = true;
        }
        int ordinal = vertices.FindIndex(held);
        std::string name = ordinal ? label_name(sub) : "";
        if (!name.empty()) part->vertex_names[ordinal] = name;
      }
    }
    if (!holding.empty()) part->color = held_colors(faces, holding, part->color, part->face_colors);
    if (!held_material.empty())
      part->material = held_materials(faces, held_material, part->material, part->face_materials);
  }
  std::string name = step ? step_name(label_name(label)) : label_name(label);
  part->name = name.empty() ? "part" + std::to_string(index + 1) : name;
  read_declarations(*part, label_text(label, DECLARATIONS_GUID));
  return part;
}

// document._matrix: 4x4, column-major.
std::array<double, 16> matrix_of(const TopLoc_Location& location) {
  std::array<double, 16> found;
  const gp_Trsf transform = location.Transformation();
  for (int column = 0; column < 4; ++column)
    for (int row = 0; row < 4; ++row)
      found[column * 4 + row] = row < 3 ? transform.Value(row + 1, column + 1) : (column == 3 ? 1.0 : 0.0);
  return found;
}

Value string_value(const std::string& text) {
  Value v;
  v.kind = Value::STRING;
  v.text = text;
  return v;
}

Value integer_value(long long n) {
  Value v;
  v.kind = Value::INT;
  v.text = std::to_string(n);
  return v;
}

class Walker {
 public:
  Document& doc;
  // A STEP's names as the file means them (step_name); an xbf's as the engine wrote them.
  bool step = false;
  // A STEP's parts are keyed by the file and their labels (Reading::keyed): `keyed` and the label's entry.
  std::string keyed;
  std::map<int, std::string> label_entries;  // each part's label entry, for that
  // The geometries of parts given by key (Reading::pooled), by the shape each label holds; none for a file's.
  const std::map<const TopoDS_TShape*, std::shared_ptr<Geometry>>* pooled = nullptr;
  // A file of the canonical rule (Reading::canonical): each placement read is made the canonical one.
  bool canonical = false;
  CanonicalPlacements placements;
  TopLoc_Location read(const TopLoc_Location& location) { return canonical ? placements.of(location) : location; }

  // A STEP's keys: by the part's geometry key, `keyed` and the entry of the last part of that geometry
  // (a dict by geometry key), so parts of one geometry share one key, as they share their answers.
  void step_keys() {
    if (keyed.empty()) return;
    std::map<std::string, std::string> by_geometry;
    for (auto& part : doc.parts) by_geometry[part->key] = keyed + label_entries[part->index];
    for (auto& part : doc.parts) part->key = by_geometry[part->key];
  }
  std::string named(const TDF_Label& label) const { return step ? step_name(label_name(label)) : label_name(label); }
  std::map<std::string, int> by_entry;
  std::map<int, std::string> claims;
  int counted = 0;
  // document.Loaded's instance_paths, worlds and occurrences: what its mechanism is read by.
  std::vector<Occurrence> instance_paths;
  std::map<Occurrence, std::array<double, 16>> worlds;
  std::map<std::string, Occurrence> occurrences;
  std::map<Occurrence, TopLoc_Location> locals;  // document.Loaded.locals

  explicit Walker(Document& d) : doc(d) {}

  // document.Loaded._walk's visit: the tree's node for the label.
  Value visit(const TDF_Label& label, const TopLoc_Location& location, const std::vector<std::string>& path,
              std::optional<Rgba> inherited, const std::string& name, const Occurrence& occurrence,
              const std::vector<std::string>& entries, const std::set<std::string>& ancestors) {
    if (++counted > MAX_OCCURRENCES) throw std::runtime_error("the assembly names too many occurrences");
    if ((int)occurrence.size() > MAX_ASSEMBLY_DEPTH) throw std::runtime_error("the assembly is too deep");
    std::optional<Rgba> color = label_color(label);
    if (!color) color = inherited;
    worlds[occurrence] = matrix_of(location);
    std::string joined;
    for (size_t i = 0; i < entries.size(); ++i) joined += (i ? "/" : "") + entries[i];
    occurrences[joined] = occurrence;
    Value node;
    node.kind = Value::OBJECT;
    node.keys.emplace_back("name", string_value(name));
    if (XCAFDoc_ShapeTool::IsAssembly(label)) {
      std::string own = entry_of(label);
      if (ancestors.count(own)) throw std::runtime_error("an assembly contains itself");
      std::set<std::string> inner = ancestors;
      inner.insert(own);
      Value list;
      list.kind = Value::LIST;
      NCollection_Sequence<TDF_Label> components;
      XCAFDoc_ShapeTool::GetComponents(label, components, false);
      for (int at = 1; at <= components.Length(); ++at) {
        const TDF_Label& component = components.Value(at);
        TDF_Label referred;
        XCAFDoc_ShapeTool::GetReferredShape(component, referred);
        const TopLoc_Location own = read(XCAFDoc_ShapeTool::GetLocation(component));
        TopLoc_Location placed = location.Multiplied(own);
        std::string child_name = named(component);
        if (child_name.empty()) child_name = named(referred);
        if (child_name.empty()) child_name = name + "." + std::to_string(at);
        std::optional<Rgba> child_color = label_color(component);
        if (!child_color) child_color = color;
        std::vector<std::string> child_path = path;
        child_path.push_back(child_name);
        Occurrence child = occurrence;
        child.push_back(at - 1);
        locals[child] = own;
        std::vector<std::string> child_entries = entries;
        child_entries.push_back(entry_of(component));
        list.items.push_back(visit(referred, placed, child_path, child_color, child_name, child, child_entries, inner));
      }
      node.keys.emplace_back("children", std::move(list));
      return node;
    }
    TopoDS_Shape shape = XCAFDoc_ShapeTool::GetShape(label);
    std::string entry = entry_of(label);
    auto found = by_entry.find(entry);
    int index;
    if (found == by_entry.end()) {
      index = by_entry[entry] = (int)doc.parts.size();
      std::shared_ptr<Geometry> kept;
      if (pooled && !shape.IsNull()) {
        auto given = pooled->find(shape.TShape().get());
        if (given != pooled->end()) kept = given->second;
      }
      doc.parts.push_back(make_part(index, label, shape, step, kept, canonical));
      if (!keyed.empty()) label_entries[index] = entry;
      if (auto claim = label_text(label, KEY_GUID)) claims[index] = *claim;
    } else {
      index = found->second;
    }
    const TopLoc_Location within = read(shape.Location());
    TopLoc_Location placed = location.Multiplied(within);
    if (auto own = locals.find(occurrence); own != locals.end()) own->second = own->second.Multiplied(within);
    Instance instance;
    instance.prototype = index;
    for (size_t i = 0; i < path.size(); ++i) instance.path += (i ? "/" : "") + path[i];
    std::array<double, 16> matrix = matrix_of(placed);
    std::copy(matrix.begin(), matrix.end(), instance.matrix);
    const Part& prototype = *doc.parts[index];
    if (color != prototype.color) instance.color = color;
    doc.instances.push_back(instance);
    instance_paths.push_back(occurrence);
    node.keys.emplace_back("prototype", integer_value(index));
    node.keys.emplace_back("instance", integer_value((long long)doc.instances.size() - 1));
    return node;
  }

  // document._checked_keys: a part keeps the key its file names only where every part naming it makes it again.
  void checked_keys() {
    std::map<std::string, std::vector<Part*>> named;
    for (auto& part : doc.parts) {
      auto claim = claims.find(part->index);
      if (claim != claims.end() && !claim->second.empty()) named[claim->second].push_back(part.get());
    }
    for (auto& [claim, group] : named) {
      std::string key = claim;
      bool held = true;
      for (Part* part : group) held = held && part->key == claim;
      if (!held) {
        std::vector<std::string> keys;
        for (Part* part : group) keys.push_back(part->key);
        std::sort(keys.begin(), keys.end());
        std::string made = std::string("named") + '\0' + claim;
        for (const std::string& k : keys) made += '\0' + k;
        key = blake2b_hex(made.data(), made.size());
      }
      for (Part* part : group) part->key = key;
    }
  }
};

// A plain application with BinXCAF's drivers: XCAFApp_Application would register its presentation driver
// (XCAFPrs_Driver, TPrsStd's driver table), which links OCCT's whole visualization (AIS, PrsDim, HLR, fonts) for
// nothing a read or an export does.
occ::handle<TDocStd_Application> application() {
  static occ::handle<TDocStd_Application> app;
  if (app.IsNull()) {
    quiet_messages();
    app = new TDocStd_Application();
    // The application's own messenger (CDM_Application makes one, with a console printer), which its readers use.
    app->MessageDriver()->ChangePrinters().Clear();
    BinXCAFDrivers::DefineFormat(app);
  }
  return app;
}

}  // namespace

occ::handle<TDocStd_Application> xbf_application() { return application(); }

bool canonical_writer(const std::string& record) {
  const std::optional<std::string> format = written_format(record);
  return format && *format == std::to_string(CANONICAL_FORMAT);
}

namespace {
// The twelve numbers the kernel writes of a datum (BinTools_LocationSet): each row of its 3x3, then of its move.
void written(const gp_Trsf& trsf, double v[12]) {
  const gp_Mat turned = trsf.VectorialPart();
  const gp_XYZ& moved = trsf.TranslationPart();
  for (int row = 0; row < 3; ++row) {
    for (int column = 0; column < 3; ++column) v[row * 4 + column] = turned(row + 1, column + 1);
    v[row * 4 + 3] = moved.Coord(row + 1);
  }
}

// The placement the kernel's reader makes of twelve numbers (BinTools_LocationSet).
gp_Trsf read_of(const double v[12]) {
  gp_Trsf made;
  made.SetValues(v[0], v[1], v[2], v[3], v[4], v[5], v[6], v[7], v[8], v[9], v[10], v[11]);
  return made;
}
}  // namespace

gp_Trsf canonical_placement(const gp_Trsf& read) {
  double v[12];
  written(read, v);
  canonical_placement(v);
  gp_Trsf made = read_of(v);
  // A reader's placement is not one whose numbers, written, are those it was made of: the kernel's reader of a file
  // that holds it makes another. Read again from what it writes until what it writes stays, the placement the
  // kernel's reader makes of that file is this one (a read or two moves it by a last bit; then it stays). Some never
  // stay, a last bit moving back and forth at every read: after eight reads the placement is the one read last, and
  // the kernel's reader of the file makes the other (core.hpp).
  double again[12];
  for (int reads = 0; reads < 8; ++reads) {
    written(made, again);
    if (std::memcmp(again, v, sizeof again) == 0) break;
    std::copy(again, again + 12, v);
    made = read_of(v);
  }
  return made;
}

TopLoc_Location CanonicalPlacements::of(const TopLoc_Location& read) {
  if (read.IsIdentity()) return read;
  std::vector<std::pair<const TopLoc_Location*, int>> chain;  // each datum made canonical, and its power
  for (TopLoc_Location rest = read; !rest.IsIdentity();) {
    const occ::handle<TopLoc_Datum3D> datum = rest.FirstDatum();
    auto found = datums_.find(datum.get());
    if (found == datums_.end()) {
      held_.push_back(datum);
      found = datums_.emplace(datum.get(), TopLoc_Location(canonical_placement(datum->Trsf()))).first;
    }
    chain.emplace_back(&found->second, rest.FirstPower());
    const TopLoc_Location next = rest.NextLocation();  // held before `rest` lets its first go
    rest = next;
  }
  TopLoc_Location made;
  for (size_t at = chain.size(); at-- > 0;) made = made * chain[at].first->Powered(chain[at].second);
  return made;
}

// OCCT's messages to a console no one reads: each a line the host would print (a STEP's reader its load errors; the
// binary reader, through the application's messenger, the attribute it has no driver for, XCAFDoc_MaterialTool, at
// every read). What a document holds is the same without them: a refusal says its own reason. The material tool is
// the label that holds the materials, no data of its own; its children, the XCAFDoc_Material attributes, have their
// driver and are read (tools/fixtures/fixture.py's materials are the engine's, from its .xbf and its STEP alike).
void quiet_messages() {
  static bool done = false;
  if (done) return;
  Message::DefaultMessenger()->ChangePrinters().Clear();
  done = true;
}

// document._whole: what is no .xbf cad wrote refused from its header and its last bytes alone, before OCCT reads it
// (whose reader, given a file cut short, reads past its end): no BinOcaf magic and byte order is another file; a
// header whose sections end past the file, or, in the layout cad writes (its shapes inline), a root label whose
// declared size ends past the file or on no label's end, is cut short. A file of another layout is left to the reader.
void refuse_unwhole(const uint8_t* data, size_t size) {
  static const char magic[] = "BINFILE";
  static const uint8_t toc_end[32] = {4, 0, 0, 0, ':', 0, 0, 0};
  auto i32 = [&](size_t at) { int32_t v; std::memcpy(&v, data + at, 4); return v; };
  const std::runtime_error cut("cannot read the xbf: it is cut short");
  if (size < 11) {
    uint8_t head[11];
    std::memcpy(head, magic, 7);
    const int32_t order = 0x04030201;
    std::memcpy(head + 7, &order, 4);
    if (std::memcmp(head, data, size) == 0) throw cut;
  }
  if (size < 11 || std::memcmp(data, magic, 7) != 0 || i32(7) != 0x04030201)
    throw std::runtime_error("cannot read the xbf: it is another file");
  if (size < 27) throw cut;
  const int64_t info = i32(11), info_end = i32(15), comments_end = i32(23);
  const int64_t root = comments_end + 32;
  if (!(0 < info && info <= info_end && info_end <= comments_end) || root + 12 + 4 > (int64_t)size) throw cut;
  // The header's sections as OCCT's reader walks them (FSD_BinaryFile::ReadCompleteInfo): it reads the info section
  // (a count, then strings, each a length and that many bytes, or two a character; a length of 0 or less none), then
  // loops until its position reaches the data's end, reading the section that starts where it stands -- and reads
  // nothing, for ever, where none does (measured: the engine hangs past 150 s). So that position is followed as OCCT
  // follows it, and the file refused only where it would stand short of the data's end at no section's start; a
  // string running past the file is refused too, as OCCT's reader throws there. Fields the loop never reaches are
  // left as they are, whatever they hold.
  {
    const std::runtime_error header("cannot read the xbf: it is damaged (its header's sections do not meet)");
    if (size < 7 + 13 * 4) throw cut;
    int32_t fields[13];
    for (int k = 0; k < 13; ++k) fields[k] = i32(7 + 4 * k);
    const int64_t begin_comment = fields[3], end_data = fields[12];
    const int64_t starts[] = {fields[5], fields[7], fields[9], fields[11]};  // types, roots, references, data
    int64_t p = 7 + 13 * 4;
    auto count = [&]() -> int32_t {
      if (p + 4 > (int64_t)size) throw cut;
      const int32_t n = i32(p);
      p += 4;
      return n;
    };
    auto skip = [&](int64_t width) {
      const int32_t n = count();
      if (n > 0) {
        if (p + width * (int64_t)n > (int64_t)size) throw cut;
        p += width * n;
      }
    };
    count();  // the number of objects
    for (int64_t width : {1, 1, 1, 1, 2, 1, 2}) skip(width);
    for (int32_t lines = count(), k = 0; k < lines; ++k) skip(1);
    const auto section_starts_at = [&](int64_t at) {
      for (int64_t start : starts)
        if (start == at) return true;
      return false;
    };
    if (p < end_data) {
      if (p == begin_comment) {
        for (int32_t comments = count(), k = 0; k < comments; ++k) skip(2);
        if (p < end_data && !section_starts_at(p)) throw header;
      } else if (!section_starts_at(p)) {
        throw header;
      }
    }
  }
  if (std::memcmp(data + comments_end, toc_end, 32) == 0) {
    uint64_t declared;
    std::memcpy(&declared, data + root + 4, 8);
    if (i32(root) != 0 || declared > (uint64_t)size || root + 4 + (int64_t)declared > (int64_t)size ||
        root + 4 + (int64_t)declared < 4 || i32(root + 4 + declared - 4) != -2)
      throw cut;
    // Inside the tree, nothing more: OCCT's reader takes sizes this would refuse (measured: of 720 damaged .xbf,
    // 33 a walk of every label's and attribute's size refused, the engine opened whole), and what a damaged size
    // makes it allocate is held to the budget. Bytes after the tree, which the reader never reads, are let be.
  }
}

// What a read that failed leaves is never destroyed: OCCT's half-made document and its reader's tables of what it
// read can throw from their destructors, which ends the module (std::terminate). Kept here, they cost a damaged
// file's memory until the module is let go (a page holds one document a module).
std::vector<occ::handle<Standard_Transient>>& failed_reads() {
  static std::vector<occ::handle<Standard_Transient>> kept;
  return kept;
}

std::unique_ptr<Document> open_shape(const uint8_t* data, size_t size) {
  auto doc = std::make_unique<Document>();
  doc->loose = true;
  auto part = std::make_unique<Part>();
  part->geometry = std::make_shared<Geometry>();
  Geometry& geometry = *part->geometry;
  geometry.bytes.assign(reinterpret_cast<const char*>(data), size);
  // Read once here, so bytes that are no shape are refused as they are opened, not at the first answer.
  geometry.shape = read_shape(geometry.bytes);
  if (geometry.shape.IsNull()) throw std::runtime_error("the bytes hold no shape");
  geometry.key = blake2b_hex(geometry.bytes.data(), geometry.bytes.size());
  part->key = geometry.key;
  doc->parts.push_back(std::move(part));
  return doc;
}

std::unique_ptr<Document> open_xbf(const uint8_t* data, size_t size, const std::string& given_stem) {
  refuse_unwhole(data, size);
  occ::handle<TDocStd_Application> app = application();
  occ::handle<TDocStd_Document> xdoc = new TDocStd_Document(TCollection_ExtendedString("BinXCAF"));
  {
    // The bytes read where they lie: an .xbf is not copied again for its reader.
    Bytes bytes(reinterpret_cast<const char*>(data), size);
    std::istream stream(&bytes);
    classic(stream);
    occ::handle<Storage_Data> header;
    occ::handle<BinXCAFDrivers_DocumentRetrievalDriver> driver = new BinXCAFDrivers_DocumentRetrievalDriver();
    auto& kept = failed_reads();
    kept.push_back(xdoc);
    kept.push_back(driver);
    PCDM_ReadWriter::FileFormat(stream, header);
    driver->Read(stream, header, xdoc, app, occ::handle<PCDM_ReaderFilter>(), Message_ProgressRange());
    static const char* names[] = {
        "OK", "NoDriver", "UnknownFileDriver", "OpenError", "NoVersion", "NoSchema", "NoDocument",
        "ExtensionFailure", "WrongStreamMode", "FormatFailure", "TypeFailure", "TypeNotFoundInSchema",
        "UnrecognizedFileFormat", "MakeFailure", "PermissionDenied", "DriverFailure", "AlreadyRetrievedAndModified",
        "AlreadyRetrieved", "UnknownDocument", "WrongResource", "ReaderException", "NoModel", "UserBreak"};
    const int status = (int)driver->GetStatus();
    if (status != PCDM_RS_OK)
      throw std::runtime_error(std::string("cannot read the xbf: PCDM_RS_") +
                               (status >= 0 && status < 23 ? names[status] : std::to_string(status).c_str()));
    kept.pop_back();  // read whole: the reader goes as it would, and the document is the caller's
    kept.pop_back();
  }
  refuse_other_format(xdoc->Main());
  Reading reading;
  if (auto writer = label_text(xdoc->Main(), WRITER_GUID)) reading.canonical = canonical_writer(*writer);
  return read_document(xdoc, given_stem, reading);
}

std::unique_ptr<Document> read_document(const occ::handle<TDocStd_Document>& xdoc, const std::string& given_stem,
                                        const Reading& reading) {
  auto doc = std::make_unique<Document>();
  doc->xcaf = xdoc;
  const std::string stem = given_stem.empty() ? "document" : given_stem;
  Walker walker(*doc);
  walker.step = reading.step;
  if (!reading.keyed.empty()) walker.keyed = reading.keyed;
  if (!reading.pooled.empty()) walker.pooled = &reading.pooled;
  walker.canonical = doc->canonical = reading.canonical;
  occ::handle<XCAFDoc_ShapeTool> shapes = XCAFDoc_DocumentTool::ShapeTool(xdoc->Main());
  NCollection_Sequence<TDF_Label> free;
  shapes->GetFreeShapes(free);
  std::vector<Value> roots;
  for (int at = 1; at <= free.Length(); ++at) {
    const TDF_Label& label = free.Value(at);
    std::string name = walker.named(label);
    if (name.empty()) name = free.Length() == 1 ? stem : stem + std::to_string(at);
    roots.push_back(walker.visit(label, TopLoc_Location(), {name}, std::nullopt, name,
                                 free.Length() == 1 ? Occurrence{} : Occurrence{at - 1}, {entry_of(label)}, {}));
  }
  if (roots.size() == 1) {
    doc->tree = roots[0];
    doc->name = roots[0].get("name")->text;
  } else {
    doc->name = stem;
    doc->tree.kind = Value::OBJECT;
    doc->tree.keys.emplace_back("name", string_value(stem));
    Value list;
    list.kind = Value::LIST;
    list.items = std::move(roots);
    doc->tree.keys.emplace_back("children", std::move(list));
  }
  walker.checked_keys();
  walker.step_keys();
  // A placement that is no finite number (a STEP's coordinate past a double's range) places nothing anywhere: the
  // document is refused, where the engine would serve the NaN no page can read.
  for (const Instance& instance : doc->instances)
    for (double v : instance.matrix)
      if (!std::isfinite(v)) throw std::runtime_error("the document places a part by a number that is not finite");
  const TDF_Label main = xdoc->Main();
  // The document's records on its main label: the closure, the animations (by name, as from_record keeps them:
  // a later row of a name in the first one's place), the parameters (parameters.recorded: each its _RECORDED
  // fields, a row with no string name left out; text that is no list is none).
  // The closure as serve._closed serves it (previous._head): JSON of a closure schema, else none -- a closure that no
  // longer reads (a damaged file's) is none, and the document opens, as the engine's does.
  if (auto text = label_text(main, CLOSURE_GUID); text && !text->empty()) {
    try {
      Value closure = Value::parse(*text);
      const Value* schema = closure.get("schema");
      if (schema && schema->kind == Value::STRING && schema->text.rfind("cadgen.engine closure/", 0) == 0)
        doc->closure = closure;
    } catch (const std::exception&) {
    }
  }
  for (const auto& [occurrence, location] : walker.locals) doc->locals[occurrence] = matrix_of(location);
  if (auto text = label_text(main, ANIMATIONS_GUID); text && !text->empty()) {
    doc->animations_record = *text;
    for (const Value& row : Value::parse(*text).items) {
      const Value* name = row.get("name");
      const Value* duration = row.get("duration");
      if (!name || !duration) throw std::runtime_error("the document's animations name no name or duration");
      bool replaced = false;
      for (auto& [held, seconds] : doc->animations)
        if (held == name->text) { seconds = duration->number(); replaced = true; }
      if (!replaced) doc->animations.emplace_back(name->text, duration->number());
    }
  }
  doc->parameters.kind = Value::LIST;
  if (auto text = label_text(main, PARAMETERS_GUID); text && !text->empty()) {
    Value found;
    try {
      found = Value::parse(*text);
    } catch (const std::runtime_error&) {
      found = Value();
    }
    for (const Value& row : found.items) {
      const Value* name = row.kind == Value::OBJECT ? row.get("name") : nullptr;
      if (!name || name->kind != Value::STRING) continue;
      Value kept;
      kept.kind = Value::OBJECT;
      for (const char* key : RECORDED) {
        const Value* v = row.get(key);
        kept.keys.emplace_back(key, v ? *v : Value());
      }
      doc->parameters.items.push_back(std::move(kept));
    }
  }
  doc->kinematics = kinematics(main, walker.occurrences, walker.instance_paths, walker.worlds);
  return doc;
}

// document.untextured: the texture maps a part's materials carry, by material name.
std::vector<std::pair<std::string, std::vector<std::string>>> untextured(const Part& part) {
  std::map<std::string, std::set<std::string>> found;
  auto add = [&](const Value& given) {
    const Value* pbr = given.get("pbr");
    const Value* maps = pbr ? pbr->get("textures") : nullptr;
    if (!maps || maps->kind != Value::OBJECT || maps->keys.empty()) return;
    std::string name;
    const Value* physics = given.get("material");
    const Value* named = physics ? physics->get("name") : nullptr;
    if (named && named->kind == Value::STRING && !named->text.empty()) name = named->text;
    if (name.empty() && (named = pbr->get("name")) && named->kind == Value::STRING && !named->text.empty())
      name = named->text;
    if (name.empty()) name = "material";
    for (const auto& [map, _] : maps->keys) found[name].insert(map);
  };
  if (part.material) add(*part.material);
  for (const auto& [_, given] : part.face_materials) add(given);
  std::vector<std::pair<std::string, std::vector<std::string>>> listed;
  for (const auto& [name, maps] : found) listed.emplace_back(name, std::vector<std::string>(maps.begin(), maps.end()));
  return listed;
}

std::string structure(const Document& doc) {
  Json j;
  auto color = [&](const std::optional<Rgba>& rgba) {
    if (!rgba) { j.null(); return; }
    j.open_list();
    for (double c : *rgba) j.num(c);
    j.close_list();
  };
  auto names = [&](const std::map<int, std::string>& table) {
    j.open();
    for (const auto& [ordinal, name] : table) j.key(ordinal).str(name);
    j.close();
  };
  j.open().key("name").str(doc.name).key("units").str("mm").key("tessellation").str(TESSELLATION);
  j.key("prototypes").open_list();
  for (const auto& part : doc.parts) {
    j.open().key("index").integer(part->index).key("key").str(part->key).key("name").str(part->name);
    j.key("color");
    color(part->color);
    j.key("faceNames");
    names(part->face_names);
    j.key("edgeNames");
    names(part->edge_names);
    j.key("vertexNames");
    names(part->vertex_names);
    j.key("faceColors").open();
    for (const auto& [ordinal, rgba] : part->face_colors) {
      j.key(ordinal);
      color(rgba);
    }
    j.close().key("material");
    if (part->material) part->material->write(j); else j.null();
    j.key("faceMaterials").open();
    for (const auto& [ordinal, given] : part->face_materials) {
      j.key(ordinal);
      given.write(j);
    }
    j.close().key("frames").open();
    for (const auto& [name, values] : part->frames) {
      j.key(name).open_list();
      for (double v : values) j.num(v);
      j.close_list();
    }
    j.close();
    for (const auto& [name, value] : part->declared) {
      j.key(name);
      value.write(j);
    }
    auto maps = untextured(*part);
    if (!maps.empty()) {
      j.key("untextured").open();
      for (const auto& [name, listed] : maps) {
        j.key(name).open_list();
        for (const std::string& map : listed) j.str(map);
        j.close_list();
      }
      j.close();
    }
    j.close();
  }
  j.close_list().key("instances").open_list();
  for (const Instance& instance : doc.instances) {
    j.open().key("prototype").integer(instance.prototype).key("path").str(instance.path).key("matrix").open_list();
    for (double v : instance.matrix) j.num(v);
    j.close_list().key("color");
    color(instance.color);
    j.close();
  }
  j.close_list().key("tree");
  doc.tree.write(j);
  if (doc.kinematics) j.key("kinematics").raw(*doc.kinematics);
  if (!doc.animations.empty()) {
    j.key("animations").open_list();
    for (const auto& [name, duration] : doc.animations) j.open().key("name").str(name).key("duration").num(duration).close();
    j.close_list();
  }
  if (!doc.parameters.items.empty()) {
    j.key("parameters");
    doc.parameters.write(j);
  }
  j.key("closure");
  if (doc.closure) doc.closure->write(j); else j.null();
  j.close();
  return j.out;
}

}  // namespace cad
