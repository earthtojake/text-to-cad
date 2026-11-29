// dxf_geometry.cpp: an entity's curves and fills, placed in the world and projected on its XY plane (dxf.hpp), and
// the sink they are emitted into. An arc or an ellipse is cubic Béziers (a quarter turn at most each), which an affine
// placement and the projection carry exactly; a B-spline of degree up to 3 is its Bézier pieces (OCCT's
// GeomConvert_BSplineCurveToBezierCurve), one of higher degree or rational is sampled; a spline of fit points alone is
// the cubic through them CAD programs make (chord-length parameters, no bending at its ends unless end tangents are
// given), as ezdxf's fit_points_to_cad_cv makes it. 3D entities are drawn as seen from above.
#include <algorithm>
#include <cctype>
#include <cmath>

#include <GeomConvert_BSplineCurveToBezierCurve.hxx>
#include <Geom_BSplineCurve.hxx>
#include <Geom_BezierCurve.hxx>
#include <NCollection_Array1.hxx>
#include <Standard_Failure.hxx>
#include <gp_Pnt.hxx>
#include <gp_Vec.hxx>

#include "dxf.hpp"

namespace vc::dxf {

namespace {
constexpr double PI = 3.14159265358979323846;
// The most a drawing may draw: entities placed (a block's members once for each place), and coordinates emitted.
constexpr size_t MAX_EXPANDED = 1000000, MAX_COORDINATES = 8000000;
// Past this a coordinate is no geometry a drawing means (OCCT's own bar is 1000 km in millimetres): refused.
constexpr double ABSURD = 1e12;

bool inside(const std::vector<std::array<double, 2>>& polygon, double x, double y) {
  bool in = false;
  const size_t n = polygon.size();
  for (size_t i = 0, j = n - 1; i < n; j = i++) {
    const double xi = polygon[i][0], yi = polygon[i][1], xj = polygon[j][0], yj = polygon[j][1];
    if ((yi > y) != (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) in = !in;
  }
  return in;
}

// The parts of a segment inside a polygon (even-odd): its parameters where it crosses an edge, each piece between
// two kept where its middle is inside.
void clip_segment(const std::vector<std::array<double, 2>>& polygon, double x0, double y0, double x1, double y1,
                  std::vector<double>& out) {
  std::vector<double> ts{0.0, 1.0};
  const size_t n = polygon.size();
  const double dx = x1 - x0, dy = y1 - y0;
  for (size_t i = 0, j = n - 1; i < n; j = i++) {
    const double ex = polygon[i][0] - polygon[j][0], ey = polygon[i][1] - polygon[j][1];
    const double den = dx * ey - dy * ex;
    if (std::fabs(den) < 1e-300) continue;
    const double qx = polygon[j][0] - x0, qy = polygon[j][1] - y0;
    const double t = (qx * ey - qy * ex) / den, u = (qx * dy - qy * dx) / den;
    if (t > 0 && t < 1 && u >= 0 && u <= 1) ts.push_back(t);
  }
  std::sort(ts.begin(), ts.end());
  for (size_t k = 1; k < ts.size(); ++k) {
    const double a = ts[k - 1], b = ts[k];
    if (b - a < 1e-12) continue;
    const double m = (a + b) / 2;
    if (inside(polygon, x0 + dx * m, y0 + dy * m))
      out.insert(out.end(), {x0 + dx * a, y0 + dy * a, x0 + dx * b, y0 + dy * b});
  }
}

// A ring clipped by a convex polygon (Sutherland-Hodgman).
std::vector<std::array<double, 2>> clip_ring(const std::vector<std::array<double, 2>>& ring,
                                             const std::vector<std::array<double, 2>>& convex) {
  // The clip's orientation, so "inside" is to the left of its counter-clockwise edges.
  double area = 0;
  for (size_t i = 0, j = convex.size() - 1; i < convex.size(); j = i++)
    area += convex[j][0] * convex[i][1] - convex[i][0] * convex[j][1];
  const double turn = area >= 0 ? 1 : -1;
  std::vector<std::array<double, 2>> out = ring;
  for (size_t i = 0, j = convex.size() - 1; i < convex.size() && !out.empty(); j = i++) {
    const auto a = convex[j], b = convex[i];
    auto side = [&](const std::array<double, 2>& p) {
      return turn * ((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]));
    };
    std::vector<std::array<double, 2>> next;
    for (size_t k = 0; k < out.size(); ++k) {
      const auto p = out[k], q = out[(k + 1) % out.size()];
      const double sp = side(p), sq = side(q);
      if (sp >= 0) next.push_back(p);
      if ((sp >= 0) != (sq >= 0)) {
        const double t = sp / (sp - sq);
        next.push_back({p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t});
      }
    }
    out = std::move(next);
  }
  return out;
}

// A simple polygon as triangles (ear clipping): the convex pieces a fill is clipped by, where its boundary is not
// convex.
std::vector<std::vector<std::array<double, 2>>> triangles(std::vector<std::array<double, 2>> polygon) {
  std::vector<std::vector<std::array<double, 2>>> out;
  double area = 0;
  for (size_t i = 0, j = polygon.size() - 1; i < polygon.size(); j = i++)
    area += polygon[j][0] * polygon[i][1] - polygon[i][0] * polygon[j][1];
  if (area < 0) std::reverse(polygon.begin(), polygon.end());
  auto cross = [](const std::array<double, 2>& a, const std::array<double, 2>& b, const std::array<double, 2>& c) {
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
  };
  size_t guard = polygon.size() * polygon.size() + 8;
  while (polygon.size() > 3 && guard--) {
    bool cut = false;
    const size_t n = polygon.size();
    for (size_t i = 0; i < n; ++i) {
      const auto& a = polygon[(i + n - 1) % n];
      const auto& b = polygon[i];
      const auto& c = polygon[(i + 1) % n];
      if (cross(a, b, c) <= 0) continue;
      bool empty = true;
      for (size_t k = 0; k < n && empty; ++k) {
        if (k == i || k == (i + n - 1) % n || k == (i + 1) % n) continue;
        const auto& p = polygon[k];
        empty = !(cross(a, b, p) >= 0 && cross(b, c, p) >= 0 && cross(c, a, p) >= 0);
      }
      if (!empty) continue;
      out.push_back({a, b, c});
      polygon.erase(polygon.begin() + (long)i);
      cut = true;
      break;
    }
    if (!cut) break;
  }
  if (polygon.size() == 3) out.push_back(polygon);
  return out;
}

void cubic_points(const double* p, double tolerance, std::vector<std::array<double, 2>>& out) {
  // p: x0 y0 x1 y1 x2 y2 x3 y3; pieces enough that each lies within tolerance of the curve.
  const double ax = p[0] - 2 * p[2] + p[4], ay = p[1] - 2 * p[3] + p[5];
  const double bx = p[2] - 2 * p[4] + p[6], by = p[3] - 2 * p[5] + p[7];
  const double reach = std::max(std::hypot(ax, ay), std::hypot(bx, by));
  int n = (int)std::ceil(std::sqrt(0.75 * reach / std::max(tolerance, 1e-12)));
  n = std::clamp(n, 1, 1024);
  for (int k = 1; k <= n; ++k) {
    const double t = (double)k / n, s = 1 - t;
    const double b0 = s * s * s, b1 = 3 * s * s * t, b2 = 3 * s * t * t, b3 = t * t * t;
    out.push_back({b0 * p[0] + b1 * p[2] + b2 * p[4] + b3 * p[6], b0 * p[1] + b1 * p[3] + b2 * p[5] + b3 * p[7]});
  }
}

}  // namespace

double length(V3 a) { return std::sqrt(a.x * a.x + a.y * a.y + a.z * a.z); }
V3 cross(V3 a, V3 b) { return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x}; }
V3 unit(V3 a) {
  const double l = length(a);
  return l > 0 ? a * (1 / l) : a;
}

