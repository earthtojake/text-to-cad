// step_read.cpp (the step build): a STEP's bytes read as cad's engine reads the file, so a page shows what the engine
// answers of it -- its parts, keys, names, colours, materials, instances and element ordinals, which `cad inspect
// FILE.step REF` resolves. document._read's STEP reader (names, colours, materials, the file's element names), its
// refusal of a file naming another, its corrections (correct_step_densities, forget_step_attributes) and its looks
// (step_style.read_visual_styles); then document.Loaded's walk with the file's names (step_name) and each part's
// geometry as the engine's conversion makes it (serve._read_foreign: export.tree.tree_of, a part of a STEP cad did not
// write made direct, document.direct, and keyed by that geometry, document.geometry_key).
#include <algorithm>
#include <array>
#include <cctype>
#include <cmath>
#include <cstdlib>
#include <cstring>
#include <map>
#include <regex>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

#include <BRepBuilderAPI_Copy.hxx>
#include <IFSelect_ReturnStatus.hxx>
#include <Interface_EntityIterator.hxx>
#include <Interface_InterfaceModel.hxx>
#include <Interface_Static.hxx>
#include <Interface_UndefinedContent.hxx>
#include <Quantity_Color.hxx>
#include <Quantity_ColorRGBA.hxx>
#include <STEPCAFControl_Reader.hxx>
#include <STEPConstruct.hxx>
#include <STEPConstruct_Styles.hxx>
#include <STEPControl_Reader.hxx>
#include <ShapeCustom.hxx>
#include <Standard_Failure.hxx>
#include <StepBasic_DocumentFile.hxx>
#include <StepData_UndefinedEntity.hxx>
#include <StepVisual_Colour.hxx>
#include <StepVisual_PresentationStyleAssignment.hxx>
#include <StepVisual_PresentationStyleSelect.hxx>
#include <StepVisual_RenderingPropertiesSelect.hxx>
#include <StepVisual_StyledItem.hxx>
#include <StepVisual_SurfaceSideStyle.hxx>
#include <StepVisual_SurfaceStyleElementSelect.hxx>
#include <StepVisual_SurfaceStyleRenderingWithProperties.hxx>
#include <StepVisual_SurfaceStyleTransparent.hxx>
#include <StepVisual_SurfaceStyleUsage.hxx>
#include <TCollection_AsciiString.hxx>
#include <TCollection_ExtendedString.hxx>
#include <TCollection_HAsciiString.hxx>
#include <TDF_ChildIterator.hxx>
#include <TDF_Label.hxx>
#include <TDocStd_Document.hxx>
#include <TopExp.hxx>
#include <TopoDS_TShape.hxx>
#include <Transfer_TransientProcess.hxx>
#include <XCAFDoc_DocumentTool.hxx>
#include <XCAFDoc_Material.hxx>
#include <XCAFDoc_MaterialTool.hxx>
#include <XCAFDoc_ShapeTool.hxx>
#include <XCAFDoc_VisMaterial.hxx>
#include <XCAFDoc_VisMaterialTool.hxx>
#include <XSControl_TransferReader.hxx>
#include <XSControl_WorkSession.hxx>

#include "core.hpp"

