/**
 * The mail a sign-in code goes in: one subject, and the same words twice, as plain text and as HTML. The HTML is
 * the service's name, a line, the code large, and what holds for it; it draws nothing from anywhere (no picture, no
 * link that counts an opening, no font), so a mail program shows it whole without asking, and its colours follow a
 * reader's dark theme where the program lets them. The colours are the pages' palette's, written out: a mail takes
 * no stylesheet but its own, and few mail programs read a colour that is not a hex one.
 */

import { escape } from "../pages/page";

export interface CodeMail {
  subject: string;
  text: string;
  html: string;
}

const HOLDS = "It works for 10 minutes, and only in the browser that asked for it.";
const IGNORE = "If you did not ask to sign in, ignore this mail: nothing happens without the code.";

/** The mail of `code`, asked for to sign in as `email`. */
export function codeMail(code: string, email: string): CodeMail {
  const subject = `${code} is your cad.fun code`;
  const text = `cad.fun\n\nYour code to sign in as ${email} is ${code}.\n\n${HOLDS}\n\n${IGNORE}\n`;
  const sans = "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif";
  const mono = "font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace";
  const html = `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark"><meta name="supported-color-schemes" content="light dark">
<title>${escape(subject)}</title>
<style>@media (prefers-color-scheme:dark){.ground{background:#1f2228!important}.sheet{background:#282b33!important;
border-color:#3b404c!important}.ink{color:#f5f5f5!important}.soft{color:#aeb5c1!important}
.code{background:#1f2228!important;border-color:#3b404c!important;color:#f5f5f5!important}
.rule{border-color:#3b404c!important}}</style></head>
<body class="ground" style="margin:0;padding:24px 12px;background:#f5f7f9;${sans}">
<div style="display:none;max-height:0;overflow:hidden">Enter it in the browser where you asked to sign in. ${escape(HOLDS)}</div>
<div class="sheet" style="max-width:440px;margin:0 auto;padding:32px 28px;background:#ffffff;border:1px solid #dde2e8;border-radius:14px">
<p class="ink" style="margin:0 0 24px;font-size:20px;line-height:1;font-weight:700;letter-spacing:.02em;color:#1a1a1a">cad.fun</p>
<p class="ink" style="margin:0 0 16px;font-size:16px;line-height:1.5;color:#1a1a1a">Your code to sign in as <strong>${escape(email)}</strong>:</p>
<p class="code" style="margin:0 0 20px;padding:16px 8px;background:#f5f7f9;border:1px solid #dde2e8;border-radius:10px;${mono};font-size:30px;line-height:1.2;font-weight:700;letter-spacing:.18em;text-align:center;color:#1a1a1a">${escape(code)}</p>
<p class="ink" style="margin:0 0 20px;font-size:15px;line-height:1.5;color:#1a1a1a">${escape(HOLDS)}</p>
<hr class="rule" style="margin:0 0 16px;border:0;border-top:1px solid #dde2e8">
<p class="soft" style="margin:0;font-size:13px;line-height:1.5;color:#6b7482">${escape(IGNORE)}</p>
</div></body></html>
`;
  return { subject, text, html };
}