V3 Mat::apply(V3 p) const {
  return {m[0][0] * p.x + m[0][1] * p.y + m[0][2] * p.z + m[0][3], m[1][0] * p.x + m[1][1] * p.y + m[1][2] * p.z + m[1][3],
          m[2][0] * p.x + m[2][1] * p.y + m[2][2] * p.z + m[2][3]};
}
V3 Mat::linear(V3 v) const {
  return {m[0][0] * v.x + m[0][1] * v.y + m[0][2] * v.z, m[1][0] * v.x + m[1][1] * v.y + m[1][2] * v.z,
          m[2][0] * v.x + m[2][1] * v.y + m[2][2] * v.z};
}
Mat Mat::operator*(const Mat& o) const {
  Mat r;
  for (int i = 0; i < 3; ++i) {
    for (int j = 0; j < 4; ++j) {
      double v = j == 3 ? m[i][3] : 0;
      for (int k = 0; k < 3; ++k) v += m[i][k] * o.m[k][j];
      r.m[i][j] = v;
    }
  }
  return r;
}
Mat Mat::translate(V3 t) {
  Mat r;
  r.m[0][3] = t.x;
  r.m[1][3] = t.y;
  r.m[2][3] = t.z;
  return r;
}
Mat Mat::scale(double sx, double sy, double sz) {
  Mat r;
  r.m[0][0] = sx;
  r.m[1][1] = sy;
  r.m[2][2] = sz;
  return r;
}
Mat Mat::rotate_z(double a) {
  Mat r;
  r.m[0][0] = std::cos(a);
  r.m[0][1] = -std::sin(a);
  r.m[1][0] = std::sin(a);
  r.m[1][1] = std::cos(a);
  return r;
}
Mat Mat::ocs(V3 n) {
  // The arbitrary axis algorithm (the DXF reference's): an extrusion direction's OCS, to the WCS.
  Mat r;
  if (!(std::isfinite(n.x) && std::isfinite(n.y) && std::isfinite(n.z)) || length(n) < 1e-12) return r;
  n = unit(n);
  if (std::fabs(n.x) < 1e-12 && std::fabs(n.y) < 1e-12) {
    if (n.z > 0) return r;
    r.m[0][0] = -1;  // (0, 0, -1): x mirrored
    r.m[2][2] = -1;
    return r;
  }
  V3 ax = std::fabs(n.x) < 1.0 / 64 && std::fabs(n.y) < 1.0 / 64 ? unit(cross({0, 1, 0}, n)) : unit(cross({0, 0, 1}, n));
  V3 ay = unit(cross(n, ax));
  const V3 cols[3] = {ax, ay, n};
  for (int j = 0; j < 3; ++j) {
    r.m[0][j] = cols[j].x;
    r.m[1][j] = cols[j].y;
    r.m[2][j] = cols[j].z;
  }
  return r;
}
bool Mat::finite() const {
  for (auto& row : m)
    for (double v : row)
      if (!std::isfinite(v)) return false;
  return true;
}

void Curve::append(const Curve& o) {
  if (o.pts.empty()) return;
  if (pts.empty()) {
    *this = o;
    closed = false;
    return;
  }
  V3 a = last(), b = o.pts.front();
  if (length(a - b) > 1e-9 * std::max(1.0, length(a))) line(b);
  size_t at = 1;
  for (char s : o.segs) {
    if (s == 'L') {
      line(o.pts[at]);
      at += 1;
    } else {
      cubic(o.pts[at], o.pts[at + 1], o.pts[at + 2]);
      at += 3;
    }
  }
}

