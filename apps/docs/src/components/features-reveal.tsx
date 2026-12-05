"use client";

import { useEffect, useRef, type ReactNode } from "react";
import { revealFeatures } from "@/lib/reveal-features";

/**
 * The Features grid, whose drawings draw themselves in once, each as its tile first scrolls into
 * view (`revealFeatures`). The server's page has them drawn, so without scripts, for reduced motion,
 * or for a tile already on screen (a link to `#features`) nothing moves. The list is `data-features`,
 * by which a page with no React finds it (cad.fun's, `src/cad-fun/client.ts`).
 */
export function FeaturesReveal({ className, children }: { className?: string; children: ReactNode }) {
  const listRef = useRef<HTMLUListElement>(null);

  useEffect(() => {
    const list = listRef.current;
    if (!list) return;
    return revealFeatures(list);
  }, []);

  return (
    <ul ref={listRef} data-features="" className={className}>
      {children}
    </ul>
  );
}
