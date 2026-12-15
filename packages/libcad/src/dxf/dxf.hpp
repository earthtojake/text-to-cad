// dxf.hpp: a DXF read and flattened into the drawing payload (include/libcad.h, cad_drawing), shared by its parts:
//   dxf_read.cpp      the file's bytes as tags (ASCII or binary, its encoding), its sections, tables, blocks, objects
//   dxf_pens.cpp      layers, colours (ACI, true colour, by layer, by block), linetypes and their dashes, units
//   dxf_geometry.cpp  each entity's curves and fills (OCS, arcs, bulges, ellipses, splines, 3D projected), the sink
//   dxf_hatch.cpp     a HATCH's boundaries, its fill and its pattern lines
//   dxf_blocks.cpp    INSERT (nesting, arrays, attributes, XCLIP), DIMENSION, LEADER and MULTILEADER, arrowheads
//   dxf_text.cpp      TEXT, ATTRIB and MTEXT laid out by the carried metrics (dxf_tables.inc)
//   dxf_payload.cpp   the walk of the modelspace and the payload's JSON
// The page's and the stills' rules were those of cad's two earlier Python readers (the pane's, through ezdxf's
// drawing add-on, and the stills' own); where this reader departs from them on purpose, the README says which and why.
#pragma once

#include <array>
#include <cstdint>
#include <functional>
#include <map>
#include <optional>
#include <set>
#include <stdexcept>
#include <string>
#include <tuple>
#include <vector>

#include "../base/numbers.hpp"
#include "../base/text.hpp"

namespace cad::dxf {

// The whole file refused, in one line (its structure does not read, or it would draw past what is bounded).
struct Refused : std::runtime_error {
  using std::runtime_error::runtime_error;
};
// One entity whose codes do not read (a number that is no number): it is skipped and counted, the drawing drawn.
struct Unreadable : std::runtime_error {
  using std::runtime_error::runtime_error;
};

struct Tag {
  int code;
  std::string value;
};

// An entity, table record or object: its kind and its codes (the tags after its 0), up to the first embedded object
// (101) or extended data (1001), which `xdata` holds on to; a POLYLINE's VERTEXes and an INSERT's ATTRIBs are its
// children.
struct Entity {
  std::string kind;
  const Tag* tags = nullptr;
  size_t count = 0;   // its own codes
  size_t whole = 0;   // its codes with embedded objects and extended data
  std::vector<Entity> children;

  const std::string* get(int code) const;
  bool has(int code) const { return get(code) != nullptr; }
  double num(int code, double fallback) const;       // Unreadable where the value is no number
  long integer(int code, long fallback) const;
  std::string text(int code, const std::string& fallback = std::string()) const;
  std::vector<double> nums(int code) const;
  std::string handle() const;  // code 5 (105 for a DIMSTYLE)
  // The extended data of an application (1001 NAME), its tags.
  std::vector<const Tag*> xdata(const std::string& application) const;
  // The handle a group of 102 {NAME ... } names by `code` (an extension dictionary's 360).
  std::string group(const std::string& name, int code) const;
};

double number(const std::string& value, const std::string& where);  // Unreadable where it is no finite-or-not number

struct Layer {
  std::string name;
  int aci = 7;
  std::optional<uint32_t> rgb;
  bool off = false, frozen = false;
  std::string linetype = "CONTINUOUS";
};

struct Style {
  std::string name, font, family;
  double width = 1, oblique = 0;
  int generation = 0;  // 2 backward, 4 upside down
  bool bold = false, italic = false;
};

struct Block {
  std::string name;
  double base[3] = {0, 0, 0};
  int flags = 0;
  std::vector<Entity> entities;
};

// The file read: its tags and what its sections hold (dxf_read.cpp).
struct File {
  std::vector<Tag> tags;
  std::map<std::string, std::vector<Tag>> header;  // a variable's tags
  std::map<std::string, Layer> layers;             // by upper-case name
  std::map<std::string, std::vector<double>> linetypes;  // by upper-case name: the simplified pattern (dxf_pens)
  std::set<std::string> complex_linetypes;
  std::map<std::string, Style> styles;             // by upper-case name
  std::map<std::string, Entity> dimstyles;         // by upper-case name
  std::map<std::string, std::string> records;      // a BLOCK_RECORD's handle: its block's name
  std::map<std::string, std::string> style_names;  // a STYLE's handle: its name
  std::map<std::string, std::string> linetype_names;  // an LTYPE's handle: its name
  std::map<std::string, Block> blocks;             // by upper-case name
  std::vector<Entity> entities;                    // the ENTITIES section's, modelspace and paper space
  std::map<std::string, Entity> objects;           // by handle
  std::string version;                             // $ACADVER
  bool foreign_codepage = false;                   // text in a code page the reader has no table for
  size_t paper_blocks = 0;                         // entities in the layouts' blocks

