/** The frame as the pages the function writes itself wear it: sign-in's pages, the device flow's, an app's consent,
 * the account page and the page of nothing (cad_fun/auth/pages.py and cad_fun/page.py, through auth/basics.py's
 * `page`). They are answered by the function, not read from the bucket, so the build writes the frame out for them
 * (`frame`, which ../render.mjs's `frameModule` makes cad_fun/auth/frame.py from; `node apps/hosted/site/render.mjs
 * --frame` writes it again, and render.test.mjs holds it to this): the site's one stylesheet (`page.ts`'s, then what
 * these pages add to it, below), its header for each reader, its footer, its icons, and the marks of the two
 * providers a person signs in with. So a page of the function is the site's own to look at, and has no style, header
 * or footer of its own.
 *
 * What these pages add: a page of one thing to do is a card (`site-card`), in the middle of the page (`site-stage`),
 * which a phone shows with no edge, as wide as its screen; the account page is the width of a document
 * (`site-settings`), each part of it a panel, the last a danger's. Their colours are the palette's, as the frame's are.
 */

import { GITHUB_MARK, header, type Header, ICONS, mark, SITE_FOOTER, STYLE as PAGE_STYLE } from "./page";

const STYLE = `.site-stage{flex:1 0 auto;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:1.25rem;
width:100%;padding:3rem 1rem 4rem;overflow-wrap:break-word}
.site-card{width:100%;max-width:26rem;padding:2rem;border:1px solid var(--border);border-radius:calc(var(--radius) + 4px);
background:var(--card);color:var(--card-foreground);box-shadow:0 1px 2px 0 rgb(0 0 0 / .05)}
.site-card>:last-child{margin-bottom:0}
.site-card h1{font-size:1.5rem;margin:0 0 1.25rem}
.site-card h1+p:not(.notice){margin-top:-.75rem}
.site-card hr{margin:1.25rem 0}
.site-card :is(button,a.btn){height:2.5rem}
.site-stage .site-foot{width:100%;max-width:26rem;margin:0;text-align:center;font-size:.8125rem;line-height:1.6;
color:var(--muted-foreground)}
.site-foot a,.fine a{font-weight:400;color:inherit}
.lead{margin:0 0 1.25rem;color:var(--muted-foreground)}
.lead strong{font-weight:500;color:var(--foreground);overflow-wrap:anywhere}
.site-text .fine{margin:1.25rem 0 0;font-size:.8125rem;line-height:1.6;color:var(--muted-foreground)}
.site-text .notice{margin:0 0 1.25rem;padding:.625rem .75rem;border:1px solid var(--border);
border-radius:calc(var(--radius) - 2px);background:var(--muted);font-size:.875rem;line-height:1.5;overflow-wrap:anywhere}
.site-text .notice.bad{border-color:var(--border-error);background:color-mix(in oklab,var(--destructive) 10%,transparent);
color:var(--foreground-error)}
.site-text .notice.warn{border-color:color-mix(in oklab,var(--warning) 55%,transparent);
background:color-mix(in oklab,var(--warning) 14%,transparent)}
.site-text .notice code{background:none;padding:0}
.ways{display:grid;gap:.5rem}
.ways svg{flex:none;width:1.125rem;height:1.125rem;margin-right:.625rem;fill:currentColor}
.site-text form.stack{flex-direction:column;flex-wrap:nowrap;align-items:stretch;margin:0}
.stack label{font-size:.875rem;font-weight:500}
.site-text .stack input{width:100%;height:2.5rem}
.stack button{margin-top:.5rem}
.site-text .stack input.code{height:3rem;padding:0 .5rem;text-align:center;font-size:1.375rem;letter-spacing:.2em}
.code::placeholder{color:var(--muted-foreground);opacity:.5}
.site-text .others{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:.25rem 1rem;
margin:1.25rem 0 0;font-size:.875rem}
.site-text .others form{margin:0}
.site-text button.link{height:auto;padding:0;border:0;border-radius:2px;background:none;box-shadow:none;font-size:inherit;
text-decoration:underline;text-decoration-color:var(--border);text-underline-offset:4px}
.site-text button.link:hover{background:none;color:var(--foreground);text-decoration-color:var(--foreground)}
.site-text button.link:focus-visible{outline:2px solid var(--ring);outline-offset:2px;box-shadow:none}
.site-text .shown{margin:0 0 1.25rem;padding:.875rem .5rem;border:1px solid var(--border);border-radius:var(--radius);
background:var(--muted);text-align:center;font:600 1.5rem/1.2 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
letter-spacing:.15em}
.site-card table{display:table;width:100%;margin:0}
.site-card th{width:1%;padding-right:1.5rem;white-space:nowrap;font-weight:400;color:var(--muted-foreground)}
.site-card td{padding-right:0;overflow-wrap:anywhere}
.site-card tr:last-child>*{border-bottom:0}
.by{color:var(--muted-foreground)}.by strong{font-weight:500;color:var(--foreground)}
.site-text .acts{display:flex;flex-wrap:nowrap;gap:.5rem;margin:1.5rem 0 0}
.acts>*{flex:1 1 0;min-width:0}
.site-text .acts form{margin:0}.acts form button{width:100%}
.who{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:.5rem 1rem;margin:1.5rem 0 0;
padding-top:1rem;border-top:1px solid var(--border);font-size:.8125rem;line-height:1.5;color:var(--muted-foreground)}
.who span{min-width:0;overflow-wrap:anywhere}.who strong{font-weight:500;color:var(--foreground)}
.site-text .who form{margin:0}
.site-text .who button{height:2rem;padding:0 .625rem;font-size:.8125rem}
.profile{display:flex;flex-wrap:wrap;align-items:flex-start;justify-content:space-between;gap:.75rem 1rem;margin:0 0 1.5rem}
.profile>div{min-width:0}
.site-text .profile h1{margin:0 0 .25rem;overflow-wrap:anywhere}
.site-text .profile p,.site-text .profile form{margin:0}
.panel{margin:1.5rem 0 0;padding:1.25rem 1.5rem 1.5rem;border:1px solid var(--border);border-radius:var(--radius);
background:var(--card);color:var(--card-foreground)}
.site-text .panel h2{margin:0 0 .25rem;padding:0;border:0;font-size:1.0625rem}
.site-text .panel>p{margin:0 0 1rem;font-size:.875rem;line-height:1.6}
.site-text .panel>:last-child{margin-bottom:0}
.panel.danger{border-color:var(--border-error)}
.site-text .panel.danger h2{color:var(--foreground-error)}
.site-text .rows{list-style:none;margin:0 0 1rem;padding:0;border:1px solid var(--border);
border-radius:calc(var(--radius) - 2px)}
.site-text .rows li{display:flex;align-items:center;justify-content:space-between;gap:.5rem 1rem;margin:0;padding:.625rem .875rem}
.rows li+li{border-top:1px solid var(--border)}
.rows li>div{display:flex;flex-direction:column;min-width:0;line-height:1.5;overflow-wrap:anywhere}
.rows li>div>:first-child{font-weight:500}
.rows .muted{font-size:.8125rem}
.site-text .rows form{flex:none;margin:0}
.site-text .rows :is(button,a.btn){height:2rem;padding:0 .75rem;font-size:.8125rem}
.rows a.btn{flex:none}
.site-text form.make{display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:end;gap:.75rem 1rem;margin:1.25rem 0 0}
.site-text :is(.make,.sure) label:not(.check){flex-direction:column;flex-wrap:nowrap;align-items:stretch;gap:.25rem;
font-size:.875rem;font-weight:500}
.make .check{align-self:center;font-size:.875rem}
.make button{justify-self:end}
.site-text form.sure{align-items:flex-end;gap:.75rem 1rem;margin:0}
.site-text .sure label{flex:1 1 16rem;min-width:0;font-weight:400}
.site-text :is(.make,.sure) :is(input:not([type=checkbox]),select){width:100%}
@media (max-width:639.98px){.site-stage{justify-content:flex-start;padding:2rem 1rem 3rem}
.site-card{padding:0;border:0;border-radius:0;background:none;box-shadow:none}
.site-main.site-settings{padding-top:1.75rem}
.panel{padding:1rem 1rem 1.25rem}
.site-text form.make{grid-template-columns:minmax(0,1fr)}.make button{justify-self:stretch}
.site-text .sure button{flex:1 1 100%}}`;

