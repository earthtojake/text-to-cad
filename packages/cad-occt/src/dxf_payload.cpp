// dxf_payload.cpp: the walk of a drawing's modelspace, and the payload's JSON (include/viewcore.h, vc_drawing;
// schema 4). Every entity is drawn by its kind; one whose codes do not read is skipped and counted by its kind, what
// it had drawn taken back; what no reader here draws is counted by its kind, never dropped in silence. Numbers are
// cad.engine.drawing_payload's: coordinates to 4 decimals, a text transform's linear part to 6, a whole number
// written whole, no negative zero, compact UTF-8 JSON.
#include <algorithm>
#include <cctype>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <map>
#include <set>

#include "dxf.hpp"
#include "json.hpp"

namespace vc::dxf {

namespace {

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

// Python's round(value, places), and the payload's form of it: whole where it is, never -0.
double rounded(double value, int places) {
  char buf[512];
  std::snprintf(buf, sizeof buf, "%.*f", places, value);
  double r = std::strtod(buf, nullptr);
  return r == 0 ? 0.0 : r;
}
void number(std::string& out, double value) {
  if (value == std::trunc(value) && std::fabs(value) < 9e15) {
    char buf[32];
    std::snprintf(buf, sizeof buf, "%lld", (long long)value);
    out += buf;
  } else {
    append_double(out, value);
  }
}

struct Box {
  double x0 = 0, y0 = 0, x1 = 0, y1 = 0;
  bool seen = false;
  void add(double x, double y) {
    if (!seen) {
      x0 = x1 = x;
      y0 = y1 = y;
      seen = true;
      return;
    }
    x0 = std::min(x0, x);
    x1 = std::max(x1, x);
    y0 = std::min(y0, y);
    y1 = std::max(y1, y);
  }
};

void color(std::string& out, int rgb) {
  if (rgb == DEFAULT_PEN) {
    out += "null";
    return;
  }
  char buf[16];
  std::snprintf(buf, sizeof buf, "\"#%06x\"", rgb & 0xFFFFFF);
  out += buf;
}

void string(std::string& out, const std::string& text) {
  Json j;
  j.str(text);
  out += j.out;
}

// A coordinate pair, rounded, counted into the box: x,y written.
void pair(std::string& out, Box& box, double x, double y) {
  const double rx = rounded(x, 4), ry = rounded(y, 4);
  box.add(rx, ry);
  number(out, rx);
  out += ',';
  number(out, ry);
}

void path(std::string& out, Box& box, const Path& p) {
  out += '[';
  size_t at = 0;
  for (size_t i = 0; i < p.ops.size(); ++i) {
    if (i) out += ',';
    const char op = p.ops[i];
    out += "[\"";
    out += op;
    out += '"';
    const int count = op == 'C' ? 3 : op == 'Z' ? 0 : 1;
    for (int k = 0; k < count; ++k) {
      out += ',';
      pair(out, box, p.pts[at], p.pts[at + 1]);
      at += 2;
    }
    out += ']';
  }
  out += ']';
}

}  // namespace

void draw_entity(Drawer& d, const Entity& e, const Context& c) {
  d.room(1);
  ++d.expanded;
  const std::string& k = e.kind;
  const size_t before = d.primitives.size();
  try {
    Pen pen = d.pen(e, c);
    if (!pen.visible) return;
    if (k == "LINE" || k == "CIRCLE" || k == "ARC" || k == "ELLIPSE" || k == "LWPOLYLINE" || k == "POLYLINE" ||
        k == "SPLINE" || k == "HELIX" || k == "SOLID" || k == "TRACE" || k == "3DFACE" || k == "POINT" || k == "RAY" ||
        k == "XLINE" || k == "MESH" || k == "IMAGE") {
      if (k == "HELIX") {  // a spline by another name
        Entity as = e;
        as.kind = "SPLINE";
        draw_curves(d, as, c, pen);
      } else {
        draw_curves(d, e, c, pen);
      }
    } else if (k == "HATCH") {
      draw_hatch(d, e, c, pen);
    } else if (k == "INSERT" || k == "ACAD_TABLE") {
      draw_insert(d, e, c, pen);
    } else if (k == "DIMENSION" || k == "ARC_DIMENSION" || k == "LARGE_RADIAL_DIMENSION") {
      draw_dimension(d, e, c, pen);
    } else if (k == "LEADER") {
      draw_leader(d, e, c, pen);
    } else if (k == "MULTILEADER" || k == "MLEADER") {
      draw_mleader(d, e, c, pen);
    } else if (k == "TEXT" || k == "ATTRIB") {
      draw_text(d, e, c, pen);
    } else if (k == "ATTDEF") {
      if (c.depth == 0) draw_text(d, e, c, pen);  // in the modelspace its tag is drawn; in a block, nothing
    } else if (k == "MTEXT") {
      draw_mtext(d, e, c, pen);
    } else if (k == "VIEWPORT") {
      // a layout's window onto the modelspace: nothing of its own to draw
    } else {
      // 3DSOLID, REGION, BODY and SURFACE (ACIS data, which no reader here reads), SHAPE, TOLERANCE, OLE2FRAME,
      // WIPEOUT, MPOLYGON, an underlay, a proxy entity, and every other kind: counted.
      d.count(k);
    }
  } catch (const Unreadable& why) {
    // What it had drawn is taken back; it is counted by its kind (decision: an entity that does not read is skipped
    // and said, the drawing drawn).
    d.primitives.resize(before);
    d.count(k + " (unreadable: " + std::string(why.what()) + ")");
  }
}

std::string payload(const uint8_t* data, size_t size) {
  File file = read(data, size);
  Drawer d(file);
  // The modelspace: the ENTITIES section's entities not in paper space (67 = 1), each a top-level entity.
  size_t paper = 0;
  std::map<std::string, const Entity*> drawn;  // handle: the entity, for its row
  std::vector<std::string> order;
  for (const Entity& e : file.entities) {
    bool in_paper = false;
    try {
      in_paper = e.integer(67, 0) == 1;
    } catch (const Unreadable&) {
    }
    if (in_paper) {
      ++paper;
      continue;
    }
    Context c;
    c.top = e.handle();
    c.top_kind = e.kind;
    draw_entity(d, e, c);
    if (!c.top.empty() && !drawn.count(c.top)) drawn[c.top] = &e;
  }
  for (const auto& [handle, e] : d.rows) drawn.emplace(handle, e);
  paper += file.paper_blocks;
  if (paper) d.count("in a layout (paper space): not the modelspace", paper);
  if (file.foreign_codepage)
    d.count("text in a code page with no table here (" + file.header_text("$DWGCODEPAGE") +
            "): its characters past ASCII drawn as U+FFFD");

  // The JSON.
  std::string out;
  out.reserve(64 + d.primitives.size() * 64);
  Box box;
  std::string prims;
  prims.reserve(d.primitives.size() * 64);
  prims += '[';
  std::vector<std::string> layer_order;
  std::map<std::string, std::set<std::string>> layer_entities;
  std::vector<std::string> entity_order;
  std::set<std::string> entity_seen;
  for (size_t i = 0; i < d.primitives.size(); ++i) {
    const Primitive& p = d.primitives[i];
    if (i) prims += ',';
    static const char* TYPES[] = {"point", "lines", "path", "filled-paths", "filled-polygon", "text"};
    prims += "{\"type\":\"";
    prims += TYPES[p.kind];
    prims += "\",\"layer\":";
    string(prims, p.layer);
    prims += ",\"color\":";
    color(prims, p.color);
    prims += ",\"entity\":";
    string(prims, p.entity);
    if (!layer_entities.count(p.layer)) layer_order.push_back(p.layer);
    layer_entities[p.layer].insert(p.entity);
    if (!p.entity.empty() && entity_seen.insert(p.entity).second) entity_order.push_back(p.entity);
    switch (p.kind) {
      case Primitive::POINT:
        prims += ",\"geometry\":[";
        pair(prims, box, p.nums[0], p.nums[1]);
        prims += ']';
        break;
      case Primitive::LINES:
        prims += ",\"geometry\":[";
        for (size_t k = 0; k + 3 < p.nums.size(); k += 4) {
          if (k) prims += ',';
          prims += '[';
          pair(prims, box, p.nums[k], p.nums[k + 1]);
          prims += ',';
          pair(prims, box, p.nums[k + 2], p.nums[k + 3]);
          prims += ']';
        }
        prims += ']';
        break;
      case Primitive::PATH:
        prims += ",\"geometry\":";
        path(prims, box, p.paths[0]);
        break;
      case Primitive::FILLED_PATHS:
        prims += ",\"geometry\":[";
        for (size_t k = 0; k < p.paths.size(); ++k) {
          if (k) prims += ',';
          path(prims, box, p.paths[k]);
        }
        prims += ']';
        break;
      case Primitive::FILLED_POLYGON:
        prims += ",\"geometry\":[";
        for (size_t k = 0; k + 1 < p.nums.size(); k += 2) {
          if (k) prims += ',';
          prims += '[';
          pair(prims, box, p.nums[k], p.nums[k + 1]);
          prims += ']';
        }
        prims += ']';
        break;
      case Primitive::TEXT: {
        double t[6];
        for (int k = 0; k < 4; ++k) t[k] = rounded(p.transform[k], 6);
        t[4] = rounded(p.transform[4], 4);
        t[5] = rounded(p.transform[5], 4);
        const double descender = 0.2853315472203617 * p.height;  // DejaVu Sans's, of the cap height
        const double corners[4][2] = {{0, -descender}, {p.width, -descender}, {p.width, p.height}, {0, p.height}};
        for (auto& q : corners) {
          box.add(rounded(t[0] * q[0] + t[2] * q[1] + t[4], 4), rounded(t[1] * q[0] + t[3] * q[1] + t[5], 4));
        }
        prims += ",\"text\":";
        string(prims, p.text);
        prims += ",\"font\":" + std::to_string(p.font) + ",\"height\":";
        number(prims, rounded(p.height, 4));
        prims += ",\"width\":";
        number(prims, rounded(p.width, 4));
        prims += ",\"transform\":[";
        for (int k = 0; k < 6; ++k) {
          if (k) prims += ',';
          number(prims, t[k]);
        }
        prims += ']';
        break;
      }
    }
    prims += '}';
  }
  prims += ']';

  const Units u = units((int)file.header_number("$INSUNITS", 0));
  out += "{\"schemaVersion\":4,\"units\":{\"insunits\":" + std::to_string(u.code) + ",\"name\":";
  string(out, u.name);
  out += ",\"toMillimetres\":";
  if (u.mm) append_double(out, *u.mm); else out += "null";
  out += "},\"bounds\":";
  if (box.seen) {
    out += '[';
    number(out, box.x0);
    out += ',';
    number(out, box.y0);
    out += ',';
    number(out, box.x1);
    out += ',';
    number(out, box.y1);
    out += ']';
  } else {
    out += "null";
  }
  // Each layer something drew on, in the order it was first drawn on, its own colour, the entities on it.
  out += ",\"layers\":[";
  for (size_t i = 0; i < layer_order.size(); ++i) {
    if (i) out += ',';
    out += "{\"name\":";
    string(out, layer_order[i]);
    out += ",\"color\":";
    auto found = file.layers.find(upper(layer_order[i]));
    int own = found == file.layers.end() ? DEFAULT_PEN : found->second.rgb ? (int)*found->second.rgb : aci_rgb(found->second.aci);
    color(out, own);
    out += ",\"entities\":" + std::to_string(layer_entities[layer_order[i]].size()) + "}";
  }
  // Each modelspace entity that drew something: its handle, kind, own layer, an insert's block, a circle's or an
  // arc's centre and radius in the drawing.
  out += "],\"entities\":[";
  for (size_t i = 0; i < entity_order.size(); ++i) {
    const std::string& h = entity_order[i];
    const Entity* e = drawn.count(h) ? drawn[h] : nullptr;
    if (i) out += ',';
    out += "{\"handle\":";
    string(out, h);
    out += ",\"type\":";
    string(out, e ? e->kind : "");
    out += ",\"layer\":";
    string(out, e ? trim(e->text(8, "0")) : "");
    if (e && (e->kind == "INSERT")) {
      out += ",\"block\":";
      string(out, trim(e->text(2)));
    } else if (e && (e->kind == "CIRCLE" || e->kind == "ARC")) {
      try {
        const V3 centre = Mat::ocs({e->num(210, 0), e->num(220, 0), e->num(230, 1)})
                              .apply({e->num(10, 0), e->num(20, 0), e->num(30, 0)});
        out += ",\"center\":[";
        number(out, rounded(centre.x, 4));
        out += ',';
        number(out, rounded(centre.y, 4));
        out += "],\"radius\":";
        number(out, rounded(e->num(40, 0), 4));
      } catch (const Unreadable&) {
      }
    }
    out += '}';
  }
  out += "],\"fonts\":[";
  for (size_t i = 0; i < d.fonts.size(); ++i) {
    if (i) out += ',';
    out += "{\"family\":";
    string(out, d.fonts[i].family);
    out += ",\"weight\":" + std::to_string(d.fonts[i].weight) + ",\"italic\":" + (d.fonts[i].italic ? "true" : "false") + "}";
  }
  out += "],\"primitives\":";
  out += prims;
  out += ",\"skipped\":{";
  bool first = true;
  for (const auto& [what, count] : d.skipped) {
    if (!first) out += ',';
    first = false;
    string(out, what);
    out += ':' + std::to_string(count);
  }
  out += "}}";
  return out;
}

}  // namespace vc::dxf
