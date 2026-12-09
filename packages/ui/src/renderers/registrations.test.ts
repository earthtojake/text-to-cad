import { describe, expect, it, vi } from "vitest";

import type { FileMetadata } from "../file-viewer/types.js";
import { selectRenderer } from "../file-viewer/registry.js";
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
