// canonical.cpp: the canonical form of a part's shape bytes.
//
// The kernel's reader does not hold a rotation or a direction as its file gives it: it makes each again (a
// location's matrix is scaled and made orthogonal, gp_Trsf::SetValues; a direction is divided by its length, an axis
// system built of two of its three), so what it writes back differs from what it read in the last bits, at every
// read, and for some values never comes to rest. The canonical form is unmoved by that: each such number is re-made
// here from a value snapped to a grid 2^-40 wide, far coarser than the reader's noise (about 1e-16) and far finer
// than anything a part is built to.
//
// - A rotation (a location's 3x3; an axis system's X, N^X and N as columns): one of four charts, the identity or a
//   half turn about x, y or z, the first whose rotation after it is far from a half turn; that rotation's Rodrigues
//   vector (its axis times the tangent of half its angle) snapped to the grid; the matrix made again of the snapped
//   vector. A rotation whose entries are 0 and 1 and -1, and one about x, y or z, come back bit for bit.
// - A direction: the first of z, x, y that is large; the other two over it, snapped; the unit vector made again.
// - A 2D direction likewise; a 2D axis system is its X made so and its Y a quarter turn from it, on its side.
// - A mirrored location (its determinant -1 within 1e-9) is minus one times a rotation: that rotation re-made, and
//   negated. A reader makes a mirror again as it makes a rotation, its scale -1 found by a cube root whose last bit
//   may differ between C libraries, and the form snaps whatever it found back to the one value.
// - A location that is neither (scaled or sheared: its determinant not 1 or -1 within 1e-9) is left as it is. A
//   reader makes its scale again by that cube root, so a shape placed so may be written with other last bits on
//   another machine's read. The kernel's operations make none (a scale or a mirror asked of a shape makes its
//   geometry anew, BRepBuilderAPI_Transform): only a location built by hand of a scaled transformation places one.
// - A value that would be written is written + 0.0, so no zero is negative.
// - A group the arithmetic does not define -- no component reaches its chart, a division by zero, a quotient to snap
//   that is no finite number -- or of which a re-made number would not be finite is left as its bytes are. Honest
//   shape bytes hold none; bytes made to hold one get no number here that differs from one machine to the next.
//
// The arithmetic is IEEE 754 double +, -, *, / and square root alone, each rounded once, in the order written here
// (the parentheses are part of the form): no library function whose last bit differs between C libraries, no fused
// multiply-add, no reordering. Every machine makes the same bytes, and every build is held to them by the vectors of
// tests/python/packages/libcad/fixtures/canonical.json. The builds compile with contraction off (scripts/flags.sh); the
// lines below keep it off in this file where a build's flags say nothing or let a pragma decide, and refuse a build
// whose arithmetic is not IEEE's. Clang's -ffp-contract=fast overrides its pragmas: only the vectors catch that build.
#if defined(__clang__)
#pragma STDC FP_CONTRACT OFF
#elif defined(__GNUC__)
#pragma GCC optimize("fp-contract=off")
#elif defined(_MSC_VER)
#pragma fp_contract(off)
#pragma float_control(precise, on)
#endif
#if defined(__FAST_MATH__)
#error "the canonical form is exact IEEE arithmetic: it is not built with -ffast-math"
#endif
#if defined(__FLT_EVAL_METHOD__) && __FLT_EVAL_METHOD__ != 0
#error "the canonical form is IEEE double arithmetic, each operation rounded to double"
#endif

#include "canonical.hpp"

#include <cmath>
#include <cstdint>
#include <cstring>
#include <stdexcept>

