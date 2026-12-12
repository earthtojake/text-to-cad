import { describe, expect, it, vi } from "vitest";

import type { FileMetadata } from "../file-viewer/types.js";
import { selectRenderer } from "../file-viewer/registry.js";
import { ENTRY_ICON_KIND } from "../file-viewer/navigation/entryIconKind.js";
import { viewFeaturesOf } from "@cad/core/common/viewSettings.js";
import { DOCUMENT_TYPE_REGISTRY } from "@cad/core/lib/documentTypes.generated.js";
import { typeIconsOf } from "../file-viewer/navigation/typeIcons.js";
import { boardView } from "./board/view.js";
import { dxfView } from "./dxf/view.js";
import { fieldView } from "./field/view.js";
import { meshView } from "./mesh/view.js";
import { robotView } from "./robot/view.js";
import { schematicView } from "./schematic/view.js";
import { xbfView } from "./xbf/view.js";

const DOCUMENT_TYPE_VIEWS = [dxfView, boardView, schematicView, meshView, fieldView, robotView, xbfView];
import { createBoardRenderer } from "./board/index.js";
import { createDxfRenderer } from "./dxf/index.js";
import { createMeshRenderer } from "./mesh/index.js";
import { createFieldRenderer } from "./field/index.js";
import { createRobotRenderer } from "./robot/index.js";
import { createSchematicRenderer } from "./schematic/index.js";
import { createXbfRenderer } from "./xbf/index.js";

// A registration loads its component beside its document; these tests are about the document.
vi.mock("./board/BoardRenderer.jsx", () => ({ default: () => null }));
vi.mock("./dxf/DxfRenderer.jsx", () => ({ default: () => null }));
vi.mock("./mesh/MeshRenderer.jsx", () => ({ default: () => null }));
vi.mock("./field/FieldRenderer.jsx", () => ({ default: () => null }));
vi.mock("./robot/RobotRenderer.jsx", () => ({ default: () => null }));
vi.mock("./schematic/SchematicRenderer.jsx", () => ({ default: () => null }));
vi.mock("./xbf/XbfRenderer.jsx", () => ({ default: () => null }));

const file = (path: string, mediaType: string, mime?: string): FileMetadata => ({
  path,
  name: path.split("/").at(-1) ?? path,
  kind: "file",
  size: 12,
  extension: path.split(".").at(-1)?.toLowerCase() ?? "",
  mediaType,
  mime,
});

