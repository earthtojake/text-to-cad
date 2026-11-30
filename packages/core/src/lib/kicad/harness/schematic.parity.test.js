// The JavaScript schematic plotter makes the engine's payload from the same sheets (the rule: payloadEqual.js).
import test from "node:test";

import { plotSchematic } from "../schematic.js";
import { parityCases } from "./fixtures.js";
import { assertPayloadEqual } from "./payloadEqual.js";

for (const { name, input, expected } of parityCases("schematic")) {
  test(`the schematic ${name} plots as the engine plots it`, () => {
    assertPayloadEqual(plotSchematic(input), expected);
  });
}