namespace cad {

namespace {

// The grid: 2^-40 in a rotation's Rodrigues vector and in a direction's slopes.
const double SCALE = 1099511627776.0;
// The charts' thresholds, no round angle's: 4 * 0.4567891234^2, 0.5432109876 and 0.6543210987, each the double said.
const double ROTATION_CHART = 0x1.ab53fef4ba925p-1;
const double DIRECTION_CHART = 0x1.161fc02523c4ep-1;
const double DIRECTION_2D_CHART = 0x1.4f032ccfffa2bp-1;

// The nearest whole number, a half to the even one, never a negative zero.
double nearest(double x) {
  if (!(std::fabs(x) < 4503599627370496.0)) return x;  // 2^52 and past: whole already
  const double below = std::floor(x), over = x - below;
  double whole = below;
  if (over > 0.5 || (over == 0.5 && std::fmod(below, 2.0) != 0.0)) whole = below + 1.0;
  return whole + 0.0;
}

// `quotient` on the grid; false where it is no finite number to snap.
bool snapped(double quotient, double& out) {
  const double scaled = quotient * SCALE;
  if (!std::isfinite(scaled)) return false;
  out = nearest(scaled) / SCALE;
  return true;
}

// A rotation's rows (r[0..2] the first) re-made; false where the form does not define it.
bool rotation(const double r[9], double out[9]) {
  double a = r[0], b = r[1], c = r[2], d = r[3], e = r[4], f = r[5], g = r[6], h = r[7], i = r[8];
  double sx, sy, sz;
  if (((1.0 + a) + e) + i >= ROTATION_CHART) {
    sx = 1.0, sy = 1.0, sz = 1.0;
  } else if (((1.0 + a) - e) - i >= ROTATION_CHART) {
    sx = 1.0, sy = -1.0, sz = -1.0;
  } else if (((1.0 - a) + e) - i >= ROTATION_CHART) {
    sx = -1.0, sy = 1.0, sz = -1.0;
  } else {
    sx = -1.0, sy = -1.0, sz = 1.0;
  }
  a = sx * a, b = sx * b, c = sx * c;
  d = sy * d, e = sy * e, f = sy * f;
  g = sz * g, h = sz * h, i = sz * i;
  const double t = ((1.0 + a) + e) + i;
  if (t == 0.0) return false;
  double gx, gy, gz;
  if (!snapped((h - f) / t, gx) || !snapped((c - g) / t, gy) || !snapped((d - b) / t, gz)) return false;
  const double xx = gx * gx, yy = gy * gy, zz = gz * gz;
  const double den = 1.0 + ((xx + yy) + zz);
  const double rows[9] = {((1.0 + xx) - yy) - zz,         (2.0 * gx) * gy - 2.0 * gz, (2.0 * gx) * gz + 2.0 * gy,
                          (2.0 * gx) * gy + 2.0 * gz,     ((1.0 + yy) - xx) - zz,     (2.0 * gy) * gz - 2.0 * gx,
                          (2.0 * gx) * gz - 2.0 * gy,     (2.0 * gy) * gz + 2.0 * gx, ((1.0 + zz) - xx) - yy};
  const double signs[3] = {sx, sy, sz};
  for (int at = 0; at < 9; ++at) out[at] = (signs[at / 3] * rows[at]) / den;
  return true;
}

bool direction(const double v[3], double out[3]) {
  int k;
  if (std::fabs(v[2]) >= DIRECTION_CHART) {
    k = 2;
  } else if (std::fabs(v[0]) >= DIRECTION_CHART) {
    k = 0;
  } else if (std::fabs(v[1]) >= DIRECTION_CHART) {
    k = 1;
  } else {
    return false;
  }
  const int i = (k + 1) % 3, j = (k + 2) % 3;
  double u, w;
  if (!snapped(v[i] / v[k], u) || !snapped(v[j] / v[k], w)) return false;
  const double n = std::sqrt((1.0 + u * u) + w * w);
  const double sign = v[k] > 0 ? 1.0 : -1.0;
  out[k] = sign / n;
  out[i] = (sign * u) / n;
  out[j] = (sign * w) / n;
  return true;
}

bool direction2d(double x, double y, double out[2]) {
  double u;
  if (std::fabs(x) >= DIRECTION_2D_CHART) {
    if (!snapped(y / x, u)) return false;
    const double n = std::sqrt(1.0 + u * u), sign = x > 0 ? 1.0 : -1.0;
    out[0] = sign / n;
    out[1] = (sign * u) / n;
    return true;
  }
  if (y == 0.0 || !snapped(x / y, u)) return false;
  const double n = std::sqrt(1.0 + u * u), sign = y > 0 ? 1.0 : -1.0;
  out[0] = (sign * u) / n;
  out[1] = sign / n;
  return true;
}

// A location's rotation: its rows re-made, where it is a rotation.
bool placement(const double r[9], double out[9]) {
  const double det = (r[0] * (r[4] * r[8] - r[7] * r[5]) - r[1] * (r[3] * r[8] - r[6] * r[5])) +
                     r[2] * (r[3] * r[7] - r[6] * r[4]);
  if (std::fabs(det - 1.0) <= 1e-9) return rotation(r, out);
  if (std::fabs(det + 1.0) > 1e-9) return false;
  // A mirror: minus one times a rotation, the rotation re-made.
  double turned[9];
  for (int at = 0; at < 9; ++at) turned[at] = -r[at];
  if (!rotation(turned, out)) return false;
  for (int at = 0; at < 9; ++at) out[at] = -out[at];
  return true;
}

// An axis system's N, X and Y (v[0..2] the N) re-made: the rotation whose columns are X, N^X and N, its second
// column turned back where Y was on the other side.
bool axes(const double v[9], double out[9]) {
  const double* n = v;
  const double* x = v + 3;
  const double* y = v + 6;
  const double yy[3] = {n[1] * x[2] - n[2] * x[1], n[2] * x[0] - n[0] * x[2], n[0] * x[1] - n[1] * x[0]};
  const bool left = (yy[0] * y[0] + yy[1] * y[1]) + yy[2] * y[2] < 0;
  const double rows[9] = {x[0], yy[0], n[0], x[1], yy[1], n[1], x[2], yy[2], n[2]};
  double c[9];
  if (!rotation(rows, c)) return false;
  for (int at = 0; at < 3; ++at) {
    out[at] = c[at * 3 + 2];
    out[3 + at] = c[at * 3];
    out[6 + at] = left ? -c[at * 3 + 1] : c[at * 3 + 1];
  }
  return true;
}

// A 2D axis system's X and Y (v[0..1] the X).
bool axes2d(const double v[4], double out[4]) {
  if (!direction2d(v[0], v[1], out)) return false;
  const bool left = (-v[1]) * v[2] + v[0] * v[3] < 0;
  out[2] = left ? out[1] : -out[1];
  out[3] = left ? -out[0] : out[0];
  return true;
}

double load(const unsigned char* at) {
  uint64_t bits = 0;
  for (int byte = 7; byte >= 0; --byte) bits = (bits << 8) | at[byte];
  double value;
  std::memcpy(&value, &bits, 8);
  return value;
}

void store(unsigned char* at, double value) {
  value = value + 0.0;
  uint64_t bits;
  std::memcpy(&bits, &value, 8);
  for (int byte = 0; byte < 8; ++byte) at[byte] = (unsigned char)(bits >> (8 * byte));
}

[[noreturn]] void refuse(const std::string& what) { throw std::invalid_argument("the shape bytes " + what); }

// The bytes as they are walked: every read is held to their end.
struct Walk {
  unsigned char* data;
  size_t size, at = 0;
  const char* table = "header";

