// The board reader makes each case's golden payload from its text (the rule: payloadEqual.js; the goldens:
// README.md).
import test from "node:test";

import { plotBoard } from "../board.js";
import { parityCases } from "./fixtures.js";
import { assertPayloadEqual } from "./payloadEqual.js";

for (const { name, input, expected } of parityCases("board")) {
  test(`the board ${name} plots as its golden`, () => {
    assertPayloadEqual(plotBoard(input), expected);
  });
}
