// dxf_hatch.cpp: a HATCH (dxf.hpp). Its boundary paths (polylines with bulges; edges: lines, arcs, ellipses and
// splines) in its OCS; a solid or gradient hatch is its paths filled even-odd (a gradient in its pen, flat), a pattern
// hatch the lines of the pattern the file stores with it (already scaled and turned), clipped to its paths even-odd
// and dashed by each line's own dashes, as ezdxf's hatching draws them, without the random jiggle ezdxf gives each
// pattern's origin: a drawing draws the same every time. A path marked as a text box is left out, as ezdxf does.
#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <map>

#include "dxf.hpp"

namespace cad::dxf {

namespace {
constexpr double PI = 3.14159265358979323846;
constexpr double MIN_LINE_DISTANCE = 1e-4;  // ezdxf's: pattern lines closer than this are refused there
constexpr size_t MAX_HATCH_LINES = 2000000;  // hatch lines one pattern line may cross a boundary with

double sweep_of(double start, double end) {
  double s = std::fmod(end - start, 2 * PI);
  if (s < 0) s += 2 * PI;
  return s < 1e-12 ? 2 * PI : s;
}

struct Reader {
  const Entity& e;
  size_t at = 0;
  explicit Reader(const Entity& entity) : e(entity) {}
  bool more() const { return at < e.count; }
  int code() const { return e.tags[at].code; }
  double num() {
    double v = number(e.tags[at].value, "HATCH's code " + std::to_string(e.tags[at].code));
    ++at;
    return v;
  }
  long integer() { return (long)num(); }
  // Moves to the next tag of `code` before any of `stops`; false where there is none.
  bool seek(int code, std::initializer_list<int> stops = {}) {
    while (at < e.count) {
      int c = e.tags[at].code;
      if (c == code) return true;
      for (int s : stops)
        if (c == s) return false;
      ++at;
    }
    return false;
  }
  double take(int code, double fallback) {
    if (more() && this->code() == code) return num();
    return fallback;
  }
};

// One boundary path: its curve in the OCS (z the hatch's elevation), and whether it is a text box's.
struct Loop {
  Curve curve;
  bool text_box = false;
};

Curve reversed(const Curve& c) {
  Curve r;
  if (c.pts.empty()) return r;
  r.start(c.pts.back());
  size_t at = c.pts.size() - 1;
  for (size_t s = c.segs.size(); s-- > 0;) {
    if (c.segs[s] == 'L') {
      at -= 1;
      r.line(c.pts[at]);
    } else {
      r.cubic(c.pts[at - 1], c.pts[at - 2], c.pts[at - 3]);
      at -= 3;
    }
  }
  return r;
}

std::vector<Loop> loops_of(const Entity& e, Reader& r, double z) {
  std::vector<Loop> loops;
  if (!r.seek(91)) return loops;
  long paths = r.integer();
  for (long p = 0; p < paths && r.more(); ++p) {
    if (!r.seek(92, {75, 76})) break;
    const long flags = r.integer();
    Loop loop;
    loop.text_box = (flags & 8) != 0;
    if (flags & 2) {  // a polyline
      long has_bulge = 0, closed = 1, count = 0;
      while (r.more() && (r.code() == 72 || r.code() == 73 || r.code() == 93)) {
        const int c = r.code();
        const long v = r.integer();
        if (c == 72) has_bulge = v; else if (c == 73) closed = v; else count = v;
      }
      std::vector<V3> points;
      std::vector<double> bulges;
      while ((long)points.size() < count && r.more()) {
        if (r.code() == 10) {
          double x = r.num();
          double y = r.take(20, 0);
          points.push_back({x, y, z});
          bulges.push_back(0);
        } else if (r.code() == 42 && has_bulge && !bulges.empty()) {
          bulges.back() = r.num();
        } else if (r.code() == 92 || r.code() == 97 || r.code() == 75) {
          break;
        } else {
          ++r.at;
        }
      }
      if (r.more() && r.code() == 42 && has_bulge && !bulges.empty()) bulges.back() = r.num();
      (void)closed;
      if (points.size() >= 2) {
        loop.curve = bulged(points, bulges, true);
        loops.push_back(loop);
      }
      continue;
    }
    // Edges.
    if (!r.seek(93, {92, 75})) continue;
    const long edges = r.integer();
    Curve ring;
    for (long k = 0; k < edges && r.more(); ++k) {
      if (!r.seek(72, {92, 97, 75})) break;
      const long type = r.integer();
      std::map<int, std::vector<double>> v;
      if (type == 4) {
        // A spline edge: degree, rational, periodic, knot and control counts, the knots, the controls (each with
        // its weight where it is rational); from R2010 its fit points and end tangents.
        v[94].push_back(r.take(94, 3));
        const bool rational = r.take(73, 0) != 0;
        r.take(74, 0);
        const long knots = (long)r.take(95, 0), controls = (long)r.take(96, 0);
        if (knots < 0 || controls < 0 || knots > (long)e.count || controls > (long)e.count)
          throw Unreadable("HATCH's spline edge counts more knots or points than it holds");
        for (long i = 0; i < knots && r.more() && r.code() == 40; ++i) v[40].push_back(r.num());
        for (long i = 0; i < controls && r.more() && r.code() == 10; ++i) {
          v[10].push_back(r.num());
          v[20].push_back(r.take(20, 0));
          if (rational && r.more() && r.code() == 42) v[42].push_back(r.num());
        }
        if (r.more() && r.code() == 97) {
          const long fits = r.integer();
          for (long i = 0; i < fits && r.more() && r.code() == 11; ++i) {
            v[11].push_back(r.num());
            v[21].push_back(r.take(21, 0));
          }
          if (r.more() && r.code() == 12) { v[12].push_back(r.num()); v[22].push_back(r.take(22, 0)); }
          if (r.more() && r.code() == 13) { v[13].push_back(r.num()); v[23].push_back(r.take(23, 0)); }
        }
      } else {
        // A line's, an arc's or an ellipse's codes, up to the next edge, path or the hatch's own.
        while (r.more()) {
          const int c = r.code();
          if (c == 72 || c == 92 || c == 97 || c == 75 || c == 76 || c == 98) break;
          v[c].push_back(r.num());
        }
      }
      auto first = [&](int code, double fallback) { return v.count(code) && !v[code].empty() ? v[code][0] : fallback; };
      Curve piece;
      if (type == 1) {
        piece.start({first(10, 0), first(20, 0), z});
        piece.line({first(11, 0), first(21, 0), z});
      } else if (type == 2) {
        const double radius = first(40, 0);
        if (!(radius > 0)) continue;
        const bool ccw = first(73, 1) != 0;
        double start = first(50, 0), end = first(51, 360);
        if (!ccw) {  // stored as the complementary angles (ezdxf's ArcEdge.load_tags)
          const double s = 360 - end, t = 360 - start;
          start = s;
          end = t;
        }
        const double a = start * PI / 180, sweep = sweep_of(a, end * PI / 180);
        ellipse_arc(piece, {first(10, 0), first(20, 0), z}, {radius, 0, 0}, {0, radius, 0}, a, sweep, true);
        if (!ccw) piece = reversed(piece);
      } else if (type == 3) {
        const V3 centre{first(10, 0), first(20, 0), z}, major{first(11, 0), first(21, 0), 0};
        const double ratio = first(40, 1);
        if (length(major) < 1e-12) continue;
        const bool ccw = first(73, 1) != 0;
        double start = first(50, 0), end = first(51, 360);
        if (!ccw) {
          const double s = 360 - end, t = 360 - start;
          start = s;
          end = t;
        }
        // Stored as angles, drawn as the ellipse's parameters at them (ezdxf's EllipseEdge.start_param).
        auto param = [&](double degrees) {
          const double a = degrees * PI / 180;
          double p = std::atan2(std::sin(a) / ratio, std::cos(a));
          return p < 0 ? p + 2 * PI : p;
        };
        const double p0 = param(start), p1 = param(end);
        double sweep = sweep_of(p0, p1);
        if (std::fabs(std::fmod(end - start, 360.0)) < 1e-9 && end != start) sweep = 2 * PI;
        const V3 minor{-major.y * ratio, major.x * ratio, 0};
        ellipse_arc(piece, centre, major, minor, p0, sweep, true);
        if (!ccw) piece = reversed(piece);
      } else if (type == 4) {
        // degree 94, knots 40, controls 10/20 (weights 42), fits 11/21, tangents 12/22, 13/23.
        std::vector<V3> controls, fits;
        const auto& xs = v[10];
        const auto& ys = v[20];
        for (size_t i = 0; i < xs.size() && i < ys.size(); ++i) controls.push_back({xs[i], ys[i], z});
        const auto& fx = v[11];
        const auto& fy = v[21];
        for (size_t i = 0; i < fx.size() && i < fy.size(); ++i) fits.push_back({fx[i], fy[i], z});
        V3 t0{first(12, 0), first(22, 0), 0}, t1{first(13, 0), first(23, 0), 0};
        const bool tangents = v.count(12) && v.count(13);
        std::string why;
        piece = spline((int)first(94, 3), v[40], controls, v[42], fits, tangents ? &t0 : nullptr,
                       tangents ? &t1 : nullptr, false, why);
        if (piece.pts.size() < 2) {
          throw Unreadable("HATCH's spline edge (" + why + ")");
        }
      } else {
        continue;
      }
      if (piece.pts.empty()) continue;
      if (!ring.pts.empty()) {
        // Joined end to end: a piece whose far end meets the ring is turned round.
        const V3 end = ring.last();
        if (length(piece.pts.front() - end) > length(piece.last() - end) * 1.0000001 + 1e-12) piece = reversed(piece);
      }
      ring.append(piece);
    }
    if (ring.pts.size() >= 2) {
      ring.closed = true;
      loop.curve = ring;
      loops.push_back(loop);
    }
  }
  return loops;
}

struct PatternLine {
  double angle = 0, bx = 0, by = 0, ox = 0, oy = 0;
  std::vector<double> dashes;
};

std::vector<PatternLine> pattern_of(Reader& r) {
  std::vector<PatternLine> lines;
  if (!r.seek(78, {98, 450})) return lines;
  const long count = r.integer();
  for (long i = 0; i < count && r.more(); ++i) {
    if (!r.seek(53, {98, 450})) break;
    PatternLine l;
    l.angle = r.num();
    l.bx = r.take(43, 0);
    l.by = r.take(44, 0);
    l.ox = r.take(45, 0);
    l.oy = r.take(46, 0);
    long dashes = r.more() && r.code() == 79 ? r.integer() : 0;
    for (long k = 0; k < dashes && r.more() && r.code() == 49; ++k) l.dashes.push_back(r.num());
    lines.push_back(l);
  }
  return lines;
}

// One pattern line's segments inside the polygons (even-odd), dashed: ezdxf's hatch_polygons and PatternRenderer.
void hatch_line(const PatternLine& line, const std::vector<std::vector<std::array<double, 2>>>& polygons,
                std::vector<double>& out, size_t& budget) {
  const double a = line.angle * PI / 180;
  const double dx = std::cos(a), dy = std::sin(a);
  const double ox = line.bx, oy = line.by;
  const double normal = dx * line.oy - dy * line.ox;  // the distance between two hatch lines
  if (std::fabs(normal) < MIN_LINE_DISTANCE) throw Unreadable("HATCH's pattern lines lie closer than 1e-4");
  auto distance = [&](double px, double py) {  // signed, from the base line
    const double wx = ox - px, wy = oy - py;
    return wx * dy - wy * dx;
  };
  std::map<long, std::vector<double>> crossings;  // a hatch line's index: where the polygons cross it, along it
  for (const auto& poly : polygons) {
    size_t n = poly.size();
    if (n >= 2 && poly[0] == poly[n - 1]) --n;
    if (n < 3) continue;
    double pd = distance(poly[n - 1][0], poly[n - 1][1]);
    for (size_t i = 0; i < n; ++i) {
      const auto& p = poly[(i + n - 1) % n];
      const auto& q = poly[i];
      const double qd = distance(q[0], q[1]);
      const double f0 = pd / normal, f1 = qd / normal;
      const double lo = std::ceil(std::min(f0, f1)), hi = std::ceil(std::max(f0, f1));
      if (hi - lo > (double)budget) throw Refused("a HATCH's pattern would draw more than " +
                                                  std::to_string(MAX_HATCH_LINES) + " lines: refused, not grown into");
      for (double k = lo; k < hi; k += 1) {
        const double t = (k * normal - pd) / (qd - pd);
        const double x = p[0] + (q[0] - p[0]) * t, y = p[1] + (q[1] - p[1]) * t;
        crossings[(long)k].push_back((x - ox) * dx + (y - oy) * dy);
      }
      pd = qd;
    }
  }
  double length = 0;
  for (double d : line.dashes) length += std::fabs(d);
  for (auto& [k, along] : crossings) {
    std::sort(along.begin(), along.end());
    // The hatch line's own origin: the base point moved by the offset k times; its pattern runs from there.
    const double hx = ox + line.ox * k, hy = oy + line.oy * k;
    const double shift = (hx - ox) * dx + (hy - oy) * dy;  // the origin's place along the base direction
    auto emit = [&](double s0, double s1) {  // positions along the base direction
      const double x0 = hx + (s0 - shift) * dx, y0 = hy + (s0 - shift) * dy;
      const double x1 = hx + (s1 - shift) * dx, y1 = hy + (s1 - shift) * dy;
      out.insert(out.end(), {x0, y0, x1, y1});
      if (out.size() / 4 > budget) throw Refused("a HATCH's pattern draws more than " + std::to_string(MAX_HATCH_LINES) +
                                                 " lines: refused, not grown into");
    };
    for (size_t i = 0; i + 1 < along.size(); i += 2) {
      const double s0 = along[i], s1 = along[i + 1];
      if (s1 - s0 <= 1e-12) continue;
      if (line.dashes.empty() || length < 1e-9) {
        emit(s0, s1);
        continue;
      }
      // Relative to the hatch line's origin, the pattern repeating every `length`.
      const double r0 = s0 - shift, r1 = s1 - shift;
      if ((r1 - r0) / length > (double)budget)
        throw Refused("a HATCH's pattern dashes would draw more than " + std::to_string(MAX_HATCH_LINES) +
                      " lines: refused, not grown into");
      double index = std::floor(r0 / length);
      for (double base = index * length; base < r1; base += length) {
        double at = base;
        for (double dash : line.dashes) {
          const double next = at + std::fabs(dash);
          if (dash >= 0) {
            const double from = std::max(at, r0), to = std::min(dash == 0 ? at : next, r1);
            if (dash == 0 ? (at >= r0 && at <= r1) : to > from) emit(from + shift, (dash == 0 ? from : to) + shift);
          }
          at = next;
          if (at >= r1) break;
        }
      }
    }
  }
}

}  // namespace

void draw_hatch(Drawer& d, const Entity& e, const Context& c, const Pen& pen) {
  const V3 extrusion{e.num(210, 0), e.num(220, 0), e.num(230, 1)};
  const double z = e.num(30, 0);
  const Mat m = c.place * Mat::ocs(extrusion);
  Reader r(e);
  std::vector<Loop> loops = loops_of(e, r, z);
  std::vector<Curve> shown;
  for (const Loop& l : loops)
    if (!l.text_box && l.curve.pts.size() >= 2) shown.push_back(l.curve);
  if (shown.empty()) return;
  const bool solid = e.integer(70, 0) & 1;
  const bool gradient = e.integer(450, 0) != 0;
  if (solid || gradient) {
    std::vector<Path> rings;
    for (const Curve& curve : shown) rings.push_back(d.place(curve, m));
    d.fill(c, pen, rings);
    return;
  }
  // A pattern: its lines, in the OCS, then placed.
  Reader p(e);
  p.seek(75);
  std::vector<PatternLine> lines = pattern_of(p);
  if (lines.empty()) {
    d.count("HATCH pattern with no lines of its own");
    return;
  }
  std::vector<std::vector<std::array<double, 2>>> polygons;
  const Mat identity;
  for (const Curve& curve : shown) {
    Path local = d.place(curve, identity);
    // In the OCS: flattened as finely as it is drawn (its placement's scale taken into account).
    const double scale = std::max(1e-12, length(m.linear({1, 0, 0})));
    polygons.push_back(flatten(local, d.flatness / scale));
  }
  std::vector<double> segments;
  size_t budget = MAX_HATCH_LINES;
  for (const PatternLine& l : lines) hatch_line(l, polygons, segments, budget);
  for (size_t i = 0; i + 1 < segments.size(); i += 2) {
    V3 w = m.apply({segments[i], segments[i + 1], z});
    segments[i] = w.x;
    segments[i + 1] = w.y;
  }
  d.lines(c, pen, segments);
}

}  // namespace cad::dxf
