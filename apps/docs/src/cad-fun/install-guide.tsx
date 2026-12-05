import type { ReactNode } from "react";
import type { AppRoute, Block, Inline, InstallRoutes } from "@/cad-fun/install-routes";
import { INSTALL_GUIDE_URL } from "@/cad-fun/install-routes";
import { installCommands, installSummary } from "@/lib/content";
import { cn } from "@/lib/utils";
import { withCode } from "@/lib/with-code";

/**
 * cad.fun's install guide: how a person connects their agent, in two kinds. A coding agent (Claude Code,
 * Codex and every app docs/install.md names) gets the text-to-cad plugin -- all at once with the one-line
 * install, or app by app: its listing where it has one, otherwise its commands -- then signs in with
 * `cad login`. A chatbot (claude.ai, ChatGPT) adds cad.fun's MCP server as a connector and signs in there.
 *
 * It needs no script: each choice is a radio button, and what it shows is chosen in CSS (`:has(:checked)`),
 * so the kinds and the apps switch, and are reached by the keyboard, as a page's own controls are. Every
 * command is selected whole by a click, to copy.
 */

// The ids of the guide's controls: one guide on a page.
const KIND = "cf-kind";
const CODING = "cf-coding";
const CHAT = "cf-chat";

// A choice: a radio button inside its label, the label drawn as a tab, marked while it is chosen and
// ringed while the keyboard is on it.
function Choice({ name, value, checked, children }: { name: string; value: string; checked?: boolean; children: ReactNode }) {
  return (
    <label
      className={cn(
        "relative cursor-pointer rounded-full px-3 py-1.5 text-sm font-medium whitespace-nowrap text-muted-foreground transition hover:text-foreground",
        "has-[:checked]:bg-background has-[:checked]:text-foreground has-[:checked]:shadow-xs",
        "has-[:focus-visible]:ring-3 has-[:focus-visible]:ring-ring/50",
      )}
    >
      <input type="radio" name={name} id={`${name}-${value}`} value={value} defaultChecked={checked} className="sr-only" />
      {children}
    </label>
  );
}

// What a choice shows: hidden until its radio button is chosen.
function Shown({ name, value, children }: { name: string; value: string; children: ReactNode }) {
  return (
    <div data-shown={`${name}-${value}`} className={`hidden group-has-[#${name}-${value}:checked]/guide:block`}>
      {children}
    </div>
  );
}

function Code({ code, prompt }: { code: string; prompt?: string }) {
  return (
    <pre className="overflow-x-auto rounded-xl border border-border bg-muted/50 px-4 py-3 text-left font-mono text-[13px] leading-6">
      <code className="flex gap-3 text-foreground">
        {prompt ? <span className="shrink-0 select-none text-muted-foreground" aria-hidden="true">{prompt}</span> : null}
        <span className="select-all whitespace-pre">{code}</span>
      </code>
    </pre>
  );
}

function Text({ content }: { content: Inline[] }) {
  return content.map((part, index) => {
    if (part.kind === "code") return <code key={index} className="whitespace-nowrap rounded-md bg-muted px-[0.3em] py-[0.1em] font-mono text-[0.86em] text-foreground">{part.text}</code>;
    if (part.kind === "strong") return <strong key={index} className="font-semibold text-foreground">{part.text}</strong>;
    if (part.kind === "link") {
      return (
        <a key={index} href={part.href} target="_blank" rel="noreferrer" className="font-medium text-foreground underline underline-offset-4">
          {part.text}
        </a>
      );
    }
    return part.text;
  });
}

const PROMPTS: Record<string, string> = { bash: "$", powershell: ">" };

