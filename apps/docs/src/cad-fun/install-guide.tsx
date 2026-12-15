import type { ConnectAgent, ConnectGuide } from "@cad/core/connect";
import type { ReactNode } from "react";
import { AgentAction, AgentIcon, chosenRules, Steps } from "@/cad-fun/connect";
import type { AppRoute, Block, Inline, InstallRoutes } from "@/cad-fun/install-routes";
import { INSTALL_GUIDE_URL } from "@/cad-fun/install-routes";

/**
 * The connect guide, `/install`: every agent app of the one guide (`connect-guide.ts`), each a part of the
 * page at its own address (`/install#<app>`, where the homepage's "How to connect?" leads without script): the
 * app's one action, as its tab on the homepage has it, then its steps. A coding agent's steps hold its route as
 * docs/install.md gives it, whole: its listing where it has one, and every command, each with the sentence that
 * introduces it. It needs no script: every command is selected whole by a click, to copy.
 */

function Code({ code, prompt }: { code: string; prompt?: string }) {
  return (
    <pre className="overflow-x-auto rounded-lg border border-border bg-muted/50 px-3 py-2 text-left font-mono text-[13px] leading-6">
      <code className="flex gap-3 text-foreground">
        {prompt ? <span className="shrink-0 select-none text-muted-foreground" aria-hidden="true">{prompt}</span> : null}
        <span className="select-all whitespace-pre">{code}</span>
      </code>
    </pre>
  );
}

const LINK = "font-medium text-foreground underline decoration-border underline-offset-4 transition-colors hover:decoration-foreground";

function Text({ content }: { content: Inline[] }) {
  return content.map((part, index) => {
    if (part.kind === "code") return <code key={index} className="whitespace-nowrap rounded-md bg-muted px-[0.3em] py-[0.1em] font-mono text-[0.86em] text-foreground">{part.text}</code>;
    if (part.kind === "strong") return <strong key={index} className="font-semibold text-foreground">{part.text}</strong>;
    if (part.kind === "link") {
      // Another site's page opens beside this one; the guide's own headings, in the documentation, in its place.
      const away = part.href.startsWith("https://") ? { target: "_blank", rel: "noreferrer" } : {};
      return <a key={index} href={part.href} {...away} className={LINK}>{part.text}</a>;
    }
    return part.text;
  });
}

const PROMPTS: Record<string, string> = { bash: "$", powershell: ">" };

function Blocks({ blocks }: { blocks: Block[] }): ReactNode {
  return blocks.map((block, index) => {
    if (block.kind === "heading") return <h4 key={index} className="pt-1 text-sm font-medium text-foreground">{block.text}</h4>;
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
      <div key={index} className="overflow-x-auto rounded-lg border border-border">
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

function AgentPart({ agent, route }: { agent: ConnectAgent; route?: AppRoute }) {
  // The route stands where the steps name it; an app whose steps name none (the one-line install) has it after them.
  const named = agent.steps.some((step) => step.route);
  const blocks = route ? <div className="space-y-2.5"><Blocks blocks={route.blocks} /></div> : null;
  return (
    <section id={agent.id} aria-labelledby={`${agent.id}-title`} className="@container/connect scroll-mt-20 space-y-5 border-t border-border py-8">
      <h2 id={`${agent.id}-title`} className="flex items-center gap-2 text-heading font-semibold tracking-tight text-foreground">
        <AgentIcon agent={agent} scope="part" className="size-5" />
        <a href={`#${agent.id}`} className="rounded-sm">{agent.name}</a>
      </h2>
      <div className="flex max-w-[38rem] justify-start">
        <AgentAction agent={agent} scope="part" popup={false} />
      </div>
      <div className="max-w-[44rem]">
        <Steps agent={agent} route={named ? blocks : undefined} />
        {!named && blocks ? (
          <div className="mt-6 space-y-2.5 text-sm leading-6 text-muted-foreground">
            <h3 className="text-sm font-medium text-foreground">Or agent by agent, by hand</h3>
            {blocks}
          </div>
        ) : null}
      </div>
    </section>
  );
}

/** `/install`: the guide, every app a part of it. */
export function ConnectGuidePage({ guide, routes }: { guide: ConnectGuide; routes: InstallRoutes }) {
  return (
    <div className="mx-auto w-full max-w-[1200px] px-4 py-10 sm:px-6">
      <style dangerouslySetInnerHTML={{ __html: chosenRules(guide, ["part"]) }} />
      <h1 className="text-3xl font-semibold tracking-tight text-foreground">Connect your agent</h1>
      <p className="mt-2 max-w-[44rem] text-sm leading-6 text-muted-foreground">
        Coding agents get the text-to-cad plugin; chat apps connect to cad.fun&rsquo;s MCP server. Either way you sign in to
        cad.fun, and your account is made the first time. Updating and removing the plugin, app by app:{" "}
        <a href={INSTALL_GUIDE_URL} className={LINK}>the install guide</a>.
      </p>
      <nav aria-label="Agents" className="mt-5 mb-8 flex flex-wrap gap-1.5">
        {guide.agents.map((agent) => (
          <a key={agent.id} href={`#${agent.id}`} className="inline-flex h-8 items-center gap-1.5 rounded-md border border-border bg-background px-2.5 text-sm font-medium text-foreground transition-colors hover:bg-accent hover:text-accent-foreground">
            <AgentIcon agent={agent} scope="nav" />
            {agent.name}
          </a>
        ))}
      </nav>
      {guide.agents.map((agent) => <AgentPart key={agent.id} agent={agent} route={routes.apps.find((app) => app.id === agent.id)} />)}
    </div>
  );
}