void ellipse_arc(Curve& out, V3 centre, V3 major, V3 minor, double start, double sweep, bool first) {
  if (!std::isfinite(start) || !std::isfinite(sweep)) throw Unreadable("an arc's angles are no numbers");
  const int pieces = std::max(1, (int)std::ceil(std::fabs(sweep) / (PI / 2) - 1e-9));
  const double step = sweep / pieces;
  const double k = 4.0 / 3.0 * std::tan(step / 4);
  auto at = [&](double t) { return centre + major * std::cos(t) + minor * std::sin(t); };
  auto tangent = [&](double t) { return major * (-std::sin(t)) + minor * std::cos(t); };
  if (first) out.start(at(start));
  else if (out.pts.empty()) out.start(at(start));
  else out.line(at(start));
  for (int i = 0; i < pieces; ++i) {
    const double a = start + step * i, b = a + step;
    out.cubic(at(a) + tangent(a) * k, at(b) - tangent(b) * k, at(b));
  }
}

Curve bulged(const std::vector<V3>& points, const std::vector<double>& bulges, bool closed) {
  Curve out;
  if (points.empty()) return out;
  out.start(points[0]);
  const size_t n = points.size();
  for (size_t i = 0; i < (closed ? n : n - 1); ++i) {
    const V3 a = points[i], b = points[(i + 1) % n];
    const double bulge = i < bulges.size() ? bulges[i] : 0.0;
    const double chord = std::hypot(b.x - a.x, b.y - a.y);
    if (std::fabs(bulge) < 1e-12 || chord < 1e-12) {
      out.line(b);
      continue;
    }
    const double sweep = 4 * std::atan(bulge);
    const double radius = chord / (2 * std::sin(std::fabs(sweep) / 2));
    const V3 middle = (a + b) * 0.5;
    const V3 normal{-(b.y - a.y) / chord, (b.x - a.x) / chord, 0};
    const double offset = radius * std::cos(std::fabs(sweep) / 2) * (bulge > 0 ? 1 : -1);
    const V3 centre = middle + normal * offset;
    const double first = std::atan2(a.y - centre.y, a.x - centre.x);
    ellipse_arc(out, {centre.x, centre.y, a.z}, {radius, 0, 0}, {0, radius, 0}, first, sweep, false);
  }
  out.closed = closed;
  return out;
}

namespace {

// The natural cubic spline through points at chord-length parameters (0 to 1), as Béziers; where end tangents are
// given, its first derivative there the tangent at the fit polygon's length (ezdxf's fit_points_to_cad_cv).
Curve interpolated(std::vector<V3> fits, const V3* t0, const V3* t1) {
  std::vector<V3> pts;
  for (const V3& p : fits)
    if (pts.empty() || length(p - pts.back()) > 0) pts.push_back(p);
  Curve out;
  if (pts.size() < 2) return out;
  out.start(pts[0]);
  if (pts.size() == 2 && !(t0 && t1)) {
    out.line(pts[1]);
    return out;
  }
  const size_t n = pts.size() - 1;
  std::vector<double> h(n);
  double total = 0;
  for (size_t i = 0; i < n; ++i) total += h[i] = length(pts[i + 1] - pts[i]);
  for (double& v : h) v /= total;
  // Second derivatives M: a tridiagonal system per coordinate.
  std::vector<double> lower(n + 1, 0), diag(n + 1, 0), upper(n + 1, 0);
  std::vector<V3> right(n + 1);
  std::vector<V3> slope(n);
  for (size_t i = 0; i < n; ++i) slope[i] = (pts[i + 1] - pts[i]) * (1 / h[i]);
  for (size_t i = 1; i < n; ++i) {
    lower[i] = h[i - 1];
    diag[i] = 2 * (h[i - 1] + h[i]);
    upper[i] = h[i];
    right[i] = (slope[i] - slope[i - 1]) * 6;
  }
  bool tangents = t0 && t1 && length(*t0) > 0 && length(*t1) > 0;
  if (!tangents) {
    diag[0] = diag[n] = 1;
  } else {
    // In parameters of 0 to 1, its first derivative at each end: the tangent, as long as the fit polygon.
    const V3 s0 = unit(*t0) * total, s1 = unit(*t1) * total;
    diag[0] = 2 * h[0];
    upper[0] = h[0];
    right[0] = (slope[0] - s0) * 6;
    lower[n] = h[n - 1];
    diag[n] = 2 * h[n - 1];
    right[n] = (s1 - slope[n - 1]) * 6;
  }
  // Thomas' algorithm.
  std::vector<double> c(n + 1);
  std::vector<V3> d(n + 1);
  c[0] = upper[0] / diag[0];
  d[0] = right[0] * (1 / diag[0]);
  for (size_t i = 1; i <= n; ++i) {
    const double m = diag[i] - lower[i] * c[i - 1];
    c[i] = upper[i] / m;
    d[i] = (right[i] - d[i - 1] * lower[i]) * (1 / m);
  }
  std::vector<V3> M(n + 1);
  M[n] = d[n];
  for (size_t i = n; i-- > 0;) M[i] = d[i] - M[i + 1] * c[i];
  for (size_t i = 0; i < n; ++i) {
    const double hi = h[i];
    const V3 start = slope[i] - (M[i] * 2 + M[i + 1]) * (hi / 6);
    const V3 end = slope[i] + (M[i] + M[i + 1] * 2) * (hi / 6);
    out.cubic(pts[i] + start * (hi / 3), pts[i + 1] - end * (hi / 3), pts[i + 1]);
  }
  return out;
}

}  // namespace

