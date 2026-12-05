import { describe, expect, it } from "vitest";

import table from "../../share/src/share-names.json";
import { collisionKey, kindOf, named, pathProblem, sourceName } from "../src/api/names";

describe("a file's name", () => {
  it("judges each path as cad and the share service do, by the one table their tests read too", () => {
    expect(table.names.length).toBeGreaterThan(40);
    for (const [path, taken, source] of table.names as [string, boolean, boolean][]) {
      expect(pathProblem(path) === null, `${JSON.stringify(path)} as a path`).toBe(taken);
      if (taken) expect(sourceName(path), `${JSON.stringify(path)} in a source`).toBe(source);
      // A name of a kind's suffix is one exactly where a source would hold it.
      if (kindOf(path)) expect("problem" in named(path), `${JSON.stringify(path)} as a name`).toBe(!(taken && source));
    }
  });

  it("takes two names of one collision key for one name, by the table's pairs", () => {
    expect(table.collisions.length).toBeGreaterThan(10);
    for (const [first, second, collide] of table.collisions as [string, string, boolean][]) {
      expect(collisionKey(first) === collisionKey(second), `${first} beside ${second}`).toBe(collide);
    }
  });

  it("takes a name of one of the seven kinds by its suffix, in any case, and no other", () => {
    expect(named("parts/bracket.xbf")).toEqual({ name: "parts/bracket.xbf", kind: "xbf", key: "parts/bracket.xbf" });
    expect(named("Motor.STP")).toMatchObject({ kind: "step", key: "motor.stp" });
    for (const [name, kind] of [["a.step", "step"], ["a.stl", "stl"], ["a.3mf", "3mf"], ["a.glb", "glb"],
                                ["a.dxf", "dxf"], ["lib/a.py", "py"]] as const) {
      expect(kindOf(name), name).toBe(kind);
      expect(named(name), name).toMatchObject({ kind });
    }
    for (const name of ["notes.txt", "a.urdf", "board.kicad_pcb", "step", ".step", "a.step.zip"]) {
      expect(named(name), name).toHaveProperty("problem");
      expect((named(name) as { problem: string }).problem, name).toContain(JSON.stringify(name));
    }
  });

  it("refuses a path that would escape, hide or run where it is written", () => {
    for (const name of ["/a.step", "../a.step", "a/../b.step", "a//b.step", "C:a.step", "a\\b.step", ".git/a.step",
                        "a/.hidden.step", "__pycache__/a.py", "sitecustomize.py", "con.py", "lpt1.step",
                        "a\u0000.step", `${"x".repeat(1020)}.step`]) {
      expect(named(name), JSON.stringify(name)).toHaveProperty("problem");
    }
  });
});
