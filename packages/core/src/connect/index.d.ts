/** Something to copy: a command, an address or a prompt. */
export interface ConnectCopy {
  text: string;
  /** What its Copy button says to assistive technology. */
  label: string;
  /** A command's prompt, shown before it and never copied. */
  prompt?: "$" | ">";
  /** Whether it is prose, set on as many lines as it takes; else it is one line a row, as a command is. */
  lines?: boolean;
}

/** A link that leaves the page: https. */
export interface ConnectLink { label: string; href: string }

/** One step of connecting an app: what to do, how (code between backticks), a link to it and what to copy. */
export interface ConnectStep {
  title: string;
  /** Whether the step is the install guide's own route for the app: a page that has the route shows it in its place. */
  route?: true;
  text?: string;
  link?: ConnectLink;
  copy?: ConnectCopy[];
}

/** A command to run in a terminal, as one system takes it: `system` names it ("macOS / Linux", "Windows"). */
export interface ConnectCommand extends ConnectCopy { system: string }

/** An app's one action: a link that does it or leads to where it is done (`open`: the app's add-a-connector screen,
 * its plugin directory), its steps shown (`steps`), a prompt to copy and send to the app (`send`), or one command to
 * copy and run in a terminal, as each system takes it, the first the one shown first (`run`). */
export type ConnectAction =
  | ({ kind: "open"; short: string } & ConnectLink)
  | { kind: "steps"; label: string; short: string }
  | { kind: "send"; to: string; text: string }
  | { kind: "run"; commands: ConnectCommand[] };

/** The first thing to ask an app: a prompt to copy and send to `to`, and where the app takes one in its address, a
 * link to a new chat with it. A coding agent's also sets it up where it is not. */
export interface ConnectAsk { to: string; text: string; open?: ConnectLink }

export interface ConnectAgent {
  id: string;
  name: string;
  /** A chat app connects to the service's server; a coding agent takes the plugin and builds on the computer. */
  kind: "chat" | "coding";
  /** Its picture among the service's, `/agents/<icon>.svg`; null for none. */
  icon: string | null;
  /** Whether a page names it in its row; else it is under Other. */
  tab: boolean;
  /** Its steps' title. */
  title: string;
  action: ConnectAction;
  steps: ConnectStep[];
  ask: ConnectAsk;
}

export interface ConnectGuide {
  /** The service's name. */
  service: string;
  /** Where a chat app connects to it. */
  address: string;
  /** The named apps first, in the row's order. */
  agents: ConnectAgent[];
}

export declare function connectText(text: string): { code: boolean; text: string }[];
export declare function readConnectGuide(value: unknown): ConnectGuide | null;
