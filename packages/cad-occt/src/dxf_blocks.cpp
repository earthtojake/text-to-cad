// dxf_blocks.cpp: what places a block, and what draws arrowheads (dxf.hpp).
//   - INSERT (and MINSERT's grid, ACAD_TABLE): its block's members, each drawn where the insert places it (its
//     insertion point, scales, rotation, OCS; the block's base at its origin), nested blocks within (16 deep at most);
//     its attributes where they stand; an XCLIP boundary (SPATIAL_FILTER) clips what it draws: a stroke cut at the
//     boundary, a fill cut to it, a string kept whole inside it (one the boundary cuts is left out and counted); the
//     boundary itself drawn as the drawing's $XCLIPFRAME says; an inverted clip is not drawn, and counted.
//   - DIMENSION (and its kinds): the block the file holds its picture in, as a CAD program draws it; BYBLOCK inside
//     it is the dimension's own pen, as AutoCAD resolves it (ezdxf drew it in the default pen).
//   - LEADER: its vertices (straight or the spline through them) and its arrowhead, by its dimension style and the
//     overrides in its extended data, as ezdxf's leader renderer draws them.
//   - MULTILEADER: its leader lines (with their doglegs and arrowheads) and its text or block, from the context its
//     entity holds, as ezdxf's renders it; its own values stand for its style's.
#include <algorithm>
#include <cctype>
#include <cmath>
#include <cstdlib>
#include <map>

#include "dxf.hpp"

