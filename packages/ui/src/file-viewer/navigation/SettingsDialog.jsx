import { useContext, useEffect, useId, useMemo, useRef, useState } from "react";
import { ArrowUpRight, Search, X } from "lucide-react";

import { Dialog, DialogClose as DialogCloseButton, DialogContent, DialogDescription, DialogTitle } from "@cad/ui/primitives/dialog";
import { useI18n } from "@cad/ui/i18n";
import { cn } from "@cad/ui/utils";
import { Button } from "../../primitives/button.jsx";
import { Input } from "../../primitives/input.jsx";
import { ScrollArea } from "../../primitives/scroll-area.jsx";
import { SegmentedControl } from "../../primitives/segmented-control.jsx";
import { Switch } from "../../primitives/switch.jsx";
import { ValueDropdown } from "../../primitives/value-dropdown.jsx";

import { FeedbackDialog } from "../../feedback/FeedbackDialog.js";
import { ViewerHostContext } from "../../host/context.js";
import { useViewerMobile } from "../responsive.js";
import { useControlUsage } from "../../usage/controls.js";
import { useFollow } from "./NavbarLinks.jsx";
import { searchSettings, settingsSections } from "./settingsSections.js";

// The card: 85% of the window each way, at most 60rem by 44rem, centred over the page dimmed (the dialog's own
// overlay); a phone's the whole window. Sized by its caps, never by a window breakpoint (`docs/design-system.md`). Where
// motion is not welcome it does not zoom in or out: it is there, and gone.
const CARD_CLASS = "flex max-w-none flex-col gap-0 overflow-hidden p-0 text-ui motion-reduce:data-[state=closed]:animate-none motion-reduce:data-[state=open]:animate-none";
const DESKTOP_CLASS = "h-[min(85vh,44rem)] w-[min(85vw,60rem)]";
const PHONE_CLASS = "h-dvh w-screen rounded-none border-0";
// A row of the section list: its glyph and its name, the control + 4 tall, a soft fill while chosen.
const SECTION_CLASS = "flex min-h-[calc(var(--cad-control)+4px)] w-full shrink-0 cursor-default items-center gap-2 rounded-md px-2 text-left text-ui text-foreground outline-none transition-colors "
  + "hover:bg-accent/50 focus-visible:ring-2 focus-visible:ring-ring/45 aria-selected:bg-accent [&_svg]:size-glyph-sm [&_svg]:shrink-0 [&_svg]:text-muted-foreground";

/**
 * Settings: the person's own settings, as one large dialog (`docs/viewer-ux.md`, "Settings"), opened by the navbar's
 * cog (`SettingsButton.jsx`), which hands it `open` and `onOpenChange` and gets the focus back (`returnFocus`) as it
 * closes. Its header is the title and its X; at its left a search, then the sections (`settingsSections.js`), a hairline
 * between their groups, the one shown on a soft fill; at its right the section's name and its rows, each a label, one
 * muted sentence and one control (Help's rows, the viewer's controls, show a key or a gesture there). A change is made, and kept, as it is made: there is no OK, Apply or Cancel. The
 * search narrows every section's rows by their words to those that hold it, each under its section's name; Enter in it
 * takes the first row's control, and Escape there empties it before it closes the dialog. The sections' list is one
 * Tab stop, its keys ↑ and ↓ (← and → on a phone's row), Home and End, a section shown as it is reached. About's Send
 * feedback opens the feedback dialog (`FeedbackDialog`) over it.
 *
 * @param {{ open: boolean, onOpenChange(open: boolean): void, returnFocus?: import("react").RefObject<HTMLElement | null>,
 *   links?: import("../../host/types.js").ViewerLinks, appSettings?: readonly import("../types.js").AppSetting[],
 *   colorScheme?: import("../types.js").ColorSchemeSetting, language?: import("../types.js").LanguageSetting,
 *   display?: object | null, platform?: string, community?: import("../../host/types.js").ViewerHost["community"] }} props
 */
export function SettingsDialog({ open, onOpenChange, returnFocus = null, ...menu }) {
  return <Dialog open={open} onOpenChange={onOpenChange}>
    {open ? <SettingsCard menu={menu} returnFocus={returnFocus} /> : null}
  </Dialog>;
}

