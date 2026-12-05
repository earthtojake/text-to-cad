import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { Check, ChevronDown, Copy, ExternalLink } from 'lucide-react';
import { connectText, readConnectGuide, type ConnectAgent, type ConnectCopy, type ConnectGuide } from '@cad/core/connect';
import { Button } from '@cad/ui/primitives/button';
import { Dialog, DialogClose, DialogContent, DialogFooter, DialogHeader, DialogTitle } from '@cad/ui/primitives/dialog';
import { DropdownMenu, DropdownMenuContent, DropdownMenuRadioGroup, DropdownMenuRadioItem, DropdownMenuTrigger } from '@cad/ui/primitives/dropdown-menu';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@cad/ui/primitives/tabs';
import { useI18n } from '@cad/ui/i18n';
import { cn } from '@cad/ui/utils';
import { pageClipboard } from './host/clipboard';

/**
 * The hosted service's home with no model in it yet: Get started. The service's logo, then the agent apps as tabs
 * and, for the chosen one, the two steps in order: connect it (the app's one action, as the service's landing page
 * has it), then ask it for a model (a first prompt to copy, and where the app takes one in its address, a button
 * that opens a new chat with it). A coding agent's prompt does both, so it is one box. What it shows is the guide
 * the service's page carries (in `@cad/core/connect`'s shape, the one the landing page is drawn from); the page's
 * list is read again as ever, and the first model takes the screen's place.
 */

/** Where the home's page carries the guide, as JSON. */
export const CONNECT_ID = 'cad-connect';
// The named apps a narrow row keeps: the rest are in Other, first.
const KEPT = 2;
// The row's width under which it keeps those alone.
const NARROW_PX = 560;

/** The guide the page carries, or null where it carries none (a page no deploy built one for). */
export function pageGuide(page: Document = document): ConnectGuide | null {
  return readConnectGuide(page.getElementById(CONNECT_ID)?.textContent ?? '');
}

/** An app's picture in the text's colour: its file (a light glyph on a black square) as a mask, its glyph alone in
 * view; an app with none shows nothing. */
function AgentIcon({ agent, className }: { agent: ConnectAgent; className?: string }) {
  const mask = useId();
  if (!agent.icon) return null;
  return <svg viewBox="29 29 42 42" className={cn('size-glyph flex-none', className)} aria-hidden="true">
    <mask id={mask}><image href={`/agents/${agent.icon}.svg`} width="100" height="100" /></mask>
    <rect width="100" height="100" fill="currentColor" mask={`url(#${mask})`} />
  </svg>;
}

function CopyButton({ text, label }: { text: string; label: string }) {
  const { t } = useI18n();
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    if (!copied) return undefined;
    const back = window.setTimeout(() => setCopied(false), 1600);
    return () => window.clearTimeout(back);
  }, [copied]);
  return <Button variant="outline" size="xs" className="flex-none" aria-label={label} data-started-copy=""
    onClick={() => { void pageClipboard.writeText(text).then(() => setCopied(true), () => {}); }}>
    {copied ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
    <span aria-live="polite">{copied ? t('hosted.started.copied') : t('hosted.started.copy')}</span>
  </Button>;
}

/** A prompt to copy and send: its title over its text, which a click selects whole. */
function PromptBox({ title, text, label }: { title: string; text: string; label: string }) {
  return <div className="w-full overflow-hidden rounded-lg border border-border bg-card text-left" data-started-prompt="">
    <div className="flex min-h-[calc(var(--cad-control)+0.5rem)] items-center justify-between gap-2 border-b border-border py-1 pr-1.5 pl-pad">
      <p className="m-0 min-w-0 font-medium text-foreground">{title}</p>
      <CopyButton text={text} label={label} />
    </div>
    <pre className="m-0 max-h-36 overflow-y-auto px-pad py-2 font-mono text-xs leading-5 whitespace-pre-wrap text-muted-foreground"><code className="select-all">{text}</code></pre>
  </div>;
}

function CopyLine({ copy }: { copy: ConnectCopy }) {
  const { t } = useI18n();
  if (copy.lines) return <PromptBox title={t('hosted.started.send')} text={copy.text} label={copy.label} />;
  return <div className="flex items-start gap-2 rounded-md border border-border bg-muted/50 py-1 pr-1 pl-pad text-left">
    <pre className="m-0 min-w-0 flex-1 overflow-x-auto py-0.5 font-mono text-xs leading-5 text-foreground"><code className="flex gap-2">
      {copy.prompt ? <span className="flex-none text-muted-foreground select-none" aria-hidden="true">{copy.prompt}</span> : null}
      <span className="whitespace-pre select-all">{copy.text}</span>
    </code></pre>
    <CopyButton text={copy.text} label={copy.label} />
  </div>;
}

