// dxf_bspline.cpp: a DXF B-spline's Bézier pieces, by OCCT (GeomConvert_BSplineCurveToBezierCurve): the one part of
// drawing a DXF that needs the kernel (dxf/dxf_geometry.cpp's spline calls it).
#include <algorithm>
#include <cmath>

#include <GeomConvert_BSplineCurveToBezierCurve.hxx>
#include <Geom_BSplineCurve.hxx>
#include <Geom_BezierCurve.hxx>
#include <NCollection_Array1.hxx>
#include <Standard_Failure.hxx>
#include <gp_Pnt.hxx>
#include <gp_Vec.hxx>

#include "../dxf/dxf.hpp"

namespace cad::dxf {

bool bspline_pieces(int degree, const std::vector<double>& unique, const std::vector<int>& mults,
                    const std::vector<V3>& controls, const std::vector<double>& weights, bool rational, Curve& out) {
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
    return true;
  } catch (const Standard_Failure&) {
    return false;
  }
}

}  // namespace cad::dxf