Curve spline(int degree, const std::vector<double>& knots, const std::vector<V3>& controls,
             const std::vector<double>& weights, const std::vector<V3>& fits, const V3* start_tangent,
             const V3* end_tangent, bool closed, std::string& why) {
  Curve out;
  if (controls.size() >= 2 && degree >= 1 && degree <= 25 && knots.size() == controls.size() + degree + 1) {
    std::vector<double> unique;
    std::vector<int> mults;
    const double span = std::max(1e-12, std::fabs(knots.back() - knots.front()));
    for (double k : knots) {
      if (!std::isfinite(k)) { why = "a knot is no number"; return out; }
      if (!unique.empty() && std::fabs(k - unique.back()) <= 1e-12 * span) ++mults.back();
      else { unique.push_back(k); mults.push_back(1); }
    }
    bool rational = weights.size() == controls.size();
    if (rational) {
      rational = false;
      for (double w : weights) {
        if (!(w > 0) || !std::isfinite(w)) { why = "a weight is not positive"; return out; }
        if (std::fabs(w - 1) > 1e-12) rational = true;
      }
    }
    try {
      NCollection_Array1<gp_Pnt> poles(1, (int)controls.size());
      for (size_t i = 0; i < controls.size(); ++i) poles.SetValue((int)i + 1, gp_Pnt(controls[i].x, controls[i].y, controls[i].z));
      NCollection_Array1<double> ks(1, (int)unique.size());
      NCollection_Array1<int> ms(1, (int)mults.size());
      for (size_t i = 0; i < unique.size(); ++i) {
        ks.SetValue((int)i + 1, unique[i]);
        ms.SetValue((int)i + 1, std::min(mults[i], degree + 1));
      }
      // Interior knots past the degree's multiplicity are clamped there: a curve with breaks is drawn with them.
      occ::handle<Geom_BSplineCurve> curve;
      if (rational) {
        NCollection_Array1<double> ws(1, (int)weights.size());
        for (size_t i = 0; i < weights.size(); ++i) ws.SetValue((int)i + 1, weights[i]);
        curve = new Geom_BSplineCurve(poles, ws, ks, ms, degree);
      } else {
        curve = new Geom_BSplineCurve(poles, ks, ms, degree);
      }
      GeomConvert_BSplineCurveToBezierCurve pieces(curve);
      for (int a = 1; a <= pieces.NbArcs(); ++a) {
        occ::handle<Geom_BezierCurve> bz = pieces.Arc(a);
        const int np = bz->NbPoles();
        auto pole = [&](int i) {
          gp_Pnt p = bz->Pole(i);
          return V3{p.X(), p.Y(), p.Z()};
        };
        if (out.pts.empty()) out.start(pole(1));
        if (!bz->IsRational() && np == 2) {
          out.line(pole(2));
        } else if (!bz->IsRational() && np == 3) {
          const V3 p0 = pole(1), p1 = pole(2), p2 = pole(3);
          out.cubic(p0 + (p1 - p0) * (2.0 / 3), p2 + (p1 - p2) * (2.0 / 3), p2);
        } else if (!bz->IsRational() && np == 4) {
          out.cubic(pole(2), pole(3), pole(4));
        } else {
          // Rational, or of a degree past 3: cubic pieces through its points with its derivatives there (Hermite),
          // within far less than a drawing's tolerance of it.
          const int pieces = 4 * std::max(1, bz->Degree());
          const double u0 = bz->FirstParameter(), u1 = bz->LastParameter(), du = (u1 - u0) / pieces;
          for (int s = 0; s < pieces; ++s) {
            gp_Pnt a, b;
            gp_Vec da, db;
            bz->D1(u0 + du * s, a, da);
            bz->D1(u0 + du * (s + 1), b, db);
            out.cubic({a.X() + da.X() * du / 3, a.Y() + da.Y() * du / 3, a.Z() + da.Z() * du / 3},
                      {b.X() - db.X() * du / 3, b.Y() - db.Y() * du / 3, b.Z() - db.Z() * du / 3}, {b.X(), b.Y(), b.Z()});
          }
        }
      }
      out.closed = false;
      (void)closed;
      return out;
    } catch (const Standard_Failure& failure) {
      if (fits.size() < 2) {
        why = "its knots, degree and control points make no B-spline";
        return Curve();
      }
    }
  }
  if (fits.size() >= 2) return interpolated(fits, start_tangent, end_tangent);
  if (controls.size() >= 2) {
    // No knots that fit: the control polygon stands in, as the stills drew it, and it is counted by the caller.
    why = "its knots do not fit its control points";
    return Curve();
  }
  why = "it has neither control points nor fit points";
  return out;
}

std::vector<std::vector<std::array<double, 2>>> flatten_parts(const Path& path, double tolerance) {
  std::vector<std::vector<std::array<double, 2>>> parts;
  size_t at = 0;
  for (char op : path.ops) {
    switch (op) {
      case 'M':
        parts.push_back({{path.pts[at], path.pts[at + 1]}});
        at += 2;
        break;
      case 'L':
        if (parts.empty()) parts.push_back({});
        parts.back().push_back({path.pts[at], path.pts[at + 1]});
        at += 2;
        break;
      case 'C': {
        if (parts.empty() || parts.back().empty()) { at += 6; break; }
        double p[8] = {parts.back().back()[0], parts.back().back()[1], path.pts[at], path.pts[at + 1],
                       path.pts[at + 2], path.pts[at + 3], path.pts[at + 4], path.pts[at + 5]};
        cubic_points(p, tolerance, parts.back());
        at += 6;
        break;
      }
      case 'Z':
        if (!parts.empty() && parts.back().size() > 1) parts.back().push_back(parts.back().front());
        break;
    }
  }
  return parts;
}

std::vector<std::array<double, 2>> flatten(const Path& path, double tolerance) {
  std::vector<std::array<double, 2>> out;
  for (auto& part : flatten_parts(path, tolerance)) out.insert(out.end(), part.begin(), part.end());
  return out;
}

// --- the sink ---------------------------------------------------------------------------------------------------

void Drawer::room(double n) {
  if (!(expanded + n <= (double)MAX_EXPANDED))
    throw Refused("its blocks draw more than " + std::to_string(MAX_EXPANDED) + " entities: refused, not grown into");
}

namespace {
void sane(double v) {
  if (!std::isfinite(v) || std::fabs(v) > ABSURD)
    throw Refused("it draws a coordinate that is no finite number or past 1e12 drawing units: damaged, refused");
}
}  // namespace

