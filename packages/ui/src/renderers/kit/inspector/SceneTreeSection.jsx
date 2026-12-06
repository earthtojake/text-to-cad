import { useEffect, useMemo, useRef, useState } from "react";
import { Box, Eye, EyeOff, Focus, X } from "lucide-react";
import { Button } from "@cad/ui/primitives/button";
import { TooltipHint } from "@cad/ui/primitives/tooltip";
import { ROW_NAME_UNDER_ACTIONS, TREE_GLYPH_STROKE, TREE_ROW_DENSE_ICON_CLASS, TREE_ROW_NAME_CLASS, TreeRowActions, TreeRowDetail, TreeRowGlyph, TreeRowLabel, TreeRowName, TreeRowSurface, TreeRowToggle } from "@cad/ui/primitives/tree-row";
import { TreeFilterHighlight, TreeSearchStatus } from "@cad/ui/primitives/tree-filter";
import { cn } from "@cad/ui/utils";
import { useControlUsage } from "../../../usage/controls.js";
import ToolPanel from "../tools/ToolPanel.jsx";
import { useFlatPanel, useFlatPanelSection } from "../shell/FlatPanel.jsx";
import { useTreeSearch } from "./modelTreeSearch.js";
import { revealRow } from "./VirtualRows.jsx";
import { useI18n } from "@cad/ui/i18n";

// A scene's Model tab: the file's tree of nodes (its scene's `nodeTree`) in the view's panel, drawn with the one row
// every list of the panel draws (`primitives/tree-row.jsx`), as the assembly tree is. A node that draws is a part, the
// one Select picks (its `part`): a press on its row picks it as a press on the model does (Shift, Ctrl or Cmd adds), and
// a pick on the model lights its row and brings it into view, its owners opened. A node that only groups is a branch,
// its chevron (and its name) opening it. The panel's search finds a node by its name. A row that draws, itself or under
// it, carries the eye and, where the file has more than one part, Isolate (`useSceneVisibility.js`), as an assembly's
// rows do: they float over its right end on hover, and stay while they are on (a hidden row's crossed-out eye, an
// isolated row's X, its way out).

const EMPTY = Object.freeze([]);
const REVEAL_ON_HOVER = "opacity-0 group-hover/row:opacity-100 focus-visible:opacity-100 [@media(hover:none)]:opacity-100";
const ACTION_CLASS = "cad-hit h-[calc(var(--cad-glyph)+4px)] w-glyph";
const glyph = Icon => <TreeRowGlyph><Icon className={TREE_ROW_DENSE_ICON_CLASS} strokeWidth={TREE_GLYPH_STROKE} /></TreeRowGlyph>;

// Each node's owners, for a pick's reveal.
function ownersOf(roots) {
  const owners = new Map();
  const visit = (nodes, chain) => { for (const node of nodes) { owners.set(node.id, chain); visit(node.children, [...chain, node.id]); } };
  visit(roots, []);
  return owners;
}

// A row's actions, and how much of its right end they take: none where it draws nothing or the view hides nothing.
function rowActions(node, visibility) {
  if (!visibility?.draws(node.id)) return { count: 0, name: "", hidden: false, isolated: false };
  const hidden = visibility.rowHidden(node.id), isolated = visibility.isolated.includes(node.id);
  return { count: visibility.isolates ? 2 : 1, name: hidden || isolated ? ROW_NAME_UNDER_ACTIONS.shown : ROW_NAME_UNDER_ACTIONS.hover, hidden, isolated };
}