function SettingsCard({ menu, returnFocus }) {
  const { t } = useI18n();
  const mobile = useViewerMobile();
  const usage = useControlUsage();
  const follow = useFollow(menu.links);
  // About's Send feedback opens its dialog over this one, where the host sends reports; closing it comes back here.
  const sends = Boolean(useContext(ViewerHostContext)?.feedback);
  const [writing, setWriting] = useState(false);
  const feedback = useMemo(() => (sends ? { open: writing, onOpen: () => setWriting(true) } : null), [sends, writing]);
  // The Studio section's config, loaded once the dialog opens; until it lands (or without a studio
  // capability) there is no Studio section. A text row's save reloads it through `onStudioConfigChange`.
  const [studioConfig, setStudioConfig] = useState(null);
  useEffect(() => {
    if (!menu.studio?.load) return undefined;
    let live = true;
    menu.studio.load().then(config => { if (live) setStudioConfig(config); }).catch(() => {});
    return () => { live = false; };
  }, [menu.studio]);
  const groups = useMemo(() => settingsSections(menu, { t, follow, used: name => usage.used(name), feedback, mobile,
    studioConfig, onStudioConfigChange: setStudioConfig }), [menu, t, follow, usage, feedback, mobile, studioConfig]);
  const sections = groups.flat();
  const [chosen, setChosen] = useState(sections[0]?.id ?? null);
  const [query, setQuery] = useState("");
  const found = useMemo(() => searchSettings(groups, query), [groups, query]);
  const searching = query.trim() !== "";
  const shown = sections.find(section => section.id === chosen) ?? sections[0] ?? null;
  const ids = useId();
  const tabId = id => `${ids}-section-${id}`;
  const paneId = `${ids}-pane`;
  const searchRef = useRef(null);
  const paneRef = useRef(null);
  const listRef = useRef(null);
  const choose = id => { setChosen(id); setQuery(""); };
  // The list's keys: the neighbour (wrapping), the first and the last, each shown as it is reached.
  const onListKey = event => {
    const at = sections.findIndex(section => section.id === shown?.id);
    const step = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[event.key];
    const to = step !== undefined ? (at + step + sections.length) % sections.length
      : event.key === "Home" ? 0 : event.key === "End" ? sections.length - 1 : -1;
    if (to < 0) return;
    event.preventDefault();
    choose(sections[to].id);
    listRef.current?.querySelector(`#${CSS.escape(tabId(sections[to].id))}`)?.focus();
  };
  // Enter in the search takes the first row's control: the keyboard's way into what it found.
  const onSearchKey = event => {
    if (event.key !== "Enter") return;
    event.preventDefault();
    paneRef.current?.querySelector("[data-setting-control] button, [data-setting-control] a, [data-setting-control] input, [data-setting-control] textarea, button[data-setting-control], a[data-setting-control]")?.focus();
  };
  return <DialogContent className={cn(CARD_CLASS, mobile ? PHONE_CLASS : DESKTOP_CLASS)} aria-describedby={undefined} data-settings-dialog=""
    // It opens on its search, so a person can type at once (the X comes first in the order, not first to hand); a
    // phone's keyboard is not raised as it opens: the dialog itself has the focus there, the search a tap away.
    onOpenAutoFocus={event => {
      event.preventDefault();
      if (mobile) paneRef.current?.closest("[role=dialog]")?.focus(); else searchRef.current?.focus();
    }}
    // It gives the focus back to what opened it (the cog), as a menu does.
    onCloseAutoFocus={event => { if (!returnFocus?.current) return; event.preventDefault(); returnFocus.current.focus({ preventScroll: true }); }}
    onEscapeKeyDown={event => { if (searching && document.activeElement === searchRef.current) { event.preventDefault(); setQuery(""); } }}>
    <div className="flex h-[calc(var(--cad-control)+20px)] shrink-0 items-center justify-between gap-2 border-b border-border pr-2.5 pl-4">
      <DialogTitle className="text-heading font-semibold">{t("menu.settings")}</DialogTitle>
      <DialogClose label={t("settings.close")} />
    </div>
    <div className={cn("flex min-h-0 flex-1", mobile ? "flex-col" : "flex-row")}>
      <nav className={cn("flex shrink-0 flex-col gap-2", mobile ? "px-4 pt-3" : "w-[clamp(13rem,26%,16rem)] border-r border-border p-3")} aria-label={t("settings.sections")}>
        <div className="relative">
          <Search className="pointer-events-none absolute top-1/2 left-pad size-glyph-sm -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
          <Input ref={searchRef} type="search" value={query} onChange={event => setQuery(event.target.value)} onKeyDown={onSearchKey}
            className="h-control pr-pad pl-[calc(var(--cad-pad)*2+var(--cad-glyph-sm))] text-ui" placeholder={t("settings.search")}
            aria-label={t("settings.search")} aria-controls={paneId} data-settings-search="" />
        </div>
        <div ref={listRef} role="tablist" aria-orientation={mobile ? "horizontal" : "vertical"} aria-label={t("settings.sections")} onKeyDown={onListKey}
          className={cn("flex", mobile ? "flex-row flex-wrap gap-1" : "flex-col gap-0.5")}>
          {groups.map((group, index) => <div key={index} role="presentation" className={cn("flex", mobile ? "flex-row flex-wrap items-center gap-1" : "flex-col gap-0.5")}>
            {/* A phone's row wraps, where a rule between groups would stand at a line's start: it has none. */}
            {index && !mobile ? <div role="presentation" className="mx-2 my-1.5 h-px bg-border" /> : null}
            {group.map(section => {
              const selected = !searching && section.id === shown?.id;
              return <button key={section.id} type="button" role="tab" id={tabId(section.id)} aria-selected={selected} aria-controls={paneId}
                tabIndex={section.id === shown?.id ? 0 : -1} onClick={() => choose(section.id)}
                className={cn(SECTION_CLASS, mobile && "w-auto whitespace-nowrap")} data-settings-section={section.id}>
                <section.Icon aria-hidden="true" /><span className="min-w-0 truncate">{section.label}</span>
              </button>;
            })}
          </div>)}
        </div>
      </nav>
      <ScrollArea className="min-h-0 flex-1">
        <div ref={paneRef} id={paneId} role={searching ? "region" : "tabpanel"} aria-labelledby={searching ? undefined : shown ? tabId(shown.id) : undefined}
          aria-label={searching ? t("settings.results") : undefined} className={cn("flex flex-col", mobile ? "px-4 pt-4 pb-6" : "px-8 pt-6 pb-8")} data-settings-pane="">
          {searching
            ? found.length ? found.map(section => <SectionBody key={section.id} section={section} />)
              : <p className="pt-2 text-muted-foreground" data-settings-empty="">{t("settings.noResults", { query: query.trim() })}</p>
            : shown ? <SectionBody section={shown} /> : null}
        </div>
      </ScrollArea>
    </div>
    <DialogDescription className="sr-only">{t("settings.description")}</DialogDescription>
    {sends ? <FeedbackDialog open={writing} onOpenChange={setWriting} /> : null}
  </DialogContent>;
}

