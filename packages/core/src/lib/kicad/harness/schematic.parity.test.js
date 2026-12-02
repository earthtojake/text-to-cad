// The schematic reader makes each case's golden payload from its sheets (the rule: payloadEqual.js; the goldens:
// README.md).
import test from "node:test";

import { plotSchematic } from "../schematic.js";
import { parityCases } from "./fixtures.js";
import { assertPayloadEqual } from "./payloadEqual.js";

for (const { name, input, expected } of parityCases("schematic")) {
  test(`the schematic ${name} plots as its golden`, () => {
    assertPayloadEqual(plotSchematic(input), expected);
  });
}