  size_t left() const { return size - at; }
  void need(uint64_t bytes) const {
    if (bytes > left()) refuse(std::string("end inside their ") + table);
  }
  void skip(uint64_t bytes) {
    need(bytes);
    at += (size_t)bytes;
  }
  // `count` items of `each` bytes: a count the bytes' length cannot hold is refused before it is multiplied.
  void skip(uint64_t count, uint64_t each) {
    if (count > left() / each) refuse(std::string("end inside their ") + table);
    at += (size_t)(count * each);
  }
  unsigned u8() {
    need(1);
    return data[at++];
  }
  unsigned u16() {
    need(2);
    const unsigned value = data[at] | (unsigned)data[at + 1] << 8;
    at += 2;
    return value;
  }
  int32_t i32() {
    need(4);
    const uint32_t value = data[at] | (uint32_t)data[at + 1] << 8 | (uint32_t)data[at + 2] << 16 | (uint32_t)data[at + 3] << 24;
    at += 4;
    return (int32_t)value;
  }
  uint64_t count() {
    const int32_t value = i32();
    if (value < 0) refuse(std::string("hold a count below zero in their ") + table);
    return (uint64_t)value;
  }
  // A table's head, as the kernel writes it: its name, how many it holds in decimal, a line's end.
  uint64_t head(const char* name, const char* what) {
    table = what;
    const size_t length = std::strlen(name);
    if (left() < length || std::memcmp(data + at, name, length) != 0)
      refuse(std::string("hold no table of ") + what + " where one must be");
    at += length;
    uint64_t value = 0;
    size_t digits = 0;
    while (at < size && data[at] >= '0' && data[at] <= '9' && digits < 10) value = value * 10 + (data[at++] - '0'), ++digits;
    if (!digits || at >= size || data[at] != '\n' || value > 0x7fffffff)
      refuse(std::string("hold no count of their ") + what);
    ++at;
    return value;
  }

