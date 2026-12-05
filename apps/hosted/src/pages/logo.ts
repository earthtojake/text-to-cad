/**
 * The service's logo in its pages' header (`page.ts`): the lockup, the mark and the name drawn on one pixel grid
 * (brand/cadfun-lockup.svg, served at /brand/), at its own size of 140 by 29, one CSS pixel to each of its own, so
 * every pixel of it lands on whole screen pixels. Its words are its `alt`.
 */
export function cadFunLogo(): string {
  return '<img class="cadfun-logo" src="/brand/cadfun-lockup.svg" width="140" height="29" alt="cad.fun">';
}
