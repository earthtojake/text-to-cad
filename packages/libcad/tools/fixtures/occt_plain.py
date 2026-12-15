"""A fixture for the core's acceptance parity: an .xbf as plain OCCT writes one (XCAF's application, BinXCAF),
with none of cad's attributes -- an assembly of a box and a pin, a colour, names -- and standard attributes cad never
writes (a real, an integer, a comment, two arrays). What the engine opens, the core must."""
from pathlib import Path

from nanocct.BinXCAFDrivers import BinXCAFDrivers
from nanocct.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
from nanocct.gp import gp_Trsf, gp_Vec
from nanocct.Quantity import Quantity_Color, Quantity_TOC_RGB
from nanocct.TCollection import TCollection_ExtendedString
from nanocct.TDataStd import TDataStd_Comment, TDataStd_Integer, TDataStd_IntegerArray, TDataStd_Name, TDataStd_Real, TDataStd_RealArray
from nanocct.TDocStd import TDocStd_Document
from nanocct.TopLoc import TopLoc_Location
from nanocct.XCAFApp import XCAFApp_Application
from nanocct.XCAFDoc import XCAFDoc_ColorSurf, XCAFDoc_DocumentTool


def occt_plain(path: Path) -> None:
    app = XCAFApp_Application.GetApplication_s()
    BinXCAFDrivers.DefineFormat_s(app)
    doc = TDocStd_Document(TCollection_ExtendedString("BinXCAF"))
    app.InitDocument(doc)
    shapes = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    assembly = shapes.NewShape()
    TDataStd_Name.Set_s(assembly, TCollection_ExtendedString("assembly"))
    box = shapes.AddShape(BRepPrimAPI_MakeBox(30, 20, 10).Shape(), False)
    TDataStd_Name.Set_s(box, TCollection_ExtendedString("box"))
    pin = shapes.AddShape(BRepPrimAPI_MakeCylinder(5, 25).Shape(), False)
    TDataStd_Name.Set_s(pin, TCollection_ExtendedString("pin"))
    XCAFDoc_DocumentTool.ColorTool_s(doc.Main()).SetColor(box, Quantity_Color(0.8, 0.2, 0.1, Quantity_TOC_RGB),
                                                         XCAFDoc_ColorSurf)
    moved = gp_Trsf()
    moved.SetTranslation(gp_Vec(40, 0, 0))
    shapes.AddComponent(assembly, box, TopLoc_Location())
    shapes.AddComponent(assembly, pin, TopLoc_Location(moved))
    shapes.UpdateAssemblies()
    TDataStd_Real.Set_s(box, 3.5)
    TDataStd_Integer.Set_s(box, 7)
    TDataStd_Comment.Set_s(box, TCollection_ExtendedString("a note"))
    TDataStd_IntegerArray.Set_s(pin, 1, 4)
    TDataStd_RealArray.Set_s(assembly, 1, 3)
    app.SaveAs(doc, TCollection_ExtendedString(str(path)))


if __name__ == "__main__":
    occt_plain(Path("occt_plain.xbf").resolve())