Path Drawer::place(const Curve& curve, const Mat& m) const {
  Path out;
  if (curve.pts.empty()) return out;
  auto put = [&](V3 p) {
    V3 w = m.apply(p);
    sane(w.x);
    sane(w.y);
    out.pts.push_back(w.x);
    out.pts.push_back(w.y);
  };
  out.ops.push_back('M');
  put(curve.pts[0]);
  size_t at = 1;
  for (char s : curve.segs) {
    out.ops.push_back(s);
    if (s == 'L') {
      put(curve.pts[at]);
      at += 1;
    } else {
      put(curve.pts[at]);
      put(curve.pts[at + 1]);
      put(curve.pts[at + 2]);
      at += 3;
    }
  }
  if (curve.closed) out.ops.push_back('Z');
  return out;
}

void Drawer::lines(const Context& c, const Pen& pen, std::vector<double>& segments) {
  for (const Clip& clip : c.clips) {
    std::vector<double> kept;
    for (size_t i = 0; i + 3 < segments.size(); i += 4)
      clip_segment(clip.polygon, segments[i], segments[i + 1], segments[i + 2], segments[i + 3], kept);
    segments.swap(kept);
  }
  if (segments.empty()) return;
  coordinates += segments.size();
  if (coordinates > MAX_COORDINATES)
    throw Refused("it draws more than " + std::to_string(MAX_COORDINATES) + " coordinates: refused, not grown into");
  Primitive p{Primitive::LINES};
  p.layer = pen.layer;
  p.entity = c.top;
  p.color = pen.color;
  p.nums = std::move(segments);
  primitives.push_back(std::move(p));
}

void Drawer::stroke(const Context& c, const Pen& pen, const Curve& curve, const Mat& m, bool line_entity) {
  if (curve.pts.size() < 2) return;
  stroke(c, pen, place(curve, m), line_entity);
}

void Drawer::stroke(const Context& c, const Pen& pen, const Path& path, bool line_entity) {
  if (path.ops.size() < 2) return;
  if (!pen.pattern.empty() || !c.clips.empty()) {
    std::vector<double> segments;
    for (auto& part : flatten_parts(path, flatness)) {
      if (part.size() < 2) continue;
      if (!pen.pattern.empty()) {
        dash(part, pen.pattern, segments);
        if (segments.size() > MAX_COORDINATES)
          throw Refused("its dashes draw more than " + std::to_string(MAX_COORDINATES) + " coordinates: refused");
      } else {
        for (size_t k = 1; k < part.size(); ++k)
          segments.insert(segments.end(), {part[k - 1][0], part[k - 1][1], part[k][0], part[k][1]});
      }
    }
    lines(c, pen, segments);
    return;
  }
  if (line_entity && path.ops.size() == 2 && path.ops[1] == 'L') {
    std::vector<double> segment(path.pts.begin(), path.pts.end());
    lines(c, pen, segment);
    return;
  }
  coordinates += path.pts.size();
  if (coordinates > MAX_COORDINATES)
    throw Refused("it draws more than " + std::to_string(MAX_COORDINATES) + " coordinates: refused, not grown into");
  Primitive p{Primitive::PATH};
  p.layer = pen.layer;
  p.entity = c.top;
  p.color = pen.color;
  p.paths.push_back(path);
  primitives.push_back(std::move(p));
}

void Drawer::fill(const Context& c, const Pen& pen, const std::vector<Path>& rings, bool polygon) {
  std::vector<Path> shown = rings;
  if (!c.clips.empty()) {
    // Each ring cut to each boundary: to a convex one at once (Sutherland-Hodgman), to one that is not by each of
    // its triangles in turn, the pieces filled together (they meet only along their edges).
    std::vector<std::vector<std::array<double, 2>>> pieces;
    for (const Path& ring : rings) pieces.push_back(flatten(ring, flatness));
    for (const Clip& clip : c.clips) {
      std::vector<std::vector<std::array<double, 2>>> regions;
      if (clip.convex) regions.push_back(clip.polygon);
      else regions = triangles(clip.polygon);
      std::vector<std::vector<std::array<double, 2>>> cut;
      for (const auto& region : regions)
        for (const auto& piece : pieces) {
          auto kept = clip_ring(piece, region);
          if (kept.size() >= 3) cut.push_back(std::move(kept));
        }
      pieces = std::move(cut);
    }
    shown.clear();
    for (const auto& pts : pieces) {
      Path p;
      p.move(pts[0][0], pts[0][1]);
      for (size_t k = 1; k < pts.size(); ++k) p.line(pts[k][0], pts[k][1]);
      p.close();
      shown.push_back(p);
    }
    polygon = false;
    if (shown.empty()) return;
  }
  size_t numbers = 0;
  for (const Path& r : shown) numbers += r.pts.size();
  coordinates += numbers;
  if (coordinates > MAX_COORDINATES)
    throw Refused("it draws more than " + std::to_string(MAX_COORDINATES) + " coordinates: refused, not grown into");
  Primitive p{polygon ? Primitive::FILLED_POLYGON : Primitive::FILLED_PATHS};
  p.layer = pen.layer;
  p.entity = c.top;
  p.color = pen.color;
  if (polygon) p.nums = shown[0].pts;
  else p.paths = std::move(shown);
  primitives.push_back(std::move(p));
}

void Drawer::point(const Context& c, const Pen& pen, V3 w) {
  sane(w.x);
  sane(w.y);
  for (const Clip& clip : c.clips)
    if (!inside(clip.polygon, w.x, w.y)) return;
  coordinates += 2;
  Primitive p{Primitive::POINT};
  p.layer = pen.layer;
  p.entity = c.top;
  p.color = pen.color;
  p.nums = {w.x, w.y};
  primitives.push_back(std::move(p));
}

