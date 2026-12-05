import { connectText, type ConnectAgent, type ConnectCopy, type ConnectGuide, type ConnectStep } from "@cad/core/connect";
import { ChevronDown, Copy, ExternalLink, X } from "lucide-react";
import type { ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

/**
 * How a person connects their agent to cad.fun, drawn from the one guide (`connect-guide.ts`): a row of tabs, one an
 * agent app, and under it the chosen app's one action -- a button that adds cad.fun to a chat app, or a prompt to copy
 * and send to a coding agent -- with its steps a press away.
 *
 * It works with no script: each tab is a radio button, and what it shows is chosen in CSS (`:has(:checked)`); Other is
 * a popover the browser opens; "How to connect?" is a link to the app's part of the install guide; and every command
 * and prompt is selected whole by a click. The page's script (`client.ts`) adds what needs one: the Copy buttons, the
 * steps in a popup over the page, and Other's menu closing on a choice.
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
      <pre className="max-h-[6.75rem] overflow-y-auto px-3.5 py-2.5 font-mono text-xs leading-5 whitespace-pre-wrap text-muted-foreground">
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

/** An app's one action: the button that does it or opens its steps, or the prompt to send, with the way to its steps.
 * `scope` keeps its pictures' ids apart from another copy's on the page. */
export function AgentAction({ agent, scope, popup = true }: { agent: ConnectAgent; scope: string; popup?: boolean }) {
  const { action } = agent;
  // A link to the app's steps in the install guide, which the page's script opens as a popup over the page instead.
  const steps = popup ? { href: stepsLink(agent), "data-popup": stepsPopup(agent) } : null;
  if (action.kind === "send") {
    return (
      <div className="flex w-full flex-col items-center gap-2.5">
        <PromptBox title={`Copy and send this to ${action.to}`} text={action.text} label={`Copy the prompt for ${action.to}`} />
        {steps ? <a {...steps} className="rounded-sm text-sm text-muted-foreground underline decoration-border underline-offset-4 transition-colors hover:text-foreground">How to connect?</a> : null}
      </div>
    );
  }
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
          <Button asChild size="lg" className="h-10 px-4">
            <a href={action.href} target="_blank" rel="noreferrer" aria-label={action.label}>{label}</a>
          </Button>
          {steps ? (
            <Button asChild size="lg" variant="outline" className="h-10 px-4">
              <a {...steps}>How to connect?</a>
            </Button>
          ) : null}
        </>
      ) : (
        <Button asChild size="lg" className="h-10 px-4">
          <a href={stepsLink(agent)} data-popup={popup ? stepsPopup(agent) : undefined} aria-label={action.label}>{label}</a>
        </Button>
      )}
    </div>
  );
}

const TAB = "relative -mb-px flex h-10 cursor-pointer items-center gap-1.5 rounded-t-md border-b-2 border-transparent px-2.5 text-sm font-medium whitespace-nowrap text-muted-foreground transition-colors hover:text-foreground";
const ITEM = "flex cursor-pointer items-center gap-2 rounded-md px-2 py-1 text-sm text-foreground hover:bg-accent has-[:checked]:bg-accent has-[:focus-visible]:bg-accent";

/** The tabs and what the chosen one shows, `#connect`: the guide's named apps in the row, the rest under Other. */
export function ConnectTabs({ guide }: { guide: ConnectGuide }) {
  const named = guide.agents.filter((agent) => agent.tab);
  const others = guide.agents.filter((agent) => !agent.tab);
  return (
    <div id="connect" data-connect="" className="group/connect @container/connect w-full max-w-[38rem] scroll-mt-24 rounded-xl">
      <fieldset className="min-w-0">
        <legend className="sr-only">Your agent</legend>
        <div className="flex justify-center border-b border-border">
          {named.map((agent, index) => (
            <label
              key={agent.id}
              className={cn(
                TAB,
                "has-[:checked]:border-foreground has-[:checked]:text-foreground has-[:focus-visible]:ring-3 has-[:focus-visible]:ring-ring/50",
                index >= KEPT && "@max-[35rem]/connect:hidden",
              )}
            >
              <input type="radio" name={AGENT} id={radio(agent)} value={agent.id} defaultChecked={index === 0} data-kept={index < KEPT ? "" : undefined} className="sr-only" />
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
              "bg-transparent focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none",
              "group-has-[[data-more]:checked]/connect:border-foreground group-has-[[data-more]:checked]/connect:text-foreground",
              "@max-[35rem]/connect:group-has-[input:not([data-kept]):checked]/connect:border-foreground @max-[35rem]/connect:group-has-[input:not([data-kept]):checked]/connect:text-foreground",
            )}
          >
            <span data-other-name="">Other</span>
            <ChevronDown className="size-3.5" aria-hidden="true" />
          </button>
        </div>
        {/* Other's apps: a list the browser opens over the page. A narrow row's missing tabs are its first. */}
        <div
          popover="auto"
          id="cf-other"
          aria-label="Other agents"
          className="m-auto max-h-[min(26rem,calc(100dvh-2rem))] w-60 overflow-y-auto rounded-lg border border-border bg-popover p-1 text-left text-popover-foreground shadow-lg backdrop:bg-transparent"
        >
          {named.slice(KEPT).map((agent) => (
            <label key={agent.id} htmlFor={radio(agent)} data-other-item={agent.name} className={cn(ITEM, "hidden @max-[35rem]/connect:flex group-has-[#" + radio(agent) + ":checked]/connect:bg-accent")}>
              <span className="flex size-4 items-center justify-center"><AgentIcon agent={agent} scope="more" /></span>
              {agent.name}
            </label>
          ))}
          {others.map((agent) => (
            <label key={agent.id} data-other-item={agent.name} className={ITEM}>
              <input type="radio" name={AGENT} id={radio(agent)} value={agent.id} data-more="" className="sr-only" />
              <span className="flex size-4 items-center justify-center"><AgentIcon agent={agent} scope="more" /></span>
              {agent.name}
            </label>
          ))}
        </div>
      </fieldset>
      {/* Every app's action in the one cell, the chosen one in sight: the block is as tall as its tallest, so nothing
          under it moves as the tab changes. */}
      <div className="mt-4 grid">
        {guide.agents.map((agent) => (
          <div
            key={agent.id}
            data-panel={agent.id}
            className={`invisible col-start-1 row-start-1 flex min-w-0 items-start justify-center group-has-[#${radio(agent)}:checked]/connect:visible`}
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