  // `values` doubles at the walk, re-made by `remake` where it defines them all finite.
  template <int N, typename F>
  void remade(F&& remake) {
    need(8 * N);
    double read[N], made[N];
    for (int value = 0; value < N; ++value) read[value] = load(data + at + 8 * value);
    bool whole = remake(read, made);
    for (int value = 0; whole && value < N; ++value) whole = std::isfinite(made[value]);
    if (whole)
      for (int value = 0; value < N; ++value) store(data + at + 8 * value, made[value]);
    at += 8 * N;
  }
  void direction3() { remade<3>([](const double* v, double* out) { return direction(v, out); }); }
  void axes3() { remade<9>([](const double* v, double* out) { return axes(v, out); }); }

  // BinTools_LocationSet: a datum's twelve numbers, or the datums a location is made of and their powers.
  void location() {
    const unsigned kind = u8();
    if (kind == 1) {
      // Its rows, each three of the rotation and one of the translation, which stays.
      need(96);
      double read[9], made[9];
      for (int value = 0; value < 9; ++value) read[value] = load(data + at + 8 * (value + value / 3));
      bool whole = placement(read, made);
      for (int value = 0; whole && value < 9; ++value) whole = std::isfinite(made[value]);
      if (whole)
        for (int value = 0; value < 9; ++value) store(data + at + 8 * (value + value / 3), made[value]);
      at += 96;
    } else if (kind == 2) {
      while (i32() != 0) i32();
    } else {
      refuse("hold a location of no kind their table has (" + std::to_string(kind) + ")");
    }
  }

  // BinTools_CurveSet: a curve that is cut or offset holds its curve after its own numbers, to any depth.
  void curve() {
    for (;;) {
      const unsigned kind = u8();
      switch (kind) {
        case 1:  // a line: its point and direction
          skip(3, 8);
          direction3();
          return;
        case 2: case 3: case 4: case 5:  // a circle, an ellipse, a parabola, a hyperbola: point, axes, one or two radii
          skip(3, 8);
          axes3();
          skip(kind == 3 || kind == 5 ? 2 : 1, 8);
          return;
        case 6: {  // a Bezier: its poles, each with its weight where rational
          const unsigned rational = u8(), degree = u16();
          skip(uint64_t(degree) + 1, rational ? 32 : 24);
          return;
        }
        case 7: {  // a B-spline: its poles, then each knot and its multiplicity
          const unsigned rational = u8();
          u8();
          u16();
          const uint64_t poles = count(), knots = count();
          skip(poles, rational ? 32 : 24);
          skip(knots, 12);
          return;
        }
        case 8:  // cut: its two parameters, then its curve
          skip(2, 8);
          break;
        case 9:  // offset: its distance and direction, then its curve
          skip(1, 8);
          direction3();
          break;
        default:
          refuse("hold a curve of no kind their table has (" + std::to_string(kind) + ")");
      }
    }
  }

  // BinTools_Curve2dSet.
  void curve2d() {
    for (;;) {
      const unsigned kind = u8();
      switch (kind) {
        case 1:
          skip(2, 8);
          remade<2>([](const double* v, double* out) { return direction2d(v[0], v[1], out); });
          return;
        case 2: case 3: case 4: case 5:
          skip(2, 8);
          remade<4>([](const double* v, double* out) { return axes2d(v, out); });
          skip(kind == 3 || kind == 5 ? 2 : 1, 8);
          return;
        case 6: {
          const unsigned rational = u8(), degree = u16();
          skip(uint64_t(degree) + 1, rational ? 24 : 16);
          return;
        }
        case 7: {
          const unsigned rational = u8();
          u8();
          u16();
          const uint64_t poles = count(), knots = count();
          skip(poles, rational ? 24 : 16);
          skip(knots, 12);
          return;
        }
        case 8:
          skip(2, 8);
          break;
        case 9:
          skip(1, 8);
          break;
        default:
          refuse("hold a 2D curve of no kind their table has (" + std::to_string(kind) + ")");
      }
    }
  }

