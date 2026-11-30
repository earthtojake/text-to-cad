// The JavaScript schematic plotter makes the engine's payload from the same sheets (the rule: payloadEqual.js).
// Each case is a TODO until the schematic port lands: remove `todo` from a case once it passes (`node --test`
// prints a passing TODO as `ok ... # TODO`), and the option altogether once all do.
import test from "node:test";

import { plotSchematic } from "../schematic.js";
import { parityCases } from "./fixtures.js";
import { assertPayloadEqual } from "./payloadEqual.js";

const TODO = "the schematic plotter's port has not landed";

for (const { name, input, expected } of parityCases("schematic")) {
  test(`the schematic ${name} plots as the engine plots it`, { todo: TODO }, () => {
    assertPayloadEqual(plotSchematic(input), expected);
  });
}