/** The header's X: the icon button, closing the dialog as Escape does. */
function DialogClose({ label }) {
  return <DialogCloseButton aria-label={label} className="grid size-control place-items-center rounded-md text-muted-foreground outline-none transition-colors hover:bg-accent hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/45" data-settings-close="">
    <X className="size-glyph" aria-hidden="true" />
  </DialogCloseButton>;
}

/** A section: its name, then its rows, under a sub-heading where it has more than one group. */
function SectionBody({ section }) {
  const headed = section.groups.length > 1;
  return <section className="flex flex-col pb-6 last:pb-0" data-settings-body={section.id}>
    <h2 className="pb-2 text-heading font-medium">{section.label}</h2>
    {section.groups.map((group, index) => <div key={index} className="flex flex-col">
      {headed && group.heading ? <h3 className={cn("pb-1 font-medium text-muted-foreground", index ? "pt-6" : "pt-2")}>{group.heading}</h3> : null}
      {group.rows.map(row => <Row key={row.id} row={row} />)}
    </div>)}
  </section>;
}

/** A row: its label and its sentence at the left, its one control at the right, a hairline under it but the last. */
function Row({ row }) {
  const labelId = useId();
  const describedId = useId();
  const control = row.control;
  const named = { "aria-labelledby": labelId, ...(row.description ? { "aria-describedby": describedId } : {}) };
  return <div className="flex min-h-[calc(var(--cad-control)+24px)] items-center justify-between gap-6 border-b border-border py-3 last:border-b-0" data-setting={row.id}>
    <div className="flex min-w-0 flex-col gap-0.5">
      <span id={labelId} className="text-foreground">{row.label}</span>
      {row.description ? <span id={describedId} className="text-xs text-muted-foreground">{row.description}</span> : null}
    </div>
    {control ? <div className="flex shrink-0 items-center" data-setting-control={control.kind}><Control control={control} label={row.label} named={named} /></div> : null}
  </div>;
}

