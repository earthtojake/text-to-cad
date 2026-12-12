/** `/acceptable-use`: what may not be shared on cad.fun, how reports are reviewed, removal and suspension, how to
 * report and to contest, copyright notices, and child sexual abuse material. */

import { FACTS } from "../legal/facts";
import { ABUSE_ADDRESS, FOOTER, html, page } from "./page";

/**
 * OWNER TO SUPPLY: the one fact of this page alone, which only the service's owner can state. Left null, it is left
 * off the page (nothing false or placeholder is shown); set it to its text once it is known.
 * - `dmcaAgent`: the agent designated with the U.S. Copyright Office to receive copyright notices (name, and the
 *   address it is registered at), where one is registered; notices go to the abuse address either way.
 *
 * Who operates the service and its postal address are the Terms' and the Privacy Policy's too: `FACTS`
 * (`../legal/facts.ts`), read here, the address left off while it is null there.
 */
export const OWNER_FACTS: { dmcaAgent: string | null } = {
  dmcaAgent: null,
};

const MAIL = html`<a href="mailto:${ABUSE_ADDRESS}">${ABUSE_ADDRESS}</a>`;

/** `GET /acceptable-use`. */
export function rulesPage(): Response {
  const { dmcaAgent } = OWNER_FACTS;
  const { operator, contact: { postal: postalAddress } } = FACTS;
  return page("Acceptable use and reporting", html`<h1>Acceptable use and reporting</h1>
<p>cad.fun keeps the CAD files people publish and shares them by public link. These rules hold for everything you
push, build or share on it, which ${operator} operates.</p>

<h2>What may not be shared</h2>
<ul>
<li>Anything illegal, and anything that helps someone break the law.</li>
<li>Anything that infringes someone else's copyright, trademark or other rights.</li>
<li>Malware, phishing, or a file made to deceive or harm whoever opens it.</li>
<li>Harassment or threats, or someone's personal data shared without their consent.</li>
<li>Child sexual abuse material, or anything that sexualises a minor.</li>
</ul>
<p>Nor may the service be used to attack it or anyone else: probing it, overloading it, or getting around its
limits.</p>

<h2>Reporting</h2>
<p>Anyone can report a share, with no account: follow the Report link on its page, or use <a href="/report">the
report form</a>, or write to ${MAIL}. A person reviews every report. A share that breaks these rules is taken down:
its link stops working for everyone but its owner, who is told why on their home page, and the same files are not
shared again, from any account. An account that breaks them may be
suspended: it cannot sign in, publish or build, its shares stop working, and it is told why when it signs in.</p>

<h2>Contesting a removal</h2>
<p>If you think a share of yours was taken down, or your account suspended, by mistake, write to ${MAIL} from your
account's email address, naming the share or the account and saying why. We review it and answer; what was removed in
error is restored.</p>

<h2 id="copyright">Copyright notices</h2>
<p>If you believe a share infringes your copyright, send a notice to ${MAIL}${dmcaAgent
    ? html`, or to our designated agent, ${dmcaAgent}` : ""}. Under the Digital Millennium Copyright Act (17 U.S.C.
512(c)(3)) a notice must contain:</p>
<ul>
<li>your physical or electronic signature, as the owner or someone authorised to act for them;</li>
<li>the copyrighted work you say is infringed;</li>
<li>the link of each share you say infringes it;</li>
<li>your name, postal address, telephone number and email address;</li>
<li>a statement that you believe in good faith that the use is not authorised by the owner, its agent or the law;</li>
<li>a statement that the notice is accurate and, under penalty of perjury, that you are the owner or authorised to
act for them.</li>
</ul>
<p>We take down what a complete notice names and tell its owner, who may send a counter-notice to the same address
(17 U.S.C. 512(g)(3)): their signature; the share taken down and its link; a statement under penalty of perjury that
they believe in good faith it was removed by mistake or misidentification; their name, address and telephone number;
and their consent to the jurisdiction of the federal court for their address (or, outside the United States, any
judicial district where the service may be found) and to accept service from whoever sent the notice. An account that
infringes again and again is suspended.</p>

<h2>Child sexual abuse material</h2>
<p>Apparent child sexual abuse material is removed, the account that shared it is suspended, and it is reported to
the National Center for Missing &amp; Exploited Children (NCMEC).</p>
${postalAddress ? html`<h2>Post</h2><p>${postalAddress}</p>` : ""}
${FOOTER}`);
}
