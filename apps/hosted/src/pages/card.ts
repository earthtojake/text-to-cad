/**
 * The pages a person answers one question on (sign in, enter a code, allow an app, approve a computer): the logo
 * above one centred card, no header, one plain foot. And the parts those pages and the account page share: buttons
 * (one filled, the rest neutral or quiet), a notice, and who is signed in. All of it is forms and CSS, in the
 * palette's colours (./palette.ts), light or dark as the system is.
 */

import { cadFunLogo } from "./logo";
import { html, Html, page, type PageOptions } from "./page";

const MONO = "ui-monospace,SFMono-Regular,Menlo,Consolas,monospace";

/** The parts: a button (`.btn`, with `.primary`, `.danger`, `.quiet`, a provider's own colours, `.wide` for a
 * card's full-width 44px one) and a notice (`.notice`, with `.bad` for a refusal and `.warn` for a warning). Each
 * rule names `main`, so it holds over the frame's own controls where a page wears both. */
export const PARTS = `
main .btn{display:inline-flex;align-items:center;justify-content:center;gap:.5rem;height:2.25rem;padding:0 1rem;
border:1px solid var(--border);border-radius:calc(var(--radius) - 2px);background:var(--card);color:var(--foreground);
box-shadow:0 1px 2px 0 rgb(0 0 0 / .05);font:inherit;font-size:.875rem;font-weight:500;line-height:1;
text-decoration:none;white-space:nowrap;cursor:pointer}
main .btn:hover{background:var(--accent);color:var(--accent-foreground)}
main .btn svg{flex:none;width:1.125rem;height:1.125rem}
main .btn.wide{display:flex;width:100%;height:2.75rem;font-size:.9375rem}
main .btn.primary{border-color:transparent;background:var(--primary);color:var(--primary-foreground)}
main .btn.primary:hover{background:color-mix(in oklab,var(--primary) 88%,var(--card))}
main .btn.github{border-color:rgb(255 255 255 / .14);background:#24292f;color:#fff}
main .btn.github:hover{background:#32383f}main .btn.github svg{fill:currentColor}
main .btn.google{border-color:#747775;background:#fff;color:#1f1f1f}
main .btn.google:hover{background:#f2f2f2}
main .btn.danger{border-color:var(--border-error);color:var(--foreground-error)}
main .btn.danger:hover{background:color-mix(in srgb,var(--destructive) 10%,var(--card));color:var(--foreground-error)}
main .btn.quiet{height:auto;padding:.25rem .125rem;border:0;border-radius:2px;background:none;box-shadow:none;
color:var(--muted-foreground);font-weight:400;text-decoration:underline;text-decoration-color:var(--border);
text-underline-offset:4px}
main .btn.quiet:hover{background:none;color:var(--foreground);text-decoration-color:currentColor}
main .btn.wide.quiet{height:2.25rem;text-decoration:none}
main .notice{margin:0 0 1rem;padding:.625rem .75rem;border:1px solid var(--border);
border-radius:calc(var(--radius) - 2px);background:var(--muted);color:var(--foreground);font-size:.875rem;
line-height:1.5;text-align:left}
main .notice.bad{border-color:var(--border-error);background:color-mix(in srgb,var(--destructive) 8%,var(--card));
color:var(--foreground-error)}
main .notice.warn{border-color:color-mix(in srgb,var(--warning) 60%,var(--border));
background:color-mix(in srgb,var(--warning) 12%,var(--card))}
main .notice code{font-family:${MONO};font-size:.9em;overflow-wrap:anywhere}`;

