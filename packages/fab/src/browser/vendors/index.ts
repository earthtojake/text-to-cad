import type { BrowserAdapter } from "../adapter.js";
import { craftcloud } from "./craftcloud.js";
import { fictiv } from "./fictiv.js";
import { jlcpcb } from "./jlcpcb.js";
import { mcmaster } from "./mcmaster.js";
import { pcbway } from "./pcbway.js";
import { protolabs } from "./protolabs.js";
import { sendcutsend } from "./sendcutsend.js";
import { xometry } from "./xometry.js";

export const browserAdapters: readonly BrowserAdapter[] = [craftcloud, fictiv, jlcpcb, mcmaster, pcbway, protolabs, sendcutsend, xometry];