/**
 * A text row's field: edits locally, saves when it loses focus or Enter is pressed — never per
 * keystroke. The password variant is never prefilled (`control.value` is always "" for it), and a
 * commit clears the field at once so the blur after an Enter does not save twice.
 */
function TextControl({ control, named }) {
  const [draft, setDraft] = useState(control.value);
  const lastCommitted = useRef(control.value);
  useEffect(() => { setDraft(control.value); lastCommitted.current = control.value; }, [control.value]);
  const commit = () => {
    if (draft === lastCommitted.current) return;
    lastCommitted.current = draft;
    control.onCommit(draft);
    if (control.inputType === "password") setDraft("");
  };
  return <Input type={control.inputType ?? "text"} value={draft} onChange={event => setDraft(event.target.value)}
    onBlur={commit}
    onKeyDown={event => { if (event.key === "Enter") { event.preventDefault(); commit(); event.currentTarget.blur(); } }}
    className="h-control w-56 text-ui" {...named} />;
}

/** A one-shot action row (the Agent test button): runs on click, shows its
 *  outcome under the button until the next press. */
function ActionControl({ control }) {
  const [state, setState] = useState(null); // null | "testing" | { ok, message }
  const run = async () => {
    setState("testing");
    try { await control.onClick(); setState({ ok: true, message: control.successLabel }); }
    catch (error) { setState({ ok: false, message: `${control.failureLabel}: ${error?.message ?? String(error)}` }); }
  };
  return <div className="flex flex-col items-end gap-1">
    <Button type="button" variant="outline" size="control" disabled={state === "testing"} onClick={run}>
      {state === "testing" ? control.testingLabel : control.label}
    </Button>
    {state && state !== "testing"
      ? <span role="status" className={state.ok ? "text-xs text-muted-foreground" : "text-xs text-destructive"}>{state.message}</span>
      : null}
  </div>;
}

function Control({ control, label, named }) {
  if (control.kind === "switch") {
    return <Switch checked={control.value} disabled={control.disabled} onCheckedChange={checked => control.onChange(checked === true)} {...named} />;
  }
  // Help's: no control, the key or the gesture that does what the row says, each on a keycap.
  if (control.kind === "keys") {
    return <span className="flex flex-wrap justify-end gap-1.5">{control.keys.map(key => <kbd key={key}
      className="rounded-sm border border-border bg-muted px-1.5 py-0.5 font-sans text-xs whitespace-nowrap text-muted-foreground">{key}</kbd>)}</span>;
  }
  if (control.kind === "segmented") return <SegmentedControl value={control.value} options={control.options} onChange={control.onChange} label={label} />;
  if (control.kind === "dialog") {
    return <Button type="button" variant="outline" size="control" aria-haspopup="dialog" aria-expanded={control.open}
      aria-describedby={named["aria-describedby"]} onClick={control.onClick}>{control.label}</Button>;
  }
  if (control.kind === "select") {
    return <ValueDropdown value={control.value} options={control.options} onChange={control.onChange} label={label} className="min-w-40"
      optionProps={option => (option.lang ? { lang: option.lang } : {})} />;
  }
  if (control.kind === "text") return <TextControl control={control} named={named} />;
  if (control.kind === "action") return <ActionControl control={control} />;
  return <Button asChild variant="outline" size="control">
    <a href={control.href} target="_blank" rel="noreferrer" onClick={control.onClick}>{control.label}<ArrowUpRight aria-hidden="true" /></a>
  </Button>;
}
