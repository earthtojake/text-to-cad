// settle.cpp: a document of the canonical rule that was read from a file, made to hold what its structure says.
//
// Such a document's every answer but one is made of its parts' canonical bytes and of canonical placements, whatever
// its file's reader made of the file's numbers (document.cpp): its structure, each part's bytes, mesh, facts and
// measures, its mesh exports. Its STEP alone is written from the XCAF document, which holds the file's shapes and
// locations as read. Here that document is made the one a document opened from the same parts holds
// (description.cpp), at the first call that writes from it, so opening a file costs no second read of any part:
//
// - each part's label holds the shape read from the part's canonical bytes, where the file's shape was placed, by
//   the canonical placement; a named or painted element's label holds the same element of it, found by its place in
//   the shape (a shape written and read keeps every sub-shape in its place);
// - each component is placed by its canonical placement, the datums of locations that shared one shared still;
// - each assembly's label holds the compound of its components made again, inner ones first, as the kernel updates
//   an assembly whose parts changed (XCAFDoc_ShapeTool::UpdateAssemblies).
#include <map>
#include <stdexcept>
#include <vector>

#include <BRep_Builder.hxx>
#include <NCollection_Sequence.hxx>
#include <TDF_Label.hxx>
#include <TDF_Tool.hxx>
#include <TNaming_Builder.hxx>
#include <TopExp.hxx>
#include <TopoDS_Compound.hxx>
#include <XCAFDoc_DocumentTool.hxx>
#include <XCAFDoc_Location.hxx>
#include <XCAFDoc_ShapeMapTool.hxx>
#include <XCAFDoc_ShapeTool.hxx>

#include "core.hpp"

namespace cad {

namespace {

std::string entry(const TDF_Label& label) {
  TCollection_AsciiString text;
  TDF_Tool::Entry(label, text);
  return text.ToCString();
}

void hold(const TDF_Label& label, const TopoDS_Shape& shape) {
  TNaming_Builder named(label);
  named.Generated(shape);
}

// Each assembly's compound made again of its components' shapes, the assemblies it places first; one with no
// component keeps the empty compound it has.
class Assemblies {
 public:
  void make(const TDF_Label& label, int depth = 0) {
    if (!XCAFDoc_ShapeTool::IsAssembly(label) || !made_.emplace(entry(label), true).second) return;
    if (depth > MAX_ASSEMBLY_DEPTH) throw std::runtime_error("the assembly is too deep");
    NCollection_Sequence<TDF_Label> components;
    XCAFDoc_ShapeTool::GetComponents(label, components, false);
    if (!components.Length()) return;
    for (int at = 1; at <= components.Length(); ++at) {
      TDF_Label referred;
      if (XCAFDoc_ShapeTool::GetReferredShape(components.Value(at), referred)) make(referred, depth + 1);
    }
    TopoDS_Compound compound;
    BRep_Builder builder;
    builder.MakeCompound(compound);
    for (int at = 1; at <= components.Length(); ++at) {
      TopoDS_Shape placed;
      if (XCAFDoc_ShapeTool::GetShape(components.Value(at), placed)) builder.Add(compound, placed);
    }
    hold(label, compound);
  }

 private:
  std::map<std::string, bool> made_;
};

}  // namespace

void settle(Document& doc) {
  if (!doc.canonical || doc.settled || doc.xcaf.IsNull()) return;
  occ::handle<XCAFDoc_ShapeTool> tool = XCAFDoc_DocumentTool::ShapeTool(doc.xcaf->Main());
  CanonicalPlacements placements;
  for (auto& part : doc.parts) {
    TopoDS_Shape read;
    if (part->label.IsNull() || !XCAFDoc_ShapeTool::GetShape(part->label, read) || read.IsNull()) continue;
    Geometry& geometry = *part->geometry;
    TopoDS_Shape made = read_shape(geometry.bytes).Located(TopLoc_Location());
    if (made.IsNull()) throw std::runtime_error("a part's canonical bytes hold no shape");
    const TopoDS_Shape placed = made.Located(placements.of(read.Location()));
    // The elements' labels first, each by its element's place in the shape as read.
    NCollection_Sequence<TDF_Label> subs;
    XCAFDoc_ShapeTool::GetSubShapes(part->label, subs);
    if (subs.Length()) {
      ShapeMap before, after;
      TopExp::MapShapes(read, before);
      TopExp::MapShapes(placed, after);
      if (before.Extent() != after.Extent())
        throw std::runtime_error("a part's canonical bytes hold another shape than its file does");
      for (int at = 1; at <= subs.Length(); ++at) {
        const TopoDS_Shape element = XCAFDoc_ShapeTool::GetShape(subs.Value(at));
        const int place = element.IsNull() ? 0 : before.FindIndex(element);
        if (place) hold(subs.Value(at), after.FindKey(place).Oriented(element.Orientation()));
      }
    }
    hold(part->label, placed);
    occ::handle<XCAFDoc_ShapeMapTool> mapped;
    if (part->label.FindAttribute(XCAFDoc_ShapeMapTool::GetID(), mapped)) mapped->SetShape(placed);
    geometry.shape = made;
  }
  NCollection_Sequence<TDF_Label> labels;
  tool->GetShapes(labels);
  for (int at = 1; at <= labels.Length(); ++at) {
    if (!XCAFDoc_ShapeTool::IsAssembly(labels.Value(at))) continue;
    NCollection_Sequence<TDF_Label> components;
    XCAFDoc_ShapeTool::GetComponents(labels.Value(at), components, false);
    for (int place = 1; place <= components.Length(); ++place)
      XCAFDoc_Location::Set(components.Value(place), placements.of(XCAFDoc_ShapeTool::GetLocation(components.Value(place))));
  }
  Assemblies assemblies;
  for (int at = 1; at <= labels.Length(); ++at) assemblies.make(labels.Value(at));
  tool->Init();  // the shapes it found by are looked up again
  doc.settled = true;
}

}  // namespace cad