void Drawer::text(const Context& c, const Pen& pen, const std::string& text, const Font& font, double height,
                  double width, const double t[6]) {
  for (int k = 0; k < 6; ++k) sane(t[k]);
  sane(height);
  sane(width);
  if (!c.clips.empty()) {
    // A string is kept whole inside every boundary, left out wholly outside one; one a boundary cuts through cannot
    // be cut (glyphs are the page's to draw), so it is left out and counted.
    const double descender = 0.2853 * height;
    const double corners[4][2] = {{0, -descender}, {width, -descender}, {width, height}, {0, height}};
    for (const Clip& clip : c.clips) {
      int in = 0;
      std::vector<std::array<double, 2>> box;
      for (auto& q : corners) {
        const double x = t[0] * q[0] + t[2] * q[1] + t[4], y = t[1] * q[0] + t[3] * q[1] + t[5];
        box.push_back({x, y});
        in += inside(clip.polygon, x, y);
      }
      if (in == 4) {
        bool vertex_in = false;
        for (auto& v : clip.polygon) vertex_in = vertex_in || inside(box, v[0], v[1]);
        if (!vertex_in) continue;
      }
      bool any = in > 0;
      for (auto& v : clip.polygon) any = any || inside(box, v[0], v[1]);
      if (any) count("TEXT cut by an XCLIP boundary");
      return;
    }
  }
  size_t index = 0;
  while (index < fonts.size() && (fonts[index] < font || font < fonts[index])) ++index;
  if (index == fonts.size()) fonts.push_back(font);
  coordinates += 6;
  Primitive p{Primitive::TEXT};
  p.layer = pen.layer;
  p.entity = c.top;
  p.color = pen.color;
  p.text = text;
  p.font = (int)index;
  p.height = height;
  p.width = width;
  for (int k = 0; k < 6; ++k) p.transform[k] = t[k];
  primitives.push_back(std::move(p));
}

// --- the curve entities --------------------------------------------------------------------------------------------

namespace {
V3 point_of(const Entity& e, int code, V3 fallback = {}) {
  return {e.num(code, fallback.x), e.num(code + 10, fallback.y), e.num(code + 20, fallback.z)};
}
V3 extrusion_of(const Entity& e) { return {e.num(210, 0), e.num(220, 0), e.num(230, 1)}; }

double radians(double degrees) { return degrees * PI / 180; }

// An angle's sweep from start to end, counter-clockwise, a whole turn for equal ends.
double sweep_of(double start, double end) {
  double s = std::fmod(end - start, 2 * PI);
  if (s < 0) s += 2 * PI;
  return s < 1e-12 ? 2 * PI : s;
}
// A polyline with widths: each segment a filled band (a straight one a quad, a bulged one its arc's ring between
// the widths), one of no width a stroke, as ezdxf fills them. False where no segment has a width.
bool wide(Drawer& d, const Context& c, const Pen& pen, const std::vector<V3>& points, const std::vector<double>& bulges,
          const std::vector<double>& starts, const std::vector<double>& ends, bool closed, const Mat& m) {
  bool any = false;
  for (size_t i = 0; i < starts.size(); ++i) any = any || starts[i] != 0 || ends[i] != 0;
  if (!any) return false;
  const size_t n = points.size();
  for (size_t i = 0; i < (closed ? n : n - 1); ++i) {
    const V3 a = points[i], b = points[(i + 1) % n];
    const double w0 = std::fabs(starts[i]), w1 = std::fabs(ends[i]), bulge = bulges[i];
    const double chord = std::hypot(b.x - a.x, b.y - a.y);
    if (chord < 1e-12) continue;
    if (w0 == 0 && w1 == 0) {
      Curve seg = bulged({a, b}, {bulge}, false);
      d.stroke(c, pen, seg, m);
      continue;
    }
    Curve ring;
    if (std::fabs(bulge) < 1e-12) {
      const V3 nrm{-(b.y - a.y) / chord, (b.x - a.x) / chord, 0};
      ring.start(a + nrm * (w0 / 2));
      ring.line(b + nrm * (w1 / 2));
      ring.line(b - nrm * (w1 / 2));
      ring.line(a - nrm * (w0 / 2));
    } else {
      const double sweep = 4 * std::atan(bulge);
      const double radius = chord / (2 * std::sin(std::fabs(sweep) / 2));
      const V3 middle = (a + b) * 0.5;
      const V3 normal{-(b.y - a.y) / chord, (b.x - a.x) / chord, 0};
      const V3 centre = middle + normal * (radius * std::cos(std::fabs(sweep) / 2) * (bulge > 0 ? 1 : -1));
      const double first = std::atan2(a.y - centre.y, a.x - centre.x);
      const int steps = std::max(8, (int)std::ceil(std::fabs(sweep) / (2 * PI) * 64));
      std::vector<V3> outer, inner;
      for (int s = 0; s <= steps; ++s) {
        const double t = (double)s / steps, angle = first + sweep * t, w = w0 + (w1 - w0) * t;
        const V3 r{std::cos(angle), std::sin(angle), 0};
        outer.push_back(V3{centre.x, centre.y, a.z} + r * (radius + w / 2));
        inner.push_back(V3{centre.x, centre.y, a.z} + r * std::max(0.0, radius - w / 2));
      }
      ring.start(outer[0]);
      for (size_t k = 1; k < outer.size(); ++k) ring.line(outer[k]);
      for (size_t k = inner.size(); k-- > 0;) ring.line(inner[k]);
    }
    ring.closed = true;
    d.fill(c, pen, {d.place(ring, m)}, true);
  }
  return true;
}

}  // namespace

