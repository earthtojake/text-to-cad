import type { D1Migration } from "cloudflare:test";

import type { Env } from "../src/env";

declare global {
  namespace Cloudflare {
    interface Env extends ProvidedEnv {}
    interface GlobalProps {
      mainModule: typeof import("../src/worker");
    }
  }
}

/** The Worker's bindings, and what the tests' configuration adds: the migrations, to apply. */
interface ProvidedEnv extends Env {
  TEST_MIGRATIONS: D1Migration[];
}
