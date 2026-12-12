"use client";

import { useRef, useState, type PointerEvent } from "react";

// How far the wordmark leans toward the pointer at its own edge and beyond, in degrees.
const LEAN = 7;

/** The hero's wordmark, TEXTTOCAD in block letters, 440px wide at most: it builds itself in as the page loads (the
 * SVG's own animation, which plays once), then keeps moving, gently: it floats and turns a little (`.hero-logo-float`,
 * globals.css), and leans toward the pointer over it. Pressed, it builds itself again. A reader who prefers less
 * motion is shown the still wordmark, which does not move. The page's `h1` says its words. */
export function HeroLogo() {
  // Each replay is a fresh URL, which restarts the SVG's clock from the first sketch stroke.
  const [run, setRun] = useState(0);
  const lean = useRef<HTMLDivElement>(null);
  const toward = (event: PointerEvent<HTMLDivElement>) => {
    const element = lean.current;
    if (!element || event.pointerType === "touch") return;
    const box = event.currentTarget.getBoundingClientRect();
    const x = Math.max(-1, Math.min(1, ((event.clientX - box.left) / box.width) * 2 - 1));
    const y = Math.max(-1, Math.min(1, ((event.clientY - box.top) / box.height) * 2 - 1));
    element.style.transform = `rotateX(${(-y * LEAN).toFixed(2)}deg) rotateY(${(x * LEAN).toFixed(2)}deg)`;
  };
  const rest = () => {
    if (lean.current) lean.current.style.transform = "";
  };
  return (
    <div
      aria-hidden="true"
      onPointerMove={toward}
      onPointerLeave={rest}
      onClick={() => setRun((value) => value + 1)}
      className="hero-logo w-[min(440px,72vw)] cursor-pointer select-none"
    >
      <div ref={lean} className="hero-logo-lean">
        <picture>
          {run === 0 ? <source media="(prefers-reduced-motion: reduce)" srcSet="/brand/logo-texttocad.svg" /> : null}
          {/* A plain image: an SVG that animates itself, served as the file it is. */}
          <img
            id="hero-wordmark"
            src={`/brand/logo-texttocad-animated.svg${run ? `?run=${run}` : ""}`}
            alt=""
            width={800}
            height={137}
            draggable={false}
            decoding="async"
            fetchPriority="high"
            className="hero-logo-float block h-auto w-full"
          />
        </picture>
      </div>
    </div>
  );
}