function NodeActions({ node, state, visibility }) {
  const usage = useControlUsage();
  const { t } = useI18n();
  if (!state.count) return null;
  const { hidden, isolated } = state;
  return <TreeRowActions persistent={hidden || isolated}>
    {visibility.isolates ? <TooltipHint content={t(isolated ? "tree.exitIsolate" : "tree.isolate")}>
      <Button type="button" variant="ghost" size="icon-xs" disabled={hidden} aria-label={t(isolated ? "tree.exitIsolateNamed" : "tree.isolateNamed", { name: node.label })}
        className={cn(ACTION_CLASS, isolated ? "text-foreground" : cn("text-muted-foreground", REVEAL_ON_HOVER))} data-isolate-exit={isolated ? "" : undefined}
        onClick={(event) => { event.stopPropagation(); if (!isolated) usage.used("isolate"); visibility.toggleIsolate([node.id]); }}>
        {isolated ? <X className="size-3" aria-hidden="true" /> : <Focus className="size-3" aria-hidden="true" />}
      </Button>
    </TooltipHint> : null}
    <TooltipHint content={t(hidden ? "tree.reveal" : "tree.hide")}>
      <Button type="button" variant="ghost" size="icon-xs" disabled={isolated} aria-label={t(hidden ? "tree.revealNamed" : "tree.hideNamed", { name: node.label })}
        className={cn(ACTION_CLASS, "text-muted-foreground", !hidden && REVEAL_ON_HOVER)}
        onClick={(event) => { event.stopPropagation(); usage.used("tree_visibility"); visibility.toggle(node.id); }}>
        {hidden ? <EyeOff className="size-3" aria-hidden="true" /> : <Eye className="size-3" aria-hidden="true" />}
      </Button>
    </TooltipHint>
  </TreeRowActions>;
}

function NodeRow({ node, depth, expanded, toggle, highlighted, choose, hover, rowRefs, visibility }) {
  const { t } = useI18n();
  const branch = node.children.length > 0, open = expanded.has(node.id);
  // A part picks; a branch opens; a leaf that draws nothing (the one row, the file's, of a scene with none) does neither.
  const press = event => (node.part ? choose(node.part, event) : branch ? toggle(node) : null);
  const actions = rowActions(node, visibility);
  return <li className="min-w-0">
    <TreeRowSurface ref={element => { if (element) rowRefs.current.set(node.id, element); else rowRefs.current.delete(node.id); }}
      dense depth={depth} actions={actions.count} active={Boolean(node.part && highlighted.has(node.part))} className="group/row"
      onMouseEnter={() => hover(node.part || "")} onMouseLeave={() => hover("")} data-scene-node={node.id}>
      {branch ? <TreeRowToggle open={open} label={t(open ? "tree.collapse" : "tree.expand", { name: node.label })} onToggle={() => toggle(node)} />
        : node.part ? glyph(Box) : <TreeRowGlyph />}
      <button type="button" aria-label={node.part ? t("tree.select", { name: node.label }) : branch ? t(open ? "tree.collapse" : "tree.expand", { name: node.label }) : node.label}
        aria-pressed={node.part ? highlighted.has(node.part) : undefined} onClick={press} className={cn(TREE_ROW_NAME_CLASS, actions.name)}>
        <TreeRowLabel>{node.label}</TreeRowLabel>
      </button>
      <NodeActions node={node} state={actions} visibility={visibility} />
    </TreeRowSurface>
    {branch && open ? <ul>{node.children.map(child => <NodeRow key={child.id} {...{ node: child, depth: depth + 1, expanded, toggle, highlighted, choose, hover, rowRefs, visibility }} />)}</ul> : null}
  </li>;
}

function NodeSearchRow({ match, highlighted, cursor, choose, visibility }) {
  const { t } = useI18n();
  const { entry, indices } = match, { node } = entry;
  const owners = entry.prefix.slice(0, -1);
  const actions = rowActions(node, visibility);
  return <li className="min-w-0" data-search-row={node.id}>
    <TreeRowSurface dense depth={0} actions={actions.count} active={Boolean(node.part && highlighted.has(node.part))} cursor={cursor} className="group/row">
      {node.part ? glyph(Box) : <TreeRowGlyph />}
      <button type="button" aria-label={t("tree.select", { name: node.label })} aria-pressed={node.part ? highlighted.has(node.part) : false}
        onClick={event => { if (node.part) choose(node.part, event); }} className={cn(TREE_ROW_NAME_CLASS, actions.name)}>
        <TreeRowName><TreeFilterHighlight indices={indices} text={entry.label} /></TreeRowName>
        {owners ? <TreeRowDetail>{owners}</TreeRowDetail> : null}
      </button>
      <NodeActions node={node} state={actions} visibility={visibility} />
    </TreeRowSurface>
  </li>;
}