void draw_curves(Drawer& d, const Entity& e, const Context& c, const Pen& pen) {
  const std::string& k = e.kind;
  const Mat ocs = c.place * Mat::ocs(extrusion_of(e));
  if (k == "LINE") {
    Curve line;
    line.start(point_of(e, 10));
    line.line(point_of(e, 11));
    d.stroke(c, pen, line, c.place, true);
  } else if (k == "CIRCLE" || k == "ARC") {
    const V3 centre = point_of(e, 10);
    const double r = e.num(40, 0);
    if (!(r > 0)) {
      d.count(k + " of no radius");
      return;
    }
    Curve curve;
    double start = 0, sweep = 2 * PI;
    if (k == "ARC") {
      start = radians(e.num(50, 0));
      sweep = sweep_of(start, radians(e.num(51, 360)));
    }
    ellipse_arc(curve, centre, {r, 0, 0}, {0, r, 0}, start, sweep, true);
    curve.closed = k == "CIRCLE";
    d.stroke(c, pen, curve, ocs);
  } else if (k == "ELLIPSE") {
    // In the WCS: its centre, its major axis (from the centre), the ratio of its minor to it, its parameters.
    const V3 centre = point_of(e, 10), major = point_of(e, 11);
    const double ratio = e.num(40, 1);
    const V3 normal = unit(extrusion_of(e));
    const V3 minor = cross(normal, major) * ratio;
    if (length(major) < 1e-12 || !(std::fabs(ratio) > 1e-12)) {
      d.count("ELLIPSE of no extent");
      return;
    }
    double start = e.num(41, 0), end = e.num(42, 2 * PI);
    double sweep = sweep_of(start, end);
    Curve curve;
    ellipse_arc(curve, centre, major, minor, start, sweep, true);
    curve.closed = std::fabs(sweep - 2 * PI) < 1e-9;
    d.stroke(c, pen, curve, c.place);
  } else if (k == "LWPOLYLINE") {
    std::vector<V3> points;
    std::vector<double> bulges, starts, ends;
    const double elevation = e.num(38, 0), constant = e.num(43, 0);
    for (size_t i = 0; i < e.count; ++i) {
      const Tag& t = e.tags[i];
      if (t.code == 10) {
        points.push_back({number(t.value, "LWPOLYLINE's code 10"), 0, elevation});
        bulges.push_back(0);
        starts.push_back(constant);
        ends.push_back(constant);
      } else if (t.code == 20 && !points.empty()) {
        points.back().y = number(t.value, "LWPOLYLINE's code 20");
      } else if (t.code == 42 && !bulges.empty()) {
        bulges.back() = number(t.value, "LWPOLYLINE's code 42");
      } else if (t.code == 40 && !starts.empty()) {
        starts.back() = number(t.value, "LWPOLYLINE's code 40");
      } else if (t.code == 41 && !ends.empty()) {
        ends.back() = number(t.value, "LWPOLYLINE's code 41");
      }
    }
    if (points.size() < 2) return;
    const bool closed = (e.integer(70, 0) & 1) != 0;
    if (!wide(d, c, pen, points, bulges, starts, ends, closed, ocs))
      d.stroke(c, pen, bulged(points, bulges, closed), ocs);
  } else if (k == "POLYLINE") {
    const long flags = e.integer(70, 0);
    if (flags & 64) {  // a polyface mesh: its faces' edges, seen from above
      std::vector<V3> vertices;
      Curve edges;
      for (const Entity& v : e.children) {
        const long vf = v.integer(70, 0);
        if ((vf & 128) && !(vf & 64)) {
          std::vector<long> idx;
          for (int code : {71, 72, 73, 74}) {
            long i = v.integer(code, 0);
            if (i) idx.push_back(i);
          }
          for (size_t a = 0; a < idx.size(); ++a) {
            long i = idx[a], j = idx[(a + 1) % idx.size()];
            if (i < 0) continue;  // an invisible edge
            size_t pi = (size_t)std::labs(i) - 1, pj = (size_t)std::labs(j) - 1;
            if (pi >= vertices.size() || pj >= vertices.size()) continue;
            Curve edge;
            edge.start(vertices[pi]);
            edge.line(vertices[pj]);
            d.stroke(c, pen, edge, c.place);
          }
        } else {
          vertices.push_back(point_of(v, 10));
        }
      }
      return;
    }
    if (flags & 16) {  // a polygon mesh: M by N vertices
      const long m = e.integer(71, 0), n = e.integer(72, 0);
      std::vector<V3> vertices;
      for (const Entity& v : e.children) vertices.push_back(point_of(v, 10));
      if (m < 1 || n < 1 || (size_t)(m * n) > vertices.size()) return;
      for (long i = 0; i < m; ++i) {
        Curve row;
        row.start(vertices[i * n]);
        for (long j = 1; j < n; ++j) row.line(vertices[i * n + j]);
        if (flags & 32) row.line(vertices[i * n]);
        d.stroke(c, pen, row, c.place);
      }
      for (long j = 0; j < n; ++j) {
        Curve column;
        column.start(vertices[j]);
        for (long i = 1; i < m; ++i) column.line(vertices[i * n + j]);
        if (flags & 1) column.line(vertices[j]);
        d.stroke(c, pen, column, c.place);
      }
      return;
    }
    std::vector<V3> points;
    std::vector<double> bulges, starts, ends;
    const bool three_d = (flags & 8) != 0;
    const double elevation = e.num(30, 0), start_width = e.num(40, 0), end_width = e.num(41, 0);
    for (const Entity& v : e.children) {
      if (v.integer(70, 0) & 16) continue;  // a spline frame's control point
      points.push_back({v.num(10, 0), v.num(20, 0), three_d ? v.num(30, 0) : elevation});
      bulges.push_back(three_d ? 0 : v.num(42, 0));
      starts.push_back(three_d ? 0 : v.num(40, start_width));
      ends.push_back(three_d ? 0 : v.num(41, end_width));
    }
    if (points.size() < 2) return;
    const bool closed = (flags & 1) != 0;
    if (three_d || !wide(d, c, pen, points, bulges, starts, ends, closed, ocs))
      d.stroke(c, pen, bulged(points, bulges, closed), three_d ? c.place : ocs);
  } else if (k == "SPLINE") {
    const long flags = e.integer(70, 0);
    std::vector<V3> controls, fits;
    for (size_t i = 0; i < e.count; ++i) {
      const Tag& t = e.tags[i];
      if (t.code == 10) controls.push_back({number(t.value, "SPLINE's code 10"), 0, 0});
      else if (t.code == 20 && !controls.empty()) controls.back().y = number(t.value, "SPLINE's code 20");
      else if (t.code == 30 && !controls.empty()) controls.back().z = number(t.value, "SPLINE's code 30");
      else if (t.code == 11) fits.push_back({number(t.value, "SPLINE's code 11"), 0, 0});
      else if (t.code == 21 && !fits.empty()) fits.back().y = number(t.value, "SPLINE's code 21");
      else if (t.code == 31 && !fits.empty()) fits.back().z = number(t.value, "SPLINE's code 31");
    }
    V3 t0 = point_of(e, 12), t1 = point_of(e, 13);
    const bool tangents = e.has(12) && e.has(13);
    std::string why;
    Curve curve = spline((int)e.integer(71, 3), e.nums(40), controls, e.nums(41), fits, tangents ? &t0 : nullptr,
                         tangents ? &t1 : nullptr, (flags & 1) != 0, why);
    if (curve.pts.size() < 2) {
      d.count("SPLINE (" + (why.empty() ? std::string("degenerate") : why) + ")");
      return;
    }
    d.stroke(c, pen, curve, c.place);
  } else if (k == "SOLID" || k == "TRACE" || k == "3DFACE") {
    V3 p[4] = {point_of(e, 10), point_of(e, 11), point_of(e, 12), e.has(13) ? point_of(e, 13) : point_of(e, 12)};
    if (k == "3DFACE") {  // a face seen from above: its visible edges
      const long hidden = e.integer(70, 0);
      for (int i = 0; i < 4; ++i) {
        if (hidden & (1 << i)) continue;
        Curve edge;
        edge.start(p[i]);
        edge.line(p[(i + 1) % 4]);
        if (length(p[i] - p[(i + 1) % 4]) > 0) d.stroke(c, pen, edge, c.place);
      }
      return;
    }
    // A SOLID's corners are in Z order: 1, 2, 4, 3 around.
    Curve ring;
    ring.start(p[0]);
    ring.line(p[1]);
    ring.line(p[3]);
    if (length(p[3] - p[2]) > 0) ring.line(p[2]);
    ring.closed = true;
    d.fill(c, pen, {d.place(ring, ocs)}, true);
  } else if (k == "POINT") {
    // A point on the layer of dimensions' definition points is not drawn, as a CAD program plots it not.
    std::string lower = pen.layer;
    for (char& ch : lower) ch = (char)std::tolower((unsigned char)ch);
    if (lower == "defpoints") return;
    V3 w = c.place.apply(point_of(e, 10));
    d.point(c, pen, w);
  } else if (k == "RAY" || k == "XLINE") {
    // An infinite line drawn a finite length from its point, as ezdxf draws it (its infinite_line_length): a RAY 20
    // drawing units on from it, an XLINE 10 each way.
    const V3 base = point_of(e, 10), direction = unit(point_of(e, 11));
    if (length(direction) < 1e-12) return;
    const double reach = k == "XLINE" ? 10 : 20;
    Curve line;
    line.start(k == "XLINE" ? base - direction * reach : base);
    line.line(base + direction * reach);
    d.stroke(c, pen, line, c.place, true);
  } else if (k == "MESH") {
    // Its faces' edges, seen from above (no subdivision).
    std::vector<V3> vertices;
    size_t i = 0;
    for (; i < e.count; ++i)
      if (e.tags[i].code == 92) break;
    long nv = i < e.count ? std::atol(e.tags[i].value.c_str()) : 0;
    for (++i; i < e.count; ++i) {
      const int code = e.tags[i].code;
      if (code == 10) {
        if ((long)vertices.size() == nv) break;
        vertices.push_back({number(e.tags[i].value, "MESH's code 10"), 0, 0});
      } else if (code == 20 && !vertices.empty()) {
        vertices.back().y = number(e.tags[i].value, "MESH's code 20");
      } else if (code == 30 && !vertices.empty()) {
        vertices.back().z = number(e.tags[i].value, "MESH's code 30");
      } else {
        break;
      }
    }
    for (; i < e.count && e.tags[i].code != 93; ++i) {}
    long left = i < e.count ? std::atol(e.tags[i].value.c_str()) : 0;
    ++i;
    while (left > 0 && i < e.count && e.tags[i].code == 90) {
      long n = std::atol(e.tags[i].value.c_str());
      ++i;
      --left;
      std::vector<long> face;
      for (long k2 = 0; k2 < n && i < e.count && e.tags[i].code == 90; ++k2, ++i, --left)
        face.push_back(std::atol(e.tags[i].value.c_str()));
      if (face.size() < 2) continue;
      Curve ring;
      bool ok = true;
      for (size_t a = 0; a < face.size(); ++a) {
        if (face[a] < 0 || (size_t)face[a] >= vertices.size()) { ok = false; break; }
        if (a == 0) ring.start(vertices[face[a]]); else ring.line(vertices[face[a]]);
      }
      if (!ok) continue;
      ring.closed = true;
      d.stroke(c, pen, ring, c.place);
    }
  } else if (k == "IMAGE") {
    // Its frame, as ezdxf draws it (pixel corner vectors from its insertion point, half a pixel out): the picture
    // itself is no part of the file.
    const V3 origin = point_of(e, 10), u = point_of(e, 11), v = point_of(e, 12), size = point_of(e, 13, {1, 1, 0});
    const V3 o = origin - u * 0.5 - v * 0.5;
    Curve frame;
    frame.start(o);
    frame.line(o + u * size.x);
    frame.line(o + u * size.x + v * size.y);
    frame.line(o + v * size.y);
    frame.closed = true;
    d.stroke(c, pen, frame, c.place);
    d.count("IMAGE (its frame drawn, not its picture)");
  }
}

}  // namespace vc::dxf
