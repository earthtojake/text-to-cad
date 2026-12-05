/**
 * The Features tiles of `list` drawing themselves in once, each as it first scrolls into view: a tile still below
 * the fold is set `data-draw="pending"` (its strokes hidden) and, entering, `"run"` (app/globals.css animates them
 * back). Nothing moves for reduced motion, for a tile already on screen, or where the browser cannot watch a tile
 * enter. Returns what stops the watching, where any began.
 */
export function revealFeatures(list: HTMLElement): (() => void) | undefined {
  if (!("IntersectionObserver" in window)) return;
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const tiles = Array.from(list.querySelectorAll<HTMLElement>("[data-feature]")).filter(
    (tile) => tile.getBoundingClientRect().top > window.innerHeight,
  );
  if (!tiles.length) return;
  const observer = new IntersectionObserver(
    (entries) => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        (entry.target as HTMLElement).dataset.draw = "run";
        observer.unobserve(entry.target);
      }
    },
    { rootMargin: "0px 0px -15% 0px" },
  );
  for (const tile of tiles) {
    tile.dataset.draw = "pending";
    observer.observe(tile);
  }
  return () => observer.disconnect();
}
