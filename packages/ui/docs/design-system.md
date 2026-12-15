# Design system

This doc holds the rules below the page's layout: the two scales and their tokens, type, spacing, colour, surfaces,
motion, icons, the one component for each job, and input. It binds every control the viewer draws, in both apps, and a
change to a rule changes this doc in the same change. Where things go and how the viewer behaves is the companion doc,
[viewer-ux.md](viewer-ux.md). Code paths are under `packages/ui/src`; `kit/` is `renderers/kit/`.

## Principles

- **One component per job** ([Components](#components)). A renderer uses it and extends it, and never draws a copy of
  its own. Why: a fix made once lands everywhere, and a copy drifts.
- **Stock shadcn first.** The primitives (`primitives/`) are shadcn's components as shipped, at the viewer's scale. A
  change to one is made in the primitive, never at a call site. Why: they already work with a finger and a keyboard.
- **The desktop is the reference.** A phone has the same components at a second scale; only the layout differs. Sizes
  come from tokens: no pixel size where a token exists, no `mobile ?` size branch, and a new size is a token in both.
- **Quiet and dense, after Figma**: neutral greys, the brand only for state, text told apart by colour and weight, one
  hairline between groups, and nothing that is only decoration.
- **Even padding.** A box is padded the same across as down. Why: uneven padding reads as a mistake.
- **The picture is not the chrome** ([The viewport's scheme](#the-viewports-scheme)).
- **Every word is translated** through `useI18n().t`; `i18n/locales/en.js` holds every key. Text from a file or the
  engine shows as written.

## Two scales

Every size the chrome draws is a token in `styles/globals.css`: `:root` holds the desktop's values and one switch holds
the phone's. Every primitive and shared class reads them; script that counts pixels reads `lib/scale.js`, its mirror.

- **The phone scale applies while the viewer itself is under 600px wide** (`VIEWER_MOBILE_BREAKPOINT`). The viewer
  says `data-viewer-layout="mobile"` and one page-wide rule switches every token, so a menu portalled out of the
  viewer matches the chrome it came from. A viewer drawn off screen for a picture never flips it.
- **Layout follows the viewer's width, never the window's**: chrome has no `sm:` or `md:` breakpoints.

| Token (Tailwind) | Desktop | Phone | What uses it |
| --- | --- | --- | --- |
| `--cad-control` (`h-control`, `size-control`) | 28 | 36 | strip and sub-toolbar tiles, navbar buttons (Donate, Discord, Feedback and the Settings cog), panel tabs and pills, head buttons and settings rows, a tab's actions, Quick Edit's buttons, dropdown triggers, fields, a segmented control's options, the scale's text button (`Button size="control"`) |
| `--cad-icon-button` (`size-icon-button`) | 24 | 36 | small icon buttons (a card's X), a settings card's controls, the `xs` button |
| `--cad-row` (`min-h-row`), `--cad-row-sm` | 28, 24 | 36 | menu and dropdown items, the panel's tree rows, the Home's places and folders; a list's rows outside the panel |
| `--cad-chip` (`h-chip`) | 20 | 28 | chips |
| `--cad-glyph`, `--cad-glyph-sm` | 16, 14 | 18, 16 | a tile's icon; Quick Edit's action icons, a chip's X button |
| `--cad-pad` (`px-pad`), `--cad-step` (`gap-step`) | 8, 4 | 10, 4 | a control's side padding; the gap between neighbouring tiles |
| `--cad-radius-control` (`rounded-control`) | 4 | 6 | a tile's corners |
| `--cad-switch-w` × `--cad-switch-h` | 24 × 14 | 36 × 20 | a switch |
| `--cad-thumb` (`size-thumb`), `--cad-check` | 12, 14 | 20, 20 | a slider's thumb; a checkbox |
| `--cad-hit` (`.cad-hit`) | 0 | 36 | the least press area round a small mark, invisible and centred on it |
| (a phone's navbar) | — | 44 | the least press area round each of the navbar's buttons on a phone (`data-navbar-touch`), Apple's least target: the row's controls are 8px apart there so no two overlap |
| `--cad-card-min` | 288 | min(320px, 100vw − 8px) | a settings card's least width |

The navbar, Preview's bar, the strip and a sub-toolbar are the control + 12 (40; 48 on a phone); the panel's head row
is the control + 4 (32; 40). Only layout is a phone's own: the panel is a sheet, More holds what does not fit, Quick
Edit spans the view, nothing peeks, no hint opens and row actions always show ([A phone](viewer-ux.md#a-phone)). Why:
the desktop stays as it is, and a phone is read at arm's length and worked with a finger: every control and row is
36px, and a small mark's press area (`.cad-hit`) grows to 36px around it.

## The type scale

Three interface sizes and one heading, each on a fixed line height, as Figma's interface type is: `text-tiny`,
`text-xs`, `text-ui` and `text-heading` (`styles/tokens.css`). On a phone each step is 2px larger, so the hierarchy
holds.

| Step | Desktop | Phone | Used for |
| --- | --- | --- | --- |
| `text-tiny` | 11/16 | 13/18 | tooltips, key hints, small metadata (the zoom's percentage) |
| `text-xs` | 12/16 | 14/20 | Quick Edit's bar and chips, sub-toolbars, the update status, every menu, list and context menu, toasts |
| `text-ui` | 13/20 | 15/20 | the navbar and file name, dialogs and the search, the Home, Quick Edit's note, the loading line, status screens; `text-sm` and `text-base` are aliases |
| `text-heading` | 15/20, 600 | 17/22, 600 | the one heading: the Home's title (at medium weight, 500, set where it is drawn), the CAD app's notice |
| `--cad-text-panel` | 12/16 | 14/20 | every step inside the panel and the settings cards |

- **No other size**: no 10px step, no `text-[Npx]`, no font size in a stylesheet but the scale's variables.
- **One size per surface.** Inside the panel (a file's: `[data-panel-surface]`), the settings cards and a pick's card
  (`[data-detail-card]`), every step is the panel's size and text is told apart by colour and weight. A menu portalled
  out of them keeps the chrome's scale. Why: nothing there jumps in size, and a pick reads alike in panel and card. The
  Home's sidebar is the panel's surface but not its size (`[data-library-sidebar]`, left out of the rule): it is a
  page's navigation, at the Home's body size, as Figma's and Drive's sidebars are at theirs.
- **A menu item** is its `text-xs` line in 6px of vertical padding, at least the row tall, set by the primitives alone.
- **Weight.** Text is regular. Medium (500) marks a title: the open tab, a card's title and section headings, a chip,
  the name on a Home's card or tile, the Home's title and section labels. Semibold (600) is the heading step's own
  and a dialog title's; the Home's title sets medium on the heading step, as Figma's file browser's title is medium. A list's emphasis is colour,
  never bold (a name in the Home's list is regular, in the foreground beside its muted facts); a search's match is
  `--brand-text` at medium weight. Numbers that change or line up are tabular.
- **The Home is three sizes**, as Figma's file browser is: one body size for its sidebar, its tabs, a file's name and
  its "Edited 1 month ago" line, told apart by weight and colour, and one title a step up at medium weight.
  - **Title**: `text-heading` at medium weight (15/20 500; 17/22 500 on a phone), the page's title alone and its `h1`:
    "Recents", "Starred", a project's name, or a project's path, every part at the title's size (as Drive's and
    Dropbox's paths are), the parts above the folder on screen and the slashes regular and muted, the folder on screen
    medium in the foreground.
  - **Body**: `text-ui` (13/20; 15/20 on a phone) for everything else: the sidebar's rows and its "Projects" heading,
    Sort, a card's or a tile's name (medium) and a card's line (regular, muted), the list's header
    (muted) and cells, the welcome's title (medium) and lines, every line and note.
  - **Chip**: the chip's own step (12/16 medium) for a card's format, and nothing else.
  No `text-tiny` (a key cap drawn by `Kbd` keeps its own step). Why: a second small size beside the body read as a
  different surface, and a title that is the body's size read as no title; one body size and one title is what a file
  browser needs.
- **The picture's own text** keeps its own sizes, never under 10px: the cube's letters and face names 10px, a
  measurement's label and the snap chip 10px semibold, a drawn text mark 16, 20 or 28px. Why: it is the picture's.
- **Greyscale antialiasing** covers the page while a viewer is on it. Why: subpixel antialiasing draws light text on
  dark a weight heavier. A phone's fields stay at 15px; the page's `maximum-scale=1`, not a 16px font, stops a phone
  zooming into one.

## Spacing and the panel inset

The spacing scale is 4, 8 and 16px, with 12px for a hairline's air and a card's inset. The panel has no 6px or 10px
vertical step.

- **The panel inset**, `--panel-inset` (16px), is one line on each side, on a desktop and a phone. Every text, glyph
  and control starts on the left line; values, switches, sliders and a row's last action end on the right one. The
  navbar's first glyph, the logo's drawn mark, stands on the same column; the panel toggle after it does not
  ([The navbar](viewer-ux.md#the-navbar)). Why: one edge the eye can follow, as in Figma's panels.
- **Only the body pads**, by the inset; no section, list or row sets its own side padding. A box hangs past the line
  by its own padding, so what it holds stays on it: a row's fill by 8px, a tab's pill by 6px, the head's icon buttons
  by 7px (11 on a phone), a value field by 7px.
- **Vertical steps.** The body starts 8px under the head. A slider control is 48px (its 28px line, its 12px band, 8px
  under). A settings row is the control tall with 8px under it; the Animation tab's rows are 4px apart. A tab's
  actions row stands 8px under the last control, with 8px under its buttons, flush against the panel's bottom.
  Nothing is pinned under the scroller: the app's links and Settings are the navbar's.
- **A card's inset is 12px on all four sides**: the panel inset less the card's 4px gap, so its content stands where
  the docked panel's does.
- **The Home's place** is padded by the panel inset on all four sides, on a desktop and a phone, and its blocks are
  16px apart: its head (one row: the title at the left, Sort and the layout at the right) and the content 16px under it; a label over a block
  of it (a project's top page's Recent and All files) stands 8px over what it labels. Its rows hang past that line as
  the panel's do. Why: the logo, the sidebar and the place share one line, and no width has gutters of its own.
- **Over the view**, the strip, the tool stack, the display column and zoom stand 8px in (`CHROME_INSET_PX`). Cards
  and peeks have 4px of clearance (`PANEL_PEEK_GAP_PX`). The navbar has 8px of side padding.

#### The panel's head

- One row, the control + 4 tall, 8px under the panel's top. **Tab pills** are the control tall, 6px in at each side
  (`TAB_PAD_PX`) and 4px apart (`TAB_GAP_PX`). The open one is `bg-accent` with foreground text at medium weight; the
  others are muted, with `bg-accent/50` under the pointer. A pill is as wide as its name at medium weight, so choosing
  a tab moves nothing, and it never shrinks, truncates or wraps.
- **Too many tabs to fit** scroll as one row (`FlatPanel.jsx`'s `TabStrip`, a `ScrollArea` with no bar): the wheel, a
  swipe and the keyboard scroll it, and the open tab is scrolled whole into view, clear of the fades. An edge with
  more tabs past it fades to nothing over 24px (`TAB_FADE_PX`, a mask, so it reads on any surface), only while there
  are. The row is padded by the focus ring's 2px inside its scroller and hangs out by as much, so a ring is never cut.
- **With tabs**, the row has 8px under it and then a full-width 1px rule, level with the strip's bottom edge. **One
  tab** is a plain title at medium weight, with no rule and no gap kept for one.
- **The search's icon button** is the control square with a 14px muted glyph, 4px after the tabs at the right end:
  `bg-accent/50` under the pointer.
- **The open search replaces the row in place**, with no box (no border, fill or ring): its magnifier on the left
  line, its X ending on the right one. It keeps the head's rule, or its lack of one, so nothing below moves. What the
  head holds, and how a fourth tab scrolls: [The panel](viewer-ux.md#the-panel).

#### Hairlines

One 1px `bg-border` rule parts groups: a card's sections, a panel tab's blocks (Joints' motion and its joints, a
board's layers and its Layer display). It spans the content width with 12px of air to the nearest ink on each side (a
switch's ink starts 5px into its row, a heading's capitals 4px into their line), and it never stands between rows.
Only the rule under the panel's tabs and a menu's separators run full width. A sub-toolbar parts its groups with a
16px vertical rule. Why: groups read as groups, without a line under every row.

## Colour

The app's theme (System, Light or Dark, Settings' Theme) colours the chrome. The viewport's scheme (Settings → Appearance → Background) colours the picture and what belongs to it.

### The palette

The tokens are shadcn's set on cool blue-greys: the chrome a pale cool grey in light and a dark blue-grey in dark,
over a canvas a step deeper in each. They are the project's one palette, `styles/palette.css`: plain CSS variables,
light under `:root` and in a `.light` scope, dark in `.dark`, which `styles/tokens.css` imports and names for Tailwind.
The documentation site (`apps/docs`) imports the same file, and the hosted service's pages are built from it
(`apps/hosted/site/render.mjs`); none of them keeps a colour of its own. A colour changes in `palette.css`, once.

| Token | Light | Dark | Used for |
| --- | --- | --- | --- |
| `--canvas` | #dbe1e9 | #2c323d | the area behind every view, a step under the chrome in both themes |
| `--background` | #ffffff | #282b33 | the page, the Home, dialogs |
| `--sidebar` | #f5f7f9 | #282b33 | the navbar, the panel, the cards |
| `--popover`, `--card` | #ffffff | #2e323b | floating chrome, menus, tooltips |
| `--secondary`, `--muted` | #eef1f5 | #343843 | secondary buttons, chips, quiet fills |
| `--accent`, `--sidebar-accent` | #e4e8ee | #3b404c | a hover (at 50%), the open tab, an open trigger, a pressed tile |
| `--border`, `--input` | #dde2e8 | white at 10% (15%) | rules, borders, field edges |
| `--foreground`, `--muted-foreground` | oklch .145, #6b7482 | oklch .985, #aeb5c1 | text and values; labels, details, glyphs |
| `--primary` | oklch .205 | oklch .922 | the one filled button, a switch that is on |
| `--brand`, `--ring` | #3b8cf0 | #3b8cf0 | focus rings; a text selection (`--selection`, the brand at 30%); a picked part's outline in the model |
| `--brand-text`, `--brand-icon` | #2a6fd0, #2f7de0 | #6aaeff | a search's match; the tool in hand's glyph, the changed dot |
| `--brand-subtle` | the brand 18% into the background | 22% | a selected row |
| `--warning`, `--destructive` | amber, red | amber, red | a warning's icon, edge and tint (its words `--warning-foreground`); an error |
| `--discord` | #5865f2 | #5865f2 | the navbar's Discord icon (Discord's blurple), under its white glyph |

- **The brand marks focus and state, never an action**: focus rings and a focused field's edge, a text selection, a
  selected row, the tool in hand's glyph, a search's match, the changed dot, the Home's focused card and the ring round
  the document just left. text-to-cad's logo keeps its own blue (#249ddd). It is never a button's fill or a link in the chrome, and the panel toggle stays neutral. Why:
  blue says "on" only while nothing else is blue. **The one brand fill** has two users, the update button's
  (`@cad/ui/update`) and the navbar's Donate (`CommunityButtons.jsx`): `--brand`, the selection's blue, not Tailwind's
  `blue-500`; its hover `--brand-icon` in light and the brand at 75% in dark; the update's ring and spinner
  `--brand-icon`. They are the things the chrome asks a person to act on, a newer release and the project's support, so
  they are what stands out ([viewer layout](viewer-ux.md#the-navbar)). The update's ink is white in light (3.4:1 on
  `--brand`, 4.1:1 on hover) and `--primary-foreground` in dark (5:1 on `--brand`). Donate's glyph and word are white
  in both themes, so the button reads as one: 3.4:1 on `--brand` at rest in either theme, 4.1:1 on its light hover and
  4.7:1 on its dark one (the brand at 75% over the dark navbar). At rest that is under 4.5:1 for its `text-xs` word,
  kept for its medium weight beside a glyph that says the same, as the update's own white glyph is in light. The update's glyph is a download arrow, or a
  restart arrow where a release is installed and only the restart is left, never words; Donate has its glyph (a mug
  with a heart) and its word at medium weight. When both show they never touch: Donate stands after the
  file's own actions, then Discord, Settings, the view's and the host's controls, and the update is the row's
  outermost, so a person reads Donate as a button with words and the update as the corner's one blue icon. `--brand-icon` is at least 3:1 on the pressed fill and on white;
  `--brand-text` is darker, for text, as that blue reads dark and odd on a glyph.
- **Another service's colour, once**: the navbar's Discord icon (`CommunityButtons.jsx`) is filled with Discord's
  blurple (`--discord`, the same in both themes) under its white glyph (4.6:1). It is
  the one exception to "never a button's fill": it is another service's mark, not the chrome's, and a person knows it
  by its colour. No other control takes this colour.
- **A link in the chrome** is muted `text-tiny` that turns the foreground and underlined under the pointer or
  keyboard focus; a link out from a row of Settings is an outline button (`Button size="control"`), its words and a ↗. A slider's colours are its own `--slider-*` tokens.
- **One blue, in three strengths, for the chrome and the model alike.** What is focused, picked or in hand is blue,
  and every blue that says so is one of these; nothing else is blue but the logo and what a file draws in its own
  colours (a board's layers, a render look's lights and palettes, the X/Y/Z axes, the measurements' series).

  | Blue | Where (token or `@cad/core/lib/viewportTheme.js`'s `SELECTION_COLORS`) | Used for |
  | --- | --- | --- |
  | #3b8cf0 | `--brand`, `--ring`; `outline` | a line or edge that marks: the focus ring, a picked part's, face's and edge's outline, a picked measurement or mark, the box select's frame (its fill this at 12%), the update button's fill |
  | #8dc5ff | `fill`, `hover` | what a picked part is pulled toward under its outline, and what the pointer is over (pulled toward more weakly); a 2D selection on a dark sheet (`ink`) |
  | #6aaeff | `meshFill`; `--brand-text`, `--brand-icon` in dark | a pick with no outline round it (a mesh file's part, a reference), a shade deeper as it has no line; brand text and glyphs on the dark theme |
  | #2a6fd0, #2f7de0 | `--brand-text`, `--brand-icon` in light; `ink` | the same blue where it is text (4.5:1) or a glyph (3:1) on light chrome; a 2D selection's ink on light paper (a board's, a schematic's) |

  Tints of these are `color-mix` of the token, never a new hex: `--brand-subtle` (a selected row), `--selection` (a
  text selection). The chrome's blue is the selection's, not the other way round: a selection in the lighter logo
  blue read as washed out on a model. text-to-cad's logo keeps its own #249ddd and is the only place it appears.
  A new blue
  constant anywhere else is a bug (`renderers/kit/look/sceneColors.test.js` fails on the known ones);
  `@cad/core/lib/appTheme.js` writes `--canvas`, `--background`, `--foreground`, `--brand` and `--brand-text` out
  again for what cannot read a stylesheet; change both together (`styles/canvas.test.js` fails when they drift). The
  grid's colour is per scheme (`GRID_COLORS`).

### The viewport's scheme

- **Background is shared by the browser viewer and CAD tabs**. System is the default: the model area follows each
  viewer’s theme, and Light or Dark keeps it one way whatever the theme. Light is a cool-grey gradient down a 3D view
  (#e9edf3 to #cdd4df) and the light canvas under a flat view; Dark a dark blue-grey gradient (#2f3541 to #282e39) and
  the dark canvas.
  The model area is its own surface,
  as in a CAD program, and never white, so a white part still reads.
- **What belongs to the picture takes its scheme**, drawn inside a `.light` or `.dark` token scope (`ViewFrame.jsx`):
  the scene, grid and axes, the axis balls and the cube, labels and the hover tip, the corner's zoom and its halo, the loading covers
  (the page's own too), the update status, the alert card, and a 2D view's paper.
- **The axis balls** (`AxisGizmo.jsx`) are drawn in the viewport's scheme, with nothing behind them (no disc, no rim):
  in a 100px box whose opening-view balls stand 12px off the view's top and right edges; solid stems and balls in
  `axisColors(scheme)`, a positive end a large ball (21px facing the eye) with its letter white at 800, 1.15 of its
  radius, a negative end a smaller ring (14.4px) the colour 72% into the viewport's tone on a thinner stem, each taken
  up to 28% toward that tone as it turns away; the centre ball yellow (#fcd74a) is Home, drawn at its depth. No other
  buttons stand on the balls.
- **Preview's chrome takes its backdrop's scheme**: its bar, playbar and cover follow Preview's Background where that
  is at least 50% opaque, else the viewport's canvas (`backdropScheme`). The bar is the navbar's row with no surface (no
  fill, blur or rule: the picture runs under it), its controls in the foreground rather than muted (on no surface the
  muted ink fell under 4.5:1), its hover and open fills a wash of its ink (the foreground at 10%);
  the playbar is the strip's surface. Its Background and Floor default to the model area's
  cool greys ([render-mode.md](render-mode.md#rendering-costs-and-camera-behavior)). Why: Preview is the same app
  presenting the model, not a second scheme.
- **What the person works with keeps the app's theme**: the navbar, the strip and sub-toolbars, the panel and the
  phone's sheet, Quick Edit, Preview's Settings card, menus, tooltips and dialogs. The frosted
  surface ([below](#the-frosted-surface)) is the app's theme too, whatever the viewport's: a dark app over a light
  model is a dark frost, its text and rows the sidebar's. Why: the picture is something to look at and the chrome
  something to work with, and each keeps its own ground.
- **A page state keeps the app's theme**: a status screen has no picture to take a Background from. A picture taken
  off screen (the Home's) always uses the light viewport.

## Surfaces, layering and motion

Every surface is one of these, defined once (`lib/floatingSurface.js`, `file-viewer/panelPeek.js`); a caller adds
layout, never a surface. Why: chrome reads as chrome over any canvas, light or dark, flat or 3D.

| Surface | How | Look | Used by |
| --- | --- | --- | --- |
| Docked chrome | `bg-sidebar` | opaque, a 1px rule on its inner edge | the navbar, a tab's actions row, the Home's sidebar |
| Frosted chrome | `globals.css`, "The frosted surface" | `--frost-tint` at `--frost-panel`, a 3px blur, a 1px rule on its inner edge | the docked panel, a phone's sheet (its frost layer) |
| Floating chrome | `FLOATING_CHROME_SURFACE_CLASS` | the popover colour at 90%, a border, `shadow-md`, `backdrop-blur-sm` | the strip, sub-toolbars, the tool stack, Quick Edit's bar, the bar over picked ink, Preview's playbar |
| Popups | `FLOATING_SURFACE_CLASS` | the popover colour at 95%, a border, `shadow-sm`, `backdrop-blur-md` | dropdown lists, tool menus, the view's menu, chip lists, the search card (a card's 10px corners) |
| Cards | `PANEL_PEEK_CARD_CLASS`, `SettingsCard` | opaque `bg-sidebar`, a border, `shadow-md`, 10px corners | the panel's peek, Preview's Settings |
| On the picture | the picture's scheme | the zoom and display column: muted, haloed glyphs or words on a transparent button, a faint fill on hover or while open; the update status: the background at 95%; Preview's bar: none, its fills the foreground at 10% | the corner's zoom and the mid-right display column, the update status, Preview's bar |

Corners: a tile is `rounded-control` (4px; 6 on a phone), and a bar round tiles takes the tile's radius + 6 (10px; 12),
so the curves run parallel. A card is 10px (`rounded-lg`): the cards over the view, and a document's card on the Home,
which is a card on the page (`bg-card`, a border, no shadow). Rows, pills, fields, menus, chips and tooltips are
`rounded-md` (8px). There is no other radius: no 6px or 12px box.

### The frosted surface

The panel floats over the picture's left edge (`viewer-ux.md`, "Nothing moves under the pointer"), and a phone's sheet
over the model. They are one surface, its values tokens (`tokens.css`), never literals in a component; nothing else is
frosted (the navbar, the strip and Quick Edit keep their surfaces, above; Preview's bar has none):

- **Colour**: `--frost-tint` at `--frost-panel`: the app's `--sidebar` at 50% in the light theme; in the dark theme the
  sidebar's colour taken near black (`--sidebar` 10% into black) at 82%, so over a light model the panel still reads as the
  dark navbar beside it, not a grey box, while the model shows through.
- **Blur**: `--frost-blur`, 3px, no saturation: the model behind stays recognisable and lends it no tint. Every
  `backdrop-filter` has its `-webkit-` twin (Safari).
- **Edge**: the panel's rule on its right, `--border`.
- **Inside**: the sidebar's text and rows; accent fills (hover, the open tab) are washes of the text's colour, which
  read on any frost. Rows scrolling under the panel's head fade over 8px instead of being cut off.
- **A phone's sheet**: transparent over a frost layer of its own, always mounted, that only moves with it, so WebKit
  draws the frost on every open.
- **Presses**: the frosted surface takes every press over it; there is no orbiting through the panel.

### Layering

The view's layers, bottom to top (`kit/shell/ViewFrame.jsx`). New chrome joins one of them.

1. **The picture** and what stands on it: the corner, the notice, the loading cover, Preview's chrome.
2. **The panel**, docked over the picture's left edge (`z-20`); over both, **the alert card** (`z-30`), centred on the
   whole view and over the docked panel where they meet; and the panel's peek over all of them (`z-40`).
3. **The top layer** (`data-view-top-layer`, `z-50`): the strip, its rows, the tool stack and Quick Edit.
4. **Portalled popups** at the page's end: menus and lists (a card's own too), tooltips, dialogs (Settings among
   them) and sheets, and the search card, a dialog with nothing dimmed under it.

### Motion

- **One slide** for every card that comes in at an edge: the panel's peek, Preview's Settings
  (from the right) and the phone's sheet. It slides in over 100ms eased out (`PANEL_PEEK_IN_MS`) and out over 80ms
  eased in (`PANEL_PEEK_OUT_MS`), as a transform, and is gone at its end or after 180ms. Its classes live only in
  `file-viewer/panelPeek.js`. Pinning a peek is instant. Why: every card moves alike, and nobody waits for one.
- **Popups** fade and zoom in as shadcn's do (150ms; dialogs 200ms). A popup that a quick second tap must reach
  closes with no exit animation (the value dropdown, tool menus, chip lists). Colours, a chevron's turn
  (100ms) and a switch's thumb ease.
- **Progress may move; decoration may not.** An indeterminate bar slides (1.15s a pass), the update status's spinner
  turns and placeholder rows pulse gently. A loading screen has no animated mark or model. Preview's cover and bar
  fade over 300ms.
- **The camera's turns** to a view (a cube face, an axis ball, Flip) swing at one even pace, eased: 280ms for a quarter
  turn (`VIEW_PLANE_TRANSITION_MS`), 200ms plus 160ms a half turn (`viewTurnDurationMs`); Home and a fit ease over
  280ms. An axis ball under the pointer grows 8% over 100ms in a soft ring of its colour.
- **Less motion** (the system's setting): cards and sheets come and go without sliding, fades are cut, placeholder
  rows hold still, a turn to a view is made at once, the axis balls' growth is cut (they light at once), and an indeterminate bar
  stands across its track at 45%, as it does for the host's `reducedMotion`.

## Icons

- **Lucide** (`lucide-react`) is the set. A glyph is drawn for the viewer only where lucide has none (the panel
  toggle, the display modes' spheres, a board's sides, the pick kinds), in lucide's manner: round caps and joins.
- **Sizes**: a tile's icon is the glyph token (16; 18 on a phone) and Quick Edit's the small one (14; 16); a menu
  item's is 16px; the panel head's, a card dropdown's options and Open in's marks 14px; a row's glyph and actions, a
  dropdown's chevron, a card's X and a chip's icon and X 12px. A row's kind glyph has a 1.5 stroke, muted at 70%. A
  document is lucide's Box (a model) or File, 16px.
- **No icon for decoration.** An icon says what the words do not: a tool, a kind, a tone (the alert card's red or
  amber). There is none beside a card's title and none on a status screen.
- **An option's icon shows only where it adds information**: Projection, Style, Side, Background and Navigation keep
  theirs; an option whose icon would be its own words has none. Why: an icon of the same words says them twice.
- **Projection** shows a cube in the current projection. **Style** shows the chosen mode's glyph. The navbar's
  **Preview** uses a play triangle (`PreviewIcon.jsx`). Inside Preview, the cube opens its settings.
- **The changed dot** (`ChangedDot.jsx`) is 4px of `--brand-icon` at the top-right of a tile or a tab's name while
  what it controls is off its default. It moves neither the name nor the tab's width.
- **Open in's marks** are in the row's muted colour: an app's own single-colour mark where its licence allows, else
  lucide's AppWindow. Nothing in the chrome is a hand-drawn copy of an app's mark.

## Components

One component for each job. A renderer brings its tools, rows, tabs and state, built from these.

| Job | Component | Where |
| --- | --- | --- |
| A button | `Button`; on a toolbar, `ToolbarButton` | `primitives/button.jsx`, `primitives/toolbar-button.jsx` |
| Picking one value from a list | `ValueDropdown` | `primitives/value-dropdown.jsx` |
| A menu of actions | `DropdownMenu`; a tree row's right-click, `ContextMenu` | `primitives/dropdown-menu.jsx`, `primitives/context-menu.jsx` |
| A row of a list | `TreeRowSurface` and its parts | `primitives/tree-row.jsx` |
| A way to a place, as a row (the Home's places in its sidebar) | `PlaceLink` | `library/LibraryPlaces.jsx` |
| A document's picture | `PICTURE_CLASS`, `ROW_PICTURE_CLASS` | `library/thumbnails.ts` |
| A labelled setting in the panel | `PanelSelectRow`, `PanelSwitchRow` | `kit/inspector/panelRows.jsx` |
| A number a slider sets | `SliderField` | `kit/inspector/SliderField.jsx` |
| A number with no range | `FileSheetNumberProperty` | `kit/inspector/FileSheet.js` |
| On or off | `Switch` | `primitives/switch.jsx` |
| One of a few ways to show the same thing (the Home's grid or list; Settings' Theme, Background and Navigation) | `SegmentedControl` | `primitives/segmented-control.jsx` |
| A chip | `Badge`, as `ReferenceChips` draws it | `kit/tools/quick-edit/ReferenceChips.jsx` |
| Settings over the view | `SettingsCard` | `kit/view-settings/SettingsCard.jsx` |
| A tab's Reset | `PanelActions` | `kit/inspector/PanelActions.jsx` |
| A tool's row under the strip | `SubToolbar` | `kit/tools/SubToolbar.jsx` |
| A hint | `TooltipHint` | `primitives/tooltip.jsx` |
| A key beside what it does | `Kbd` | `primitives/kbd.jsx` |
| The places and apps a file opens in, as menu rows | `OpenInItems` | `file-viewer/navigation/OpenInItems.jsx` |
| A control's label; a scroll region | `FieldLabel`; `ScrollArea` | `primitives/field-label.jsx`, `primitives/scroll-area.jsx` |
| Loading | `LoadingStep`, over `Progress` | `loading/LoadingStep.jsx` |
| A status screen | `EmptyState` with a `StatusAction` | `file-viewer/navigation/EmptyState.jsx` |
| The page no longer hearing its backend, in the navbar | `NotLiveMark` | `file-viewer/navigation/NotLiveMark.jsx` |
| An action the backend did not answer, said beside its control | `UnreachableLine`, said by `sayUnreachable(error)` | `file-viewer/unreachable.jsx` |
| A dialog, a sheet | `Dialog` or `AlertDialog`; `Sheet` | `primitives/dialog.jsx`, `primitives/sheet.jsx` |
| Finding and opening any document | `DocumentSearch` | `search/DocumentSearch.tsx` |
| The person's settings, and the navbar's way in | `SettingsDialog`, its rows `settingsSections.js`; `SettingsButton` | `file-viewer/navigation/` |
| The navbar's Donate and Discord | `CommunityButtons` | `file-viewer/navigation/CommunityButtons.jsx` |
| The navbar's Feedback | `FeedbackButton` | `file-viewer/navigation/FeedbackButton.jsx` |
| A report to the project (Send feedback, Report bug); a form's longer text | `FeedbackDialog`; `Textarea` | `feedback/FeedbackDialog.tsx`, `primitives/textarea.jsx` |
| A screenshot marked up and cropped, in the feedback dialog | `ScreenshotEditor` | `feedback/ScreenshotEditor.tsx` |

- **Label and value.** A control's label is `FieldLabel`: muted, regular, the size of where it stands, truncating.
  Its value is the foreground. No control styles its own label. Why: Figma's rule; the eye finds values by colour.
- **Scrolling.** Every chrome scroll region is a `ScrollArea`, with thin overlay bars in the theme's colours; chrome
  has no native `overflow-auto` or `overflow-scroll`. The Home's place is a page and scrolls with the platform's
  scrollbar; its sidebar is chrome, a `ScrollArea`.

### Buttons

Buttons stay neutral: ghost, outline or secondary. At most one button in a place is filled (`default`), and only while
it can act (Quick Edit's rightmost); one that cannot act is drawn as a disabled ghost, never as a filled
grey. No button is filled with the brand. A disabled button is at 50% with no hover (Back and Forward at 40%). Why: a
quiet button reads as a button and nothing more, and the one filled button is the action at hand.

| Kind | How | Look |
| --- | --- | --- |
| A toolbar tile | `ToolbarButton`, `TOP_STRIP_BUTTON_CLASS` | the control square, `rounded-control`, its glyph the glyph token at 70% of the foreground; `sidebar-accent` under the pointer (dark: the foreground at 10%) |
| The tool in hand | `ToolbarButton active` | the neutral pressed fill (dark: the foreground at 16%), its glyph `--brand-icon`, no hint |
| A tool with a menu | the tile and `ToolSettingsMenu`'s chevron | one control under one fill, no divider; the chevron half a tile wide, touching it |
| Navbar items (logo, Back, Forward, the project's name, ⋯) and Preview | `NAV_ITEM_CLASS`; `NAVBAR_VIEW_BUTTON_CLASS` | the control tall, transparent at rest, `bg-accent` under the pointer and while open; the logo the control square, its 16px mark centred, its hint "Home" below (none on a phone); Preview a 16px muted glyph |
| The navbar's Feedback | `FeedbackButton` | the control tall, an outline button: `bg-background` with a border, its glyph (a speech bubble with a !) 16px muted, and "Feedback" at medium weight; `bg-accent` under the pointer and while its dialog is open; its hint "Report a bug or suggest an idea" below. A phone's row has none: it is a row of the ⋯ there |
| The navbar's Settings | `SettingsButton`, a `ToolbarButton` | the control square, the cog a 16px muted glyph, the foreground under the pointer, `bg-accent` while Settings is open; its hint "Settings" below (none on a phone) |
| The desktop navbar's Donate | `CommunityButtons` | the control tall, `rounded-md`, the brand fill (the update button's, its hover too); a glyph (14px) and `text-xs` medium words in white in both themes, `--cad-pad` in at both ends, no X (Settings' Community hides it) |
| The desktop navbar's Discord | `CommunityButtons` | an icon link the control square, a 16px glyph, its hint "Discord" below, no X: `--discord` under a white glyph |
| A link out from a row of Settings | `Button variant="outline" size="control"` | the control tall, `--cad-pad` in at each side, `text-ui` at regular weight, its words and a ↗ (the glyph token) |
| A row of Settings that opens a dialog (Send feedback) | `Button variant="outline" size="control"` | as a link out, without the ↗ |
| A tab's actions | `PANEL_ACTION_CLASS` | the control tall, 8px in, regular weight; Reset ghost |
| A status screen's action | `StatusAction` | outline, the control tall, `text-ui` at regular weight, never a filled primary |
| The scale's text button: the Home's Import and its welcome's | `Button variant="outline" size="control"` | the control tall, `--cad-pad` in at each side, `text-ui` at regular weight, its icon the glyph token 8px before its words; a chevron (a dropdown's, 12px at 60%) only where Import opens a menu, none where it opens the system's one chooser |
| The Home's Sort | `Button variant="ghost" size="control"`, opening a `DropdownMenu` | one control, as Figma's sort is: the control tall, `--cad-pad` from its edges to its first and last ink, a sort glyph (lucide's `ArrowDownUp`, the glyph token, muted), the sort's name in the foreground, then a 12px chevron muted at full strength; the accent fill under the pointer and while open, as every ghost control. No label beside it: a muted "Sort" flush against the trigger was hit by the trigger's fill. Its name is "Sort by Last activity" |
| The Home's way back to the document just left | `Button variant="outline" size="control"` | the same button, as tall as the row's other controls, never a name cut short: where its name has no room (a phone's) it is the back arrow the navbar's Back draws (`ArrowLeft`, the glyph token) alone, a control wide, keeping its accessible name "Back to <name>"; otherwise its name, then its key ("Esc") a `Kbd`, left out where nothing hovers. Why not the small button: it stood 24px tall in `text-xs` in a row of 28px controls in `text-ui`, a second size on one surface |
| Quick Edit's actions | `Button`, `size-control` | square and icon only, 4px apart; the rightmost `default`, the others `secondary` |
| A small icon button (a card's X) | `size-icon-button` | a 12px muted glyph; the foreground and `bg-accent` under the pointer |

- **The strip** has Figma's toolbar proportions at a 28px tile: a 40px bar with its 1px border, 5px of padding, 4px
  between tiles, 10px corners, 16px icons; a phone's uses the same classes at 36px. **A sub-toolbar** is a row at the
  strip's proportions. Rows take the width of their controls, up to the viewer's inset, and scroll horizontally when
  necessary. A slider row is 240px wide on desktop and 20rem on a phone, bounded by the space available.
- **Draw's sub-toolbar** is a single line of `ToolbarButton` tiles: the seven drawing tools (Pen, Highlighter, Line,
  Arrow, Rectangle, Ellipse, Text), then the Eraser, Colour, Stroke width, Placement (the globe), Undo, Redo and Clear.

### Dropdowns

`ValueDropdown` is the one way to pick one value from a list beside its label: panel rows, the settings cards, a board's
Layer display. It is built on `DropdownMenu`; there is no Radix Select and no native `<select>`. Why: one
popup, one keyboard and one touch rule, so a fix lands in every picker. A value picked from a control of its own, with
no label (the Home's Sort), is a ghost button opening a `DropdownMenu`, its list the value dropdown's
(`VALUE_DROPDOWN_LIST_CLASS`) and its items radio items.

- **The trigger** shows the chosen option's icon (where the options have icons), its label in the foreground and a
  12px chevron at 60%. It is bordered as a field (`border-input`, `shadow-xs`), the control tall, at least 6rem wide
  and 8px in, and `bg-accent` while open. Its accessible name is "Label: value".
- **The list** holds radio items, the chosen one ticked at the right, disabled options dimmed, and a `fallback`
  ("Custom") on the trigger where no option matches. It is at least the trigger's width, end-aligned, 6px under it
  (the menu's gap).
- **Half the row.** A dropdown takes half its row and its label the rest
  (`grid-cols-[minmax(max-content,1fr)_minmax(50%,max-content)]`), growing past half only where its value needs it. A
  colour field and a picker on a toolbar tile are as wide as their content. Why: one as wide as its value reads ragged,
  and one wider than half for no reason crowds its label.
- **In a settings card every dropdown is one width**: half the content (132px in a desktop's 288px card, 148px in a
  phone's 320px one) or the card's widest
  option (`fixedWidth`, so the width never changes with the choice), 24px tall (36 on a phone), 6px in, 14px icons.

### Menus

- **A menu of actions is a `DropdownMenu`**: the file's ⋯, the view's menu, a tool's
  chevron and the zoom. Settings is not a menu: it is a dialog ([Dialogs and sheets](#dialogs-and-sheets)). A tree row's right-click menu is `ContextMenu`, with the same items. A picker drawn as a toolbar
  tile (Draw's colour and stroke, Clip's axis, Preview's routines) keeps its tile and opens a `DropdownMenu`.
- **The menu** is `rounded-md` with 6px of padding (`p-1.5`, on both scales: its items are the row, 28 or 36), at
  least 8rem wide, 6px from its trigger (`MENU_GAP_PX`, `DropdownMenuContent`'s default, which no menu sets again) and
  8px from the window's edges. A tool's popover over the strip stands 8px off it, a chip's list 6px or 8px. Why: a menu
  pressed against its trigger, and tight inside, read cramped. A menu taller than its room scrolls in a `ScrollArea`.
- **An item** is `text-xs`, at least the row tall, `--cad-pad` in, with a 16px muted icon 8px before its words. It
  takes the accent fill under the pointer or the keyboard, is at 50% when disabled, and is worded in sentence case.
- **Checks sit on the right** (a dash for some-of), so every item's words start on one edge. Choosing a value closes
  the menu; ticking a box keeps it open.
- **Separators** run the menu's full width. **A key hint** is `text-tiny`, muted, at the item's right, and is left
  out on a touch screen.
- **A submenu** opens beside its row. A phone has no room beside a menu, so there it opens in place
  (`DropdownMenuInlineSub`): its items under its row, indented 20px, its chevron turned down.

### Rows

One primitive draws every list in the panel: `TreeRowSurface` with `TreeRowGlyph` or
`TreeRowToggle`, `TreeRowName`, `TreeRowDetail`, `TreeRowActions` and `TreeRowHeading`, long lists through
`VirtualRows`. Only it sets a row's horizontal geometry: no list pads a row, draws a chevron or sets a text size.
Why: a fix to the row lands in every list. What a row does: [Trees](viewer-ux.md#trees).

- **The box** is the row tall and `rounded-md`, its fill hanging 8px past the inset. Under the pointer it is
  `bg-accent/50`; selected, `bg-brand-subtle`; holding the pick without being it, `bg-accent/30`. Its text is the
  panel's size at regular weight.
- **One glyph slot** comes first: 12px wide on the inset, 10px further in for each level, with a 1px guide under each
  owner's slot. It holds a chevron (at half strength where the tree's shape is locked), a kind icon, a colour marker,
  or nothing, the slot kept. Why: every name at a level starts on one column.
- **Name and detail.** The name starts 4px after the slot and stays whole; a muted detail follows 4px on and
  truncates first. Text ends 8px before the row's end.
- **Actions** float over the row's right end: 12px glyphs in 16 × 20 buttons, 2px apart, the last ending on the
  inset. They show under the pointer or keyboard focus, always where nothing hovers, and stay while one is on; the
  name fades out under them.
- **A heading** (`TreeRowHeading`) is a muted line the control tall, on the inset, at regular weight. **Placeholder
  rows** (`TreeRowsLoading`) stand on the rows' lines while a tab loads, in the muted colour at 20%.
- **Outside the panel** the same primitive draws a way to a place (`PlaceLink`: the Home's places in its sidebar), the
  row tall, its glyph on the line and its fill hanging 8px past it. A folder on a project's page is not one of these:
  among cards it is a tile of the cards' family ([the project's page](viewer-ux.md#the-home)), since a row there read
  as a different surface beside the cards; and a file the viewer does not open is the same tile after the cards, its
  kind's glyph for the folder's and its ⋯ centred in a square at its right end, as tall as the tile's inside, so the
  button is padded alike on every side and its glyph ends 16px in on both scales.
- **A row with a picture** (a document in the search's results and in the Home's list) is the control + 16 tall (44px;
  a phone's 52) with a row's corners, its picture the control + 4 tall at 3:2, 8px before its name. The Home's has
  columns after the name, 16px apart, and its star and ⋯ (small icon buttons, 4px apart) over its right end.
- **Settings rows.** `PanelSelectRow` is a `FieldLabel` and a `ValueDropdown`, the control tall, the dropdown at least
  half the row and 6rem. `PanelSwitchRow` is an optional 16px icon, the label and the switch at the right end; the
  whole row is the switch's label. A parameter with no range is `FileSheetSettingRow`, its field in a 5.5rem column.

### The slider control

`SliderField` is the one control for a number a slider sets: its label, its number field and its slider. Only it and
the playback scrubber import the slider primitive. Why: no site brings its own slider and number.

- **In the panel** it is a line the control tall (the label at the left, the value at the right), then the slider's
  12px band across the full width, then 8px: 48px a control, its label and band on the inset lines. **Compact**, in a
  card, it is a 24px line over the band (36px). **Inline**, in a toolbar row, the label, slider and value share a line.
- **The look** is a 6px round track and a `size-thumb` thumb, in `--slider-*` colours only: the track the foreground
  at 9% (12% in dark), the fill 28% (32%), and 38% (42%) under the pointer; a white thumb (light grey in dark) ringed
  in black at 45% (55%), with a small shadow. Keyboard focus rings the thumb at 3px. Why: Figma's quiet sliders,
  never the primary's bar or an accent.
- **An origin**: a slider whose rest is mid-range (a joint) fills from it to the value, with a 1px tick at it.
  **Disabled**, the slider alone goes to 50%, its thumb flat; the label and the value keep their colours.
- **Scrubbing.** Dragging the label sideways moves the value one step per pixel (Shift, ten) after 3px of slop. A
  finger's press on the label scrolls the panel instead. A long label truncates and shows whole as a hint.

### Number fields

**The slider's value field** (`kit/inspector/SliderValueField.jsx`) is Figma's number field.

- It is as wide as its number and unit (32px to 96px), the icon button less 2px tall, 6px in, with 5px corners. Its
  text ends where the slider does, so a longer value grows to the left. The number is the foreground, tabular and
  right-aligned; the unit (mm, °, %) is muted and outside the input.
- It has no fill at rest, a 1px outline (the foreground at 20%) under the pointer, and while edited the background with
  a brand edge and inner ring; a destructive edge marks what is not a number. Why: nothing moves between rest, hover
  and editing.
- A click selects the number; a later click places the caret. Enter or leaving commits, Escape puts back, and a value
  left as it shows commits nothing. Up and Down step it (Shift, ten). A length or angle in another unit converts.
- A problem shows as a hint under the field ("Unknown unit: kg", "Max 9 mm", "Enter a number, 3–9 mm"). Disabled,
  the value keeps its colour; only the pointer says it is off.

**A number with no range** (Params') is `FileSheetNumberProperty`: a bordered field the control tall, a muted fill at
30%, 8px in, its number tabular. Focus selects it, Enter or leaving commits, Escape puts back; disabled, it is at 50%.

### Pills and the segmented control

- **A pill** is the panel's tab pill (`PILL_CLASS`): the control tall, 6px in at each side, `rounded-md`, `text-ui`. The one
  on is `bg-accent` with the foreground at medium weight; the others muted, with `bg-accent/50` under the pointer. The
  panel's head draws its tabs with it ([The panel's head](#the-panels-head)). The Home has no row of pills: it filters
  nothing by kind.
- **A segmented control** (`SegmentedControl`) is one choice of two (or a few) ways to show the same thing, side by
  side on one muted track (`bg-muted`), the chosen one raised on it (the page's colour and `shadow-xs`; in dark, the
  accent). Each option is a toggle (`aria-pressed`) the control tall, its face drawn 2px in, so the track shows 2px
  round the faces and 4px between them, and its corners are a face's (`rounded-control`) + 2. An icon option is the
  control + 4 wide, its glyph the glyph token. The group is one Tab stop, on the chosen option; ← and → (Home, End)
  choose the neighbour and wrap, and pressing the chosen one does nothing. Why: grid and list are one choice, and two
  loose tiles read as two.

### Switches and checkboxes

- **On or off is a `Switch`**: shadcn's, 24 × 14 (36 × 20 on a phone), the primary colour when on and the muted
  foreground at 35% when off, at its row's right end. **A section that turns on and off carries its switch on its
  heading row** and folds to the heading alone while off (Preview's Orbit and Floor).
- **In a menu, on or off is a checkbox item**: a tick at the right, the menu kept open. Outside a menu (Settings'
  rows: Telemetry, Show Donate button, Show Discord button, Show grid; a settings card) it is a `Switch` at its row's
  right end.
- **In a form, whether something goes with it is a `Checkbox`** (`primitives/checkbox.jsx`, shadcn's box at
  `--cad-check`), its label at its right: the feedback dialog's Include diagnostics, the one viewer surface that draws
  one.
  Why: it is a choice about what is sent when the form is, not a setting that acts as it changes.

### The segmented control

- **A segmented control** (`SegmentedControl`) is one choice of a few ways to show the same thing, side by side on one
  muted track (`bg-muted`), the chosen one raised on it (the page's colour and `shadow-xs`; in dark, the accent). Each
  option is a toggle (`aria-pressed`) the control tall, its face drawn 2px in, so the track shows 2px round the faces
  and 4px between them, and its corners are a face's (`rounded-control`) + 2. An icon option is the control + 4 wide,
  its glyph the glyph token. The group is one Tab stop, on the chosen option; ← and → (Home, End) choose the neighbour
  and wrap, and pressing the chosen one does nothing. Settings' Theme, Background and Navigation use it. Why: System, Light and
  Dark are one choice, and three loose tiles read as three.

### Chips

- **A chip is shadcn's `Badge`**, secondary, with an edge (`border-border`): the chip token tall, `rounded-md`,
  `text-xs` at medium weight, 8px in, its 12px icon first. `ReferenceChips.jsx` draws every chip that is pressed: Quick
  Edit's attachments and Measure's measurements. A format on a Home card's picture is the same badge, with nothing to
  press, 8px in from the picture's corner, in the light theme's tokens as the picture is. Why: a chip reads as a chip,
  the way shadcn draws one.
- Its label and its X are two buttons; the X is a muted 12px glyph in a `size-glyph-sm` box with `.cad-hit`. A part's
  name is cut to 16 characters. A reference pasted into Quick Edit's note is an inline pill on the note's 20px line.

### The settings cards

`SettingsCard` holds Preview's settings.

- **The box mirrors the peek card**: a 1px border, opaque `bg-sidebar`, `shadow-md` and 10px corners, 4px from the
  view's right edge and Preview's bar. A tall card also clears the bottom edge by 4px.
- **The width** is at least 288px on a desktop and min(320px, 100vw − 8px) on a phone. It grows to fit the widest pair, up to the view's width less 8px.
- **Inside**, a 12px inset all round and the panel's one type size (`data-panel-surface="card"`). The head is the
  title (medium) and its X on one line, the X's 12px glyph ending on the inset, with no icon beside the title. The
  body scrolls in a `ScrollArea` between the head and Reset. Its rows are a grid, the label column taking the rest and
  the control column at least half; controls are 24px (36 on a phone), 8px apart.
- **Sections** are parted by one hairline, never a line between rows. A section heading is the foreground at medium
  weight. Under a heading a label is short ("Opacity"), its accessible name whole. A file's own settings are its
  display column's; the person's (kept in `settings.json`, the same in every file and view) are Settings', so where a
  choice is kept is where it stands.
- **Reset** is a ghost button at the bottom right, the control tall, its text ending on the inset, off while nothing
  differs. Reset restores [Preview's settings](viewer-ux.md#camera-animation-and-preview).

### A tab's actions

`PanelActions` is a panel tab's last row: its Reset.

- The buttons sit at the right, 8px apart, the last ending on the right inset, with 8px under them. They are the
  control tall at regular weight (`PANEL_ACTION_CLASS`): Reset is ghost.
- The row sticks to the panel's bottom edge, full width on the panel's colour, while the tab scrolls, and stands under
  the last row when the tab is short. The body drops its bottom padding under it, so it is flush at the end too. Why:
  an action is never scrolled away from what it acts on.
- A tab has one Reset, at its bottom right. While it is enabled, the tab's name carries the changed dot. Words that
  explain the buttons stand right-aligned above them. Which tabs have actions: [Parameters](viewer-ux.md#parameters),
  [Joints](viewer-ux.md#joints), [Animation](viewer-ux.md#animation).

### Tooltips

Every hint is a `TooltipHint`, never a native `title` (Quick Edit's chip list still shows a reference's full name
with one).

- **The look**: `text-tiny` on the popover surface with a border and an arrow, 12px by 6px in, at most 16rem wide,
  6px from its control. It opens after 400ms and closes on a press. On focus it opens only when the focus came by
  Tab, never when code moved it, and a finger never opens one.
- **A key written beside what it does** (the search's keys' line and its field's key, the Home's way back) is a `Kbd`:
  `text-tiny`, muted and regular, in a hairline box a tile's corners round, 4px in. A menu's key hint has no box.
- **The words** are one or two. A tool's hint is its name, then its key muted ("Measure M"); the key is also its
  `aria-keyshortcuts`. A truncated name shows whole in a hint (`overflowOnly`).
- **No hint** on a disabled control, the tool in hand or an open trigger, except one that says why a control is off
  and what to do (`explainsDisabled`: a Params row set in another file). A control that says what it is needs none.
- The picture's hover tip (`kit/shell/HoverTip.jsx`) is the picture's own label: the same type and surface in the
  picture's scheme, after 450ms. Which controls have hints, and where:
  [Tooltips and feedback](viewer-ux.md#tooltips-and-feedback).

### Dialogs and sheets

- **Dialogs** are shadcn's `Dialog` and `AlertDialog` as shipped, on `text-ui`: one centred card, at most 28rem and
  1rem in from the window's sides, 24px in, `rounded-lg`, over a black overlay at 50%. A dialog has no corner X; it
  closes by its own buttons, Escape or a press outside. A dialog's main action is its one filled button, at 50% while
  it waits on a field (Send feedback's Send), rather than a disabled ghost: it says which button the form ends in.
  The viewer's are What's new and Send feedback (`feedback/FeedbackDialog.tsx`: its fields under `FieldLabel`-style
  muted labels, the message a stock `Textarea`, `primitives/textarea.jsx`, its body a `ScrollArea` between its header
  and footer where the window is short).
- **Settings** (`file-viewer/navigation/SettingsDialog.jsx`, opened by the navbar's cog) is the one large dialog: the same `Dialog`, 85% of the
  window each way at most 60rem by 44rem (a phone's the whole window, square), no padding of its own. A header the
  control + 20 tall, the title at `text-heading` and an X (the icon button: the control square, a muted glyph) over a
  hairline. At its left a column (a quarter, 13rem to 16rem) under a hairline at its right: the search (`Input`), then
  the sections as rows the control + 4 tall, a glyph and a name, the one shown on the accent fill, a hairline between
  their groups; no uppercase heading. At its right a `ScrollArea`: the section's name at `text-heading` (medium), its
  sub-headings muted at medium weight, then its rows: the control + 24 tall at least, a label over a muted `text-xs`
  sentence at the left and ONE control at the right (`Switch`, `SegmentedControl`, `ValueDropdown`, or an outline
  button for a link out or a dialog of its own), a hairline under each but the last. No footer. Why a dialog: what is visited rarely and holds
  sections, sentences and a search does not fit a menu, and a dialog's focus trap and Escape are the platform's.
- **The search** (`search/DocumentSearch.tsx`) is Radix's dialog with no overlay: a card near the page's top, at most
  35rem and 1rem in from the sides, on the popups' surface with a card's 10px corners, its input row and its keys'
  line (on the chrome's colour) the control + 16 and + 8 tall, parted from the results by a full-width rule. On a phone
  it is a sheet the view's width under the navbar, with no keys' line. Why: it is looked through, not at, and the page
  under it stays in sight.
- **Sheets** are shadcn's `Sheet`: three quarters of the window wide, at most 20rem. The phone's panel is one (a
  file's, and the Home's sidebar: `PanelSheet`), 85%
  wide, with no scrim (its overlay is clear, so a press beside it closes it and reaches nothing under it), sliding with
  the peek's timings and closed by a 48px swipe towards its edge ([A phone](viewer-ux.md#a-phone)).
- **No window breakpoints**: a dialog or a sheet sizes itself by its caps, never by `sm:` or `md:`, as the viewer is
  often a pane in a wider window.
- **Toasts** come only from an export: shadcn's Sonner, one line of `text-xs` at regular weight, 10px by 6px in, a
  14px icon, as wide as its text up to 30rem (under a 600px window, Sonner's own layout spans it). What a toast says:
  [Tooltips and feedback](viewer-ux.md#tooltips-and-feedback).

## Input

### Touch

- **One trigger rule for every menu and dropdown** (`DropdownMenuTrigger`). A mouse or a pen opens it at the press. A
  finger toggles it at the tap's click, from its state when the finger landed, so a second tap shuts it; iOS's late
  focus on the trigger is not focus outside. Why: a menu opened at a finger's press was shut by the rest of the tap.
- **Hover is for pointers that hover.** A hover fill shows only where the pointer can hover (Tailwind's `hover:`) or
  while a menu is open, and a ring only on `:focus-visible`, so a tap leaves neither. Where nothing hovers, row
  actions always show. A small mark (a chip's X, a slider's band, a row's action) keeps its drawn size and takes
  `.cad-hit`, a finger's 36px on a phone.
- **The picture's gestures become mouse events in one place** (`kit/viewport/touchGestures.js`). A double tap is a
  double-click (each tap within 350ms and 10px, the second within 300ms and 24px). A press held 500ms within 10px is a
  right-click, opening the menu at the finger. A second finger or more movement is neither. One finger orbits, two
  pan and zoom, and a tap picks, adding as Shift does; a pinch or a camera drag never picks. A press that would take
  something out of the selection waits the double-click window (`DOUBLE_CLICK_WAIT_MS`, 220ms; a finger's
  `DOUBLE_TAP_MS`, 300ms), and the double-click drops it: a 3D view's pick (`kit/tools/select/usePointerPick.js`) and a
  flat view's canvas (`kit/viewport/useFlatCanvasView.js`) alike, each asking its view's `takesAway`. What each gesture
  does: [Selection and gestures](viewer-ux.md#selection-and-gestures).
- **A finger reaches further on the picture**: an edge within 20px (within 16px it wins over the face under it), ink,
  a measurement or the eraser within 16px (`TOUCH_HIT_PX`), a joint's knob within 22px, an axis ball within 22px of its
  centre (the nearest wins: a 44px circle round each where they stand apart). The gizmo appears on desktop-sized views. Phones use touch gestures for 3D navigation. When touch targets overlap,
  the frontmost ball at the contact point takes the tap.
- **The pointer's kind never sets the layout**; only the viewer's width does. It may change how input is read (reach,
  slop, zoom speed, when a menu opens) and what waits for a hover (row actions, a peek, key hints). A canvas shows no
  iOS callout and selects no text.

### Keyboard focus

- **A ring only for the keyboard**, on `:focus-visible`, in `--ring`. shadcn's primitives keep their 3px ring at 50%
  (the slider's thumb at 40%); the chrome's own controls (tiles, tabs, navbar items, dropdown triggers, a card's X)
  draw 2px at 45%.
- **Focus goes back where it came from.** A closing menu, card or sheet hands it to its trigger (the peek and the
  phone's sheet to the panel toggle), and a hint does not open on focus handed back.
- **Tabs and trees.** A tab list is one Tab stop; ← and → move between tabs and wrap. Tree rows follow the WAI-ARIA
  tree pattern (`primitives/tree-keys.js`): ↓ and ↑ the next and previous row, Home and End, → opens or enters a
  branch, ← shuts it or goes to its parent, Enter and Space press the row. The row draws its name's ring, 2px inside
  its edge in `--ring` (`TreeRowSurface`): the name fades out under the row's actions by a mask, which would clip it.
  The Home's sidebar walks its rows with the same keys; each of its rows is its own Tab stop, as a list of links is.
- **The panel's grip** is a separator in the Tab order: ← and → by 16px, Home and End to its bounds.
- **Escape closes the innermost thing first**: a popup opened inside a card or the panel closes before the card or
  peek (`hasOpenPopup`), and an element marked `data-escape-owner` spends its own Escape. The rest of the order:
  [Keyboard](viewer-ux.md#keyboard).

## Checking a change

A rule changes here in the same change as its code, along with the test that holds its number. Tests exercise real
transitions and drawn sizes, not class names, and a test of a layout that is gone is replaced. Paths that start with
`scripts/test/` or `tests/python/` are the repository's.

| Test | What it holds |
| --- | --- |
| `designSystem.test.js` | the type tokens at both scales, no 10px step, no `text-[Npx]` and no stylesheet font size; no window breakpoint in chrome; every chrome scroll region a `ScrollArea`; menus at `text-xs` on the row, 6px in and 6px off their trigger, tooltips at `text-tiny`; the Home's three sizes (the title's step at a weight of its own, the body's, no `text-tiny`), its sidebar out of the panel's one size and no font in its stylesheet rules, its place on the panel's inset; the navbar's row; rows padded by the row primitive alone; only `SliderField` and the scrubber import the slider |
| `lib/scale.test.js` | `scale.js` equals the stylesheet's tokens, at both scales |
| `file-viewer/navigation/SettingsDialog.test.tsx` | Settings' sections and their groups, a row only where the host keeps its setting, one control a row and each writing its setting, the search by label and sentence (Enter, Escape), the sections' keys, the focus held and given back, a phone's whole-window card |
| `styles/canvas.test.js` | core's written-out colours equal the tokens, and every view's canvas is `--canvas` |
| `kit/look/sceneColors.test.js` | no view hard-codes a selection, hover or box blue |
| `file-viewer/panelPeek.test.js` | the slide's classes carry its duration constants; the fallback outlasts the slide |
| `kit/inspector/FieldLabels.test.tsx` | every control's label is `FieldLabel`, its value the foreground |
| `kit/shell/PanelInset.browser.test.mjs` | every piece of the panel's content on the 16px inset, in every tab of several files, placeholder rows too; a tab's actions flush against the panel's bottom, in the peek and the phone's sheet; the navbar's logo mark on the same line |
| `RendererShell.browser.test.mjs`: "the logo stands in one place on every page" | the logo first and its mark 16px in over the home, over a document with a panel and over a page with no toggle; the toggle after it |
| `RendererShell.browser.test.mjs`: "a phone's scale", "every control and every text on the walk is its scale's" | 36px controls and each text 2px up on a phone, and no fill or ring left by a tap; on a phone and a desktop, every control and text on the view, the display column, each tab, a menu, Quick Edit and Preview's Settings is its scale's |
| … "every popup trigger opens on one tap and shuts on a second tap on it" | the touch rule in the navbar, the strip, the display column, the sheet and Preview's Settings |
| … "the type scale and the strip's proportions, as drawn" | the 40px strip of 28px tiles, the 32px head with its rule under the strip, panel and menu text 12/16, the navbar 13/20, a tooltip 11/16 |
| … "a toolbar button under the pointer is seen…", "Preview's bar takes the backdrop's ink…" | hover fills and ink read on their surface |
| … "three tabs and the search fit the 216px panel…" | the tab budget, and past it the row's sideways scroll, its fades, its wheel and keys |
| `library/ModelLibrary.browser.test.mjs` | the Home's sidebar as the panel: 216px on the panel's surface and inset, its 28px rows and the marked place, pushing while pinned and gone collapsed, its peek card 4px in, its grip's bounds, a phone's sheet; nothing pinned under its places, and the navbar's cog opening Settings (centred, its caps, a Theme change shown at once, the focus back on the cog; a phone's the whole window); the logo as a link home and no "Home" in the navbar; the place's title (its h1) in one row the control tall with Sort and the layout centred on it at its right, the content 16px under it, on the 16px inset on every side, the row staying one row on a narrow page and a phone (the title cut first, then Sort its glyph alone); the layout's segmented control (its track and faces); Sort as one ghost control, its glyph and chevron 8px from its edges, its chevron muted at full strength, its hover and open fill; a menu 6px off its trigger and 6px in; a card and a place as real links; the ring round the document just left, in view; as drawn, on a desktop and a phone: the three sizes (title 15/20 and 17/22 medium, body 13/20 and 15/20, the chip's step) and nothing else; a project's top page's Recent, one row of the cards' grid (five at 1440px) in the listing's columns, its labels 8px over what they label, a resize changing how many stand across and a search replacing it; a card's corners, inset, 3:2 picture and chip, 16px between cards, a folder as a tile of the cards' family, the list's header (Name, Type, Last viewed, Last edited) and its control + 16 rows, a place's one muted line; a file that is no document as a 46px tile of that family in a grid of its own 16px under the cards (its ⋯ at its right end, there under the pointer and in focus, always on a phone), a row after the documents' in the list, a press on either opening it in an app; Import as one button where the system's chooser takes either, else a menu of two; a phone's 36px controls, chips and options |
| `file-viewer/navigation/SettingsDialog.test.tsx`, `SettingsButton.test.tsx` | Settings' sections and their groups, a row only where the host keeps its setting, one control a row and each writing its setting, the search by label and sentence (Enter, Escape), the sections' keys, the focus held and given back to the cog, a phone's whole-window card; the cog's name, hint and open state |
| `file-viewer/FileViewer.browser.test.mjs`: "the navbar's right end is one row of equal controls…" | Donate, Discord and Settings the control tall on one line, Discord the control square, and one 4px gap between every pair to the update button, over a file and the home; the 390px row keeps Settings and omits both community buttons |
| `file-viewer/navigation/CommunityButtons.test.tsx` | Donate and Discord where the host links to them and the person shows them, Donate's brand fill, Discord an icon in its colour, neither with an X, a press following the link the host's way, both links omitted on a phone |
| `primitives/segmented-control.test.tsx` | the segmented control's pressed state, its one Tab stop and its keys, and its measures from the scale's tokens |
| `scripts/test/check-ui-strings.mjs`, `i18n/i18n.test.mjs` | no English literal in the chrome; the locales mirror `en.js` |
| `tests/python/global/test_document_links.py` | every relative link and `#anchor` in these docs lands on a heading |

Run the units with `scripts/test/test-js.sh --select ui-units` (the checks, the type check, the Node tests and Vitest)
and the browser specs with `--select ui-browser`. One file runs with
`npm --prefix packages/ui test -- src/designSystem.test.js`; a browser spec reads the built package, so run
`npm run build:packages` first. The link test is in `scripts/test/test-global.sh`.