namespace vc::dxf {

namespace {
constexpr double PI = 3.14159265358979323846;
constexpr int MAX_DEPTH = 16;
constexpr double ARROW_ANGLE = 18.924644;  // ezdxf's closed and open arrows, in degrees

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

V3 point_of(const Entity& e, int code, V3 fallback = {}) {
  return {e.num(code, fallback.x), e.num(code + 10, fallback.y), e.num(code + 20, fallback.z)};
}
V3 extrusion_of(const Entity& e) { return {e.num(210, 0), e.num(220, 0), e.num(230, 1)}; }

// The placement of a block by an insert: its OCS, moved to the insertion point, turned, scaled, its base at the origin.
Mat insert_matrix(V3 extrusion, V3 insert, double rotation, V3 scale, V3 base) {
  return Mat::ocs(extrusion) * Mat::translate(insert) * Mat::rotate_z(rotation) * Mat::scale(scale.x, scale.y, scale.z) *
         Mat::translate(base * -1.0);
}

// A dimension style's value by its group code: the entity's override (its ACAD DSTYLE extended data) first, then
// its style's, then `fallback`.
std::string dimvar(const Drawer& d, const Entity& e, int code, const std::string& fallback) {
  std::vector<const Tag*> xd = e.xdata("ACAD");
  for (size_t i = 0; i < xd.size(); ++i) {
    if (!(xd[i]->code == 1000 && upper(trim(xd[i]->value)) == "DSTYLE")) continue;
    // 1002 {, then pairs: the variable's group code (1070), its value; 1002 }.
    size_t k = i + 1;
    if (k < xd.size() && xd[k]->code == 1002) ++k;
    for (; k + 1 < xd.size() && xd[k]->code != 1002; k += 2)
      if (xd[k]->code == 1070 && std::atoi(xd[k]->value.c_str()) == code) return xd[k + 1]->value;
    break;
  }
  auto style = d.file.dimstyles.find(upper(trim(e.text(3, "STANDARD"))));
  if (style == d.file.dimstyles.end()) style = d.file.dimstyles.find("STANDARD");
  if (style != d.file.dimstyles.end()) {
    const std::string* v = style->second.get(code);
    if (v) return *v;
  }
  return fallback;
}

double dimnum(const Drawer& d, const Entity& e, int code, double fallback) {
  std::string v = dimvar(d, e, code, "");
  if (v.empty()) return fallback;
  double out = number(v, "a dimension style's code " + std::to_string(code));
  return std::isfinite(out) ? out : fallback;
}

std::string arrow_key(const std::string& name) {
  // ezdxf's arrow_name: "_ArchTick" is ARCHTICK, "_ClosedFilled" the default ("").
  std::string n = upper(trim(name));
  if (!n.empty() && n[0] == '_') n = n.substr(1);
  if (n == "CLOSEDFILLED") n = "";
  return n;
}

// What a block placement draws.
void place_block(Drawer& d, const Block& block, const Mat& m, const Context& c, const Pen& pen, const Context& outer,
                 const std::vector<Clip>& clips) {
  Context inner = outer;
  inner.place = m;
  inner.layer = pen.layer;
  inner.color = pen.color;
  inner.linetype = pen.linetype;
  inner.depth = c.depth + 1;
  inner.clips = clips;
  d.room((double)block.entities.size());
  for (const Entity& member : block.entities) {
    if (member.kind == "ATTDEF") continue;  // a definition: drawn as the insert's attributes, not by itself
    draw_entity(d, member, inner);
  }
}

// An insert's XCLIP boundary, in the world for placement `m`: none where it has none or it is off; `inverted` where
// it keeps what lies outside.
std::optional<Clip> xclip(const Drawer& d, const Entity& e, const Mat& m, bool& inverted) {
  inverted = false;
  const std::string dict = e.group("ACAD_XDICTIONARY", 360);
  if (dict.empty()) return std::nullopt;
  auto entry = [&](const std::string& handle, const std::string& name) -> std::string {
    auto found = d.file.objects.find(handle);
    if (found == d.file.objects.end()) return "";
    const Entity& o = found->second;
    for (size_t i = 0; i + 1 < o.count; ++i)
      if (o.tags[i].code == 3 && upper(trim(o.tags[i].value)) == name &&
          (o.tags[i + 1].code == 350 || o.tags[i + 1].code == 360))
        return upper(trim(o.tags[i + 1].value));
    return "";
  };
  const std::string filter_dict = entry(dict, "ACAD_FILTER");
  const std::string spatial = filter_dict.empty() ? "" : entry(filter_dict, "SPATIAL");
  auto found = d.file.objects.find(spatial);
  if (spatial.empty() || found == d.file.objects.end()) return std::nullopt;
  const Entity& f = found->second;
  if (f.integer(71, 1) == 0) return std::nullopt;  // clipping off
  // Inverted clips (AutoCAD's round trip record) keep what lies outside: not drawn here.
  const std::string own = f.group("ACAD_XDICTIONARY", 360);
  if (!own.empty()) {
    const std::string record = entry(own, "ACAD_XREC_ROUNDTRIP");
    auto rec = d.file.objects.find(record);
    if (rec != d.file.objects.end())
      for (size_t i = 0; i < rec->second.count; ++i)
        if (upper(trim(rec->second.tags[i].value)) == "ACAD_INVERTEDCLIP_ROUNDTRIP") inverted = true;
  }
  std::vector<V3> points;
  for (size_t i = 0; i < f.count; ++i) {
    if (f.tags[i].code == 10) points.push_back({number(f.tags[i].value, "SPATIAL_FILTER's code 10"), 0, 0});
    else if (f.tags[i].code == 20 && !points.empty()) points.back().y = number(f.tags[i].value, "SPATIAL_FILTER's code 20");
  }
  std::vector<double> values = f.nums(40);
  if (points.size() < 2 || values.size() < 24) return std::nullopt;
  // Its points are in the boundary's own space: the inverse of the insert's placement (the last 24 values' first
  // 12, a 3 by 4 matrix row by row) takes them into the block's, the placement into the world.
  Mat inverse;
  const size_t at = values.size() - 24;
  for (int r = 0; r < 3; ++r)
    for (int k = 0; k < 4; ++k) inverse.m[r][k] = values[at + r * 4 + k];
  std::vector<V3> block;
  for (const V3& p : points) block.push_back(inverse.apply(p));
  if (block.size() == 2) {
    const double x0 = std::min(block[0].x, block[1].x), x1 = std::max(block[0].x, block[1].x);
    const double y0 = std::min(block[0].y, block[1].y), y1 = std::max(block[0].y, block[1].y);
    block = {{x0, y0, 0}, {x1, y0, 0}, {x1, y1, 0}, {x0, y1, 0}};
  }
  Clip clip;
  for (const V3& p : block) {
    V3 w = m.apply(p);
    clip.polygon.push_back({w.x, w.y});
  }
  if (clip.polygon.size() < 3) return std::nullopt;
  // Convex or not, by its turns.
  int sign = 0;
  clip.convex = true;
  const size_t n = clip.polygon.size();
  for (size_t i = 0; i < n; ++i) {
    const auto& a = clip.polygon[i];
    const auto& b = clip.polygon[(i + 1) % n];
    const auto& q = clip.polygon[(i + 2) % n];
    const double z = (b[0] - a[0]) * (q[1] - b[1]) - (b[1] - a[1]) * (q[0] - b[0]);
    if (std::fabs(z) < 1e-12) continue;
    const int s = z > 0 ? 1 : -1;
    if (sign && s != sign) clip.convex = false;
    sign = s;
  }
  return clip;
}

}  // namespace

void draw_insert(Drawer& d, const Entity& e, const Context& c, const Pen& pen) {
  const std::string name = trim(e.text(2));
  auto found = d.file.blocks.find(upper(name));
  if (found == d.file.blocks.end()) {
    d.count(e.kind + " of a block the file does not define");
    return;
  }
  const Block& block = found->second;
  if (block.flags & 4) {
    d.count(e.kind + " of an external reference (its drawing is another file)");
    return;
  }
  if (c.depth >= MAX_DEPTH) {
    d.count(e.kind + " nested more than 16 deep");
    return;
  }
  const V3 base{block.base[0], block.base[1], block.base[2]};
  const V3 extrusion = extrusion_of(e);
  V3 insert = point_of(e, 10);
  double rotation = e.num(50, 0) * PI / 180;
  V3 scale{e.num(41, 1), e.num(42, 1), e.num(43, 1)};
  if (e.kind == "ACAD_TABLE") {  // a table's block, placed at its insertion point along its direction
    const V3 direction = point_of(e, 11, {1, 0, 0});
    rotation = std::atan2(direction.y, direction.x);
    scale = {1, 1, 1};
  }
  const long columns = std::max(1L, e.integer(70, 1)), rows = std::max(1L, e.integer(71, 1));
  const double column_spacing = e.num(44, 0), row_spacing = e.num(45, 0);
  if (e.kind == "ACAD_TABLE" || !(columns > 1 || rows > 1)) {
    // a plain insert (an ACAD_TABLE's 70 and 71 mean something else)
  }
  const bool grid = e.kind == "INSERT" && (columns > 1 || rows > 1);
  d.room((double)(grid ? columns * rows : 1) * std::max<size_t>(block.entities.size(), 1));
  for (long col = 0; col < (grid ? columns : 1); ++col) {
    for (long row = 0; row < (grid ? rows : 1); ++row) {
      // A grid's cells along the insert's own axes, its spacing not scaled.
      const double sx = col * column_spacing, sy = row * row_spacing;
      const V3 cell{insert.x + sx * std::cos(rotation) - sy * std::sin(rotation),
                    insert.y + sx * std::sin(rotation) + sy * std::cos(rotation), insert.z};
      const Mat m = c.place * insert_matrix(extrusion, cell, rotation, scale, base);
      if (!m.finite()) throw Refused(said(e.kind) + " " + said(e.handle()) + " places its block by numbers that are not finite");
      std::vector<Clip> clips = c.clips;
      bool inverted = false;
      if (e.kind == "INSERT") {
        if (auto clip = xclip(d, e, m, inverted)) {
          clips.push_back(*clip);
          // Its boundary, drawn where the drawing says a clip's frame is shown and plotted ($XCLIPFRAME 1 or 2, 2
          // where it says nothing, as ezdxf reads it).
          if (d.file.header_number("$XCLIPFRAME", 2) != 0) {
            Path frame;
            frame.move(clip->polygon[0][0], clip->polygon[0][1]);
            for (size_t k = 1; k < clip->polygon.size(); ++k) frame.line(clip->polygon[k][0], clip->polygon[k][1]);
            frame.close();
            Pen plain = pen;
            plain.pattern.clear();
            d.stroke(c, plain, frame);
          }
        }
        if (inverted) {
          d.count("INSERT with an inverted XCLIP (what lies outside its boundary: not drawn)");
          return;
        }
      }
      place_block(d, block, m, c, pen, c, clips);
    }
  }
  // Its attributes, where they stand (in the world of the insert's own placement), in its pen for BYBLOCK.
  Context attribs = c;
  attribs.layer = pen.layer;
  attribs.color = pen.color;
  attribs.linetype = pen.linetype;
  attribs.depth = c.depth + 1;
  for (const Entity& a : e.children) {
    if (a.integer(70, 0) & 1) continue;  // an invisible attribute
    Context own = attribs;
    if (c.depth == 0 && !a.handle().empty()) {
      // A modelspace insert's attribute is an entity of its own, named by its own handle (as ezdxf names it).
      own.top = a.handle();
      own.top_kind = a.kind;
      d.rows.emplace(own.top, &a);
    }
    draw_entity(d, a, own);
  }
}

void draw_dimension(Drawer& d, const Entity& e, const Context& c, const Pen& pen) {
  const std::string name = trim(e.text(2));
  auto found = d.file.blocks.find(upper(name));
  if (name.empty() || found == d.file.blocks.end()) {
    d.count(e.kind + " without the block that holds its picture");
    return;
  }
  if (c.depth >= MAX_DEPTH) {
    d.count(e.kind + " nested more than 16 deep");
    return;
  }
  // Its block in the world, at its OCS, moved by its insertion point (12) where it has one (ezdxf's
  // Dimension.__virtual_entities__).
  const Mat ocs = Mat::ocs(extrusion_of(e));
  Mat m = c.place * ocs;
  if (e.has(12)) m = c.place * Mat::translate(ocs.apply(point_of(e, 12))) * ocs;
  place_block(d, found->second, m, c, pen, c, c.clips);
}

void draw_arrow(Drawer& d, const Context& c, const Pen& pen, const std::string& name, V3 tip, V3 direction,
                double size) {
  if (!(size > 0) || length(direction) < 1e-12) return;
  const double angle = std::atan2(direction.y, direction.x);
  // A block of that name in the file is the arrowhead, scaled by its size.
  if (!trim(name).empty()) {
    auto found = d.file.blocks.find(upper(trim(name)));
    if (found != d.file.blocks.end()) {
      const Block& b = found->second;
      const Mat m = c.place * Mat::translate(tip) * Mat::rotate_z(angle) * Mat::scale(size, size, size) *
                    Mat::translate({-b.base[0], -b.base[1], -b.base[2]});
      if (c.depth < MAX_DEPTH) place_block(d, b, m, c, pen, c, c.clips);
      return;
    }
  }
  const std::string key = arrow_key(name);
  const Mat m = c.place * Mat::translate(tip) * Mat::rotate_z(angle);
  const double s = size, h = std::sin(ARROW_ANGLE / 2 * PI / 180) * s;
  auto line = [&](V3 a, V3 b) {
    Curve l;
    l.start(a);
    l.line(b);
    d.stroke(c, pen, l, m);
  };
  auto polygon = [&](std::vector<V3> pts, bool filled) {
    Curve r;
    r.start(pts[0]);
    for (size_t i = 1; i < pts.size(); ++i) r.line(pts[i]);
    r.closed = true;
    if (filled) d.fill(c, pen, {d.place(r, m)}, true);
    else d.stroke(c, pen, r, m);
  };
  auto circle = [&](V3 centre, double radius, bool filled) {
    Curve r;
    ellipse_arc(r, centre, {radius, 0, 0}, {0, radius, 0}, 0, 2 * PI, true);
    r.closed = true;
    if (filled) d.fill(c, pen, {d.place(r, m)});
    else d.stroke(c, pen, r, m);
  };
  auto open = [&](double degrees) {
    const double oh = std::sin(degrees / 2 * PI / 180) * s;
    Curve r;
    r.start({-s, oh, 0});
    r.line({0, 0, 0});
    r.line({-s, -oh, 0});
    d.stroke(c, pen, r, m);
    line({0, 0, 0}, {-1, 0, 0});  // as ezdxf draws it: to one unit behind the tip, whatever the size
  };
  const double r = s / 2;
  if (key.empty() || key == "EZ_ARROW_FILLED") {
    polygon({{-s, h, 0}, {0, 0, 0}, {-s, -h, 0}}, true);
  } else if (key == "CLOSEDBLANK") {
    polygon({{-s, h, 0}, {0, 0, 0}, {-s, -h, 0}}, false);
  } else if (key == "CLOSED") {
    polygon({{-s, h, 0}, {0, 0, 0}, {-s, -h, 0}}, false);
    line({0, 0, 0}, {-s, 0, 0});
  } else if (key == "OPEN") {
    open(ARROW_ANGLE);
  } else if (key == "OPEN30") {
    open(30);
  } else if (key == "OPEN90") {
    open(90);
  } else if (key == "OBLIQUE") {
    line({-s / 2, -s / 2, 0}, {s / 2, s / 2, 0});
  } else if (key == "ARCHTICK") {
    // A stroke 0.15 of the size wide, filled.
    const double w = s * 0.15 / 2 / std::sqrt(2.0);
    polygon({{-s / 2 - w, -s / 2 + w, 0}, {s / 2 - w, s / 2 + w, 0}, {s / 2 + w, s / 2 - w, 0}, {-s / 2 + w, -s / 2 - w, 0}},
            true);
  } else if (key == "DOT") {
    line({-r, 0, 0}, {-s, 0, 0});
    circle({0, 0, 0}, r, true);
  } else if (key == "DOTSMALL") {
    circle({0, 0, 0}, r, true);
  } else if (key == "DOTBLANK") {
    circle({0, 0, 0}, r, false);
    line({-r, 0, 0}, {-s, 0, 0});
  } else if (key == "SMALL") {
    circle({0, 0, 0}, r, false);
  } else if (key == "ORIGIN") {
    circle({0, 0, 0}, r, false);
    line({0, 0, 0}, {-s, 0, 0});
  } else if (key == "ORIGIN2") {
    circle({0, 0, 0}, r, false);
    circle({0, 0, 0}, r / 2, false);
    line({-r, 0, 0}, {-s, 0, 0});
  } else if (key == "BOXBLANK" || key == "BOXFILLED") {
    polygon({{-r, -r, 0}, {r, -r, 0}, {r, r, 0}, {-r, r, 0}}, key == "BOXFILLED");
    line({-r, 0, 0}, {-s, 0, 0});
  } else if (key == "DATUMBLANK" || key == "DATUMFILLED") {
    const double t = 0.577350269 * s;
    polygon({{0, t, 0}, {0, -t, 0}, {-s, 0, 0}}, key == "DATUMFILLED");
  } else if (key == "INTEGRAL") {
    const double ri = s * 0.3535534;
    Curve a, b;
    ellipse_arc(a, {-ri, 0, 0}, {ri, 0, 0}, {0, ri, 0}, -PI / 2, PI / 2, true);
    ellipse_arc(b, {ri, 0, 0}, {ri, 0, 0}, {0, ri, 0}, PI / 2, PI / 2, true);
    d.stroke(c, pen, a, m);
    d.stroke(c, pen, b, m);
  } else if (key == "NONE") {
  } else {
    d.count("arrowhead " + name + " (a closed filled one drawn in its place)");
    polygon({{-s, h, 0}, {0, 0, 0}, {-s, -h, 0}}, true);
  }
}

namespace {
// The length an arrowhead takes from its line (ezdxf's arrow_length): none for the strokes and dots drawn on it.
double arrow_length(const std::string& name, double size) {
  const std::string key = arrow_key(name);
  if (key == "ARCHTICK" || key == "OBLIQUE" || key == "DOTSMALL" || key == "SMALL" || key == "INTEGRAL" || key == "NONE")
    return 0;
  return size;
}

std::string block_name(const Drawer& d, const std::string& handle) {
  auto found = d.file.records.find(upper(trim(handle)));
  return found == d.file.records.end() ? std::string() : found->second;
}
}  // namespace

void draw_leader(Drawer& d, const Entity& e, const Context& c, const Pen& pen) {
  std::vector<V3> vertices;
  for (size_t i = 0; i < e.count; ++i) {
    const Tag& t = e.tags[i];
    if (t.code == 10) vertices.push_back({number(t.value, "LEADER's code 10"), 0, 0});
    else if (t.code == 20 && !vertices.empty()) vertices.back().y = number(t.value, "LEADER's code 20");
    else if (t.code == 30 && !vertices.empty()) vertices.back().z = number(t.value, "LEADER's code 30");
  }
  if (vertices.size() < 2) {
    d.count("LEADER of fewer than 2 vertices");
    return;
  }
  const bool metric = d.file.header_number("$MEASUREMENT", 0) != 0;
  double scale = dimnum(d, e, 40, 1.0);
  if (scale == 0) scale = 1;
  // Its hook line, toward its text, where it has one.
  const double width = e.num(41, 0);
  if (e.integer(73, 3) == 0 && e.integer(75, 0) == 1) {
    V3 hook = point_of(e, 211, {1, 0, 0});
    if (e.integer(74, 0) == 1) hook = hook * -1;
    const double gap = dimnum(d, e, 147, metric ? 0.625 : 0.0625);
    if (dimnum(d, e, 77, 1) != 0 && width > 0) vertices.push_back(vertices.back() + unit(hook) * (gap * scale + width));
  }
  // Its pen: the dimension style's line colour where it gives one (BYBLOCK the leader's own).
  Pen line_pen = pen;
  const std::string clrd = dimvar(d, e, 176, "");
  if (!clrd.empty()) {
    const long aci = std::atol(clrd.c_str());
    if (aci == 256) line_pen.color = d.layer_color(pen.layer);
    else if (aci != 0) line_pen.color = aci_rgb((int)std::labs(aci));
  }
  if (e.integer(72, 0) == 1) {  // a spline through its vertices
    V3 t0 = vertices[1] - vertices[0], t1 = vertices.back() - vertices[vertices.size() - 2];
    std::string why;
    Curve curve = spline(3, {}, {}, {}, vertices, &t0, &t1, false, why);
    d.stroke(c, line_pen, curve, c.place);
  } else {
    for (size_t i = 1; i < vertices.size(); ++i) {
      Curve l;
      l.start(vertices[i - 1]);
      l.line(vertices[i]);
      d.stroke(c, line_pen, l, c.place, true);
    }
  }
  if (e.integer(71, 1) == 0) return;
  // Its arrowhead: the style's leader arrow (a block's record handle), at the style's size times its scale.
  std::string handle = dimvar(d, e, 341, "");
  std::string arrow = handle.empty() || trim(handle) == "0" ? "" : block_name(d, handle);
  const double size = dimnum(d, e, 41, metric ? 2.5 : 0.1875) * scale;
  draw_arrow(d, c, line_pen, arrow, vertices[0], vertices[0] - vertices[1], size);
}

void draw_mleader(Drawer& d, const Entity& e, const Context& c, const Pen& pen) {
  // The entity's tags, whole (its context is no extended data, but holds codes its own tags repeat).
  struct LeaderLine {
    std::vector<V3> vertices;
    long index = 0, color = -1056964608;  // BYBLOCK
  };
  struct Leader {
    V3 last, dogleg{1, 0, 0};
    double dogleg_length = 1;
    long attachment = 0;
    bool has_dogleg_vector = false;
    std::vector<LeaderLine> lines;
  };
  std::vector<Leader> leaders;
  MText text;
  bool has_text = false, has_block = false;
  std::string block_handle;
  V3 block_insert, block_scale{1, 1, 1};
  double block_rotation = 0, arrow_size = 4, scale = 1;
  long text_color = -1056964608, block_color = -1056964608;
  long leader_type = 1, leader_color = -1056964608;
  bool has_dogleg = true;
  std::string arrow_handle;
  std::map<long, std::string> arrow_heads;
  const Tag* t = e.tags;
  const size_t n = e.whole;
  size_t i = 0;
  bool in_context = false;
  int depth = 0;  // 0: context, 1: a leader, 2: a leader line
  enum { NONE, MTEXT_DATA, BLOCK_DATA } content = NONE;
  auto num = [&](size_t k) { return number(t[k].value, "MULTILEADER's code " + std::to_string(t[k].code)); };
  for (; i < n; ++i) {
    const int code = t[i].code;
    const std::string value = trim(t[i].value);
    if (code == 300 && value == "CONTEXT_DATA{") { in_context = true; continue; }
    if (!in_context) continue;
    if (code == 301) { in_context = false; ++i; break; }
    if (code == 302 && value == "LEADER{") { leaders.emplace_back(); depth = 1; content = NONE; continue; }
    if (code == 303) { depth = 0; continue; }
    if (code == 304 && value == "LEADER_LINE{" && depth >= 1) { leaders.back().lines.emplace_back(); depth = 2; continue; }
    if (code == 305) { depth = 1; continue; }
    if (depth == 2) {
      LeaderLine& l = leaders.back().lines.back();
      if (code == 10) l.vertices.push_back({num(i), 0, 0});
      else if (code == 20 && !l.vertices.empty()) l.vertices.back().y = num(i);
      else if (code == 30 && !l.vertices.empty()) l.vertices.back().z = num(i);
      else if (code == 91) l.index = (long)num(i);
      else if (code == 92) l.color = (long)num(i);
      continue;
    }
    if (depth == 1) {
      Leader& l = leaders.back();
      if (code == 10) l.last.x = num(i);
      else if (code == 20) l.last.y = num(i);
      else if (code == 30) l.last.z = num(i);
      else if (code == 11) l.dogleg.x = num(i);
      else if (code == 21) l.dogleg.y = num(i);
      else if (code == 31) l.dogleg.z = num(i);
      else if (code == 291) l.has_dogleg_vector = num(i) != 0;
      else if (code == 40) l.dogleg_length = num(i);
      else if (code == 271) l.attachment = (long)num(i);
      continue;
    }
    // The context itself, and its text's or block's data.
    if (code == 290) { content = num(i) != 0 ? MTEXT_DATA : NONE; has_text = has_text || content == MTEXT_DATA; continue; }
    if (code == 296) { content = num(i) != 0 ? BLOCK_DATA : NONE; has_block = has_block || content == BLOCK_DATA; continue; }
    if (content == MTEXT_DATA) {
      if (code == 304) text.content = t[i].value;
      else if (code == 340) text.style = trim(t[i].value);
      else if (code == 12) text.insert.x = num(i);
      else if (code == 22) text.insert.y = num(i);
      else if (code == 32) text.insert.z = num(i);
      else if (code == 13) text.direction.x = num(i);
      else if (code == 23) text.direction.y = num(i);
      else if (code == 33) text.direction.z = num(i);
      else if (code == 43) text.width = num(i);
      else if (code == 45) text.spacing = num(i);
      else if (code == 90) text_color = (long)num(i);
      else if (code == 171) text.attachment = (int)num(i);
      if (code == 304 || code == 340 || (code >= 11 && code <= 13) || (code >= 21 && code <= 23) ||
          (code >= 31 && code <= 33) || code == 42 || code == 43 || code == 44 || code == 45 || code == 170 ||
          code == 90 || code == 171 || code == 172 || code == 91 || code == 141 || code == 92 || code == 291 ||
          code == 292 || code == 173 || code == 293 || code == 142 || code == 143 || code == 294 || code == 144 ||
          code == 295)
        continue;
      content = NONE;
    } else if (content == BLOCK_DATA) {
      if (code == 341) block_handle = trim(t[i].value);
      else if (code == 15) block_insert.x = num(i);
      else if (code == 25) block_insert.y = num(i);
      else if (code == 35) block_insert.z = num(i);
      else if (code == 16) block_scale.x = num(i);
      else if (code == 26) block_scale.y = num(i);
      else if (code == 36) block_scale.z = num(i);
      else if (code == 46) block_rotation = num(i);
      else if (code == 93) block_color = (long)num(i);
      if (code == 341 || (code >= 14 && code <= 16) || (code >= 24 && code <= 26) || (code >= 34 && code <= 36) ||
          code == 46 || code == 93 || code == 47)
        continue;
      content = NONE;
    }
    if (code == 40) scale = num(i);
    else if (code == 41) text.height = num(i);
    else if (code == 140) arrow_size = num(i);
  }
  // The entity's own values, after its context.
  for (; i < n; ++i) {
    const int code = t[i].code;
    if (code == 1001) break;
    if (code == 170) leader_type = (long)num(i);
    else if (code == 91) leader_color = (long)num(i);
    else if (code == 291) has_dogleg = num(i) != 0;
    else if (code == 342) arrow_handle = trim(t[i].value);
    else if (code == 94 && i + 1 < n && t[i + 1].code == 345) arrow_heads[(long)num(i)] = trim(t[i + 1].value);
  }
  if (!(std::fabs(scale) > 1e-9)) return;  // it vanishes, scaled down to nothing

  const int layer_color = d.layer_color(pen.layer);
  // Its content.
  if (has_text && !text.content.empty()) {
    Pen text_pen = pen;
    text_pen.pattern.clear();
    text_pen.color = raw_color(text_color, pen.color, layer_color);
    auto style = d.file.style_names.find(upper(text.style));
    text.style = style == d.file.style_names.end() ? "" : style->second;
    text.width *= scale;
    if (length(text.direction) < 1e-12) text.direction = {1, 0, 0};
    layout_mtext(d, c, text_pen, text, c.place);
  } else if (has_block) {
    const std::string name = block_name(d, block_handle);
    auto found = d.file.blocks.find(upper(name));
    if (found != d.file.blocks.end() && c.depth < MAX_DEPTH) {
      Pen block_pen = pen;
      block_pen.color = raw_color(block_color, pen.color, layer_color);
      const Block& b = found->second;
      const Mat m = c.place * Mat::translate(block_insert) * Mat::rotate_z(block_rotation) *
                    Mat::scale(block_scale.x, block_scale.y, block_scale.z) *
                    Mat::translate({-b.base[0], -b.base[1], -b.base[2]});
      place_block(d, b, m, c, block_pen, c, c.clips);
    } else {
      d.count("MULTILEADER of a block the file does not define");
    }
  }
  if (leader_type == 0) return;
  Pen line_pen = pen;
  line_pen.color = raw_color(leader_color, pen.color, layer_color);
  for (const Leader& leader : leaders) {
    const V3 dogleg = unit(length(leader.dogleg) > 0 ? leader.dogleg : V3{1, 0, 0}) * leader.dogleg_length;
    const bool horizontal = leader.attachment == 0;
    for (const LeaderLine& line : leader.lines) {
      std::vector<V3> v = line.vertices;
      const bool dogleg_here = has_dogleg && leader_type != 2;
      if (horizontal) {
        if (dogleg_here) v.push_back(leader.last);
        v.push_back(leader.last + dogleg);
      } else {
        v.push_back(leader.last);
      }
      if (v.size() < 2) continue;
      Pen p = line_pen;
      if (raw_color(line.color, -2, -3) != -2) p.color = raw_color(line.color, line_pen.color, layer_color);
      const V3 first = v[1] - v[0];
      const double run = length(first);
      if (run > arrow_size * 2 && arrow_size > 0) {
        auto own = arrow_heads.find(line.index);
        const std::string handle = own != arrow_heads.end() ? own->second : arrow_handle;
        const std::string name = handle.empty() || handle == "0" ? "" : block_name(d, handle);
        draw_arrow(d, c, p, name, v[0], unit(first) * -1.0, arrow_size);
        v[0] = v[0] + unit(first) * arrow_length(name, arrow_size);
      }
      if (leader_type == 2) {
        V3 t0 = unit(first), t1 = horizontal ? dogleg : v.back() - v[v.size() - 2];
        std::string why;
        d.stroke(c, p, spline(3, {}, {}, {}, v, &t0, &t1, false, why), c.place);
      } else {
        for (size_t k = 1; k < v.size(); ++k) {
          Curve l;
          l.start(v[k - 1]);
          l.line(v[k]);
          d.stroke(c, p, l, c.place, true);
        }
      }
    }
  }
}

}  // namespace vc::dxf
