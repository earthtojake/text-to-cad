# Viewer layout and patterns

This document is the viewer's layout and its patterns: where each control goes and why, what each kind of file shows,
and how the page behaves as it loads, selects, measures, draws and presents. It binds both apps (the web page and the
CAD app). A change to the layout or to a pattern changes this document in the same change. Its companion,
[design-system.md](design-system.md), holds what this one builds with: the two scales, type, colour, surfaces, motion,
one component for each job, and the input rules.

## Where things go, and why

The top strip holds the tools used to work on the model. Desktop model navigation and a flat view's zoom occupy the upper-right corner.
Display controls sit at the midpoint of the right edge. Settings holds preferences shared across files.

| Region | Holds | Never holds | Why |
|---|---|---|---|
| **Navbar**, floating over the picture's top | Left: the logo (Home), the panel toggle, Back and Forward (the CAD app), the file's name and its ⋯. Right: a put-away alert, Donate and Discord, Feedback, the Settings cog, Preview, the host's actions, the update button. On a phone the ⋯ moves to the right end and holds Preview, Feedback, Settings, Discord and Donate too | Tools, a switch for one file type, the camera, a setting | One bar, the same over every file and the home, so each control is where the person last found it |
| **Panel**, over the picture's left edge | The file's structure (Model, Links, Parts, Nets, Layers), then what the file declares (Params, Joints, Animation), and one search over its trees | Tools, how the picture is drawn, what is selected | It is where the file is read and where its own settings are set. One panel keeps structure and settings together; it floats, so opening it moves nothing, and a fit frames the model as if it were shut |
| **Tool strip**, top centre of the view | The file's own tools, and under it the row of the tool in hand | View controls (Display, Preview, projection, zoom), a tool the file cannot use | Tools are used most, so they stay in reach, in the same place and order in every file |
| **Right edge** | Desktop model navigation or a flat view's zoom at the top, file-specific display controls at the midpoint | Editing tools | A person can change the model's appearance while keeping the current tool in reach |
| **Quick Edit**, bottom centre | The note to the agent, what it carries (picks, ink) as chips, and Copy, Queue, Send | Settings, tools | Always there, so it is where the eye left it. The bottom of the view is its alone |
| **Preview**, the whole view | The model presented: its own bar (the name, Settings, Exit), its Settings card, its playbar | Tools, the panel, the corner, Quick Edit | A mode of the whole view, not a setting of it: the picture alone, as it will be seen |

These reasons decide the cases the table does not:

- **The corner starts with navigation.** A desktop 3D view has axis balls or a view cube. A flat view has a zoom menu.
  File-specific display controls sit at the midpoint of the viewport's right edge. Zoom to fit is also available with F or a
  double-click on empty space. The yellow centre ball on the axis gizmo returns to the opening view.
- **The panel is for reading the file and setting what it declares.** Parameters, joints and routines are the file's
  own, so they are tabs after its structure. A board's layers and their display are the file's layers, changed now and
  then, so they are the Layers tab's, as in KiCad's Appearance panel.