function GuideText({ text }: { text: string }) {
  return <>{connectText(text).map((part, index) => (part.code
    ? <code key={index} className="rounded-sm bg-muted px-1 py-px font-mono text-xs text-foreground">{part.text}</code> : part.text))}</>;
}

/** An app's steps, numbered, as the service's install guide has them. */
function Steps({ agent }: { agent: ConnectAgent }) {
  return <ol className="m-0 flex list-none flex-col gap-4 p-0">
    {agent.steps.map((step, index) => <li key={index} className="grid grid-cols-[1.25rem_minmax(0,1fr)] gap-x-2">
      <span className="flex size-5 items-center justify-center rounded-full border border-border text-xs text-muted-foreground tabular-nums" aria-hidden="true">{index + 1}</span>
      <div className="flex min-w-0 flex-col gap-1.5">
        <h3 className="m-0 font-medium text-foreground">{step.title}</h3>
        {step.text ? <p className="m-0 text-muted-foreground"><GuideText text={step.text} /></p> : null}
        {step.link ? <p className="m-0"><a href={step.link.href} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-foreground">
          {step.link.label}<ExternalLink className="size-3.5 text-muted-foreground" aria-hidden="true" /></a></p> : null}
        {step.copy?.map((copy, at) => <CopyLine key={at} copy={copy} />)}
      </div>
    </li>)}
  </ol>;
}

/** A step of the screen: its number and what it is, over what does it. */
function Step({ number, title, children }: { number: number; title: string; children: ReactNode }) {
  return <section className="flex w-full flex-col items-center gap-2" data-started-step={number}>
    <h2 className="m-0 flex items-center gap-2 font-medium text-foreground">
      <span className="flex size-5 items-center justify-center rounded-full bg-primary text-xs text-primary-foreground tabular-nums" aria-hidden="true">{number}</span>
      {title}
    </h2>
    {children}
  </section>;
}

/** The chosen app's steps: connect it, then ask it for a model; for an app whose prompt sets it up, the one box. */
function AgentSteps({ agent, onSteps }: { agent: ConnectAgent; onSteps: (from: HTMLElement) => void }) {
  const { t } = useI18n();
  const { action, ask } = agent;
  const how = <Button variant="outline" size="control" onClick={event => onSteps(event.currentTarget)} data-started-how="">{t('hosted.started.how')}</Button>;
  if (action.kind === 'send') {
    return <div className="flex w-full flex-col items-center gap-2" data-started-agent={agent.id}>
      <PromptBox title={t('hosted.started.sendTo', { name: ask.to })} text={ask.text} label={t('hosted.started.copyPrompt', { name: ask.to })} />
      <p className="m-0 flex flex-wrap items-center justify-center gap-x-2 text-muted-foreground">
        <span>{t('hosted.started.setsUp', { name: ask.to })}</span>
        <button type="button" className="cursor-pointer rounded-sm border-0 bg-transparent p-0 text-foreground underline underline-offset-4" onClick={event => onSteps(event.currentTarget)} data-started-how="">
          {t('hosted.started.how')}</button>
      </p>
    </div>;
  }
  return <div className="flex w-full flex-col items-center gap-5" data-started-agent={agent.id}>
    <Step number={1} title={t('hosted.started.connect')}>
      <div className="flex flex-wrap items-center justify-center gap-2">
        {action.kind === 'open'
          ? <><Button asChild size="control" className="font-medium"><a href={action.href} target="_blank" rel="noreferrer" className="no-underline" data-started-connect="">
            <AgentIcon agent={agent} />{action.label}</a></Button>{how}</>
          : <Button size="control" className="font-medium" onClick={event => onSteps(event.currentTarget)} data-started-connect=""><AgentIcon agent={agent} />{action.label}</Button>}
      </div>
    </Step>
    <Step number={2} title={t('hosted.started.ask')}>
      <PromptBox title={t('hosted.started.sendTo', { name: ask.to })} text={ask.text} label={t('hosted.started.copyPrompt', { name: ask.to })} />
      {ask.open ? <Button asChild size="control" className="font-medium"><a href={ask.open.href} target="_blank" rel="noreferrer" className="no-underline" data-started-ask="">
        <AgentIcon agent={agent} />{ask.open.label}</a></Button> : null}
    </Step>
  </div>;
}

// The service's logo, the word CAD.FUN, building itself and then moving for as long as it is shown, or still for a
// reader who prefers less motion: 72px high, 108px where the page is wide.
function Logo() {
  return <picture className="flex-none" data-started-logo="">
    <source media="(prefers-reduced-motion: reduce)" srcSet="/brand/cadfun-word.svg" />
    <img src="/brand/cadfun-word-animated.svg" width={305} height={72} alt="" draggable={false}
      className="block h-[72px] w-auto max-w-none select-none @3xl:h-[108px]" />
  </picture>;
}

