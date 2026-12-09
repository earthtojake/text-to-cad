"use client";

import { useEffect } from "react";
import { enhanceConnect } from "@/cad-fun/client";

/** Runs the connect block's script (`client.ts`) once the page has loaded: the block is plain markup that works
 * without it, so nothing here draws. */
export function ConnectScript() {
  useEffect(() => { enhanceConnect(); }, []);
  return null;
}
