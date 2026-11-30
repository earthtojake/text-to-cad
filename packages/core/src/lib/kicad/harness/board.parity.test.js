// The JavaScript board plotter makes the engine's payload from the same text (the rule: payloadEqual.js).
// Each case is a TODO until the board port lands: remove `todo` from a case once it passes (`node --test` prints a
// passing TODO as `ok ... # TODO`), and the option altogether once all do.
import test from "node:test";

import { plotBoard } from "../board.js";
import { parityCases } from "./fixtures.js";
import { assertPayloadEqual } from "./payloadEqual.js";

const TODO = "the board plotter's port has not landed";

for (const { name, input, expected } of parityCases("board")) {
  test(`the board ${name} plots as the engine plots it`, { todo: TODO }, () => {
    assertPayloadEqual(plotBoard(input), expected);
  });
}
