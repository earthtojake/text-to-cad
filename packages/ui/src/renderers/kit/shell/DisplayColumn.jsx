import { useRef, useState } from "react";
import { Popover, PopoverContent, PopoverTrigger } from "@cad/ui/primitives/popover";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuLabel, DropdownMenuRadioGroup, DropdownMenuRadioItem, DropdownMenuTrigger
} from "@cad/ui/primitives/dropdown-menu";
import { ToolbarButton } from "@cad/ui/primitives/toolbar-button";
import { useI18n, english } from "@cad/ui/i18n";
import { cn } from "@cad/ui/utils";
import { FLOATING_SURFACE_CLASS } from "../../../lib/floatingSurface.js";
import { OrthographicProjectionIcon, PerspectiveProjectionIcon } from "../camera/ProjectionModeIcons.js";
import { ChangedDot } from "../tools/ChangedDot.jsx";
import { StripTouchProvider } from "../tools/stripTouch.js";
import { PROJECTION_SHORTCUT } from "../tools/toolShortcuts.js";
import { VIEWPORT_INSET_PX } from "./viewportLayout.js";

/**
 * The view's **display column** (`docs/viewer-ux.md`, "The corner"): how the picture is drawn, at hand, in the
 * vertical centre of the viewport, right-aligned on the
 * chrome's inset. One bare button a row, top to bottom in the order the view hands them (a 3D view's Style, then
 * Projection; a flat view's Side, its 2D/3D, Style, then Projection while it is drawn in 3D), then the model's effects,
 * the tools that change the model and stay changed, each only where the file offers it.
 *
 * - **A group** (`displayGroup`, `projectionGroup`, a renderer's own) is `{ id, label, value, options, onChange, data,
 *   kind, shortcut?, menuHeading? }`: `kind` "menu", a button wearing the chosen option's glyph that opens its menu to its left, the
 *   chosen row's check at the row's right; or "cycle", a button wearing the option on screen (its glyph, or its word)
 *   whose press takes the next, its tooltip naming what is on screen (`hint`, else its label) and its key.
 * - An effect opens a popover beside the button. Its dot reflects the model even when the popover is closed.
 *
 * Bare: no surface behind them; the muted ink of the navbar's glyphs, haloed in the picture's own tone, so they read over
 * a model; a faint foreground fill under the pointer, a little more while a menu is open. Tooltips open to the left.
 */

/** A bare button on the picture: no surface; the navbar's muted ink, haloed in the picture's own background tone. */
export const DISPLAY_COLUMN_BUTTON_CLASS = cn("size-control rounded-control bg-transparent text-muted-foreground shadow-none",
  "hover:bg-foreground/7 hover:text-foreground dark:hover:bg-foreground/7",
  "aria-expanded:bg-foreground/10 aria-expanded:text-foreground dark:aria-expanded:bg-foreground/10",
  "[&>svg]:size-glyph! [&>svg]:[filter:drop-shadow(0_0_1px_var(--background))_drop-shadow(0_0_2px_var(--background))]");
/** A word on a bare button ("2D", "100%"): tiny, medium, tabular figures, haloed as a glyph is. */
export const DISPLAY_COLUMN_WORD_CLASS = "w-auto min-w-control px-1.5 text-tiny font-medium tabular-nums [text-shadow:0_0_1px_var(--background),0_0_2px_var(--background)]";
// The menus' place: left of their button, its top on the button's.
const MENU_PLACE = Object.freeze({ side: "left", align: "start", sideOffset: 6, collisionPadding: 8 });

/** A 3D view's (or a board's) display modes, as **Style**: a menu. `mode`: `{ value, options, onChange }`. */
export function displayGroup(mode, t = english) {
  if (!mode?.options?.length) return null;
  return { id: "display", kind: "menu", label: t("display.style"), value: mode.value, data: "data-display-mode-option",
    options: mode.options.map(({ value, label, Icon, disabled }) => ({ value, label: label ?? t(`mode.${value}`), Icon, disabled: disabled === true })),
    onChange: value => { if (value !== mode.value) mode.onChange(value); } };
}

/** The camera's projection: one press switches Orthographic (the default) and Perspective. */
export function projectionGroup(projection, t = english) {
  if (!projection) return null;
  const value = projection.value === "perspective" ? "perspective" : "orthographic";
  return { id: "projection", kind: "cycle", label: t("projection.label"), value, data: "data-display-projection", shortcut: PROJECTION_SHORTCUT,
    options: [{ value: "orthographic", label: t("projection.orthographic"), Icon: OrthographicProjectionIcon },
      { value: "perspective", label: t("projection.perspective"), Icon: PerspectiveProjectionIcon }],
    onChange: next => { if (next !== value) projection.onChange(next); } };
}

/** A 3D view's groups, in the column's order: Style, then Projection. */
export function viewGroups3d({ mode = null, projection = null, t = english }) {
  return [displayGroup(mode, t), projectionGroup(projection, t)].filter(Boolean);
}

/**
 * Preview's settings toggle wears the cube (`usePreviewFrame.jsx`): how the picture is looked at, the orthographic cube,
 * Projection's own glyph at rest.
 */
export const DisplayIcon = OrthographicProjectionIcon;

/** The option on screen, and the one a press takes. */
const chosen = group => group.options.find(option => option.value === group.value) ?? group.options[0];
const following = group => {
  const options = group.options.filter(option => !option.disabled);
  const at = options.findIndex(option => option.value === group.value);
  return options[(at + 1) % options.length] ?? null;
};

