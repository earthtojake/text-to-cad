/**
 * How a person's agent reaches a hosted service, as data a page draws: the agent apps, in the order a page offers
 * them, and for each its one action, the steps behind it (those that are the install guide's own route marked
 * `route`, for a page that shows the route itself), and the first thing to ask it. The service makes the guide and
 * names its apps; here is its shape (index.d.ts), `connectText`, which reads a line of it, and `readConnectGuide`,
 * which takes it back from JSON. Nothing here draws anything, reads a file, or knows an app by name.
 */

/** A line of the guide in its parts: text, and what it sets as code (between backticks). */
export function connectText(text) {
  return String(text).split(/(`[^`]+`)/).filter(Boolean)
    .map((part) => (part.length > 2 && part.startsWith("`") && part.endsWith("`") ? { code: true, text: part.slice(1, -1) } : { code: false, text: part }));
}

const text = (value) => typeof value === "string" && value.length > 0;
const link = (value) => Boolean(value) && text(value.label) && typeof value.href === "string" && /^https:\/\//.test(value.href);
const copies = (value) => value === undefined || (Array.isArray(value) && value.every((copy) => copy && text(copy.text) && text(copy.label)));
function action(value) {
  if (!value || typeof value !== "object") return false;
  if (value.kind === "send") return text(value.to) && text(value.text);
  if (value.kind === "steps") return text(value.label) && text(value.short);
  if (value.kind === "run") {
    return Array.isArray(value.commands) && value.commands.length > 0
      && value.commands.every((command) => command && text(command.system) && text(command.text) && text(command.label));
  }
  return value.kind === "open" && text(value.short) && link(value);
}
function agent(value) {
  return Boolean(value) && typeof value === "object" && text(value.id) && /^[a-z0-9-]+$/.test(value.id) && text(value.name)
    && (value.kind === "chat" || value.kind === "coding") && (value.icon === null || (text(value.icon) && /^[a-z0-9-]+$/.test(value.icon)))
    && typeof value.tab === "boolean" && text(value.title) && action(value.action)
    && Boolean(value.ask) && text(value.ask.to) && text(value.ask.text) && (value.ask.open === undefined || link(value.ask.open))
    && Array.isArray(value.steps) && value.steps.every((step) => step && text(step.title)
      && (step.route === undefined || step.route === true) && (step.text === undefined || text(step.text)) && (step.link === undefined || link(step.link)) && copies(step.copy));
}

/** A guide read back from JSON (its text, or the value parsed): the guide, or null where it is not one. A link that
 * leaves is https, so nothing a page shows from it runs script. */
export function readConnectGuide(value) {
  let guide = value;
  if (typeof value === "string") {
    try { guide = JSON.parse(value); } catch { return null; }
  }
  if (!guide || typeof guide !== "object" || !text(guide.service) || !text(guide.address)) return null;
  if (!Array.isArray(guide.agents) || guide.agents.length === 0 || !guide.agents.every(agent)) return null;
  if (!guide.agents.some((candidate) => candidate.tab)) return null;
  return guide;
}
