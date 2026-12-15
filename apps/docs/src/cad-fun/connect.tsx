import { connectText, type ConnectAgent, type ConnectCommand, type ConnectCopy, type ConnectGuide, type ConnectStep } from "@cad/core/connect";
import { ChevronDown, Copy, ExternalLink, X } from "lucide-react";
import type { ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

/**
 * How a person connects their agent, drawn from the one guide (`connect-guide.ts`): a row of tabs, one an agent app,
 * and under it the chosen app's one action -- a button that adds cad.fun to a chat app, a prompt to copy and send to
 * a coding agent, or the one command that installs text-to-cad for any agent -- with its steps a press away.
 *
 * It works with no script: each tab is a radio button, and what it shows is chosen in CSS (`:has(:checked)`, the
 * rules `chosenRules` writes for the guide's apps); Other is a popover the browser opens; "How to connect?" is a link
 * to the app's part of the install guide; and every command and prompt is selected whole by a click. The page's
 * script (`client.ts`, run by `ConnectScript`) adds what needs one: the Copy buttons, the steps in a popup over the
 * page, Other's menu closing on a choice, and the command of the visitor's own system shown first.
 */

/** The tabs' radio group: one on a page. */
export const AGENT = "cf-agent";
const radio = (agent: ConnectAgent) => `${AGENT}-${agent.id}`;
/** The popup that holds an app's steps. */
export const stepsPopup = (agent: ConnectAgent) => `cf-how-${agent.id}`;
/** Where an app's steps are in the install guide. */
export const stepsLink = (agent: ConnectAgent) => `/install#${agent.id}`;
// The named apps a narrow row keeps: the rest are in Other, first.
const KEPT = 2;

/** An app's picture, in the text's colour: its file (a light glyph on a black square) as a mask, its glyph alone in
 * view; an app with none shows nothing. */
export function AgentIcon({ agent, scope, className }: { agent: ConnectAgent; scope: string; className?: string }) {
  if (!agent.icon) return null;
  const mask = `cf-icon-${scope}-${agent.id}`;
  return (
    <svg viewBox="29 29 42 42" className={cn("size-4 shrink-0", className)} aria-hidden="true">
      <mask id={mask}>
        <image href={`/agents/${agent.icon}.svg`} width="100" height="100" />
      </mask>
      <rect width="100" height="100" fill="currentColor" mask={`url(#${mask})`} />
    </svg>
  );
}

function CopyButton({ label }: { label: string }) {
  return (
    // Hidden until the page's script, which copies, shows it.
    <button
      type="button"
      hidden
      data-copy=""
      aria-label={label}
      className="inline-flex h-7 shrink-0 cursor-pointer items-center gap-1.5 rounded-md border border-border bg-background px-2 text-xs font-medium text-foreground shadow-xs transition-colors hover:bg-accent hover:text-accent-foreground focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none"
    >
      <Copy className="size-3.5" aria-hidden="true" />
      <span data-copy-word="">Copy</span>
    </button>
  );
}

/** A prompt to copy and send: its title over its text, which a click selects whole. */
export function PromptBox({ title, text, label, className }: { title: string; text: string; label: string; className?: string }) {
  return (
    <div data-copy-box="" className={cn("w-full overflow-hidden rounded-xl border border-border bg-card text-left", className)}>
      <div className="flex min-h-11 items-center justify-between gap-3 border-b border-border py-1.5 pr-2 pl-3.5">
        <p className="min-w-0 text-sm font-medium text-foreground">{title}</p>
        <CopyButton label={label} />
      </div>
      {/* Four lines and the start of a fifth, fading out: the rest scrolls into view, clear of the fade. */}
      <pre className="max-h-[6.5rem] overflow-y-auto px-3.5 pt-2.5 pb-6 font-mono text-xs leading-5 whitespace-pre-wrap text-muted-foreground [mask-image:linear-gradient(to_bottom,#000_calc(100%_-_1.75rem),transparent)] [scrollbar-width:thin]">
        <code data-copy-text="" className="select-all">{text}</code>
      </pre>
    </div>
  );
}

/** A command or an address to copy: one line a row, scrolling sideways where it is long. */
export function CopyLine({ copy }: { copy: ConnectCopy }) {
  if (copy.lines) return <PromptBox title="Copy and send this" text={copy.text} label={copy.label} />;
  return (
    <div data-copy-box="" className="flex items-start gap-2 rounded-lg border border-border bg-muted/50 py-1.5 pr-1.5 pl-3 text-left">
      <pre className="min-w-0 flex-1 overflow-x-auto py-0.5 font-mono text-[13px] leading-6 text-foreground">
        <code className="flex gap-3">
          {copy.prompt ? <span className="shrink-0 text-muted-foreground select-none" aria-hidden="true">{copy.prompt}</span> : null}
          <span data-copy-text="" className="whitespace-pre select-all">{copy.text}</span>
        </code>
      </pre>
      <CopyButton label={copy.label} />
    </div>
  );
}

/** A line of the guide: its code, between backticks, set as code. */
export function GuideText({ text }: { text: string }) {
  return connectText(text).map((part, index) => (part.code
    ? <code key={index} className="rounded-md bg-muted px-[0.3em] py-[0.1em] font-mono text-[0.86em] text-foreground">{part.text}</code>
    : part.text));
}

const LINK = "font-medium text-foreground underline decoration-border underline-offset-4 transition-colors hover:decoration-foreground";

/** An app's steps, numbered. `route`, where the page has it, stands in the place of the steps that are the install
 * guide's own route (`ConnectStep.route`). */
export function Steps({ agent, route }: { agent: ConnectAgent; route?: ReactNode }) {
  const steps: (ConnectStep | "route")[] = [];
  for (const step of agent.steps) {
    if (route && step.route) {
      if (!steps.includes("route")) steps.push("route");
    } else steps.push(step);
  }
  return (
    <ol className="space-y-5">
      {steps.map((step, index) => (
        <li key={index} className="grid grid-cols-[1.5rem_minmax(0,1fr)] gap-x-3">
          <span className="flex size-6 items-center justify-center rounded-full border border-border text-xs font-medium text-muted-foreground tabular-nums" aria-hidden="true">
            {index + 1}
          </span>
          <div className="min-w-0 space-y-2">
            <h3 className="text-sm leading-6 font-medium text-foreground">{step === "route" ? "Install the plugin" : step.title}</h3>
            <div className="space-y-2.5 text-sm leading-6 text-muted-foreground">
              {step === "route" ? route : (
                <>
                  {step.text ? <p><GuideText text={step.text} /></p> : null}
                  {step.link ? (
                    <p>
                      <a href={step.link.href} target="_blank" rel="noreferrer" className={cn(LINK, "inline-flex items-center gap-1.5")}>
                        {step.link.label}
                        <ExternalLink className="size-3.5 text-muted-foreground" aria-hidden="true" />
                      </a>
                    </p>
                  ) : null}
                  {step.copy?.map((copy, at) => <CopyLine key={at} copy={copy} />)}
                </>
              )}
            </div>
          </div>
        </li>
      ))}
    </ol>
  );
}

const QUIET = "rounded-sm text-[13px] text-muted-foreground underline decoration-border underline-offset-4 transition-colors hover:text-foreground";

// The systems' radio group of one copy of an app's command, and each system's button in it.
const systems = (agent: ConnectAgent, scope: string) => `cf-os-${scope}-${agent.id}`;
const system = (agent: ConnectAgent, scope: string, at: number) => `${systems(agent, scope)}-${at}`;

/** The one command, as each system takes it: the chosen system's in one line with its Copy, and under it the systems
 * to choose from. The first is chosen until the page's script chooses the visitor's own. */
function RunBox({ agent, commands, scope, how }: { agent: ConnectAgent; commands: ConnectCommand[]; scope: string; how?: ReactNode }) {
  return (
    <div data-run="" className="flex w-full max-w-[32rem] flex-col items-center gap-2.5">
      <div className="grid w-full">
        {commands.map((command, at) => (
          <div
            key={command.system}
            data-copy-box=""
            data-run-command={system(agent, scope, at)}
            className="invisible col-start-1 row-start-1 flex h-11 min-w-0 items-center gap-2 rounded-lg border border-border bg-card pr-1.5 pl-3.5 text-left"
          >
            <pre className="min-w-0 flex-1 overflow-x-auto font-mono text-[13px] leading-6 text-foreground [scrollbar-width:none]">
              <code className="flex gap-2.5">
                <span className="shrink-0 text-muted-foreground select-none" aria-hidden="true">{command.prompt ?? "$"}</span>
                <span data-copy-text="" className="whitespace-pre select-all">{command.text}</span>
              </code>
            </pre>
            <CopyButton label={command.label} />
          </div>
        ))}
      </div>
      <div className="flex flex-wrap items-center justify-center gap-x-4 gap-y-1">
        <fieldset className="flex items-center gap-1 text-[13px]">
          <legend className="sr-only">Your system</legend>
          {commands.map((command, at) => (
            <label key={command.system} className="cursor-pointer rounded-md px-2 py-0.5 text-muted-foreground transition-colors hover:text-foreground has-[:checked]:bg-accent has-[:checked]:text-foreground has-[:focus-visible]:ring-3 has-[:focus-visible]:ring-ring/50">
              <input type="radio" name={systems(agent, scope)} id={system(agent, scope, at)} value={command.system} defaultChecked={at === 0} data-run-system="" className="sr-only" />
              {command.system}
            </label>
          ))}
        </fieldset>
        {how}
      </div>
    </div>
  );
}

/** An app's one action: the button that does it or opens its steps, the prompt to send, or the command to run, with
 * the way to its steps. `scope` keeps its pictures' ids and its controls' apart from another copy's on the page. */
export function AgentAction({ agent, scope, popup = true }: { agent: ConnectAgent; scope: string; popup?: boolean }) {
  const { action } = agent;
  // A link to the app's steps in the install guide, which the page's script opens as a popup over the page instead.
  const steps = popup ? { href: stepsLink(agent), "data-popup": stepsPopup(agent) } : null;
  const how = steps ? <a {...steps} className={QUIET}>How to connect?</a> : null;
  if (action.kind === "send") {
    return (
      <div className="flex w-full flex-col items-center gap-2.5">
        <PromptBox title={`Copy and send this to ${action.to}`} text={action.text} label={`Copy the prompt for ${action.to}`} />
        {how}
      </div>
    );
  }
  if (action.kind === "run") return <RunBox agent={agent} commands={action.commands} scope={scope} how={how} />;
  // The whole label where the row has room for it, the short one on a phone.
  const label = (
    <>
      <AgentIcon agent={agent} scope={scope} />
      <span className="@max-[26rem]/connect:hidden">{action.label}</span>
      <span className="hidden @max-[26rem]/connect:inline">{action.short}</span>
    </>
  );
  return (
    <div className="flex flex-wrap items-center justify-center gap-2">
      {action.kind === "open" ? (
        <>
          <Button asChild size="lg" className="h-11 gap-2 rounded-lg px-4">
            <a href={action.href} target="_blank" rel="noreferrer" aria-label={action.label}>{label}</a>
          </Button>
          {steps ? (
            <Button asChild size="lg" variant="outline" className="h-11 rounded-lg px-4">
              <a {...steps}>How to connect?</a>
            </Button>
          ) : null}
        </>
      ) : (
        <Button asChild size="lg" className="h-11 gap-2 rounded-lg px-4">
          <a href={stepsLink(agent)} data-popup={popup ? stepsPopup(agent) : undefined} aria-label={action.label}>{label}</a>
        </Button>
      )}
    </div>
  );
}

/** The rules that show what is chosen, for `guide`'s apps and each copy of a command (`scopes`): the chosen app's
 * action, its row of Other's list marked, and the chosen system's command. Written out app by app, since a class
 * cannot name an id it does not know. */
export function chosenRules(guide: ConnectGuide, scopes: string[] = ["panel"]) {
  const rules: string[] = [];
  for (const agent of guide.agents) {
    rules.push(`[data-connect]:has(#${radio(agent)}:checked) [data-panel="${agent.id}"]{visibility:visible}`);
    rules.push(`[data-connect]:has(#${radio(agent)}:checked) [data-other-for="${agent.id}"]{background:var(--accent)}`);
    if (agent.action.kind !== "run") continue;
    for (const scope of scopes) {
      agent.action.commands.forEach((_, at) => {
        rules.push(`[data-run]:has(#${system(agent, scope, at)}:checked) [data-run-command="${system(agent, scope, at)}"]{visibility:inherit}`);
      });
    }
  }
  return rules.join("\n");
}

const TAB = "relative -mb-px flex h-11 cursor-pointer items-center gap-2 border-b-2 border-transparent px-3 text-sm whitespace-nowrap text-muted-foreground transition-colors hover:text-foreground";
const ITEM = "flex cursor-pointer items-center gap-2 rounded-md px-2 py-1 text-sm text-foreground hover:bg-accent has-[:checked]:bg-accent has-[:focus-visible]:bg-accent";

/** The tabs and what the chosen one shows, `#connect`: the guide's named apps in the row, the rest under Other. */
export function ConnectTabs({ guide }: { guide: ConnectGuide }) {
  const named = guide.agents.filter((agent) => agent.tab);
  const others = guide.agents.filter((agent) => !agent.tab);
  return (
    <div id="connect" data-connect="" className="group/connect @container/connect w-full max-w-[44rem] scroll-mt-24 rounded-xl">
      <style dangerouslySetInnerHTML={{ __html: chosenRules(guide) }} />
      <fieldset className="min-w-0">
        <legend className="sr-only">Your agent</legend>
        {/* The row, on a hairline as wide as itself. Other's tab takes the name of the app chosen under it, and is
            one width whatever it says (a long name is cut short inside it, its chevron beside the name), so no
            tab moves as an app is chosen; a row too narrow for all of that width takes it from this tab alone. */}
        <div className="flex justify-center">
          <div className="flex max-w-full border-b border-border">
            {named.map((agent, index) => (
              <label
                key={agent.id}
                className={cn(
                  TAB,
                  "has-[:checked]:border-foreground has-[:checked]:text-foreground has-[:focus-visible]:ring-3 has-[:focus-visible]:ring-ring/50",
                  index >= KEPT && "@max-[35rem]/connect:hidden",
                )}
              >
                <input type="radio" name={AGENT} id={radio(agent)} value={agent.id} defaultChecked={index === 0} data-agent="" data-kept={index < KEPT ? "" : undefined} className="sr-only" />
                <AgentIcon agent={agent} scope="tab" />
                {agent.name}
              </label>
            ))}
            <button
              type="button"
              popoverTarget="cf-other"
              data-other=""
              className={cn(
                TAB,
                "w-32 min-w-0 bg-transparent focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none",
                "group-has-[[data-more]:checked]/connect:border-foreground group-has-[[data-more]:checked]/connect:text-foreground",
                "@max-[35rem]/connect:group-has-[[data-agent]:not([data-kept]):checked]/connect:border-foreground @max-[35rem]/connect:group-has-[[data-agent]:not([data-kept]):checked]/connect:text-foreground",
              )}
            >
              <span data-other-name="" className="min-w-0 truncate text-left">Other</span>
              <ChevronDown className="size-3.5 shrink-0" aria-hidden="true" />
            </button>
          </div>
        </div>
        {/* Other's apps: a list the browser opens over the page. A narrow row's missing tabs are its first. */}
        <div
          popover="auto"
          id="cf-other"
          aria-label="Other agents"
          className="m-auto max-h-[min(26rem,calc(100dvh-2rem))] w-60 overflow-y-auto rounded-lg border border-border bg-popover p-1 text-left text-popover-foreground shadow-lg backdrop:bg-transparent"
        >
          {named.slice(KEPT).map((agent) => (
            <label key={agent.id} htmlFor={radio(agent)} data-other-item={agent.name} data-other-for={agent.id} className={cn(ITEM, "hidden @max-[35rem]/connect:flex")}>
              <span className="flex size-4 items-center justify-center"><AgentIcon agent={agent} scope="more" /></span>
              {agent.name}
            </label>
          ))}
          {others.map((agent) => (
            <label key={agent.id} data-other-item={agent.name} className={ITEM}>
              <input type="radio" name={AGENT} id={radio(agent)} value={agent.id} data-agent="" data-more="" className="sr-only" />
              <span className="flex size-4 items-center justify-center"><AgentIcon agent={agent} scope="more" /></span>
              {agent.name}
            </label>
          ))}
        </div>
      </fieldset>
      {/* Every app's action in the one cell, the chosen one in sight: the block is as tall as its tallest, so nothing
          under it moves as the tab changes. */}
      <div className="mx-auto mt-5 grid max-w-[38rem]">
        {guide.agents.map((agent) => (
          <div
            key={agent.id}
            data-panel={agent.id}
            className="invisible col-start-1 row-start-1 flex min-w-0 items-start justify-center"
          >
            <AgentAction agent={agent} scope="panel" />
          </div>
        ))}
      </div>
      {/* Each app's steps, a popup the page's script opens from "How to connect?". */}
      {guide.agents.map((agent) => (
        <div
          key={agent.id}
          popover="auto"
          id={stepsPopup(agent)}
          role="dialog"
          aria-labelledby={`${stepsPopup(agent)}-title`}
          className="m-auto max-h-[calc(100dvh-2rem)] w-[min(34rem,calc(100vw-2rem))] overflow-y-auto rounded-xl border border-border bg-popover p-5 text-left text-popover-foreground shadow-xl backdrop:bg-black/50"
        >
          <div className="mb-4 flex items-start justify-between gap-4">
            <h2 id={`${stepsPopup(agent)}-title`} className="text-base leading-7 font-semibold tracking-tight text-foreground">{agent.title}</h2>
            <button
              type="button"
              popoverTarget={stepsPopup(agent)}
              popoverTargetAction="hide"
              aria-label="Close"
              className="-mt-1 -mr-2 inline-flex size-8 shrink-0 cursor-pointer items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-accent hover:text-accent-foreground focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none"
            >
              <X className="size-4" aria-hidden="true" />
            </button>
          </div>
          <Steps agent={agent} />
        </div>
      ))}
    </div>
  );
}
