/**
 * The facts the service's Terms of Use and Privacy Policy are filled in with, in one place. A fact that is `null` is
 * not settled yet: each document then says what holds without it (the line that would name it is left out, or
 * points to the contact details), and names it as soon as it is set here.
 */

export interface LegalFacts {
  /** Who provides the service. */
  operator: string;
  /** The short name the documents call the operator by. */
  short: string;
  /** What the service is, completing "<operator> provides ...". */
  description: string;
  /** The service's addresses. */
  site: string;
  mcp: string;
  /** When the documents were last revised, and from when they apply (`null`: from when they are posted). */
  revised: string;
  effective: string | null;
  /** The year of the copyright notice. */
  copyrightYear: string;
  /** Who may use the service: the minimum age. */
  minimumAge: number;
  /** How to reach the operator, for every purpose (questions, privacy requests, legal and copyright notices): each
   * way that is set is listed. */
  contact: { email: string | null; postal: string | null; phone: string | null; web: string | null };
  /** The country the operator is headquartered in. */
  headquarters: string | null;
  /** The law that governs the Terms, and the courts of their disputes (a county and state). */
  governingLaw: string | null;
  venue: string | null;
  /** Where the notice that starts a dispute, and an arbitration opt-out, are sent, when not the contact email. */
  disputesAddress: string | null;
  /** The operator's representatives under the EU and UK GDPR, and its data protection officer. */
  euRepresentative: string | null;
  ukRepresentative: string | null;
  dataProtectionOfficer: string | null;
}

export const FACTS: LegalFacts = {
  operator: "Thompson Labs LLC",
  short: "Thompson Labs",
  description: "cad.fun, a hosted service for storing, building, viewing and sharing computer-aided design (CAD) models "
    + "and files, with an API and an MCP server that the apps and AI agents you choose can use on your behalf",
  site: "cad.fun",
  mcp: "mcp.cad.fun",
  revised: "December 5, 2026",
  effective: null,
  copyrightYear: "2026",
  minimumAge: 18,
  contact: { email: "contact@cad.fun", postal: null, phone: null, web: null },
  headquarters: null,
  governingLaw: null,
  venue: null,
  disputesAddress: null,
  euRepresentative: null,
  ukRepresentative: null,
  dataProtectionOfficer: null,
};

/** The ways to reach the operator, as a Markdown list. */
export function contactList(facts: LegalFacts = FACTS): string {
  const { email, postal, phone, web } = facts.contact;
  return [
    email && `- **Email**: [${email}](mailto:${email})`,
    postal && `- **Mail**: ${postal}`,
    phone && `- **Phone**: ${phone}`,
    web && `- **Online**: [${web.replace(/^https:\/\//, "")}](${web})`,
  ].filter(Boolean).join("\n");
}

/** The line a document's head carries: when it applies, and when it was last revised; `where` is what the document
 * calls the service ("the Site", "the Service"). */
export function dates(where: string, facts: LegalFacts = FACTS): string {
  return `${facts.effective ? `Effective as of ${facts.effective}` : `Effective as of its posting on ${where}`}. `
    + `Last revised ${facts.revised}.`;
}