// The card's page: the ground a shade off the card's in a light theme, the logo, the card, what stands under it,
// and the foot pushed to the page's end. The logo and the service's mark are sized by their height alone, their
// width whatever the drawing's is. Its fields are 44px high and 16px in type (a phone zooms into less).
const CARD = `${PARTS}
body:has(.card-page){background:var(--sidebar)}
.site-main.card-page{display:flex;flex-direction:column;align-items:center;max-width:none;
padding:clamp(2rem,9vh,5.5rem) 1rem 1.5rem;font-size:.9375rem;line-height:1.6}
.card-page :focus-visible{outline:2px solid var(--ring);outline-offset:2px}
.card-home{display:block;margin-bottom:1.75rem;border-radius:calc(var(--radius) - 2px)}
.card-home .cadfun-logo{width:auto;height:1.75rem}
.card{width:100%;max-width:26rem;padding:2rem;border:1px solid var(--border);border-radius:calc(var(--radius) + 4px);
background:var(--card);color:var(--card-foreground);
box-shadow:0 1px 2px rgb(0 0 0 / .04),0 12px 32px -16px rgb(0 0 0 / .16)}
.card h1{margin:0 0 1.25rem;font-size:1.25rem;line-height:1.3;font-weight:600;letter-spacing:-.01em;text-align:center;
text-wrap:balance;overflow-wrap:anywhere}
.card p{margin:0 0 1rem}.card form{margin:0}.card code{font-family:${MONO};font-size:.9em}
.card .lead{color:var(--muted-foreground);text-align:center;text-wrap:balance}
.card .lead strong{color:var(--foreground);font-weight:500;overflow-wrap:anywhere}
.card a:not(.btn),.card-under a{color:var(--foreground);font-weight:500;text-decoration:underline;
text-decoration-color:var(--border);text-underline-offset:4px}
.card a:not(.btn):hover,.card-under a:hover{text-decoration-color:currentColor}
.card hr{margin:1.5rem 0;border:0;border-top:1px solid var(--border)}
.card .stack{display:grid;gap:.625rem}
.card .field{display:grid;gap:.375rem;margin:0 0 .75rem}
.card .field label{font-size:.8125rem;font-weight:500}
.card .field input{width:100%;height:2.75rem;padding:0 .75rem;border:1px solid var(--input);
border-radius:calc(var(--radius) - 2px);background:var(--background);color:var(--foreground);font:inherit;
font-size:1rem}
.card .field input::placeholder{color:var(--muted-foreground);opacity:.65}
.card .field input:focus-visible{outline:none;border-color:var(--ring);
box-shadow:0 0 0 3px color-mix(in oklab,var(--ring) 50%,transparent)}
.card .field input.digits{height:3.25rem;padding:0 0 0 .3em;font-family:${MONO};font-size:1.5rem;
letter-spacing:.3em;text-align:center}
.card .field input.letters{font-family:${MONO};letter-spacing:.12em;text-align:center;text-transform:uppercase}
.card .fine{margin:1.25rem 0 0;font-size:.8125rem;line-height:1.5;color:var(--muted-foreground);text-align:center;
text-wrap:balance}
.card .others{display:flex;flex-wrap:wrap;align-items:center;justify-content:center;gap:.25rem 1.25rem;
margin:1rem 0 0;font-size:.875rem}
.card .others a{color:var(--muted-foreground);font-weight:400}.card .others a:hover{color:var(--foreground)}
.pair{display:flex;align-items:center;justify-content:center;margin:0 0 1.25rem}
.pair span{display:grid;place-items:center;width:3rem;height:3rem;overflow:hidden;border:1px solid var(--border);
border-radius:.75rem;background:var(--background);color:var(--muted-foreground)}
.pair i{width:1.75rem;border-top:2px dotted var(--muted-foreground);opacity:.55}
.pair img{display:block}.pair .mark{width:auto;height:2rem}.pair svg{width:1.5rem;height:1.5rem}
.card .by{margin:-.75rem 0 1.25rem;font-size:.875rem;color:var(--muted-foreground);text-align:center;
overflow-wrap:anywhere}
.card .by strong{color:var(--foreground);font-weight:500}
.card .inset{margin:0 0 1.25rem;padding:.75rem .875rem;border-radius:calc(var(--radius) - 2px);background:var(--muted);
font-size:.875rem;line-height:1.5}
.card .inset p{margin:0 0 .375rem;color:var(--muted-foreground)}
.card .inset ul{margin:0;padding:0;list-style:none}
.card .inset li{position:relative;padding-left:1.375rem}.card .inset li+li{margin-top:.25rem}
.card .inset li::before{content:"";position:absolute;left:.125rem;top:.3em;width:.625rem;height:.3125rem;
border:solid var(--brand-text);border-width:0 0 2px 2px;transform:rotate(-45deg)}
.card .inset table{width:100%;border-collapse:collapse}
.card .inset th{width:1%;padding:.125rem 1rem .125rem 0;color:var(--muted-foreground);font-weight:400;text-align:left;
vertical-align:top;white-space:nowrap}
.card .inset td{padding:.125rem 0;overflow-wrap:anywhere}
.card .shown{margin:0 0 1.25rem;padding:.875rem .5rem .875rem calc(.5rem + .14em);
border:1px dashed var(--muted-foreground);border-radius:var(--radius);font-family:${MONO};font-size:1.5rem;
font-weight:600;line-height:1.2;letter-spacing:.14em;text-align:center}
.card-under{max-width:26rem;margin:1rem 0 0;font-size:.8125rem;line-height:1.5;color:var(--muted-foreground);
text-align:center;overflow-wrap:anywhere}
.card-under.who{display:flex;flex-wrap:wrap;justify-content:center;gap:.125rem 1rem}
.card-under.who span{min-width:0;overflow-wrap:anywhere}
.card-under form{display:inline;margin:0}.card-under .btn.quiet{font-size:inherit}
.card-under strong{color:var(--foreground);font-weight:500}
.card-foot{display:flex;flex-wrap:wrap;justify-content:center;gap:.25rem 1.25rem;margin-top:auto;padding-top:3rem;
font-size:.8125rem}
.card-foot a{color:var(--muted-foreground);text-decoration:none}
.card-foot a:hover{color:var(--foreground);text-decoration:underline;text-underline-offset:4px}
@media (max-width:479.98px){.site-main.card-page{padding-top:2rem}.card{padding:1.5rem 1.25rem}}`;

