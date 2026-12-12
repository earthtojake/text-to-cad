/**
 * The project's logo in the service's pages: text-to-cad's own drawings, the site's files (served at /brand/), each
 * shown at a height.
 */

/** The C mark and the name beside it: what a page's header shows top left, leading home, as the site's header does. */
export function siteMark(): string {
  return '<img class="site-mark" src="/brand/logo-c.svg" width="24" height="24" alt=""><span class="site-name">text-to-cad</span>';
}