namespace vc {

namespace {

std::string lower(std::string_view text) {
  std::string out(text);
  for (char& c : out) c = (char)std::tolower((unsigned char)c);
  return out;
}

// Where `needle` (lower case) is in `text` from `from` on, whatever the case of its letters: npos for nowhere.
size_t ifind(std::string_view text, std::string_view needle, size_t from) {
  const char first = needle[0], other = (char)std::toupper((unsigned char)first);
  for (size_t at = from; at + needle.size() <= text.size(); ++at) {
    if (text[at] != first && text[at] != other) continue;
    size_t k = 1;
    while (k < needle.size() && std::tolower((unsigned char)text[at + k]) == needle[k]) ++k;
    if (k == needle.size()) return at;
  }
  return std::string_view::npos;
}

// The file's bytes as a stream, read where they lie: a large STEP is not copied again for its reader.
struct Bytes : std::streambuf {
  Bytes(const char* data, size_t size) { char* at = const_cast<char*>(data); setg(at, at, at + size); }
};

// Python's float(text) of a STEP parameter: the whole text a number (spaces around it allowed), else none.
bool as_float(const char* text, double& value) {
  if (!text) return false;
  while (*text == ' ' || *text == '\t') ++text;
  char* end = nullptr;
  value = std::strtod(text, &end);
  if (end == text) return false;
  while (*end == ' ' || *end == '\t') ++end;
  return *end == '\0';
}

// document.refuse_external_files: a STEP naming another file (DOCUMENT_FILE) is refused before its transfer, which
// would read that file as the STEP's own parts.
void refuse_external_files(STEPCAFControl_Reader& reader) {
  occ::handle<Interface_InterfaceModel> model = reader.ChangeReader().Model();
  if (!model.IsNull() && model->Entities().NbTyped(STANDARD_TYPE(StepBasic_DocumentFile)))
    throw std::runtime_error("the STEP names another file to read (an external reference); its own geometry only is read");
}

// The material tool's materials, each label and its XCAFDoc_Material.
template <typename F>
void each_material(const occ::handle<TDocStd_Document>& doc, F&& visit) {
  occ::handle<XCAFDoc_MaterialTool> tool = XCAFDoc_DocumentTool::MaterialTool(doc->Main());
  for (TDF_ChildIterator children(tool->Label()); children.More(); children.Next()) {
    occ::handle<XCAFDoc_Material> material;
    if (children.Value().FindAttribute(XCAFDoc_Material::GetID(), material)) visit(children.Value(), material);
  }
}

occ::handle<TCollection_HAsciiString> or_empty(const occ::handle<TCollection_HAsciiString>& text) {
  return text.IsNull() ? new TCollection_HAsciiString("") : text;
}

// The text after "#N" "=" up to the next ";": the first such entity (document.correct_step_densities's `entity`).
std::string entity(std::string_view text, const std::string& number, std::map<std::string, std::string>& held) {
  auto found = held.find(number);
  if (found != held.end()) return found->second;
  std::string body;
  const std::string head = "#" + number;
  for (size_t at = text.find(head); at != std::string::npos; at = text.find(head, at + 1)) {
    size_t p = at + head.size();
    while (p < text.size() && std::isspace((unsigned char)text[p])) ++p;
    if (p < text.size() && text[p] == '=') {
      ++p;
      while (p < text.size() && std::isspace((unsigned char)text[p])) ++p;
      size_t end = text.find(';', p);
      if (end == std::string::npos) continue;  // the regex wants the ";"
      body = std::string(text.substr(p, end - p));
      break;
    }
  }
  return held[number] = body;
}

// document.correct_step_densities: the densities OCCT read without their mass unit's prefix (kg/m^3 read 1000 times
// too small) set to what the file says.
void correct_step_densities(const occ::handle<TDocStd_Document>& doc, std::string_view text) {
  static const std::regex measure(
      R"(measure_representation_item\s*\(\s*'density[^']*'\s*,\s*(?:[a-z_]+\s*\(\s*)?([-+0-9.e]+)\s*\)?\s*,\s*#(\d+)\s*\))");
  static const std::regex element(R"(^\s*DERIVED_UNIT_ELEMENT\s*\(\s*#(\d+)\s*,\s*([-+0-9.Ee]+)\s*\))",
                                  std::regex::icase);
  static const std::regex si(R"(SI_UNIT\s*\(\s*(?:\.([A-Z]+)\.|\$)\s*,\s*\.([A-Z]+)\.\s*\))", std::regex::icase);
  static const std::regex reference(R"(#(\d+))");
  static const std::map<std::string, double> prefixes = {
      {"EXA", 1e18}, {"PETA", 1e15}, {"TERA", 1e12}, {"GIGA", 1e9}, {"MEGA", 1e6}, {"KILO", 1e3}, {"HECTO", 1e2},
      {"DECA", 1e1}, {"DECI", 1e-1}, {"CENTI", 1e-2}, {"MILLI", 1e-3}, {"MICRO", 1e-6}, {"NANO", 1e-9}};
  std::vector<std::pair<std::string, std::string>> measures;  // (value, unit), from the original text
  const std::string needle = "measure_representation_item";
  for (size_t at = ifind(text, needle, 0); at != std::string_view::npos; at = ifind(text, needle, at + 1)) {
    // A window from the keyword to its record's end, in lower case: the pattern spans one record.
    size_t end = text.find(';', at);
    std::smatch found;
    const std::string window = lower(text.substr(at, (end == std::string_view::npos ? text.size() : end) - at));
    if (std::regex_search(window, found, measure) && found.position(0) == 0) {
      const size_t value_at = at + found.position(1), unit_at = at + found.position(2);
      measures.emplace_back(std::string(text.substr(value_at, found.length(1))),
                            std::string(text.substr(unit_at, found.length(2))));
    }
  }
  if (measures.empty()) return;
  std::map<std::string, std::string> entities;
  std::vector<std::pair<double, double>> expected;  // (what OCCT should give, what it gives dropping the mass prefix)
  for (const auto& [raw, unit] : measures) {
    std::optional<double> mass, length;
    const std::string units = entity(text, unit, entities);
    for (std::sregex_iterator it(units.begin(), units.end(), reference), stop; it != stop; ++it) {
      const std::string part_text = entity(text, (*it)[1].str(), entities);
      std::smatch part;
      if (!std::regex_search(part_text, part, element)) continue;
      const std::string si_text = entity(text, part[1].str(), entities);
      std::smatch unit_found;
      if (!std::regex_search(si_text, unit_found, si)) continue;
      auto prefix = prefixes.find(unit_found[1].matched ? unit_found[1].str() : "");
      const double factor = prefix == prefixes.end() ? 1.0 : prefix->second;
      const double exponent = std::strtod(part[2].str().c_str(), nullptr);
      if (unit_found[2].str() == "GRAM" && exponent == 1) mass = factor;
      else if (unit_found[2].str() == "METRE" && exponent == -3) length = factor * 100.0;
    }
    if (!mass || !length || *mass == 1.0) continue;
    const double right = std::strtod(raw.c_str(), nullptr) * *mass / std::pow(*length, 3.0);
    expected.emplace_back(right, right / *mass);
  }
  if (expected.empty()) return;
  auto close = [](double a, double b) { return std::abs(a - b) <= 1e-9 * std::max({std::abs(a), std::abs(b), 1e-300}); };
  each_material(doc, [&](const TDF_Label& label, const occ::handle<XCAFDoc_Material>& material) {
    const double density = material->GetDensity();
    if (!(density > 0)) return;
    for (const auto& [right, _] : expected)
      if (close(density, right)) return;
    for (const auto& [right, dropped] : expected) {
      if (close(density, dropped)) {
        XCAFDoc_Material::Set(label, or_empty(material->GetName()), or_empty(material->GetDescription()), right,
                              or_empty(material->GetDensName()), or_empty(material->GetDensValType()));
        return;
      }
    }
  });
}

// document.forget_step_attributes: a CAD tool's user-defined attributes OCCT read as materials made no material
// (or one named for the attribute's value, where the attribute names a material).
void forget_step_attributes(const occ::handle<TDocStd_Document>& doc, std::string_view text) {
  if (text.find("user defined attribute") == std::string_view::npos) return;
  static const std::regex attribute(
      R"(general_property\s*\(\s*'[^']*'\s*,\s*'([^']*)'\s*,\s*'user defined attribute')");
  std::set<std::string> attributes;
  const std::string needle = "general_property";
  for (size_t at = ifind(text, needle, 0); at != std::string_view::npos; at = ifind(text, needle, at + 1)) {
    size_t end = text.find(';', at);
    const std::string window = lower(text.substr(at, (end == std::string_view::npos ? text.size() : end) - at));
    std::smatch found;
    if (std::regex_search(window, found, attribute) && found.position(0) == 0)
      attributes.insert(std::string(text.substr(at + found.position(1), found.length(1))));
  }
  each_material(doc, [&](const TDF_Label& label, const occ::handle<XCAFDoc_Material>& material) {
    const std::string name = material->GetName().IsNull() ? "" : material->GetName()->ToCString();
    const std::string value = material->GetDescription().IsNull() ? "" : material->GetDescription()->ToCString();
    if (!attributes.count(name) || material->GetDensity() > 0) return;
    std::string upper = name;
    for (char& c : upper) c = (char)std::toupper((unsigned char)c);
    const bool names_one = upper.find("MATERIAL") != std::string::npos &&
                           value.find_first_not_of(" \t\r\n\f\v") != std::string::npos;
    const std::string named = names_one ? value : "";
    XCAFDoc_Material::Set(label, new TCollection_HAsciiString(named.c_str()), new TCollection_HAsciiString(named.c_str()),
                          0.0, new TCollection_HAsciiString(""), new TCollection_HAsciiString(""));
  });
}

// step_style.read_visual_styles: a STEP's reflectance (an undefined SURFACE_STYLE_REFLECTANCE_AMBIENT_DIFFUSE_SPECULAR
// record) restored as an approximate PBR look on its shape's label.
void read_visual_styles(STEPCAFControl_Reader& reader, const occ::handle<TDocStd_Document>& doc) {
  occ::handle<XSControl_WorkSession> ws = reader.Reader().WS();
  STEPConstruct_Styles styles(ws);
  styles.LoadStyles();
  occ::handle<XCAFDoc_ShapeTool> tool = XCAFDoc_DocumentTool::ShapeTool(doc->Main());
  occ::handle<XCAFDoc_VisMaterialTool> materials = XCAFDoc_DocumentTool::VisMaterialTool(doc->Main());
  occ::handle<Transfer_TransientProcess> process = ws->TransferReader()->TransientProcess();
  std::map<std::array<double, 6>, TDF_Label> cache;
  auto clamp = [](double v) { return std::max(0.0, std::min(1.0, v)); };
  for (int i = 1; i <= styles.NbStyles(); ++i) {
    occ::handle<StepVisual_StyledItem> styled = styles.Style(i);
    // _surface: the first assignment holding a surface style usage.
    occ::handle<StepVisual_PresentationStyleAssignment> assignment;
    occ::handle<StepVisual_SurfaceStyleUsage> usage;
    for (int a = 1; a <= styled->NbStyles() && usage.IsNull(); ++a) {
      occ::handle<StepVisual_PresentationStyleAssignment> candidate = styled->StylesValue(a);
      for (int b = 1; b <= candidate->NbStyles(); ++b) {
        occ::handle<StepVisual_SurfaceStyleUsage> found = candidate->StylesValue(b).SurfaceStyleUsage();
        if (!found.IsNull()) {
          assignment = candidate;
          usage = found;
          break;
        }
      }
    }
    if (usage.IsNull() || std::strcmp(assignment->DynamicType()->Name(), "StepVisual_PresentationStyleByContext") == 0 ||
        styled->Item().IsNull())
      continue;
    occ::handle<StepVisual_SurfaceSideStyle> side = usage->Style();
    for (int j = 1; j <= side->NbStyles(); ++j) {
      occ::handle<StepVisual_SurfaceStyleRenderingWithProperties> rendering =
          occ::handle<StepVisual_SurfaceStyleRenderingWithProperties>::DownCast(side->StylesValue(j).Value());
      if (rendering.IsNull() || rendering->Properties().IsNull()) continue;
      try {
        double alpha = 1.0;
        occ::handle<Interface_UndefinedContent> data;
        for (int k = 1; k <= rendering->Properties()->Length(); ++k) {
          occ::handle<Standard_Transient> prop = rendering->Properties()->Value(k).Value();
          if (prop.IsNull()) continue;
          if (std::strcmp(prop->DynamicType()->Name(), "StepVisual_SurfaceStyleTransparent") == 0) {
            alpha = 1.0 - occ::handle<StepVisual_SurfaceStyleTransparent>::DownCast(prop)->Transparency();
          } else if (std::strcmp(prop->DynamicType()->Name(), "StepData_UndefinedEntity") == 0) {
            occ::handle<StepData_UndefinedEntity> undefined = occ::handle<StepData_UndefinedEntity>::DownCast(prop);
            if (std::strcmp(undefined->StepType(), "SURFACE_STYLE_REFLECTANCE_AMBIENT_DIFFUSE_SPECULAR") == 0)
              data = undefined->UndefinedContent();
          }
        }
        if (data.IsNull() || data->NbParams() != 5) continue;
        double factors[4];
        bool numbers = true;
        for (int k = 0; k < 4 && numbers; ++k) numbers = as_float(data->ParamValue(k + 1)->ToCString(), factors[k]);
        if (!numbers) continue;
        const double ambient = factors[0], diffuse_factor = factors[1], specular_factor = factors[2], exponent = factors[3];
        occ::handle<StepVisual_Colour> spec_color = occ::handle<StepVisual_Colour>::DownCast(data->ParamEntity(5));
        occ::handle<StepVisual_Colour> diffuse_color = rendering->SurfaceColour();
        Quantity_Color d, s;
        if (spec_color.IsNull() || diffuse_color.IsNull() || !STEPConstruct_Styles::DecodeColor(diffuse_color, d) ||
            !STEPConstruct_Styles::DecodeColor(spec_color, s))
          continue;
        const double vals[] = {ambient, diffuse_factor, specular_factor, exponent, alpha, d.Red(), d.Green(), d.Blue(),
                               s.Red(), s.Green(), s.Blue()};
        bool finite = true;
        for (double v : vals) finite = finite && std::isfinite(v);
        bool unit = true;
        for (double v : {ambient, diffuse_factor, specular_factor, alpha}) unit = unit && v >= 0.0 && v <= 1.0;
        if (!finite || !unit || exponent < 0.0) continue;
        const double diffuse[3] = {clamp(d.Red() * diffuse_factor), clamp(d.Green() * diffuse_factor),
                                   clamp(d.Blue() * diffuse_factor)};
        const double specular[3] = {clamp(s.Red() * specular_factor), clamp(s.Green() * specular_factor),
                                    clamp(s.Blue() * specular_factor)};
        auto brightness = [](const double* c) {
          return std::sqrt(0.299 * (c[0] * c[0]) + 0.587 * (c[1] * c[1]) + 0.114 * (c[2] * c[2]));
        };
        const double ds = brightness(diffuse), ss = brightness(specular);
        const double remaining = 1.0 - std::max({specular[0], specular[1], specular[2]});
        double metal;
        if (ss < 0.04) {
          metal = 0.0;
        } else {
          const double b = ds * remaining / 0.96 + ss - 0.08;
          metal = clamp((-b + std::sqrt(std::max(b * b - 0.16 * (0.04 - ss), 0.0))) / 0.08);
        }
        double base[3];
        for (int c = 0; c < 3; ++c) {
          const double diffuse_base = diffuse[c] * remaining / 0.96 / std::max(1.0 - metal, 1e-6);
          const double spec_base = (specular[c] - 0.04 * (1.0 - metal)) / std::max(metal, 1e-6);
          base[c] = clamp(diffuse_base * (1.0 - metal * metal) + spec_base * (metal * metal));
        }
        const double rough = 1.0 - clamp(exponent / 128.0);
        const std::array<double, 6> key = {base[0], base[1], base[2], clamp(alpha), metal, rough};
        TopoDS_Shape shape = STEPConstruct::FindShape(process, styled->Item());
        TDF_Label label;
        if (shape.IsNull() || !tool->Search(shape, label, false, false, true)) continue;
        auto held = cache.find(key);
        if (held == cache.end()) {
          occ::handle<XCAFDoc_VisMaterial> visual = new XCAFDoc_VisMaterial();
          XCAFDoc_VisMaterialPBR pbr = visual->ConvertToPbrMaterial();
          pbr.BaseColor = Quantity_ColorRGBA(Quantity_Color(base[0], base[1], base[2], Quantity_TOC_RGB), (float)clamp(alpha));
          pbr.Metallic = (float)metal;
          pbr.Roughness = (float)rough;
          pbr.IsDefined = true;
          visual->SetPbrMaterial(pbr);
          held = cache.emplace(key, materials->AddMaterial(visual, TCollection_AsciiString("STEP appearance"))).first;
        }
        materials->SetShapeMaterial(label, held->second);
      } catch (const Standard_Failure&) {
        continue;  // unknown or malformed foreign styles keep the reader's standard colour
      }
    }
  }
}

// document.direct: every face on a direct (right-handed) surface, as the STEP writer makes them; ordinals are kept.
// The modifier clears the Checked flag of the faces it visits: the read shape keeps its own (document.unchecked).
TopoDS_Shape direct(const TopoDS_Shape& shape) {
  ShapeMap mapped;
  TopExp::MapShapes(shape, mapped);
  std::vector<std::pair<occ::handle<TopoDS_TShape>, bool>> checked;
  for (int at = 1; at <= mapped.Extent(); ++at) checked.emplace_back(mapped.FindKey(at).TShape(), mapped.FindKey(at).TShape()->Checked());
  TopoDS_Shape found = ShapeCustom::DirectFaces(shape);
  for (auto& [tshape, flag] : checked) tshape->Checked(flag);
  return found.IsNull() ? shape : found;
}

// document._apart: the shape's topology made again over the same geometry, its ordinals kept, every Checked flag
// cleared.
TopoDS_Shape apart(const TopoDS_Shape& shape) {
  TopoDS_Shape made = BRepBuilderAPI_Copy(shape, false, false).Shape();
  ShapeMap mapped;
  TopExp::MapShapes(made, mapped);
  for (int at = 1; at <= mapped.Extent(); ++at) mapped.FindKey(at).TShape()->Checked(false);
  return made;
}

}  // namespace

std::unique_ptr<Document> open_step(const uint8_t* data, size_t size, const std::string& stem) {
  const std::string_view text(reinterpret_cast<const char*>(data), size);
  occ::handle<TDocStd_Document> xdoc = new TDocStd_Document(TCollection_ExtendedString("BinXCAF"));
  {
    STEPCAFControl_Reader reader;
    reader.SetNameMode(true);
    reader.SetColorMode(true);
    reader.SetMatMode(true);
    // The reader defines the translator's parameters: set them once it exists.
    Interface_Static::SetIVal("read.stepcaf.subshapes.name", 1);
    Bytes bytes(text.data(), text.size());
    std::istream stream(&bytes);
    if (reader.ReadStream("document.step", stream) != IFSelect_RetDone) throw std::runtime_error("cannot read the STEP: the reader refused it (no STEP, or one cut short or damaged)");
    refuse_external_files(reader);
    if (!reader.Transfer(xdoc)) throw std::runtime_error("cannot read the STEP: it holds nothing to transfer");
    correct_step_densities(xdoc, text);
    forget_step_attributes(xdoc, text);
    read_visual_styles(reader, xdoc);
  }
  Reading reading;
  reading.step = true;
  reading.remake = direct;
  reading.apart = apart;
  return read_document(xdoc, stem, reading);
}

}  // namespace vc