const FOOT = html`<nav class="card-foot" aria-label="About cad.fun"><a href="/terms">Terms</a>
<a href="/privacy">Privacy</a><a href="/acceptable-use">Acceptable use</a></nav>`;

/** A page of one card: the logo, leading home, the card, and under it what the page adds (who is signed in, where
 * abuse is reported). */
export function cardPage(title: string, card: Html, options: PageOptions & { under?: Html | "" } = {}): Response {
  const { under, ...rest } = options;
  return page(title, html`<a class="card-home" href="/" aria-label="cad.fun home">${new Html(cadFunLogo())}</a>
<section class="card">${card}</section>
${under ?? ""}
${FOOT}`, { ...rest, card: true, style: CARD });
}

/** One notice: a refusal (`bad`, said aloud), a warning, or a plain line. Nothing for no text. */
export function notice(text: string | Html | undefined, kind: "bad" | "warn" | "note" = "bad"): Html | "" {
  if (!text) return "";
  return kind === "bad" ? html`<p class="notice bad" role="alert">${text}</p>`
    : html`<p class="notice${kind === "warn" ? " warn" : ""}">${text}</p>`;
}

/** Under a card that grants access: whose account it would be, by name where it has one, and Switch account, which
 * signs out and comes back to `next` after signing in as someone else; one line where both fit, else two. */
export function signedInAs(who: { email: string; name?: string }, next: string): Html {
  const shown = who.name ? html`<strong>${who.name}</strong> (${who.email})` : html`<strong>${who.email}</strong>`;
  return html`<div class="card-under who"><span>Signed in as ${shown}</span><form method="post" action="/signout">
<input type="hidden" name="next" value="${next}"><button class="btn quiet">Switch account</button></form></div>`;
}

/** Two marks joined: the service's, and the other side's (an app's picture, or a glyph). */
export function pair(other: Html): Html {
  return html`<div class="pair" aria-hidden="true"><span><img class="mark" src="/brand/cadfun-mark.svg" width="32"
height="32" alt=""></span><i></i><span>${other}</span></div>`;
}

function glyph(paths: string): Html {
  return new Html('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" '
    + `stroke-linejoin="round" aria-hidden="true" focusable="false">${paths}</svg>`);
}

/** A terminal's prompt, for the command line; and four tiles, for an app the service does not know. */
export const TERMINAL = glyph('<path d="m5 8 4 4-4 4"/><path d="M12 16h7"/>');
export const SOME_APP = glyph('<rect x="4" y="4" width="6.5" height="6.5" rx="1.5"/><rect x="13.5" y="4" width="6.5" '
  + 'height="6.5" rx="1.5"/><rect x="4" y="13.5" width="6.5" height="6.5" rx="1.5"/><rect x="13.5" y="13.5" width="6.5" '
  + 'height="6.5" rx="1.5"/>');

/** Google's mark, in its own four colours, as its sign-in button carries it. */
export const GOOGLE_MARK = new Html('<svg viewBox="0 0 48 48" aria-hidden="true" focusable="false">'
  + '<path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 '
  + '13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z"/><path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02'
  + 'h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z"/><path fill="#FBBC05" d="M10.53 28.59'
  + 'c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z"/>'
  + '<path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22'
  + '-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z"/></svg>');