/**
 * @param {{ tree: readonly { id: string, label: string, part: string | null, children: object[] }[] | null,
 *   selection: ReturnType<typeof import("../tools/select/useSceneSelection.js").useSceneSelection>,
 *   onPick?: (() => void) | null, active?: boolean,
 *   visibility?: ReturnType<typeof import("../tools/select/useSceneVisibility.js").useSceneVisibility> | null }} props
 *   `onPick`: what a row's press does first (Select taken up, as a pick in a tree does); `visibility`: what the rows'
 *   eyes and Isolate do, none for rows without them.
 */
export default function SceneTreeSection({ tree, selection, onPick = null, active = true, visibility = null }) {
  const { t } = useI18n();
  const roots = tree || EMPTY;
  const owners = useMemo(() => ownersOf(roots), [roots]);
  // Open at first: the roots, and a chain of single groups under them, so a file opens on its parts.
  const initial = useMemo(() => {
    const open = new Set();
    for (const root of roots) for (let node = root; node && node.children.length;) { open.add(node.id); node = node.children.length === 1 ? node.children[0] : null; }
    return open;
  }, [roots]);
  const [userExpanded, setUserExpanded] = useState(null);
  const expanded = userExpanded || initial;
  const toggle = node => { const next = new Set(expanded); if (!next.delete(node.id)) next.add(node.id); setUserExpanded(next); };
  const highlighted = useMemo(() => new Set(selection.selected), [selection.selected]);
  const choose = (part, event) => { onPick?.(); selection.select(part, { multiSelect: event.ctrlKey || event.metaKey || event.shiftKey }); };

  const flatPanel = useFlatPanel();
  const onScreen = useFlatPanelSection("tree") && active;
  const external = useMemo(() => (flatPanel ? { query: flatPanel.query } : null), [flatPanel?.query]);
  const { searching, found, cursorId, listRef, onKeyDown } = useTreeSearch(roots, external);
  const keys = useRef(onKeyDown);
  keys.current = onKeyDown;
  const registerKeys = flatPanel?.registerKeys;
  useEffect(() => registerKeys?.(event => keys.current(event)), [registerKeys]);

  // A pick on the model opens its row's owners and brings it into view, once, when the list is on screen.
  const rowRefs = useRef(new Map());
  const picked = selection.selected.at(-1) || "";
  const shown = useRef("");
  useEffect(() => {
    if (!picked || shown.current === picked) return;
    const missing = (owners.get(picked) || EMPTY).filter(id => !expanded.has(id));
    if (missing.length) { setUserExpanded(new Set([...expanded, ...missing])); return; }
    if (searching || !onScreen) return;
    const row = rowRefs.current.get(picked);
    if (row && !row.closest("[hidden]")) { revealRow(row); shown.current = picked; }
  }, [picked, owners, expanded, searching, onScreen]);

  return <ToolPanel id="tree" label={t("tree.modelTree")} fit="tree" resizable collapsible={false} hidden={!active}>
    <div className="flex flex-col" aria-label={t("tree.model")}>
      <div ref={listRef} onClick={event => { if (!event.target.closest("li,button,input")) selection.clear(); }}>
        {searching && found.matches.length ? <TreeSearchStatus shown={found.matches.length} total={found.total} hit /> : null}
        {searching ? found.matches.length
          ? <ul aria-label={t("tree.model")}>{found.matches.map(match => <NodeSearchRow key={match.entry.node.id} {...{ match, highlighted, cursor: match.entry.node.id === cursorId, choose, visibility }} />)}</ul>
          : null
          : <ul aria-label={t("tree.model")}>{roots.map(node => <NodeRow key={node.id} {...{ node, depth: 0, expanded, toggle, highlighted, choose, hover: selection.hover, rowRefs, visibility }} />)}</ul>}
      </div>
    </div>
  </ToolPanel>;
}