// A tab of the row: the chosen one is underlined, a line of its own two pixels thick over the row's edge.
const TAB = 'relative -mb-px h-control flex-none gap-1.5 rounded-none rounded-t-md border-transparent bg-transparent px-2 text-ui font-medium text-muted-foreground shadow-none hover:text-foreground';
const UNDERLINE = 'shadow-[inset_0_-2px_0_0_var(--foreground)]';
const ACTIVE = 'data-[state=active]:bg-transparent data-[state=active]:text-foreground data-[state=active]:shadow-[inset_0_-2px_0_0_var(--foreground)] dark:data-[state=active]:border-transparent dark:data-[state=active]:bg-transparent';

/** The screen. */
export function GetStarted({ guide }: { guide: ConnectGuide }) {
  const { t } = useI18n();
  const named = guide.agents.filter(agent => agent.tab);
  const [chosen, setChosen] = useState(named[0].id);
  const [steps, setSteps] = useState(false);
  // What opened the steps: the keyboard goes back to it as they close.
  const opener = useRef<HTMLElement | null>(null);
  // A narrow row keeps its first tabs alone; the rest go under Other.
  const row = useRef<HTMLDivElement>(null);
  const [narrow, setNarrow] = useState(false);
  useEffect(() => {
    const element = row.current;
    if (!element || typeof ResizeObserver !== 'function') return undefined;
    const observer = new ResizeObserver(() => setNarrow(element.clientWidth < NARROW_PX));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  const tabs = narrow ? named.slice(0, KEPT) : named;
  const others = guide.agents.filter(agent => !tabs.includes(agent));
  const agent = guide.agents.find(candidate => candidate.id === chosen) ?? named[0];
  const under = others.includes(agent);
  return <div className="mx-auto flex w-full max-w-[38rem] flex-col items-center gap-4 py-[clamp(0.5rem,6vh,4rem)] text-center" data-hosted-started="">
    <Logo />
    <div className="flex flex-col gap-1">
      <h1 className="m-0 text-heading font-medium text-foreground">{t('hosted.started.title')}</h1>
      <p className="m-0 text-muted-foreground">{t('hosted.started.lead')}</p>
    </div>
    <Tabs value={agent.id} onValueChange={setChosen} className="w-full items-center gap-4">
      <div ref={row} className="flex w-full justify-center border-b border-border">
        <TabsList aria-label={t('hosted.started.agents')} className="h-auto gap-0 rounded-none bg-transparent p-0">
          {tabs.map(tab => <TabsTrigger key={tab.id} value={tab.id} className={cn(TAB, ACTIVE)}>
            <AgentIcon agent={tab} />{tab.name}</TabsTrigger>)}
        </TabsList>
        <DropdownMenu modal={false}>
          <DropdownMenuTrigger asChild>
            <button type="button" className={cn(TAB, 'inline-flex cursor-pointer items-center border outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50', under && `text-foreground ${UNDERLINE}`)} data-started-other="">
              {under ? agent.name : t('hosted.started.other')}<ChevronDown className="size-3.5" aria-hidden="true" /></button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" collisionPadding={8} aria-label={t('hosted.started.otherAria')} className="max-h-[min(24rem,var(--radix-dropdown-menu-content-available-height))] min-w-48 overflow-y-auto">
            <DropdownMenuRadioGroup value={agent.id} onValueChange={setChosen}>
              {others.map(other => <DropdownMenuRadioItem key={other.id} value={other.id}>
                <span className="flex size-glyph flex-none items-center justify-center"><AgentIcon agent={other} /></span>
                <span className="min-w-0 truncate">{other.name}</span></DropdownMenuRadioItem>)}
            </DropdownMenuRadioGroup>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
      <TabsContent value={agent.id} className="w-full flex-none">
        <AgentSteps agent={agent} onSteps={from => { opener.current = from; setSteps(true); }} />
      </TabsContent>
    </Tabs>
    <p className="m-0 text-muted-foreground" data-started-arrives="">{t('hosted.started.arrives')}</p>
    <Dialog open={steps} onOpenChange={setSteps}>
      <DialogContent aria-describedby={undefined} className="max-h-[calc(100dvh-2rem)] max-w-[min(34rem,calc(100%-2rem))] overflow-y-auto" data-started-steps={agent.id}
        onCloseAutoFocus={event => { event.preventDefault(); opener.current?.focus(); }}>
        <DialogHeader><DialogTitle>{agent.title}</DialogTitle></DialogHeader>
        <Steps agent={agent} />
        <DialogFooter><DialogClose asChild><Button variant="outline" size="control">{t('hosted.started.close')}</Button></DialogClose></DialogFooter>
      </DialogContent>
    </Dialog>
  </div>;
}