function Blocks({ blocks }: { blocks: Block[] }) {
  return blocks.map((block, index) => {
    if (block.kind === "heading") return <h4 key={index} className="pt-2 text-sm font-medium text-foreground">{block.text}</h4>;
    if (block.kind === "paragraph") return <p key={index}><Text content={block.content} /></p>;
    if (block.kind === "code") return <Code key={index} code={block.code} prompt={PROMPTS[block.language]} />;
    if (block.kind === "list") {
      return (
        <ol key={index} className="list-decimal space-y-2 pl-5 marker:text-muted-foreground">
          {block.items.map((item, at) => <li key={at} className="space-y-2 pl-1"><Blocks blocks={item} /></li>)}
        </ol>
      );
    }
    return (
      <div key={index} className="overflow-x-auto rounded-xl border border-border">
        <table className="w-full border-collapse text-sm leading-6">
          <thead>
            <tr>{block.head.map((cell, at) => <th key={at} className="border-b border-border bg-muted/60 px-3 py-2 text-left font-medium whitespace-nowrap text-foreground"><Text content={cell} /></th>)}</tr>
          </thead>
          <tbody>
            {block.rows.map((row, at) => (
              <tr key={at}>{row.map((cell, column) => <td key={column} className="border-b border-border px-3 py-1.5 align-top whitespace-nowrap"><Text content={cell} /></td>)}</tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  });
}

function Step({ number, title, children }: { number: number; title: string; children: ReactNode }) {
  return (
    <li className="grid grid-cols-[1.75rem_minmax(0,1fr)] gap-x-3">
      <span className="flex size-7 items-center justify-center rounded-full border border-border text-xs font-medium text-muted-foreground tabular-nums" aria-hidden="true">
        {number}
      </span>
      <div className="min-w-0 space-y-3 pt-0.5">
        <h3 className="text-base font-medium text-foreground">{title}</h3>
        <div className="space-y-3 text-sm leading-6 text-muted-foreground">{children}</div>
      </div>
    </li>
  );
}

// A row of choices, wrapping onto as many lines as it needs, so every one is in sight.
function Choices({ label, children }: { label: string; children: ReactNode }) {
  return (
    <fieldset className="min-w-0">
      <legend className="sr-only">{label}</legend>
      <div className="flex flex-wrap gap-1 rounded-3xl bg-muted p-1">
        {children}
      </div>
    </fieldset>
  );
}

function AppPanel({ app, cad }: { app: AppRoute; cad: string }) {
  return (
    <div className="space-y-3">
      <Blocks blocks={app.blocks} />
      <p>
        With the plugin alone, install cad too, which its skills and <code className="font-mono whitespace-nowrap text-foreground">cad login</code> run on:
      </p>
      <Code code={cad} prompt="$" />
    </div>
  );
}

function CodingAgents({ routes }: { routes: InstallRoutes }) {
  return (
    <ol className="space-y-8">
      <Step number={1} title="Install the plugin">
        <Choices label="Your agent">
          <Choice name={CODING} value="all" checked>Every agent</Choice>
          {routes.apps.map((app) => <Choice key={app.id} name={CODING} value={app.id}>{app.name}</Choice>)}
        </Choices>
        <Shown name={CODING} value="all">
          <div className="space-y-3">
            <p>One command installs cad and the plugin in every agent app on your computer.</p>
            {installCommands.map(({ system, language, command }) => (
              <div key={system} className="space-y-1.5">
                <p className="text-xs font-medium tracking-[0.1em] uppercase">{system}</p>
                <Code code={command} prompt={PROMPTS[language]} />
              </div>
            ))}
            <p>{withCode(installSummary)}</p>
          </div>
        </Shown>
        {routes.apps.map((app) => (
          <Shown key={app.id} name={CODING} value={app.id}>
            <AppPanel app={app} cad={routes.cad} />
          </Shown>
        ))}
        <p>
          Updating and removing it, app by app:{" "}
          <a href={INSTALL_GUIDE_URL} target="_blank" rel="noreferrer" className="font-medium text-foreground underline underline-offset-4">
            the install guide
          </a>
          .
        </p>
      </Step>
      <Step number={2} title="Sign in to cad.fun">
        <Code code="cad login" prompt="$" />
        <p>It shows a code and opens cad.fun to allow it. Your account is made the first time you sign in.</p>
      </Step>
      <Step number={3} title="Ask for a model">
        <p>
          Your agent builds it on your computer. <code className="font-mono whitespace-nowrap text-foreground">cad push FILE</code> puts
          it in your account on cad.fun, where you open it in the browser;{" "}
          <code className="font-mono whitespace-nowrap text-foreground">--share</code> also makes a link anyone can open.
        </p>
      </Step>
    </ol>
  );
}

const CHATBOTS = [
  {
    id: "claude",
    name: "claude.ai",
    add: "In claude.ai's settings, add a custom connector with this address:",
  },
  {
    id: "chatgpt",
    name: "ChatGPT",
    add: "In ChatGPT's settings, add a custom app (an MCP connector) with this address:",
  },
];

function Chatbots({ mcpUrl }: { mcpUrl: string }) {
  return (
    <div className="space-y-6">
      <Choices label="Your chatbot">
        {CHATBOTS.map((bot, index) => <Choice key={bot.id} name={CHAT} value={bot.id} checked={index === 0}>{bot.name}</Choice>)}
      </Choices>
      {CHATBOTS.map((bot) => (
        <Shown key={bot.id} name={CHAT} value={bot.id}>
          <ol className="space-y-8">
            <Step number={1} title="Add cad.fun's MCP server">
              <p>{bot.add}</p>
              <Code code={mcpUrl} />
            </Step>
            <Step number={2} title="Sign in to cad.fun">
              <p>Connect it, then sign in to cad.fun and allow {bot.name} to use your account. Your account is made the first time you sign in.</p>
            </Step>
            <Step number={3} title="Ask for a model">
              <p>
                {bot.name} writes it and builds it on cad.fun, on a machine of your account&rsquo;s own, then shows it in
                the chat where it can, or gives you its link to open in the browser.
              </p>
            </Step>
          </ol>
        </Shown>
      ))}
    </div>
  );
}

/** The guide: the two kinds, and each one's steps. `mcpUrl` is the MCP server's address. */
export function InstallGuide({ routes, mcpUrl }: { routes: InstallRoutes; mcpUrl: string }) {
  return (
    <div className="group/guide space-y-6">
      <fieldset className="flex justify-start">
        <legend className="sr-only">Your agent is</legend>
        <div className="flex rounded-full bg-muted p-1">
          <Choice name={KIND} value="coding" checked>Coding agents</Choice>
          <Choice name={KIND} value="chat">Chatbots</Choice>
        </div>
      </fieldset>
      <Shown name={KIND} value="coding">
        <div className="space-y-6">
          <p className="text-sm leading-6 text-muted-foreground">
            Claude Code, Codex and every other coding agent get the text-to-cad plugin, from the app&rsquo;s own
            plugin directory where it lists it, and sign in to cad.fun with cad.
          </p>
          <CodingAgents routes={routes} />
        </div>
      </Shown>
      <Shown name={KIND} value="chat">
        <div className="space-y-6">
          <p className="text-sm leading-6 text-muted-foreground">
            claude.ai and ChatGPT connect to cad.fun&rsquo;s MCP server, which builds on cad.fun.
          </p>
          <Chatbots mcpUrl={mcpUrl} />
        </div>
      </Shown>
    </div>
  );
}