/** Google's mark, in its own four colours, as its sign-in button carries it. */
const GOOGLE = '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">'
  + '<path fill="#4285f4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92a5.06 5.06 0 0 1-2.2 3.32v2.77h3.57c2.08-1.92 3.27-4.74 3.27-8.1Z"/>'
  + '<path fill="#34a853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84A11 11 0 0 0 12 23Z"/>'
  + '<path fill="#fbbc05" d="M5.84 14.1a6.6 6.6 0 0 1 0-4.2V7.07H2.18a11 11 0 0 0 0 9.86l3.66-2.84Z"/>'
  + '<path fill="#ea4335" d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15A11 11 0 0 0 2.18 7.07l3.66 2.84C6.71 7.31 9.14 5.38 12 5.38Z"/></svg>';

const HEADERS: readonly Header[] = ["visitor", "member", "plain"];

/** The frame, each part the text a page is written with. `style` is the one stylesheet in a page's head, which its
 * policy names by its hash; `headers`, the site's header by who reads the page; `footer`, the site's footer. */
export function frame(): { style: string; headers: Record<Header, string>; footer: string; icons: string;
  github: string; google: string } {
  return {
    style: `${PAGE_STYLE}\n${STYLE}`,
    headers: Object.fromEntries(HEADERS.map((kind) => [kind, header(kind).text])) as Record<Header, string>,
    footer: SITE_FOOTER.text,
    icons: ICONS.text,
    github: mark(GITHUB_MARK).text,
    google: GOOGLE,
  };
}