  double header_number(const std::string& name, double fallback) const;
  std::string header_text(const std::string& name) const;
};

File read(const uint8_t* data, size_t size);

// --- geometry --------------------------------------------------------------------------------------------------

struct V3 {
  double x = 0, y = 0, z = 0;
};
inline V3 operator+(V3 a, V3 b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
inline V3 operator-(V3 a, V3 b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
inline V3 operator*(V3 a, double s) { return {a.x * s, a.y * s, a.z * s}; }
double length(V3 a);
V3 cross(V3 a, V3 b);
V3 unit(V3 a);

// An affine map of 3D space: x' = m[0..2]·x + m[3], row by row.
struct Mat {
  double m[3][4] = {{1, 0, 0, 0}, {0, 1, 0, 0}, {0, 0, 1, 0}};
  V3 apply(V3 p) const;
  V3 linear(V3 v) const;  // without the move
  Mat operator*(const Mat& o) const;  // this after o
  static Mat translate(V3 t);
  static Mat scale(double sx, double sy, double sz);
  static Mat rotate_z(double radians);
  static Mat ocs(V3 extrusion);  // the arbitrary axis algorithm: OCS to WCS
  bool finite() const;
};

// A 2D path, after its placement and the projection on the XY plane: M x y, L x y, C x1 y1 x2 y2 x y, Z.
struct Path {
  std::vector<char> ops;
  std::vector<double> pts;
  void move(double x, double y) { ops.push_back('M'); pts.push_back(x); pts.push_back(y); }
  void line(double x, double y) { ops.push_back('L'); pts.push_back(x); pts.push_back(y); }
  void cubic(double a, double b, double c, double d, double x, double y) {
    ops.push_back('C');
    pts.insert(pts.end(), {a, b, c, d, x, y});
  }
  void close() { ops.push_back('Z'); }
  bool empty() const { return ops.empty(); }
};

// A curve in an entity's own frame (3D), placed by a matrix into a Path: straight runs and cubic Béziers, which
// an affine map and the projection carry exactly.
struct Curve {
  std::vector<V3> pts;      // the first point, then per segment its end (a line) or its two controls and end
  std::vector<char> segs;   // 'L' or 'C' per segment
  bool closed = false;
  void start(V3 p) { pts = {p}; segs.clear(); }
  void line(V3 p) { pts.push_back(p); segs.push_back('L'); }
  void cubic(V3 a, V3 b, V3 c) { pts.push_back(a); pts.push_back(b); pts.push_back(c); segs.push_back('C'); }
  V3 last() const { return pts.back(); }
  void append(const Curve& o);  // its first point joined by a line where it is not this one's last
};

// Arcs and ellipses as Béziers (at most a quarter turn each): centre, axes and parameters (radians, sweep signed).
void ellipse_arc(Curve& out, V3 centre, V3 major, V3 minor, double start, double sweep, bool first);
// A bulged polyline: points and bulges (tan of a quarter of each segment's angle), closed or not.
Curve bulged(const std::vector<V3>& points, const std::vector<double>& bulges, bool closed);
// A SPLINE (or a spline edge): degree, knots, control points and weights; or fit points and their end tangents.
// Empty where it cannot be made; `why` says why.
// A B-spline's Bézier pieces, appended to `out` (src/occt/dxf_bspline.cpp, by the kernel): false where the
// kernel refused its knots, degree and control points.
bool bspline_pieces(int degree, const std::vector<double>& unique, const std::vector<int>& mults,
                    const std::vector<V3>& controls, const std::vector<double>& weights, bool rational, Curve& out);
Curve spline(int degree, const std::vector<double>& knots, const std::vector<V3>& controls,
             const std::vector<double>& weights, const std::vector<V3>& fits, const V3* start_tangent,
             const V3* end_tangent, bool closed, std::string& why);
// A flattened curve, within `tolerance` of it.
std::vector<std::array<double, 2>> flatten(const Path& path, double tolerance);
std::vector<std::vector<std::array<double, 2>>> flatten_parts(const Path& path, double tolerance);

// --- pens ------------------------------------------------------------------------------------------------------

constexpr int DEFAULT_PEN = -1;  // ACI 7: whatever contrasts with the background (a colour of null)
int aci_rgb(int aci);            // ezdxf's palette; ACI 7 and what is out of range: DEFAULT_PEN
int raw_color(long raw, int by_block, int by_layer);  // a MULTILEADER's raw colour (0xC0.. by layer, 0xC1.. by block)
// A linetype's simplified dash pattern (dash, gap, dash, gap...; a dash of 0 a point), as ezdxf compiles it.
std::vector<double> compile_linetype(const Entity& ltype, bool& complex);
// Dashes along polylines: the pattern restarting at each polyline, each dash at least `min_dash` long.
void dash(const std::vector<std::array<double, 2>>& line, const std::vector<double>& pattern,
          std::vector<double>& segments);
struct Units {
  int code = 0;
  std::string name;
  std::optional<double> mm;
};
Units units(int insunits);

// --- what is drawn ---------------------------------------------------------------------------------------------

// What an entity inherits from where it is drawn: the modelspace's, or an insert's (its block placed).
struct Clip {
  std::vector<std::array<double, 2>> polygon;  // world, closed implicitly
  bool convex = false;
};
struct Context {
  Mat place;                // the entity's block into the world
  std::string layer = "0";  // what layer 0 is drawn on
  int color = DEFAULT_PEN;  // what BYBLOCK draws in
  std::string linetype = "CONTINUOUS";  // what BYBLOCK dashes with
  double ltscale = 1;
  std::string top;          // the modelspace entity's handle everything it draws names
  std::string top_kind;
  std::vector<Clip> clips;  // the XCLIP boundaries it lies inside
  int depth = 0;
};

// The pen of one entity, resolved.
struct Pen {
  std::string layer;   // the layer it draws on
  int color = DEFAULT_PEN;
  std::vector<double> pattern;  // its dashes, scaled; empty for a continuous line
  std::string linetype = "CONTINUOUS";  // its linetype's name, resolved: what BYBLOCK means inside it
  bool visible = true;
};

class Drawer;
// One modelspace entity, or a block's member, drawn into `d` (dxf_payload.cpp dispatches by kind).
void draw_entity(Drawer& d, const Entity& e, const Context& c);
void draw_curves(Drawer& d, const Entity& e, const Context& c, const Pen& pen);   // dxf_geometry
void draw_hatch(Drawer& d, const Entity& e, const Context& c, const Pen& pen);    // dxf_hatch
void draw_insert(Drawer& d, const Entity& e, const Context& c, const Pen& pen);   // dxf_blocks
void draw_dimension(Drawer& d, const Entity& e, const Context& c, const Pen& pen);
void draw_leader(Drawer& d, const Entity& e, const Context& c, const Pen& pen);
void draw_mleader(Drawer& d, const Entity& e, const Context& c, const Pen& pen);
void draw_text(Drawer& d, const Entity& e, const Context& c, const Pen& pen);    // dxf_text
void draw_mtext(Drawer& d, const Entity& e, const Context& c, const Pen& pen);
// An arrowhead by its block's name ("" closed filled), its tip at `tip`, pointing along `direction`, `size` long.
void draw_arrow(Drawer& d, const Context& c, const Pen& pen, const std::string& name, V3 tip, V3 direction,
                double size);
// MTEXT laid out from its parts (a MULTILEADER's text): content, cap height, column width, attachment 1..9,
// direction, line spacing factor, its insertion point; all in the world (`c.place` applied).
struct MText {
  std::string content;
  double height = 1, width = 0, spacing = 1;
  int attachment = 1;
  V3 insert, direction{1, 0, 0};
  double ysign = 1;  // -1 where its plane is seen from below (an extrusion of -Z): mirrored, as ezdxf draws it
  std::string style;
};
void layout_mtext(Drawer& d, const Context& c, const Pen& pen, const MText& m, const Mat& frame);
// Text measured by the carried metrics: a string's advance at cap height 1, regular or bold.
double measure(const std::string& utf8, bool bold);
// Decoded text: %%-codes, \U+XXXX, specials.
std::string plain_text(const std::string& raw, bool* underline = nullptr, bool* overline = nullptr);

// The drawing as it is drawn: every primitive, by what draws it.
struct Font {
  std::string family;
  int weight = 400;
  bool italic = false;
  bool operator<(const Font& o) const {
    return std::tie(family, weight, italic) < std::tie(o.family, o.weight, o.italic);
  }
};
struct Primitive {
  enum Kind { POINT, LINES, PATH, FILLED_PATHS, FILLED_POLYGON, TEXT } kind;
  std::string layer, entity;
  int color = DEFAULT_PEN;
  std::vector<double> nums;      // POINT: x y; LINES: x0 y0 x1 y1 ...; FILLED_POLYGON: x y ...
  std::vector<Path> paths;       // PATH: one; FILLED_PATHS: its rings
  std::string text;              // TEXT
  int font = 0;
  double height = 0, width = 0;
  double transform[6] = {1, 0, 0, 1, 0, 0};
};

class Drawer {
 public:
  const File& file;
  std::vector<Primitive> primitives;
  std::map<std::string, size_t> skipped;  // what is not drawn, by kind
  std::vector<Font> fonts;
  size_t expanded = 0;    // entities drawn, a block's members once per place they are drawn
  size_t coordinates = 0; // numbers emitted
  double flatness = 0.01; // how far a flattened curve may lie from it, in drawing units (ezdxf's)
  std::map<std::string, const Entity*> rows;  // the entities rows name beside the modelspace's (attributes)

  explicit Drawer(const File& f) : file(f) {}
  // An entity's pen where it is drawn: its layer (layer 0 the insert's), its colour, its dashes, whether it shows.
  Pen pen(const Entity& e, const Context& c) const;
  int layer_color(const std::string& layer) const;
  void count(const std::string& what, size_t n = 1) { skipped[what] += n; }
  void room(double n);  // refuses a drawing that would draw past the bounds
  // Emitting, each in the world: a stroke (dashed by the pen, clipped by the context), a LINE's segment, a fill,
  // a point, a string.
  void stroke(const Context& c, const Pen& pen, const Path& path, bool line_entity = false);
  void stroke(const Context& c, const Pen& pen, const Curve& curve, const Mat& m, bool line_entity = false);
  void fill(const Context& c, const Pen& pen, const std::vector<Path>& rings, bool polygon = false);
  void point(const Context& c, const Pen& pen, V3 world);
  // A string: its text, font, cap height, its advance at that height, and its space to the world (a 2D affine).
  void text(const Context& c, const Pen& pen, const std::string& text, const Font& font, double height,
            double width, const double transform[6]);
  // Segments (x0 y0 x1 y1 ...) in the world, as they are: clipped by the context, not dashed.
  void lines(const Context& c, const Pen& pen, std::vector<double>& segments);
  Path place(const Curve& curve, const Mat& m) const;
};

// The payload's JSON (dxf_payload.cpp): what cad_drawing answers.
std::string payload(const uint8_t* data, size_t size);

}  // namespace cad::dxf