/** A cycle group: the option on screen, its glyph or its word; a press takes the next. */
function CycleButton({ group, disabled }) {
  const option = chosen(group);
  const next = following(group);
  const hint = option.hint ?? option.label;
  return <ToolbarButton label={hint} tooltip={hint} tooltipSide="left" shortcut={group.shortcut} disabled={disabled}
    className={cn(DISPLAY_COLUMN_BUTTON_CLASS, !option.Icon && DISPLAY_COLUMN_WORD_CLASS)} onClick={() => { if (next) group.onChange(next.value); }}
    data-view-column-item={group.id} {...{ [`data-view-${group.id}`]: String(group.value), [group.data]: String(group.value) }}>
    {option.Icon ? <option.Icon aria-hidden="true" /> : <span>{option.label}</span>}
  </ToolbarButton>;
}

/** A menu can use a fixed icon or the selected option's icon. The menu marks the selection with a check. */
function MenuButton({ group, disabled }) {
  const option = chosen(group);
  const Icon = group.Icon ?? option.Icon;
  return <DropdownMenu modal={false}>
    <DropdownMenuTrigger asChild disabled={disabled}>
      <ToolbarButton label={`${group.label}: ${option.label}`} tooltip={group.label} tooltipSide="left" disabled={disabled}
        className={DISPLAY_COLUMN_BUTTON_CLASS} data-view-column-item={group.id} {...{ [`data-view-${group.id}`]: String(group.value) }}>
        {Icon ? <Icon aria-hidden="true" /> : <span className={DISPLAY_COLUMN_WORD_CLASS}>{option.label}</span>}
      </ToolbarButton>
    </DropdownMenuTrigger>
    <DropdownMenuContent {...MENU_PLACE} aria-label={group.label} className={cn(FLOATING_SURFACE_CLASS, "w-44 data-[state=closed]:animate-none!")}
      data-view-column-menu={group.id}>
      {group.menuHeading && <DropdownMenuLabel className="text-muted-foreground">{group.menuHeading}</DropdownMenuLabel>}
      <DropdownMenuRadioGroup value={String(group.value)} onValueChange={group.onChange}>
        {group.options.map(item => <DropdownMenuRadioItem key={item.value} value={item.value} disabled={item.disabled}
          {...{ [group.data]: item.value }}>
          {item.Icon ? <item.Icon className="size-4 text-muted-foreground" aria-hidden="true" /> : null}
          <span>{item.label}</span>
        </DropdownMenuRadioItem>)}
      </DropdownMenuRadioGroup>
    </DropdownMenuContent>
  </DropdownMenu>;
}

function EffectButton({ tool, mobile, open, onOpenChange, handedOff }) {
  const container = useRef(null);
  return <div ref={container} className="relative flex items-center" data-view-column-tool={tool.id}>
    <Popover open={open} onOpenChange={onOpenChange}>
      <PopoverTrigger asChild>
        <ToolbarButton label={tool.label} tooltipSide="left" disabled={tool.disabled}
          className={cn(DISPLAY_COLUMN_BUTTON_CLASS, "relative aria-expanded:bg-transparent dark:aria-expanded:bg-transparent aria-expanded:text-muted-foreground")}
          data-view-column-item={tool.id} data-changed={tool.changed ? "" : undefined}>
          {tool.icon}
          {tool.changed ? <ChangedDot /> : null}
        </ToolbarButton>
      </PopoverTrigger>
      <PopoverContent container={container.current} side="left" align="center" sideOffset={8} collisionPadding={8}
        aria-label={tool.label} data-view-column-row={tool.id} data-escape-owner=""
        onCloseAutoFocus={event => { if (handedOff()) event.preventDefault(); }}
        className={cn("pointer-events-auto flex w-max border-0 bg-transparent p-0 shadow-none data-[state=open]:animate-none data-[state=closed]:animate-none",
          mobile ? "max-w-[calc(100cqw-60px)]" : "max-w-[calc(100cqw-52px)]")}>
        <StripTouchProvider value={mobile}>{tool.row}</StripTouchProvider>
      </PopoverContent>
    </Popover>
  </div>;
}

/**
 * The column holds the available display groups and tools at the midpoint of the viewport’s right edge.
 * @param {{ groups?: object[], tools?: object[], mobile?: boolean, disabled?: boolean }} props
 */
export default function DisplayColumn({ groups = [], tools = [], mobile = false, disabled = false }) {
  const { t } = useI18n();
  const [openEffect, setOpenEffect] = useState(null);
  // An effect closed because another opened leaves focus with the one that opened, rather than taking it back
  // to its own button; read when it closes, which is after the render that closed it.
  const openNow = useRef(null);
  openNow.current = openEffect;
  const shown = groups.filter(group => group?.options?.length);
  if (!shown.length && !tools.length) return null;
  return <div role="toolbar" aria-orientation="vertical" aria-label={t("toolbar.view")}
    className="pointer-events-none absolute inset-y-0 z-30 my-auto flex h-max flex-col items-end gap-0.5 [&_button]:pointer-events-auto"
    style={{ right: VIEWPORT_INSET_PX }} data-view-column="">
    {shown.map(group => (group.kind === "menu"
      ? <MenuButton key={group.id} group={group} disabled={disabled} />
      : <CycleButton key={group.id} group={group} disabled={disabled} />))}
    {tools.map(tool => <EffectButton key={tool.id} tool={tool} mobile={mobile} open={openEffect === tool.id}
      handedOff={() => openNow.current !== null}
      onOpenChange={open => {
        if (open) tool.onOpen();
        setOpenEffect(current => open ? tool.id : current === tool.id ? null : current);
      }} />)}
  </div>;
}
