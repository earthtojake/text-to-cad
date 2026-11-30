// The JavaScript board plotter makes the engine's payload from the same text (the rule: payloadEqual.js).
import test from "node:test";

import { plotBoard } from "../board.js";
import { parityCases } from "./fixtures.js";
import { assertPayloadEqual } from "./payloadEqual.js";

for (const { name, input, expected } of parityCases("board")) {
  test(`the board ${name} plots as the engine plots it`, () => {
    assertPayloadEqual(plotBoard(input), expected);
  });
}
