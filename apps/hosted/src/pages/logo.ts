/**
 * The service's logo, the one place it is drawn: its pages' header (`page.ts`) and the landing page's hero
 * (`site.mjs` hands it to the page it renders) both show this. For now the wordmark set in text, in the size and
 * colour of where it sits; its art, inline SVG or text, replaces it here. It names no file: the pages' policy
 * loads none.
 */
export function cadFunLogo(): string {
  return '<span class="cadfun-logo">cad<span class="cadfun-logo-dot">.</span>fun</span>';
}