describe("viewer renderer registrations", () => {
  const client = {} as never;
  it("gives .dxf its own renderer", () => {
    const dxf = createDxfRenderer({ client });
    const xbf = createXbfRenderer({ client });
    expect([dxf.id, xbf.id]).toEqual(["dxf", "xbf"]);
    expect(selectRenderer([xbf, dxf], file("plate.dxf", "cad"))).toBe(dxf);
    expect(selectRenderer([xbf, dxf], file("part.step", "cad"))).toBe(xbf);
    // Preview is each viewer's own mode, never a flag a registration offers a host.
    expect(["fullscreen", "preview", "previewing"].some(key => key in dxf || key in xbf)).toBe(false);
  });

  it("opens a STEP and an .xbf in the model's renderer, and nothing else in it", () => {
    const renderers = [createDxfRenderer({ client }), createBoardRenderer({ client }), createMeshRenderer({ client }),
      createFieldRenderer({ client }), createRobotRenderer({ client }), createSchematicRenderer({ client }), createXbfRenderer({ client })];
    for (const path of ["part.step", "PART.STP", "model.xbf"]) expect(selectRenderer(renderers, file(path, "cad"))?.id).toBe("xbf");
    for (const [path, id] of [["plate.dxf", "dxf"], ["blinky.kicad_pcb", "board"], ["divider.kicad_sch", "schematic"], ["arm.glb", "mesh"], ["arm.stl", "mesh"], ["arm.3mf", "mesh"], ["bot.urdf", "robot"], ["bracket.gsl", "field"], ["BRACKET.GSL", "field"]]) {
      expect(selectRenderer(renderers, file(path, "cad"))?.id).toBe(id);
    }
    // A document no computer holds (a hosted service's) is named by its id, its own file's name saying what draws it.
    const ID = "3062067c-120c-401b-91f0-eebfe04fb38d";
    for (const [name, id] of [["box.stl", "mesh"], ["plate.xbf", "xbf"], ["plate.dxf", "dxf"], ["ball.gsl", "field"]]) {
      expect(selectRenderer(renderers, { ...file(name, "cad"), path: ID })?.id).toBe(id);
    }
  });

  it("draws every document type of the registry in one view, named by its id, and no view asks a file's name", () => {
    const renderers = [createDxfRenderer({ client }), createBoardRenderer({ client }), createMeshRenderer({ client }),
      createFieldRenderer({ client }), createRobotRenderer({ client }), createSchematicRenderer({ client }), createXbfRenderer({ client })];
    const types = DOCUMENT_TYPE_REGISTRY.documentTypes;
    const viewOfType = (type: string) => renderers.find(renderer => renderer.types?.includes(type)) ?? null;
    const iconOfType = typeIconsOf(renderers);
    // Each registration is its view's own facts, and the views together take every type once.
    expect(renderers.map(renderer => renderer.id).sort()).toEqual(DOCUMENT_TYPE_VIEWS.map(view => view.id).sort());
    for (const renderer of renderers) {
      const view = DOCUMENT_TYPE_VIEWS.find(each => each.id === renderer.id)!;
      expect([renderer.types, renderer.priority, renderer.features, renderer.icon, renderer.icons, renderer.picture])
        .toEqual([view.types, view.priority, view.features, view.icon, view.icons, view.picture]);
    }
    expect(DOCUMENT_TYPE_VIEWS.flatMap(view => view.types).sort()).toEqual(types.map(type => type.id).sort());
    for (const type of types) {
      const view = viewOfType(type.id)!;
      // A file of the type is its view's renderer's by each of the type's extensions, in either case, at its path
      // or, for a document named by its id, at its name.
      for (const extension of type.extensions) {
        for (const name of [`part${extension}`, `PART${extension.toUpperCase()}`, `folder#1/part${extension}`]) {
          expect(selectRenderer(renderers, file(name, "cad")).id).toBe(view.id);
          expect(selectRenderer(renderers, { ...file(name, "cad"), path: "3062067c-120c-401b-91f0-eebfe04fb38d" }).id).toBe(view.id);
        }
      }
      // What its view offers is what a snapshot reads for the view the registry gives the type.
      for (const scene of [{}, { parts: 1 }, { parts: 3 }, { parts: 3, explodeParts: 2 }]) {
        expect(view.features!(scene)).toEqual(viewFeaturesOf(type.view, scene));
      }
      expect(Object.values(ENTRY_ICON_KIND)).toContain(iconOfType(type.id));
    }
    expect(Object.fromEntries(types.map(type => [type.id, iconOfType(type.id)]))).toEqual({
      xbf: "step", step: "step", stl: "stl-mesh", threemf: "3mf-mesh", glb: "glb-mesh", dxf: "dxf", urdf: "robot",
      srdf: "robot", kicad_pcb: "kicad_pcb", kicad_sch: "kicad_pcb", gsl: "field" });
    // The page draws its own picture of the types its own reader plots.
    expect(renderers.filter(view => view.picture === "page").flatMap(view => view.types)).toEqual(["kicad_pcb", "kicad_sch"]);
    // A file of no type is no view's: nothing takes it.
    for (const name of ["notes.md", "scene.gltf", "part.step.bak", "step", "archive.xbf/readme"]) {
      expect(() => selectRenderer(renderers, file(name, "cad"))).toThrow(/No registered renderer/);
    }
    expect([viewOfType("nothing"), iconOfType("nothing")]).toEqual([null, null]);
  });

  it("prepares every file with the CAD service its document is read through, and asks it nothing: the view opens its document", async () => {
    const asked: string[] = [];
    const client = { documents: { open: async (ref: string) => { asked.push(ref); throw new Error("not asked"); } } } as never;
    const renderers = [createDxfRenderer({ client }), createBoardRenderer({ client }), createMeshRenderer({ client }),
      createFieldRenderer({ client }), createRobotRenderer({ client }), createSchematicRenderer({ client }), createXbfRenderer({ client })];
    for (const renderer of renderers) {
      const prepared = await renderer.prepare({ file: file("part.step", "cad"), source: {} as never, signal: new AbortController().signal });
      expect(typeof prepared.Component).toBe("function");
      prepared.dispose?.();
    }
    expect(asked).toEqual([]);
  });

});