  // BinTools_SurfaceSet: a surface that is cut or offset holds its surface after its own numbers; one swept holds
  // its curve.
  void surface() {
    for (;;) {
      const unsigned kind = u8();
      switch (kind) {
        case 1: case 2: case 3: case 4: case 5:  // a plane, a cylinder, a cone, a sphere, a torus
          skip(3, 8);
          axes3();
          skip(kind == 1 ? 0 : kind == 3 || kind == 5 ? 2 : 1, 8);
          return;
        case 6:  // extruded: its direction, then its curve
          direction3();
          curve();
          return;
        case 7:  // revolved: its point and direction, then its curve
          skip(3, 8);
          direction3();
          curve();
          return;
        case 8: {
          const unsigned u_rational = u8(), v_rational = u8();
          const uint64_t u_degree = u16(), v_degree = u16();
          skip((u_degree + 1) * (v_degree + 1), u_rational || v_rational ? 32 : 24);
          return;
        }
        case 9: {
          const unsigned u_rational = u8(), v_rational = u8();
          u8();
          u8();
          u16();
          u16();
          const uint64_t u_poles = count(), v_poles = count(), u_knots = count(), v_knots = count();
          skip(u_poles * v_poles, u_rational || v_rational ? 32 : 24);
          skip(u_knots + v_knots, 12);
          return;
        }
        case 10:  // cut: its four parameters, then its surface
          skip(4, 8);
          break;
        case 11:  // offset: its distance, then its surface
          skip(1, 8);
          break;
        default:
          refuse("hold a surface of no kind their table has (" + std::to_string(kind) + ")");
      }
    }
  }
};

}  // namespace

void make_canonical(std::string& bytes) {
  Walk walk{reinterpret_cast<unsigned char*>(bytes.data()), bytes.size()};
  // BinTools_ShapeSet::Write, format 4: the version's line, then each table in the kernel's order.
  static const char VERSION[] = "\nOpen CASCADE Topology V4, (c) Open Cascade\n";
  if (walk.left() < sizeof VERSION - 1 || std::memcmp(walk.data, VERSION, sizeof VERSION - 1) != 0)
    refuse("are no shape bytes of the format read (BinTools format 4)");
  walk.at = sizeof VERSION - 1;
  for (uint64_t left = walk.head("Locations ", "locations"); left; --left) walk.location();
  for (uint64_t left = walk.head("Curve2ds ", "2D curves"); left; --left) walk.curve2d();
  for (uint64_t left = walk.head("Curves ", "curves"); left; --left) walk.curve();
  for (uint64_t left = walk.head("Polygon3D ", "polygons"); left; --left) {
    // Its nodes, whether each has a parameter, its deflection, the nodes and the parameters.
    const uint64_t nodes = walk.count();
    const unsigned parameters = walk.u8();
    walk.skip(1, 8);
    walk.skip(nodes, 24);
    if (parameters) walk.skip(nodes, 8);
  }
  for (uint64_t left = walk.head("PolygonOnTriangulations ", "polygons on triangulations"); left; --left) {
    const uint64_t nodes = walk.count();
    walk.skip(nodes, 4);
    walk.skip(1, 8);
    if (walk.u8()) walk.skip(nodes, 8);
  }
  for (uint64_t left = walk.head("Surfaces ", "surfaces"); left; --left) walk.surface();
  for (uint64_t left = walk.head("Triangulations ", "triangulations"); left; --left) {
    // Its nodes and triangles, whether it has UV nodes and normals, its deflection, then each of them.
    const uint64_t nodes = walk.count(), triangles = walk.count();
    const unsigned uv = walk.u8(), normals = walk.u8();
    walk.skip(1, 8);
    walk.skip(nodes, 24);
    if (uv) walk.skip(nodes, 16);
    walk.skip(triangles, 12);
    if (normals) walk.skip(nodes, 12);
  }
  // The shapes' own table and the root after it hold none of these numbers: they stay as they are.
  walk.head("\nTShapes ", "shapes");
}

void canonical_placement(double rows[12]) {
  double read[9], made[9];
  for (int value = 0; value < 9; ++value) read[value] = rows[value + value / 3];
  if (!placement(read, made)) return;
  for (int value = 0; value < 9; ++value)
    if (!std::isfinite(made[value])) return;
  for (int value = 0; value < 9; ++value) rows[value + value / 3] = made[value] + 0.0;
}

}  // namespace cad
