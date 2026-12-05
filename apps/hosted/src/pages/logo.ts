/**
 * The service's logo in its pages (brand/, served at /brand/): drawings that scale, each shown at a height.
 */

/** The mark, the C alone: what a page's header shows top left, leading home. Its name is its `alt`. */
export function cadFunMark(): string {
  return '<img class="cadfun-mark" src="/brand/cadfun-mark.svg" width="32" height="32" alt="cad.fun">';
}

/** The word CAD.FUN, for a card of a page: 2rem high, as wide as that makes it. Its words are its `alt`. */
export function cadFunLogo(): string {
  return '<img class="cadfun-logo" src="/brand/cadfun-word.svg" width="136" height="32" alt="cad.fun">';
}