- **A board's Side, 2D/3D and Style** sit together at mid-right. The Layers tab holds individual layers and their visibility.
- **Select, Draw and Measure** share the strip across the formats that support them.
- **What is selected is read in Quick Edit's chips,** never in a panel pane: the panel's lists are the hierarchy.
- **Nothing moves under the pointer.** No panel pushes anything, the model included: the picture fills the view under
  the navbar and the panel floats over its left edge, as Fusion's Browser does. Everything drawn over the view (the
  strip and the tool row, Quick Edit, the alert card, the loading step, the update line, the selection bars, a
  drawing's empty line, Preview's chrome) is centred on the whole view, the panel open or shut, and so is a fit: the
  panel never moves the model, open, shut or toggled ([The panel](#the-panel)). What is drawn on the model (labels, measurements, ink) and
  the corner stay with it. Search replaces the panel's head row. A card opens over the view and never pushes it.
- **What belongs to the picture takes the picture's colours.** Whatever is drawn over a 2D or 3D view (the loading
  cover, the update line, the corner, Preview's bar and cover) follows the view's Background or Preview's backdrop,
  never the app's theme. Chrome on a surface of its own (the navbar, the panel, the strip, the cards, Quick Edit,
  menus) keeps the app's theme ([The viewport's scheme](design-system.md#the-viewports-scheme)).

## The page

The viewer has two pages. A file's page is the navbar over the view: the picture filling the view, the panel over its
left edge, and the chrome that floats over the picture. The home is the navbar over the library. The panel, and a
phone's sheet, are the frosted surface ([The frosted surface](design-system.md#the-frosted-surface)).

- `FileViewer.tsx` owns the navbar and its menus. `ViewFrame.jsx`, the one frame every renderer mounts (2D or 3D), owns
  everything in the view: the panel, the strip and the row under it, the update line, the corner, the display column,
  Quick Edit and Preview's chrome. A renderer brings its canvas, tools, tool rows, tabs and document state, and the
  frame never looks inside a format ([cad-renderer.md](cad-renderer.md#kit)).
- A pick or a tool never opens the panel, and never closes the pinned panel.
- The navbar is always there, over a file and over the home, in every host. Only Preview (which draws its own bar) and
  a compact view are without it: a compact view (the home's thumbnails, a small inline view) draws the model alone, with
  no navbar, panel, tools, corner or Quick Edit.
- Menus, tooltips and dialogs stand over the view controls ([Layering](design-system.md#layering)).

### The navbar

- One row, the control's height plus 12px (40px; 48px on a phone), the strip's height, on `bg-sidebar` with a rule
  under it, the same over every file and the home (`ViewerNavbar.jsx`, `navbarRow.js`).
- It is there from the first paint: the web page draws a static bar before its script runs, then `StartingView.tsx`
  draws the real frame, toggle, logo and name included. Why: nothing appears or moves as the app takes over.
- **Left**, 4px apart (a phone's 8px): the logo (Home); the panel toggle (over a file that has a panel); Back and Forward where
  the host keeps the view's history (the CAD app; desktop only, disabled with nowhere to go); the file's name, plain
  text (no glyph, no menu); its ⋯ (on a phone, at the row's right end). Over the home: the logo, then "Recent" and its count. Past the toggle they have no
  fill at rest, the accent fill on hover and while their menu is open, and no tooltip, since each says what it is.
  Why the logo first: it is where a person looks for the way home, the leftmost thing on every page.
- **Right**, left to right: the file's own actions, only where it has some (a put-away alert's icon: red for an
  error, amber for a warning; a file's first, then a failed update's); Donate and Discord; Feedback, where the host
  takes reports; the Settings cog; Preview; the host's actions (the CAD app's Full size); then, outermost, the update
  button while it shows. Over the home: a failed update's put-away icon, Donate, Discord, Feedback, Settings, Full
  size, then the update button. Why: what the
  file says comes first, nearest the file's name; then what is always there and the same everywhere (the community's
  and the person's); then the view's; then the host's, at the edge. They are one row: each the control tall (28px;
  36px on a phone; Discord the icon buttons' square, Donate as tall with its words; the update button its own 24px), and
  4px apart, with 8px padding at the row's sides, every pair alike, with no margin round a group (`lib/navbarRow.js`). The trailing controls keep the row's
  right end over the home too, past the home's own controls on the grid's column, so the update button is always the
  navbar's top-right corner.
- **On a phone** the row keeps the logo, the toggle and the name (cut short with an ellipsis) at its left, and at its
  right the file's own actions, the host's, then one ⋯ ("More"), the row's last control but the update
  button, which keeps the corner while it shows. The ⋯ holds first the view's Preview (where the view has it, with
  its play triangle; it opens Preview, which is no on/off state to show), then a rule,
  the file's ⋯ moved there, its file actions as on a desktop, then a rule, then Feedback, Settings, Discord and Donate,
  each a row with its icon (over the home, those rows alone). Discord and Donate are rows there even where the person
  put their buttons away in Settings, which only clears the row. Settings' key opens Settings from there too. The
  row's controls are 8px apart, each with 44px square to press (Apple's least target), invisibly, centred on its
  36px tile. Why: a phone's row has room for the name, not for five more buttons; one ⋯ at
  the edge, as Material's top app bar and Apple's toolbars keep it, holds what does not fit, and two ⋯ side by side
  would read as one.
- **The update button** (`@cad/ui/update`), over every file and over the home, always the navbar's rightmost control:
  a 24px brand-blue icon and nothing else, in one look, automatic updates on or off; none where cad cannot
  update itself. While a global install of cad is behind a newer release of its own major, as 0.11.1 had it, a download
  arrow, its tooltip "Update": a click updates cad in place and restarts onto it in one step, the icon a ring that fills
  a stage at a time (asked, the update underway, the server gone while it restarts), each step eased, then a spinner.
  The page then reloads into the new release once nothing on it is unsaved, and nothing opens: one click, no popover, no prompt. An
  automatic update underway shows the same. The page reads the server again once a minute while it is seen, and as it
  is shown again, so the button changes by itself, and never while it is hidden. Why: it is the one thing the chrome
  asks a person to act on, so it is always in the same corner; cad updates only when the person asks
  or as the server next starts, never in the background and never by how busy the server is, so no page, seen or
  hidden, can hold an update off. A failed update, automatic or
  not, is the viewer's alert card, the one every error is said in ([the alert card](#loading-and-status-screens)), and
  the button shows as it is offered; the card's Try again is its click. Why: automatic updates fail on some
  computers, and this is where the person learns why and what to do; nothing is blocked, and an error looks like every
  other error.
- The first glyph stands 16px in, on the page's gutter and the panel's 16px line: the logo's drawn mark (the row's
  8px, the tile's 6px and the artwork's 2px).
- The panel toggle is a 28px tile with the sidebar glyph, the same neutral button open or shut (`aria-expanded` says
  which; the panel beside the model already shows it). Its tooltip, "Show panel" or "Hide panel" with ⌘\, opens to its
  right and hides while the panel peeks.
- Preview is a control-sized play triangle (28px, or 36px on a phone). Its tooltip opens below on desktop. Entering
  Preview replaces the navbar with Preview's transparent bar.
- **The Settings cog** (`navigation/SettingsButton.jsx`), over every file and the home, in both hosts, also while a
  file loads or after it failed: a control-sized tile with the cog glyph, muted at rest, in the accent fill while
  [Settings](#settings) is open, its tooltip "Settings" below (none on a phone). It is the one way to Settings. Why: a
  person looks for their settings at a page's top-right, and one way in is one place to learn.
- **The logo is Home** (`ViewerNavbar.jsx`), over every file and the home, also while a file loads or after it
  failed: the C mark in a control-sized tile, its hint "Home" below (none on a phone), and no menu. A press opens the
  home; over the home it goes back to Recents, the listing as it first opens (the search emptied, the type filter on
  All, scrolled to the top). Where the host gives the home an address (the web viewer's `navigation.homeHref`) it is
  a real link, so ⌘ or Ctrl and a middle click open the home in a new tab; elsewhere (the CAD app) a button. Where
  the host has no home, the logo opens [Settings](#settings) instead, its hint "Settings". Why: the mark that names
  the app is where every site keeps its way home, and a menu behind it hid the one thing it is pressed for.
- **Donate and Discord** (`navigation/CommunityButtons.jsx`), after the file's own actions, over every file and the
  home, each where the host links to it (`links.donate`, the project's Ko-fi; `links.discord`) and the person has not
  hidden it. Both are shown by default in the desktop layout; a press opens the link the host's way.
  - **Donate** is a button the control tall in the viewer's one brand fill, the update button's blue, its glyph (a mug
    with a heart) and "Donate". With the update button showing too, Donate stays here and the update stays outermost:
    a worded blue button among the controls, and the one blue icon in the corner.
  - **Discord** is an icon the control square, its hint "Discord", filled in Discord's blurple under a white glyph.
  - **Neither has an X**: Settings' Community hides either. Why: one place to hide them, and no small target beside a
    link a person meant to press.
  - The choices are the person's, kept in `settings.json` and the same in every view and both apps. Why: the project
    lives on its community and its donors; a person who does not want to be asked says so once. The phone layout omits both links ([A phone](#a-phone)).
- **The name** is the file's name, plain text, truncated where the row is short; a press does nothing. Why: the home
  lists every model and file, one press of the logo away.
- **The ⋯ file menu**: Copy path, Copy link, Open in ▸ (Browser, the file manager, the source's apps, each export's
  apps, Default app), then the host's items, Export ▸ last, each only where the host can do it. Apps are looked up as
  the menu opens; where the source was moved or deleted, what would open it is disabled and says why.

#### The home

- The same navbar, with "Recent" and its count after the logo (which goes back to Recents), and at the right the
  search and Open (where the host has a file chooser), lined up with the library's column, then Donate, Discord, the
  Settings cog and the host's actions at the row's end. No toggle and no ⋯.
- A centred column at most 1128px wide on 24px gutters, 20px under the navbar, with no hero (`library/ModelLibrary.tsx`,
  the `.cad-library` rules). A filter row: the type filter (All, Models, Files, only when both kinds are listed) at the
  left, the grid/list switch at the right.
- Cards in columns at least 232px wide (the picture on the light gradient, then the name, size and age), or 44px rows.
  Each has a pin and a ⋯ (Open, Copy path, Copy link, Reveal, Pin, Delete, which asks first), shown on hover or focus
  and always on touch. Pinned cards come first, then by last activity. With nothing opened yet the page shows the C
  mark, "Nothing opened yet", one line, Open file, and the formats the viewer opens.

### Settings

The person's own settings, in one dialog (`navigation/SettingsDialog.jsx`, its rows as data in
`navigation/settingsSections.js`), opened by the navbar's Settings cog over every file and the home, in both hosts (and by the logo where the host has
no home).

- **The card**: 85% of the window each way, at most 60rem by 44rem, centred over the page dimmed; a phone's is the whole
  window. Its header is the title and an X over a hairline. No footer: a change is made, and kept, as it is made.
- **At its left** (a quarter of its width), a search, then the sections, each a glyph and a name, a hairline between
  their groups and a soft fill on the one shown: Appearance and Language; Privacy and Community; Help and About. On a phone the
  sections are a row under the search.
- **At its right**, the section's name and its rows, a hairline between them, under sub-headings where a section has
  more than one kind of row. A row is a label, one muted sentence saying what it does, and ONE control: a switch, a
  segmented control, a dropdown, a link out, or a button that opens a dialog of its own (Send feedback's). Help's
  rows set nothing: each shows a key or a gesture, on a keycap, where a control would be.

  | Section | Rows |
  |---|---|
  | Appearance | Interface: Theme (System, Light, Dark; the tab's). Model view: Background (System, Light, Dark), Navigation (Axis balls, View cube), Show grid |
  | Language | Language: Automatic (naming what it infers), then each language in its own name |
  | Privacy | Telemetry (the host's switch; set by the environment, shown and not changeable) |
  | Community | Show Donate button, Show Discord button, each where the host links to it |
  | Help | Documentation (the viewer's page, where the host links to it). Mouse: Orbit, Pan, Zoom, View menu. Tools: Select, Measure and each drawing tool, with its letter. View: the zoom's keys, Projection, the panel, its search, Settings. Edit: Undo, Redo, Copy, Delete. On a phone, Touch alone: Orbit, Pan and zoom, Select, View menu |
  | About | Version and its Release notes; Send feedback (the [feedback dialog](#feedback), over Settings); GitHub (the source); Made by and its X account. Send feedback is where the host sends reports, GitHub where it links to it |

- A row is there only where the host keeps that setting, and a section with no row is left out.
- **Help** is the viewer's controls, the same list over every file: a key does something only in a view that has
  what it is for. Each key is read from the table that binds it (`lib/shortcuts.js`), for the host's platform, so the
  list and a tooltip cannot say different keys. Why here and not a panel of its own: it is read rarely, it is
  sections of short rows, and Settings' search then finds a control by its name or its key ("orbit", "Ctrl+Z").
- **The search** narrows every section to the rows whose label, sentence or key holds its words, each under its section's
  name; Enter takes the first row's control, and Escape in it empties it before it closes the dialog.
- **Keys**: the dialog holds the focus until it closes, and gives it back to the cog; Escape closes it. The sections
  are one Tab stop, ↑ and ↓ (← and → on a phone), Home and End showing the section reached. It opens on its search,
  but on a phone, where the keyboard is not raised. Where motion is not welcome it does not zoom in or out.
- **Not here**: a file's own settings (the display column), actions, and a way to another page (the logo's).
- Why a dialog and not a menu: what is visited rarely and holds sections, sentences and a search does not fit
  a 12rem menu, and a dialog's focus trap and Escape are the platform's.

### The panel

- One panel, docked over the picture's left edge at the view's full height, on the frosted surface with a rule on its
  right: it reads as the navbar beside it, with a soft hint of the model through it (`FlatPanel.jsx`,
  `PanelSurface.jsx`, `sidebars.js`). It takes every press over it.
- **Open, it overlays; nothing moves.** The picture keeps the whole view, and showing or hiding the panel moves
  neither the model nor anything over it. A fit (the first framing, 100%, F, Zoom to fit, Zoom to selection, Home)
  frames the model the same whether the panel is open or not: centred on the whole view across, and down in the room
  between the tool strip (with its row) and Quick Edit, an equal margin above and below (`lib/fitClearance.js`; the
  cameras' view offset in 3D, so the orbit still turns about the model's centre, and a flat view's own fit on a board,
  schematic or drawing). Why: one rule, never pushed by the sidebar; as in Fusion, a glance at the tree should not move
  the model, and a panel that pushed moved it on every toggle.
- **Collapsed, it leaves nothing** over the model: no rail, no hot edge. A pick never opens it.
- **The peek.** A mouse or pen resting 250ms on the toggle (`PANEL_PEEK_DELAY_MS`) shows the collapsed panel as a card
  over the view, 4px in from the window's left, the navbar and the view's bottom, its contents where a pinned panel's
  stand. It slides in over 100ms and out over 80ms, and works from the page's first frame. It goes
  150ms after the pointer has left both toggle and card (`PANEL_PEEK_LEAVE_MS`; not while a menu opened from it is up), on Escape, or on a
  press on the model. Only a click on the toggle or ⌘\ pins it; nothing done inside it does, and a peek is never kept.
  There is no peek for a finger, a held button or keyboard focus.
- **Width.** 232px at first (`DEFAULT_PANEL_WIDTH`), 200 to 480 by its grip, the same at every desktop width. Why 232:
  the least width on the 8px grid where any three tabs fit beside the search icon, so the panel covers no more of the
  model than three tabs need.
- **It opens by itself only until the person chooses.** Until they open or close it on a file, the view decides: open
  where the view is at least 872px wide (`MIN_MODEL_WIDTH`, 640, plus 232), collapsed below, following resizes. Once
  they open, close or pin it on that file, their choice holds at any width. A peek is no choice.
- Its open state, width and tab are kept per file for the session, never globally ([Settings memory](#settings-memory)).
  Why: everything else about a file is kept per file, and forgotten with the tab.
- **From the first frame** the toggle and the name are in the navbar and the panel is open or shut as it will be, its
  tab showing placeholder rows. Neither arrives late.
- Every tab stays mounted, so a tree keeps its folds, and each keeps its own scroll. The first tab opens by default.
- **Rows** are the control's height on the panel's 16px inset in every tab: a tree's rows ([Trees](#trees)), and the
  settings rows (`panelRows.jsx`), each a muted label on the left line and its control ending on the right one, a
  dropdown half the row wide ([Spacing and the panel inset](design-system.md#spacing-and-the-panel-inset)).

#### The head and its tabs

- One head row, on a desktop and a phone alike, the control plus 4 tall ([its measures](design-system.md#spacing-and-the-panel-inset)).
  Tabs are pills at its left, each as wide as its name, so choosing one moves nothing; ←/→ move between them.
- **Budget three tabs.** A file seldom has four at once. Where they do not all fit, the row scrolls sideways, every tab
  in it in order, up to the search icon (there only where a tab can be searched): a trackpad's or a finger's swipe, a
  mouse's wheel, and the keyboard (the open tab, chosen by a press or by ←/→, scrolls whole into view). An edge with
  more tabs past it fades out over 24px, and only while there are; there is no bar and no ⋯. Why: tabs behind a ⋯
  were out of sight and its menu read as the file's actions; a row that runs on under a fade says there is more and
  where. Fit is measured, never a breakpoint.
- **One tab is a plain title**, not a pill, with no rule under it and no gap kept for one: with one tab there is
  nothing to separate. Tabs have a full-width rule under their row, level with the strip's bottom edge. A file whose
  tabs arrive after it has loaded (a STEP's Params or Joints) gains the rule once.
- **Search replaces the head row.** Pressed (or "/"), the row becomes the search box at the same height and place: no
  tabs or title while it is open. It keeps the head's rule (none over a lone title), so nothing below moves. Why:
  there is no point in tabs while searching, and a second row would push the list down. What it finds: [Trees](#trees).
- A tab with something to reset (Params, Joints, Animation) carries the changed dot on its name while its Reset is
  enabled. Its actions stay in a sticky row at the panel's bottom, its one
  Reset (and Params' Save) at the right ([A tab's actions](design-system.md#a-tabs-actions)).

### The tool strip and the corner

**The strip** (`FloatingToolBar.js`):

- It floats at the top centre of the whole view, 8px down and at least 8px from the sides. No panel moves it; where
  they meet, it stands over the panel. Why: a strip that slid with each panel moved under the pointer.
- The strip offers Select, Draw and Measure in that order, where the format supports them
  ([What each file shows](#what-each-file-shows)). On a desktop it wraps before it would overflow.
- There is no strip with nothing to hold, while the file first loads, after it failed, in a compact view or in Preview.
- Draw's tools and Measure's measurements open in a row centred 8px under the strip.
- The update line stands centred under them ([Loading and status screens](#loading-and-status-screens)). A renderer's
  own panels may hang in a column below (`ToolStack.jsx`, stopping above Quick Edit); no file type uses it today.

**The corner** starts with the camera controls. `viewportLayout.js` positions the display column beneath them.

- A desktop 3D view: the person's navigation, Settings' Navigation, one choice for every file and every CAD view (kept in their
  settings beside the language: [viewer-host.md](viewer-host.md#host-chrome-slots)). A new person gets the axis balls.
  - **The axis balls** (`AxisGizmo.jsx`, the default), the viewer's first orientation sphere's balls with nothing
    behind them, in a 100px box whose opening-view balls stand 12px off the view's top and right edges. A stem from the
    centre to each of the six axis ends, solid in the axis's colour (`axisColors`, the grid's). A positive end is a
    large ball of the colour with its letter in bold white; a negative end a smaller ring of the colour dimmed on a
    thinner stem, which fills and says "−X" under the pointer. They turn with the camera, drawn back to front, those
    turned away a little dimmer and smaller. The yellow centre ball, drawn at its depth, is **Home**: it eases back to
    the opening view, framed whole. A click on a ball looks down its axis at the model (X: the right view), eased as a
    cube's face is; on the axis already looked down, from the other side. A drag anywhere within the balls' circle
    orbits, as the cube's does. Under the pointer a ball grows a little in a soft ring of its colour; the view on
    screen's ball is ringed.
  - **The view cube** (`ViewPlaneControl.js`) shares the axis gizmo's footprint. A click on a face, edge or corner
    turns the view there. A drag across it orbits.
- A flat view, including a board in 3D, has a zoom percentage aligned with the middle of the strip. Its menu offers
  Zoom in, Zoom out, Zoom to 100%, Zoom to fit and Zoom to selection. On a board in 3D these act on its camera.
- The host's corner offsets move the desktop gizmo or a flat view's zoom. On a phone, including landscape, 3D navigation uses gestures. Preview, loading, failed and compact views hide the column.

### The display column

`DisplayColumn.jsx` draws one bare button per row. The whole group is vertically centred in the viewport, 8px from the right edge. Each button shows
its setting or the current choice. A desktop tooltip opens to its left.

- **Mesh and CAD models** show Style, Projection, Clip and Explode in that order, wherever supported. Style opens a menu on the
  left with the current mode checked. A STEP assembly offers Solid, Shaded, Parts, X-ray, Hidden line, Wireframe and Scribble.
  Projection switches between Orthographic (the default) and Perspective with one press or the **5** key.
- **Clip and Explode** open a popover to the left of their button. A second press, Escape, or a press outside closes it.
  The current tool stays active and a dot marks each applied effect. Each row has its own Reset.
- **Boards** show Side (Top or Bottom, **Shift+F**), **2D/3D** (**3**) and Style at mid-right. Style
  opens the Board, Copper, Assembly and Placement presets. Custom identifies a layer combination changed in the
  Layers tab. In 3D, Projection follows Style.
- **Drawings and schematics** have just the zoom control.
- **Settings → Appearance → Model view** holds Background, Navigation and Show grid for all files.
- **GSL models** use shaded rendering. Their display column holds Detail, Projection and Clip, in that order.
  Detail uses a fixed horizontal-sliders icon. Its menu lists the levels under Quality and checks the current choice.
  Detail controls how much of the field each ray asks gsl's march for. Full asks for all of it; Balanced (the
  default) lets go what a pixel cannot show, at the sizes on screen gsl's own viewer uses (a displacement narrower
  than 128 pixels, a texture finer than 16, a body smaller than 32 drawn as its `.simple` stand-in where it has one,
  one smaller than 4 left out); Fast lets go twice as much and takes fewer steps a ray. Preview's Settings has the same
  row.

### Quick Edit

The bar where a person writes a note to their agent about what is on screen (`QuickEdit.jsx`).

- **Always there**, with no X and no setting, wherever a note can carry the view's picks or ink: STEP, .xbf, GLB, STL,
  3MF, a robot, a GSL model, a drawing, and a board or schematic once indexed. It is hidden (its note kept) while the file loads and
  in Preview, and absent in a compact view. Why: a bar that came and went was not there when wanted.
- **One row at rest**: the note ("Describe a change…") with its buttons at the right of its last line. A row of
  attachments appears above it only while something is attached; the bar grows upward, its bottom and note in place.
  One solid surface, the strip's, at rest and in use: no dimmed rest state.
- **Placement**: 16px off the bottom, centred on the whole view, at most 560px wide (else the view less 16px a side),
  placed by CSS alone: no panel moves it, and where they meet it stands over the panel. On a phone it spans the view
  less 8px a side, above the safe area. The bottom of the view is Quick Edit's alone.
- **The note** grows upward as it is written (never on focus) to four lines, then scrolls, its scrollbar at the bar's
  inner right edge; its border turns brand blue while focused. Why four: the bar always stands over the model. A
  reference line pasted into it becomes a pill, which Backspace takes whole.
- **Buttons**: square icon buttons, only those the host can carry out: Copy Prompt (copy) always, Queue (list-plus)
  where the host has a composer, Send (an up arrow) where it can post now. The rightmost is primary; Enter presses it,
  Shift+Enter is a new line. Why icons: words took a third of the row and put the note's scrollbar mid-bar.
- Copy shows a tick for about 1.6s and keeps everything. Queue and Send clear the note, the selection and the ink once
  the note has gone. A failure keeps the note and says why under it.
- **Chips** ([Chips](design-system.md#chips)): all the geometry picked is ONE chip, a single pick by its name and
  several by their count ("5 refs"); the Annotation chip (the pen) stands apart. One row, then "+N more". A press on
  the refs chip (or a short mouse rest) opens its list: each pick's name, kind, X and key facts; a press on a name
  copies it. Why one chip: a chip per kind crowded the note and said no more than a count.
- **The keyboard**: on a desktop the note takes it after the person's own pick in the view (within 1.5s of their
  press) or their first ink stroke; never for an agent's selection, and never on a phone, where it would raise the
  keyboard. Escape in a written note gives the focus back to the view; in an empty note it also does the viewer's.
- **What goes**: the note, the file's path, the references one a line, and a snapshot of the view and any views with
  ink, made only when Copy, Queue or Send is pressed. Params' saved values add a line ([Parameters](#parameters)).

### A phone

- **One breakpoint.** A phone is a viewer narrower than 600px (`VIEWER_MOBILE_BREAKPOINT`), measured on the viewer and
  never the window, so a narrow desktop window works as a phone. Its sizes are the phone scale
  ([Two scales](design-system.md#two-scales)); what changes in the layout is below.
- **The page is pinned** (`fixed inset-0`) and never scrolls.
- **The navbar** is 48px tall. It omits Back and Forward, and its ⋯ at the right end holds Preview, the file's actions,
  Feedback, Settings, Discord and Donate ([The navbar](#the-navbar)). The ⋯ uses a 36px tile without
  a tooltip, with 44px to press. Over the home the search folds to its icon. The Community switches in Settings
  control the buttons in wider views.
- **Settings** is the whole window, its sections a row under the search, and it does not raise the keyboard as it
  opens.
- **The panel is a sheet** from the left, under the navbar and over the model: 85% of the width, at most
  20rem, with no scrim, on the frosted surface (a frost layer of its own, always mounted, that slides with it: WebKit
  dropped a frost carried by the sheet's own mount and slide on alternate opens). It slides in over 100ms and out over
  80ms, starts closed, is never kept open, and has no grip and no peek. The strip and Quick Edit are hidden while it is
  open, and back once it has slid away. Inside are the same tabs, search and rows, with row actions always shown.
  - It closes on a tap outside it (a tap on the picture only closes it), a swipe left of at least 48px, Escape, the
    toggle or ⌘\. A tap on Preview also closes the sheet.
  - A press on a row of a board's or schematic's tree closes it and frames what was chosen.
  - The focus goes into it as it opens and back to the toggle as it closes.
- **The strip** is one row of 36px tiles that never wraps. Tools that do not fit go, from the end, into More (an
  ellipsis, last, there only while a tool does not fit), where a tool is a row ticked while it is in hand. A slider row
  is 20rem. Draw keeps its 36px tiles in a single horizontally scrollable row.
- **Navigation** uses gestures on a phone. Flat views keep the zoom menu at the top-right. Pinch to zoom, drag to orbit, or
  long-press for the view's menu, including Zoom to fit and Zoom to selection.
- **Quick Edit** spans the view less 8px a side, above the safe area, and never takes the keyboard by itself.
- **Menus** open and close at a finger's tap; a submenu opens in place ([Menus](design-system.md#menus)). No hint opens.
- **Preview**: a tap shows its bar for 2s. What a tap, a double tap and a long press do on the picture is in
  [Selection and gestures](#selection-and-gestures).

## What each file shows

| File | Panel tabs | Tool strip | Display column, top to bottom | Navigation | Preview |
|---|---|---|---|---|---|
| STEP, .xbf | Model, Params where declared, Joints or Motion where present | Select ⌄, Draw, Measure ⌄ | Style, Projection, Clip, Explode (assembly) | Axis balls or cube | Yes |
| GLB | Model, Animation where present | Select, Draw, Measure | Style, Projection, Clip, Explode (at least two rigid parts) | Axis balls or cube | Yes |
| STL | Model | Select, Draw | Style, Projection, Clip | Axis balls or cube | Yes |
| 3MF | Model | Select, Draw, Measure | Style, Projection, Clip | Axis balls or cube | Yes |
| URDF, SRDF | Links, Joints where present | Select ⌄ (posable), Draw, Measure | Style, Projection, Clip | Axis balls or cube | Yes |
| KiCad board | Parts, Nets, Layers | Select ⌄, Draw, Measure | Side, 2D/3D, Style, Projection (in 3D) | Zoom | Yes |
| KiCad schematic | Parts, Nets, Hierarchy for multiple sheets | Select ⌄, Draw, Measure | — | Zoom | No |
| DXF | Layers | Select, Draw, Measure | — | Zoom | No |
| GSL (.gsl) | Model, Params and Motion where present | Select, Draw, Measure | Detail, Projection, Clip | Axis balls or cube (desktop) | Yes |

- ⌄ marks a tool with a menu ([Select's menu](#selects-menu)). A STEP opens as an engine
  document, the same view as an .xbf ([cad-renderer.md](cad-renderer.md#engine-document-renderer)).
- An STL has no Measure: it carries no unit to measure in. Its bodies are its runs of triangles that share corners,
  largest first, found after the model is on screen (a file of more than 2,000 is not split).
- A tree always shows, even with one row (a STEP part, a 3MF of one object); a GLB with no node shows one row named
  after the file.
- A GSL model is a field, drawn by marching it on the GPU, with no mesh. Its Model tab lists the bodies it returns, a
  row each named as the model names them (`gear1`, `gear2`; a body it names no other way, "body 2"), as an STL's
  bodies are: Select picks one on the model or its row, Quick Edit naming it (`model.gsl#gear1`), and a row's eye
  and Isolate leave bodies out of the field itself, so the march, a pick and a cut go through where they were. A
  point on it (Measure's, the ink's) is where the pointer's ray meets the surface, marched as
  the picture is. Clip's cut is capped by the march itself, the cap in the one section colour or, with Clip's Part
  colours on, in its body's, as a mesh's stencilled cap is. The view frames the model by its own `.box`, declared
  (`name.box = [lo, hi];`) or inferred by gsl, the boxes of the bodies it returns together; else by its `@scene` box (a gyroid
  that fills space), which is otherwise only how far the march looks: only what the model says, never what an
  evaluation of its field finds (a box with no extent at all frames nothing, and the `@scene` box is taken). While the view moves the field is drawn as a draft, fewer
  pixels and fewer steps a ray at a level that follows how long the frames take, and each next still frame refines it
  until the picture is whole. It is lit as a mesh is: its material is three's physical one, the marched point,
  normal and body in place of a triangle's (`fieldScene.js`; the replacements are written against three r187's
  `meshphysical` chunks, refused by name and held to the three installed by its tests), so the stage's lights, its
  environment and the Display card's look reach it, and Preview draws it in Render's studio, at the values on screen.
  Each body wears the colour and the material its file gives it (`.color`, `.material`), asked where the ray meets
  it, so a colour can vary over a body; a body with none wears the field's own, the first a neutral grey and the
  rest told apart. They are its source colours, as a mesh part's are: Part colours' Original keeps them, shaped by
  the look as a mesh's are and as written in Preview, and a single colour fills every body instead. A material's
  roughness, metalness and glow are drawn where a mesh's own finish is kept (not under a single colour); its index of
  refraction, transmission, absorption and displacement are not drawn. It casts and takes no shadow, and draws no
  edges.
- A GSL model is drawn by running the shader gsl writes of its field as it is written, or not at all. A device that
  cannot run it (its WebGL context lost while the field is on screen, no working context to run it in, a program it
  cannot compile or link, a GPU limit the field needs more of) shows one card in the view's place, with no viewport
  under it: "This device can't draw this GSL model", why in a sentence, and that the model is fine (a desktop browser,
  `cad gsl snapshot`, `cad gsl export`). It retries nothing by itself and draws nothing around it (no fewer pixels or
  steps, no other shader); its one button, Try again, reloads the view. Why: a phone whose GPU gives up on the shader
  gives up again, and a picture drawn some other way would not be the model's (`field/FieldDevice.jsx`).

### A board in 3D

- **It is the same view.** The 2D/3D button (or the key 3) draws the board in 3D, as KiCad's Alt+3 opens its 3D viewer.
  The strip, the panel, Quick Edit, the selection, ink, measurements and the corner's zoom all stay, and the zoom then
  zooms the 3D camera (`Board3dView.jsx`; 2D loads no 3D code). There is no cube and no Home: Projection is the
  column's last button (Orthographic by default), and Zoom to fit is the way back.
- **What it draws**: a slab cut to the board's outline, with the 2D pictures as its faces. KiCad's stack-up colours
  show only in the Board style; Copper, Assembly, Placement and a focused layer keep the layer colours, as 2D always
  does. Parts are the footprints' STEP models in their own colours; a missing model is a see-through 1mm block.
- **Working in it**: a pick lands on the face the ray meets, under the same filter; a drag orbits (box select is
  2D's); Measure works on the board's plane; ink sits on the face and is shared by both modes. The hover tip, the menu
  and the double-click are the same.
- **Side** (or ⇧F) turns the camera over the board's left-right axis, eased, never through the board.
- **Entering** starts head-on at the 2D window, the 2D picture held until 3D has drawn the same picture, then eases to
  the opening tilt (or the last 3D camera) on the same side. **Leaving** restores 2D's own window. Each mode keeps its
  own last view; only the side carries over. The home's picture of a board is the flat board. Its Preview:
  [Camera, animation and Preview](#camera-animation-and-preview).

## The panel's tabs

The structure tabs come first, then what the file declares (Params, Joints, Animation), each where the file has it,
under every tool. Rows, settings rows and sliders are the design system's ([Rows](design-system.md#rows),
[The slider control](design-system.md#the-slider-control)); a tab's groups are parted by one hairline, never a box.

### Trees

Model, Links, Parts, Nets, a board's Layers, Hierarchy and a drawing's Layers are trees: dense rows, a long list
mounting its rows as they scroll into view (`VirtualRows`).

- **A row press** selects as a click on the picture does (taking Select up first), without moving the view. Shift,
  Ctrl or Cmd adds. A double-click on an assembly's row isolates it; on a board's or schematic's row it frames it.
- **The keys** are the WAI-ARIA tree's (`primitives/tree-keys.js`) on a STEP's Model tree, Links, Parts, Nets and
  Hierarchy: Down and Up, Home and End; Right opens a row and then goes into it, Left shuts it and then goes up to
  its owner; Enter and Space press the row. On a row they never orbit or pan the view.
- **Row actions** float at the row's right end on hover or focus (always on touch): Isolate, then the eye, on an
  assembly's rows (in a part file, the eye alone); the eye on part, net, layer and link rows. A GLB's, an STL's and a
  3MF's rows are an assembly's where the file has several parts: a row hides or isolates what it draws and what is
  under it, as a pick of it lights them, and an isolation leaves the rest out of the picture (a STEP's dims it). An
  isolated row keeps an X, "Exit isolate". A row's menu (a right click, a long press) is the picture's menu for that
  item.
- **A link's eye** hides the link's own visuals, never its child links. A partly hidden link counts as shown, so its
  eye hides the rest; a row that draws nothing has no eye.
- **A pick in the picture shows its row** once, opening what it must. The selected row is lit, and a row that holds
  the pick is tinted. On a board at most one block is opened by the latest pick, shut again when the next pick goes
  elsewhere; blocks the person opened or shut stay theirs. Why: the list stays the shape the person left it.
- While parts are hidden, a line over the Model rows says "3 hidden · Show all". Select's filter shapes the tree: Parts
  alone opens assemblies and shuts parts, Faces or Edges open assemblies, Parts with either keeps the person's folds.
- **A board's Parts** are grouped by the schematic block each footprint records (else by kind: ICs, Resistors…), and
  end with a shut "No 3D model" group that says why for each part. Its **Nets** are flat, with pad and pin counts, and
  unconnected pins in a shut group of their own, as Altium's PCB panel lists them. A block's name opens or shuts it and
  selects nothing; its menu has "Select all N parts" and "Zoom to" it.
- **A schematic's Hierarchy** (KiCad's Hierarchy Navigator) lists the root and its sheets in page order. The sheet on
  screen is lit, and a press shows that sheet.

**Search** covers the trees only, never Params, Joints or Animation.

- An empty box changes only the head. A query shows results only. A file with one tree shows that tree's hits,
  whatever tab was open; a file with several (a board, a schematic) shows one list, a group per tab with hits, in tab
  order, each under its tab's name and count.
- Hits act as their tab's rows; the arrow keys walk across the groups, and Enter picks. Most tabs list hits flat. A
  drawing's Layers keep them under their layer, and folds made while searching go when the search closes. A board's
  Parts search finds pads and pins too (`#U3.9` finds a pad).
- Escape or the X brings back the tab as it was, with its scroll and folds. Search never changes the open tab.

### Parameters

The Params tab (`kit/inspector/ParametersSection.jsx`) of an engine document, and of a GSL model (`.gsl`), after Model
and before Joints, on a phone too, wherever the model declares parameters. An engine document's is the one control in
the viewer that changes a design; everything else in the viewer only looks (a GSL model's previews values and has no
Save: see its bullet below).

- **Edits are drafts until Save.** While a draft differs, the view shows the model built at the drafts; nothing is
  written until Save.
- **Rows**: a parameter with a range is the slider control, filled from the left end; any other is its name and a
  number field ([Number fields](design-system.md#number-fields)). Values carry their unit. Integers step by one, floats
  by their declared step, else by a power of ten giving 100 to 1,000 steps. Parameters from other files follow the
  model's own, each file under a muted heading.
- **The foot** is the tab's actions row: a status right-aligned above Reset (it drops the drafts) and Save (filled only
  while it can save; it sends the changed values in one request). Both are off while nothing differs.
- **The status** says why the buttons are off, or "Saved" once a save is answered, else nothing; never a count of
  unsaved values. Why: why the buttons are off is read where they are.
  - "Edit these in the script." (an .xbf opened as a file), "Run the script again to edit." (the script's process has
    gone), "Script changed. Run it again." (the file was edited by hand since it ran).
  - Any other reason Save is off is its hint: one short line, never the engine's message, which can run to many lines.
  - A parameter that cannot be written is off and says why ("Set in lib/spec.py.", "Calculated in the code.").
- **The preview** follows the slider on a fast model (one that answers within 250ms). A slower one is built only at the
  value the slider comes to: released, stepped by a key, typed, or still for 300ms. Each answer draws in place, the
  camera kept and the update line silent; controls never lock or snap back. Why: a build cannot be stopped, so none is
  spent on a value already passed.
- **Saving** turns the controls off and Save says "Saving…". The rebuilt model arrives as a new version.
- **The agent learns of a save**: the next Quick Edit message says once what was saved, so the agent keeps the values.
  Unsaved drafts add a line to every message saying they are shown, not saved. How the tab works:
  [cad-renderer.md](cad-renderer.md#engine-document-panels).
- **A GSL model's sliders** are the names it ranges (`@range(2, 15)` over `r = 8.0;`), each a slider, read with the
  field: the tab is there before the field's program has compiled (seconds, the first time), and a value set then is
  the one it is first drawn at; the panel itself, its Model tab first, is there from the view's first frame. A draft is drawn
  at once: the field's own number moves, with no build and no request. A count, a slider whose range's ends and value
  the file writes as whole numbers (`@range(6, 40)` over `teeth = 20;`), shows as one (20, not 20.0) and steps by one.
  **The tab has no Save**: a GSL model is changed by the agent, in its file. Its foot is Reset alone, which drops the
  drafts. Every Quick Edit message sent while drafts differ names each one, its value and the file's
  (`r = 10.5 (was 8.0)`), so the agent can write them into the file when the message asks for it.

### Joints

A STEP with movable joints, and a robot with joints it can drive, have a Joints tab, under every tool.

- **A mechanism's one tab.** Where the model also has motions, the Joints tab holds both: the motion's rows on top
  (the [Animation](#animation) tab's rows), one hairline (no heading), then the joints. There is no Motion tab beside
  it. Why: the motions drive the joints the sliders set, so two tabs split one subject in two.
- **The Position row** leads the joints: "Position", a dropdown of Default, the named poses, and "Custom" while the
  joints are set by hand.
- **Each joint is the slider control**: its name and value ("90.0°", or mm for a slide). The fill runs from the rest
  position to the value, with a tick at rest. Why: a joint's zero is mostly mid-range, so a fill from the left end
  would mean nothing.
- **One Reset**, at the bottom right, puts the motion back at its start and the joints at their default. It is on
  while either is off.
- The knobs in the picture belong to Select while its filter ticks Position. None show while the model is exploded or
  a routine plays, and using a joint turns Explode off.
- The pose holds across tools, and across model updates with the same joints. Default restores the authored values
  (an SRDF's home among them) and stops the motion.

### Animation

A GLB with animations, an engine document's motions without joints (the tab is then "Motion"), or a GSL model that
reads its clock (`time`; the tab is then "Motion", its one routine "Time", 0 to 60 seconds, the model drawn at the time
it runs to) has this tab, last.

- Its rows: the routine (a dropdown, "Animation", or "Sequence" for a motion), where a choice plays from its start;
  the transport, a Play/Pause tile and a scrubber filling the row, with no time readout; Speed ("1×"); and Loop, a
  switch.
- **Reset**, at the bottom right, puts the routine back at its start and the model at rest. The transport has no Reset
  of its own. Why: one Reset per tab, always in the same place.
- A routine opens at rest, and nothing plays it but the person. Leaving the tab or closing the panel leaves it playing.
- In the tools view routines play only from here; Preview has its own playbar.
- Speed and Loop are kept with the file and never light the tab's dot.

### Layers

**A board's Layers** (`board/LayersSection.jsx`):

- Grouped Front, Inner, Back and Other, under muted headings. Each row has a colour swatch, the name, a count and the
  eye. A press makes a layer active: a 6px dot after its name, the layer drawn on top.
- Last in Other, "3D models" (a count of the parts that have one, and its eye) shows or hides the parts in 3D.
- **Layer display**, under one hairline and its heading: Others (Shown, Dimmed or Hidden; ⌘H cycles it), Pours (a
  switch, only while copper is drawn), and the Zones (60%) and Tracks (100%) opacities. Why: they are changed now and
  then, so they are the panel's, as in KiCad's Appearance panel; how the board is drawn as a whole (Side, Mode,
  Style) is Display's.

**A drawing's Layers** (`dxf/LayersSection.jsx`) are in the drawing's order, each row with its pen colour, name, entity
count and eye (a hidden layer is not drawn, picked or snapped to). Block references open under their layer, named by
their handle ("#9C").

## Loading and status screens

**Opening a file** shows one indicator, `LoadingStep`, the same in every phase and every view:

- A step line ("Reading model", its count at the right) over a thin bar (its share, or a sliding segment where the
  share is unknown), 240px wide and centred on the whole view (the
  cover is the picture's; no panel moves the step). No mark, no spinner, no headline. The steps are a
  closed vocabulary ("Finding file", "Reading model"…), never the engine's own words.
- It stands on the viewer's Background, in that scheme's ink; Preview's cover stands on Preview's backdrop. Why: a
  page never flashes from one background to the other.
- The navbar, the toggle and the name are there from the first frame, and the panel stands open or shut as it will
  be. A tree with no rows yet shows six placeholder rows on the rows' own lines, fading downward and pulsing gently.
  Why: the navbar names the file and the panel shows it is loading, so the indicator needs no more, and nothing moves
  at the hand-over. The strip, the corner and Quick Edit arrive with the model.
- A lost connection adds "Waiting for a response. Retrying…", and a step's detail shows after 10s, both hanging under
  the bar so the step line never moves.

**Updating a file on screen** never brings back the loading screen. The rebuilt model loads behind the picture, and
the old one stays until it is ready; the camera stays put. One update line says so, centred under the strip (at the
top centre of the whole view where there is none): after 150ms, a small spinner and words on a pill in the picture's scheme ("Updating
model…"), or "Couldn't update view" with Retry. It never blocks anything. On a phone it is an icon with a popover.

**The alert card** says what went wrong, over the view: Retry (which reloads the file), Report bug where the host sends
reports (the [feedback dialog](#feedback), on Bug, with what the card says), and Details with a copy button. It is centred on the whole view, as the strip and Quick Edit are, and no
panel moves it: where it meets the docked panel it stands over it. Its icon, first of the navbar's right-hand controls,
shows for as long as the alert stands, the card open or put away. A card the model survives (a failed update, a
warning) has an X; it then stays away while that alert stands, and its icon toggles it, bringing it back or putting
it away as the X does. A card the model does not survive stays: its icon only says it is there.

- **A failed update of cad** is the same card wherever the update button is: over a file, and over the home, centred
  under the navbar as a view's card is over the view. Red, "Couldn't update to 0.12.3", the cause in plain words and
  what to do; "Try again" in Retry's place, which is the button's click; Details holds `cad update`, the way on in a
  terminal, and the path of the update's log as a comment line, so the copy pastes and runs. Report bug only where
  the cause is cad's own fault (the update's helper could not start, raised, went silent, or met a uv failure cad
  does not recognize, or the new release did not run or start); a cause that is the person's to fix (a file in use, the
  network, the disk, uv's settings) says what to do instead. Where the cause is a reinstall (an older Python, no uv, an install that cannot switch), the sentence names the command of whoever made the install: `uv tool install --force cad`, or `pipx install --force cad` where pipx did. It blocks nothing: its X, Escape or its icon puts it away behind that icon, for every
  page and through a reload, until another attempt begins or fails anew. Why: the cause is said where every error is, and
  a report is asked for only where we must fix something.
- **One card at a time.** A file's own card wins: a failed update's waits behind it, shown once the file's is put
  away, and not over a file that would not open, whose page says why.

**Status screens** (`EmptyState.jsx`) cover every state with nothing to show: a file that is not there, one that will
not open, CAD not running, a replaced link, a server that does not answer.

- One quiet column, 22rem wide, centred and left-aligned: the title, the explanation 4px under it in muted text, then
  one small outline button 12px under that (`StatusAction`). No icon, no tinted tile, no colour for the tone, in the
  app's theme. Why: the words say how serious it is, and a page state has no picture to take a Background from.
- A file that will not open shows under the navbar ("File does not exist" with its path, "Could not open that file"
  with the reason), with Go home where the host has a home. "CAD is not running" covers the whole page, and the page
  under it is inert, so no tools or panel show.

## Feedback

**Send feedback** (`FeedbackDialog.tsx`) is how a person tells us something, from the navbar's Feedback (a phone's ⋯), Settings'
About, or an alert card's Report bug, which opens it on Bug with the card attached. It sends the report to the project through the host;
nothing opens in a browser and no account is asked for.

- **One stock dialog**, 28rem wide, over whatever opened it: its title and a sentence, then the type (Bug, Idea,
  Other, a segmented control: Other from Settings and the navbar, Bug from an error or from the navbar while an
  error's card shows), the message (required, its label the type's question: "What happened, and what did you expect?", "What would you like text-to-cad to do?", "What's on your
  mind?"; up to 5000 characters, counted from 4500; on a bug that carries its card, "Anything to add? (optional)",
  "What were you doing when it happened?" under it, and not required, since the card says what happened), "Email (optional)", "Only if you'd like a reply", Screenshots,
  and Include diagnostics. Cancel and Send at its foot, Send the dialog's one filled button, at 50% until there is
  something to send. Why: the
  type keeps bugs, ideas and the rest apart, and nothing but the message is asked for.
- **Take screenshot** (a camera), the first of Screenshots' two buttons: the dialog opens at once, with no picture
  taken, and a picture of the page is taken only when this is pressed. The dialog, overlay and all, stands aside
  while the page is read, so the picture is the page as the person sees it under it: the viewer, its panels and an
  alert card, on the home and an error's page too, with the 3D view put in from the renderer's own capture
  (`feedback/pageShot.ts`; a page rasteriser, `modern-screenshot`, reads a WebGL canvas as blank). Other dialogs
  (Settings), menus and hints are left out. The picture says no more of the machine than the report's words do: an
  alert card in it reads as the alert the report carries, its file by its name, and any other path is its name too;
  the page on screen keeps them. The dialog comes back as soon as the page is read, a spinner on the button while the
  picture is drawn; then it is added and opened straight in the editor (below): Done keeps what was marked, Cancel
  keeps it as taken. Each press adds another, up to three with the person's own. One that cannot be taken is said
  under the thumbnails. The type has no say in any of it. Why: the person decides when the picture is taken and
  sees what they send; the dialog stands aside so it is not in the picture, and goes from capture to crop as the
  reports people know do.
- **Screenshots of their own** are added with Add screenshot (on a phone, its photos), pasted (an image; a paste of
  text into a field stays the field's), or dropped on the dialog: three at most, those taken with Take screenshot among them. Each is drawn
  again in the page, which leaves what its file said beside its pixels (where and when a photo was taken) behind,
  at most 2560px on its longest side; a PNG stays a PNG, anything else is a JPEG. A fourth, one over 5 MB, or one
  that is no PNG, JPEG or WebP is said under them, and not added.
- **Marking one up**: a press on a thumbnail opens it in the dialog (`ScreenshotEditor.tsx`), 48rem wide at most,
  the picture fitted to it with Done always in sight: Box (a rectangle round what matters), Pen (a line by hand) and
  Crop (what is cut away dimmed), in one red that reads on light and dark, Undo (⌘/Ctrl+Z), then Cancel or Done,
  which draws the marks into the picture sent (made afresh, as an added one is). A finger draws as a mouse does. From
  the keyboard, on the picture, Enter adds a box (or a crop) in the middle, the arrows move it and Shift with them
  resizes it; Escape goes back to the form, the report as it was.
- **What's sent**, under Include diagnostics (on), shows each value as it will go before it goes: the version, the
  platform, the agent app and the language, and for a bug the card's title, message, reason, file name and Details,
  with no path of the computer (a file is its name, a home `~/`). Off, only what they write and add goes. The
  screenshots are listed there too, whichever it is.
- **Send** (⌘/Ctrl+Enter from anywhere in the form) shows "Sending…" and waits. Sent, the dialog thanks them with a
  reference to quote ("Thanks! Your reference is 3F2A9C1E."), Copy and Close, Close focused. A report not taken is
  said in the dialog, what they wrote kept: "Couldn't send. Check your connection and try again.", "Too many reports.
  Try again in a minute.", or "Couldn't send (503). Try again."
- **The draft** is kept for the page's session, however the dialog closes, wherever it is opened from next; a report
  sent forgets it.
- **Keys**: it opens on the message. Escape closes it, before Settings or the card under it. An email that is no
  address is said under its field when Send is pressed, and nothing goes.
- Why in the viewer and not a page of GitHub's: a report needs no account, says what the person saw (the card, the
  view) without their copying it, and carries nothing they did not see first.

## Selection and gestures

- **A click selects; Shift adds** (in a tree, Shift, Ctrl or Cmd). A click on empty space clears. On a STEP the picks
  reach faces and edges as well as parts, as the filter allows ([Select's menu](#selects-menu)).
- From front to back, a press takes a measurement, then ink, then the model. The selection stays lit, and in Quick
  Edit's chip, under every tool. The hover tip names what a press would pick
  ([Tooltips and feedback](#tooltips-and-feedback)).
- **A double-click never takes the selection away**, on a flat view as on a 3D one. A click that would let something
  go (the selected thing pressed again, or taken out with Shift or a finger) waits the double-click window: 220ms for a
  mouse (`DOUBLE_CLICK_WAIT_MS`), 300ms for a finger. A double-click drops it; a click on something else lets it act
  first. A press on empty space clears at once, since what a double-click there does needs no selection. The same in
  every view, 2D and 3D, a board in 3D included.
- **A double-click** under Select (under Draw or Measure it is the tool's):
  - On a STEP or .xbf: on a part of an assembly it isolates the part and shows its row, keeping the selection; on a
    face, an edge or ink it turns the view square to it, keeping what the first click picked; on empty space it leaves
    isolation, else fits. Isolation also ends with the row's X, "Exit all isolates" or Escape, and the tree then
    shuts again what isolating opened.
  - On a GLB, STL, 3MF or robot: on empty space it fits; on a part it does nothing more.
  - On a flat view it fits; on a schematic's sheet symbol it opens that sheet.
- **Box select.** On a STEP or .xbf, Select's menu chooses Select (a drag orbits) or Box select (a drag from empty
  space draws a box; one from the model, ink or a measurement still orbits). On a flat view a plain drag under Select
  draws a box anywhere. The box takes what it touches, even in part, and in 3D only what is visible. Shift adds;
  otherwise the box replaces the selection. Escape or a second finger drops it.
- **The view's menu** (a right click; a long press on touch) is one list in every view: Copy Reference; Select,
  Isolate, Exit all isolates (on a 3D view, Select tangent faces or edges where they apply); Hide others, Show all,
  Hide; the view's own items; and last, Zoom to fit and Zoom to selection.
- **Touch.** One finger orbits a 3D view, two fingers pan and zoom, and a tap picks. A tap adds to the selection (a
  finger has no Shift), a tap on a selected item takes it out (after the double-tap window), and a tap on empty space
  clears at once, in every view (a board in 3D too). A tap takes a measurement or ink the same way. A double tap is a
  double-click, and a long press
  is a right click: the menu opens at the finger, and what the press started is cancelled
  ([Touch](design-system.md#touch)).

### Select's menu

Select carries a menu where the file has something to filter: a STEP or .xbf, a robot while it can be posed, a board,
a schematic. On a STEP or .xbf, Measure carries one too.

- The tool and its chevron are one control under one fill. Changing the filter takes the tool up.
- **The menu**: on a STEP or .xbf a "Selection tool" section comes first (Select or Box select; choosing closes the
  menu), then a rule, then ONE "Filter" row. The row names what is ticked: All, the one kind, None, or "3 of 9".
- **The Filter submenu** (in place under its row on a phone): All (a tick, or a dash when some are ticked), a rule, the
  kinds as names alone in one column, a rule, then the extras that All leaves alone (a board's Locked items, a posable
  model's Position). Ticking keeps it open. It is KiCad's Selection Filter.
- **The kinds**:
  - STEP, .xbf: Parts (assemblies only), Faces, Edges, Annotations, Measurements, and Position where the model can be
    posed. Its Measure: Vertices, Edges, Faces.
  - Robot: Links, and Position. There is no menu where nothing can be driven.
  - Board: Footprints, Text, Tracks, Vias, Pads, Graphics, Zones, Rule areas, Dimensions, then Locked items, off at
    open. A click takes the most specific item; a whole net comes from the Nets tab.
  - Schematic: Symbols, Pins, Wires, Labels, Sheets, Other items.
- Every box is ticked when a file opens (but a board's Locked items), and kept across updates of that file. With
  nothing ticked nothing lights, a click clears and a box takes nothing.
- **The badge.** The tool's tile shows its filter: no badge when everything is ticked, the one kind's glyph when one
  is, Position's knobs when only Position is, else a funnel. Why: what a click will take shows on the strip, not only
  in a closed menu.
- Select tangent faces and Select tangent edges are actions of the view's menu, never a setting of the filter.

## Tools

- **One tool in hand,** and only it lit (the pressed fill, its glyph in brand blue, no tooltip). Pressing it again
  does nothing. A tool goes down when another is taken up, or with Escape, which goes back to Select.
- **Select** is every file's default, and every open starts in it: the tool in hand is never kept. A pick in a panel
  tree takes Select up before it acts. Select has no row under the strip, but on a phone (a STEP, .xbf, GLB, STL or
  3MF), while something is hidden or isolated: an eye crossed out and the count ("2 hidden"), Undo while the last hide
  can be undone (the parts come back, picked again), and Show all; then Exit isolate (Exit all isolates for several).
  Why: a phone's
  panel is a sheet over the model, so a part hidden from the bar over it comes back without opening the sheet; a
  desktop's panel says what is hidden beside the model.
- **The bar over a pick.** On a STEP or .xbf assembly, the parts Select has picked get a small bar just above them
  (below where there is no room above), following them as the camera or an Explode moves them, kept clear of the strip
  and of Quick Edit, and gone while they are off the view: Isolate (pressed while they are isolated: a press then leaves
  isolation) and Hide, nothing else: the rest stays in the view's menu. Isolate from the bar keeps the pick, so the bar
  stays. Why: the two things a person does to a part there and then, at the part, rather than in a menu they must know
  to long-press for or in a panel that covers the model on a phone (where the panel is a sheet over it). As the bar over picked ink ([Draw](#draw)) is for
  ink.
- **Measure** is the ruler.
  - On a STEP or .xbf it takes whole things, as its filter allows: a vertex within 10px of an edge's end, else the
    edge, else the face; with nothing ticked, or Shift held, a free point. A hover lights what a press would take. A
    pair reads as a CAD measure does: a distance (with ΔX ΔY ΔZ), ⟂, C-C from a hole, or ∠.
  - On a mesh (GLB, 3MF, robot) it takes two surface points, approximately, with no menu; on a GSL model too, where
    the pointer's ray meets its surface, in millimetres. On a flat view it snaps to the drawing and reads in its unit.
  - Its row is the measurements as chips, each with an X to delete it, then a rule and Clear; no row while nothing is
    measured. Measurements stay drawn under every tool, and never reach the agent or Quick Edit.
- **Explode** and **Clip** change the model and stay changed.
  - Each opens its row to the left of its button in the display column. Explode: its name, a slider, a whole percentage, Reset. Clip: an axis
    button (X, Y or Z, then Part colours and Reverse), a slider of the share cut away, a percentage, Reset. Values can
    be typed. There is no on/off switch: at 0 the effect is gone.
  - Clip's cut faces are one flat orange (#e9a451), so the section reads as a section in every file and against every
    part's colour, as a CAD program's section view draws it. Part colours, off by default, fills each part's cut in
    the part's own colour instead; a person's choice is kept with the file's view. `cad` snapshots draw the same.
  - Opening or closing these controls preserves Select, Draw or Measure and the applied effect. Reset sets the
    amount to 0 and keeps Clip's axis and settings.
  - Explode is offered only where parts can separate: a STEP assembly, or a GLB with two or more rigid parts.
- **One motion at a time.** Explode, the pose and a routine (and on a GLB or a robot, Clip) replace each other:
  setting one puts the others back at rest. None disables another's controls.
- **Undo** (⌘Z, ⇧⌘Z) walks the view's one history: ink and measurements. The camera, the selection, Display,
  Explode, Clip, hiding and the pose are not steps; each has its own way back. Draw's row has Undo and Redo buttons
  too; no other tool has them.

### Draw

Draw is the one drawing tool: ink on the model, for a note to the agent ([its mechanism](cad-renderer.md#draw)).

- **One plain button** with no chevron. It shows what it draws with (the last one used), and its tooltip names that
  and its key ("Rectangle R"). A press takes up the last tool chosen.
- **Its row** ("Annotation controls") is a single line, starting with the seven drawing tools:
  Pen, Highlighter, Line, Arrow, Rectangle, Ellipse, Text. Next come Eraser, Colour, Stroke width,
  Placement (3D only), Undo, Redo, and Clear (a bin, off with no ink). Undo and Redo are off where the history has no
  step that way, and their tooltips give their keys (⌘Z, ⇧⌘Z; Ctrl+Z, Ctrl+Y). When the controls exceed the viewer width, the row scrolls sideways. It may overlap the side controls. Why: the order a person reaches for them, as in design tools.
- **Style** is kept per kind (the Pen, the Highlighter, the shapes); every stroke starts at 2px. The Pen and the
  shapes start red (#ff2d55), the Highlighter yellow (#ffe600), which draws five times wider at 35% opacity.
- **Colour** is a grid of seven bright colours and one neutral that reads on the picture (white on a dark Background,
  near-black on a light one), then the system's colour wheel. Stroke width (1, 2, 4, 6px) shows the lines themselves.
  Every stroke is solid. Placement is On surface (the default) or On plane; a flat view has none.
- Controls that do not apply grey out and stay where they are: the Eraser greys the three style controls. Why: the
  row never jumps.
- Draw has no Select or Pan of its own: a right or middle drag is the view's, and holding Space hands the pointer to
  the view. The axis balls and the cube stay live.
- **Ink stays where it was drawn**, on the model's surface or a plane, from every angle, and across a new version of
  the file: its marks are in the scene's coordinates, so a rebuild never throws away what a person drew. **Picked ink** (under Select)
  gets a small bar just above it: Colour, Stroke width, a rule, Delete. Ink has
  no panel: it is Quick Edit's Annotation chip, whose X clears it. Under Draw, ⌘C copies the view with its ink.

## Camera, animation and Preview

**The camera** (how it is framed: [cad-renderer.md](cad-renderer.md#preview-and-the-camera)):

- A drag orbits as a turntable that goes over the top: sideways about the world's vertical, up and down about the
  view's level right, never rolled. The arrow keys and a drag across the axis balls or the cube orbit the same way. A
  click on a ball or on the cube turns the view and keeps its target and distance, landing upright.
- **The opening view** is the standard CAD isometric, from the front, right and top (along (1, −1, 1): azimuth 45°,
  elevation 35.26°): the first framing, Home, the yellow centre ball and the view cube's home corner are all it.
- **Zoom to fit** (F, ⇧1, a double-click on empty space under Select, every view's menu, the zoom menu) frames what is
  shown now (exploded or posed as it stands, hidden parts left out) at the current angle, in the room under the strip.
  **Zoom to selection** (⇧2) frames what is picked, and is off with nothing picked.
- **100%** is the model as authored, framed whole: a fixed ruler that Explode, a pose, a routine, Clip, hiding and
  isolating never move. A rebuild that changes the model's box redefines it.
- **The camera is the person's once they touch it.** Until they orbit, pan, zoom, use the axis balls or the cube or look at a face, a
  rebuild that changes the model's box fits again (eased, as F is). Once touched, a rebuild keeps the camera exactly,
  and a fit hands it back. Why: as in desktop CAD, the view never jumps away from where the person put it.
- Projection is Orthographic unless the person picks Perspective. A Display change never refits and never touches the
  pose, the selection or what is hidden.

**Preview** presents the model as it will be seen: the picture alone, rendered at its best.

- **Where**: the play triangle in the navbar. It is not a tool: pressing it
  leaves the tool in hand. Every 3D file offers it, and so does a KiCad board; a drawing and a schematic do not.
- **Entering** covers the view at once with "Preparing preview…" (the one loading indicator, on Preview's backdrop),
  which lifts once the picture has settled: after at least 700ms, and by 6s at the latest.
- **It hides** the navbar, the strip and its row, the corner, Quick Edit, the update line and the
  panel (kept as it was, out of sight). Leaving brings them back as they were. **Its bar** stands in the navbar's place
  at its height, transparent: no surface, blur or rule, so the picture runs under it to the view's top edge, as a
  presentation does. Its ink is the backdrop's and its hover a wash of that ink, so it reads on any backdrop: the
  file's name at the left, as the navbar's; Display (the cube for Preview's settings)
  and Exit preview (X) at the right; tooltips below.
- **The bar comes and goes** with the playbar: up on entry, hidden after 2s without pointer movement over the view
  (`PREVIEW_IDLE_MS`) or at once when the pointer leaves, back on a move, a tap or keyboard focus. It stays while
  hovered or focused, or while one of its menus or the Settings card is open. On a phone a tap shows it for 2s.
- **Its colours** are the backdrop's: the bar, the playbar and the cover take the light or dark of Preview's backdrop,
  never the app's theme. The Settings card keeps the app's theme. The backdrop's defaults
  are the model area's cool greys ([Display modes](render-mode.md#rendering-costs-and-camera-behavior)), so Preview
  reads as the same app, only presented.
- **Its own view**: the model as authored (the opening pose; nothing hidden, isolated, picked, measured, exploded or
  clipped), fitted at the default angle and still, through its own perspective camera. Leaving (Exit preview, Escape,
  or another file) discards it, and the working view is as it was. The tools' and the board's keys do nothing in it.
- **The Settings card** uses `SettingsCard`, titled "Settings", docked under Preview's bar at the right
  and closed on every entry. Its sections, parted by hairlines: Orbit (a switch on its heading, off on every entry,
  with Speed while on); a GSL model's Detail; Part colours (Source, then a colour or the palette; none on a board); Lighting (Quality,
  Exposure, Rotation, Softbox, Fill); Background (Colour, Opacity); Floor (a switch on its heading, on by default at
  the model's lowest point, with Colour, Opacity, Placement, Finish). Its Reset takes back only Preview's own changes.
- **The playbar**, for a file with routines, is one row under the model on the strip's surface, as Quick Edit's bar
  is in the tools view: the routines (where there are two or more),
  Play/Pause, the scrubber and a Playback settings menu (Speed, Loop). It plays Preview's own routine; in the tools
  view a routine plays only from its tab ([Animation](#animation)), one motion at a time ([Tools](#tools)).
- **A board's Preview** draws the whole board in 3D with the default Display, whatever the Layers tab shows: its parts
  (but missing models), with no highlight, isolation, ink or measurements.

## Settings memory

The server keeps Background and Language across viewers. Each viewer keeps its own tab and file state
(the web page in sessionStorage, the CAD app in memory).

- **Tab-wide**: the appearance (System, Light or Dark; a new tab follows the system), the home's layout and the tool stack's layout.
- **Per file**, by its path and its view: the panel's open state, width and tab; Style and Projection; the
  camera; Explode and Clip; the pose; hidden and isolated parts and the tree's folds; a board's layers, side, mode and
  3D projection; Preview's settings; Speed and Loop.
- A reload brings back the file on screen. The page keeps the views of up to 32 files it has left, in memory, and
  gives one back when its file is shown again. A file not yet shown opens fitted, at the defaults.
- **Never kept**: the tool in hand (every open starts in Select), the selection, measurements, ink, an open card, menu
  or peek, the phone's sheet, Orbit, and where a routine was.
- **The person's own settings** (the language, the telemetry switch, the What's new already seen, the Background,
  Navigation and Show grid, whether the navbar shows Donate and Discord) are the host's, kept in `settings.json` in the
  state folder and the same everywhere. Settings alone changes them; a file's view
  settings are never there. The theme is the tab's (above), and
  Settings' Theme changes it.

## Keyboard

Keys belong to one viewer: the one with the focus, or the one last pressed in; a field being typed in keeps its own.
A file shown in a page of its own takes the keyboard where nothing else has it, so its keys work without a click.

- **Single keys** need no ⌘, Ctrl or Alt, do not repeat, and never fire in a text field or in Preview: V Select,
  M Measure, F Zoom to fit, and Draw's tools, each taking Draw up with that tool: P Pen, ⇧P Highlighter, E Eraser,
  L Line, ⇧L Arrow, R Rectangle, O Ellipse, T Text.
- **Zoom**: + (or =) in and − out, by half again (also with ⌘ or Ctrl, which then zoom the view, not the page); ⇧1
  fit, ⇧2 the selection, ⇧0 100%. These repeat.
- **The arrow keys** orbit the viewer that has the focus or the pointer; never in Preview, a text field or a tree row,
  or with ⌘, Ctrl or Alt held.
- **The panel**: ⌘\ (Ctrl+\) shows or hides it, and pins a peek. "/" opens it on its search (a peek searches where it
  is). On a phone ⌘\ opens and shuts the sheet, and "/" does nothing. Neither works in Preview. Tabs, tree rows and
  the grip keep the keys in [Keyboard focus](design-system.md#keyboard-focus).
- **⌘C** (Ctrl+C) copies the view with its ink as a picture under Draw, else the selection's references; never while
  text is selected or a field has the focus. **⌘Z, ⇧⌘Z** (Ctrl+Z, Ctrl+Y) undo and redo ink and measurements.
  **Delete** or Backspace deletes picked ink and measurements.
- **The axis balls** are buttons in the Tab order Home, X, Y, Z, −X, −Y, −Z, each named by the view it turns to
  ("Jump to right view"); Enter or Space presses one, and the focused ball is lit as under the pointer.
- **A board**, while it has the keyboard: ⌘H (Ctrl+H) cycles Others, 3 switches 2D and 3D, ⇧F flips the board.
- **Escape** undoes the innermost thing first: an open menu or dropdown, the panel's
  search or its peek, a failed update's card; then Preview; then the view's own steps, one a press and in the same order in every view: picked
  ink, a box being drawn or a measurement under way, the tool in hand going back to Select (its effect kept), the
  measurements picked, then the selection, then (in a view that isolates) the isolation. Why: Escape leaves the tool first, as in design tools, and the
  selection, which feeds Quick Edit's chips, survives it. The pinned panel never closes on Escape. Quick Edit's note has its own Enter and Escape ([Quick Edit](#quick-edit)).

## Tooltips and feedback

- Every hint is the one `TooltipHint` ([Tooltips](design-system.md#tooltips)); below is which controls have one.
- **Which side**: above the strip's tools and Quick Edit's buttons; below Draw's row, the effects' Resets,
  the navbar's logo, Discord, Feedback, Settings and Preview, and Preview's bar; to the right of the panel toggle and left of zoom and the display column.
- **No hint** where the control says what it is: Back, Forward, the name, the ⋯, Donate, the X on
  a chip, a card or a navbar button,
  Play/Pause, the scrubber, the Playback menu, Clip's axis, Colour, Clear, and buttons with words. Exit preview is the
  one X with a hint. A finger never raises a hint, and the navbar's logo and ⋯ have none on a phone.
- **The hover tip** names what a press would pick. Every picking view's frame owns one (`HoverTip.jsx`): under Select,
  after a 450ms rest, a small tip near where the pointer stopped gives the thing's name and a short kind. It goes on
  leaving, on a press or when Select is put down, and takes no pointer. The panel never shows a pick's details.
- **Feedback is quiet.** Copy and the other clipboard actions work silently, their button showing a tick for a moment.
- **One toast**: Export. "Preparing part.step…" with a spinner while it runs, at the top right under the navbar, gone
  when the browser's download starts; or the error and its one-line reason, kept until dismissed.
- **What's new** is the one dialog the viewer opens by itself: once after a release with notes, never on a first run,
  a loading page or under a host's notice. It has one button, Got it
  ([Dialogs and sheets](design-system.md#dialogs-and-sheets)).

## Naming the page

- What a person reads says "browser" for the browser (Open in ▸ Browser, the CAD app's Open in browser) and "the
  viewer" or "this page" for the page, in every locale. The page has no other name.
- Developer docs and the skills call it the viewer too, and its command is `cad viewer`. Where a reader has no context
  (a file read on its own, a package's description), it is "the text-to-cad viewer".
- The skills say what a person can do in the viewer, never where its controls are or how they look: that is this
  document's alone.

## Not done this way

- **A board's Side and Mode in the Layers tab.** The corner groups them with Style, while Layers controls individual layers.
- **Tools other than zoom in the "100%" menu.** A zoom menu that does other things is a surprise.
- **+/− buttons in the corner.** The zoom menu and its keys already do their work.
- **A Home button of the corner's own.** Zoom to fit already frames the model; Home is the yellow
  centre ball of the axis gizmo or the home corner of the cube.
- **Search as a row above the tabs.** Tabs mean nothing while searching, and a second row pushes the list down.
- **A loading animation.** The animated 3D mark looked dated, cost time, and said nothing the step line does not.
- **Icons on status screens.** The words carry the state; an icon on an empty page is noise.
- **A dimmed Quick Edit at rest.** A bar that fades at rest reads as off.
- **Autoplay for routines.** Settings last a session, so a switch to play on open saved nothing.
- **A scrim behind the phone's panel sheet.** The view stays readable beside the sheet, and a tap on it closes it.
- **A panel that pushes the model.** Every toggle moved the model, and every overlay needed its own sum to stay on the
  view's centre. The panel floats, as Fusion's Browser does.
- **A fit framed right of an open panel.** The same model framed differently with the panel open or shut, and a fit
  pushed by the sidebar. A fit is centred on the whole view, the panel open or not.
- **A panel with no surface, its rows drawn on the picture.** Tried, with a halo round the text: it read as outlined
  text over geometry. The frosted surface reads in both themes over any model.
- **A frosted navbar, strip and Quick Edit, the model running under the navbar.** Tried: thin glass over a busy model
  read as washed out, and the bars lost their edge. They keep their solid surfaces; only the panel, which covers the
  most model, is frosted, and as dense as the navbar beside it.
- **Tabs that do not fit behind a ⋯.** The hidden tabs were out of sight, and the ⋯ with its dot read as the file's
  menu. The row scrolls sideways under a fade instead.
- **A surface under Preview's bar.** A frosted bar cut a band off the top of the picture Preview presents; the bar
  is the backdrop's ink alone, and goes with the pointer.
- **A Motion tab beside Joints, and a Reset on the transport.** One subject is one tab, with one Reset.
- **Pencil and Shapes as two tools.** Draw is the one drawing tool, and its row holds them all.
