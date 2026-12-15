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
| **Navbar**, floating over the picture's top | Left: the logo (the way home), the panel toggle, Back and Forward (the CAD app), the project's name, the file's name and its ⋯. Right: a put-away alert, Donate and Discord, Feedback, the account (a hosted service's), the Settings cog, Preview, the host's actions (the "Not live" mark), the update button. On a phone the ⋯ moves to the right end and holds Preview, Feedback, Settings, Discord and Donate too | Tools, a switch for one file type, the camera, a list of documents, how the picture is drawn | One bar, the same over every file and the home, so each control is where the person last found it |
| **Panel**, over the picture's left edge | Over a file: its structure (Model, Links, Parts, Nets, Layers), then what the file declares (Params, Joints, Animation), and one search over its trees. Over the home: its places | Tools, how the picture is drawn, what is selected; over a file, other documents; the app's links and settings (the navbar's) | It is where the page on screen is read: a file's structure and its own settings, the home's places. One panel on both pages: over a file it floats, so opening it moves nothing, and a fit frames the model as if it were shut; on the home it leaves the rest of the view to the place |
| **Tool strip**, top centre of the view | The file's own tools, and under it the row of the tool in hand | View controls (Preview, how the picture is drawn, zoom), a tool the file cannot use | Tools are used most, so they stay in reach, in the same place and order in every file |
| **The corner**, top right of the view | Camera navigation only: a 3D view's axis balls (their yellow centre ball Home) or view cube, the person's choice, on a desktop; one "100%" zoom menu on a flat view | How the picture is drawn, tools, +/− buttons | The corner is where the picture is looked at from. A setting or a tool there would mix moving the camera with changing the picture |
| **The display column**, mid-height at the view's right edge | How this file is drawn: a 3D file's Style, Projection and its effects (Clip, Explode); a GSL model's Detail, Projection and Clip; a board's Side and Style | Editing tools, a camera reset, the person's own settings (Settings') | One place, at the same edge for every file type, so a person changes how the model looks while the tool in hand stays in reach |
| **Settings**, a large dialog over the page | The person's own settings, the same in every file and view: Appearance (Theme, Background, Navigation, Show grid), Language, Privacy, Community (Donate and Discord), Updates, About | A file's own settings, actions, a way to another page | One place for what follows the person; a dialog because it is visited rarely and holds more than a menu can |
| **Quick Edit**, bottom centre | The note to the agent, what it carries (picks, ink) as chips, and Copy, Queue, Send | Settings, tools | Always there, so it is where the eye left it. The bottom of the view is its alone |
| **Preview**, the whole view | The model presented: its own bar (the name, Settings, Exit), its Settings card, its playbar | Tools, the panel, the corner, Quick Edit | A mode of the whole view, not a setting of it: the picture alone, as it will be seen |

These reasons decide the cases the table does not:

- **How the file is drawn lives in one place for every file type**: the display column, at the middle of the view's
  right edge. A model's style, projection and effects, and a board's side and style, are its buttons. What follows the
  person everywhere (the Background, the Navigation, Show grid) is Settings', so the column holds only that file's; a
  drawing and a schematic, which have nothing of their own, have no column.
- **The corner is only for navigating the camera.** Its zoom menu holds zoom commands and nothing else. Zoom to fit is
  already F, a double-click on empty space and an item of every menu, so there are no +/−. The axis balls' Home, their
  yellow centre ball, turns the camera as the other balls do, so it is the gizmo's own, not a button of the corner's.
  On a phone, gestures navigate and a 3D view's corner is empty.
- **The panel is for reading the file and setting what it declares.** Parameters, joints and routines are the file's
  own, so they are tabs after its structure. A board's layers and their display are the file's layers, changed now and
  then, so they are the Layers tab's, as in KiCad's Appearance panel.
- **A board's Side and Style** sit together in the display column. The Layers tab holds individual layers and their visibility.
- **Select, Draw and Measure** share the strip across the formats that support them.
- **What is selected is read in Quick Edit's chips,** never in a panel pane: the panel's lists are the hierarchy.
- **The panel is the document's own.** Moving to another document is the navbar's (the project's name), the keys' (`[`
  and `]`, ⌘K) and the search's, never a tab beside the model. Why: a list of other documents leading the panel hid the
  model's own tree, which is what the panel is for.
- **What is the app's, not a file's or a place's, is the navbar's**: the links out (Donate, Discord), the account and
  the person's settings (the cog), at its right, the same over every file and the home ([The navbar](#the-navbar)).
  Nothing of the app's is in the panel.
- **The browser's tabs are the viewer's tabs.** There are no document tabs in the page: wherever a document or a project
  is named, opening it in a new tab is laid out plainly (a real link, Open in new tab, ⌘Enter).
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
left edge, and the chrome that floats over the picture. The home is the navbar over the library: its places in the same
panel at the left ([The panel](#the-panel)), and the place on screen. A file's panel, and a phone's sheet, are the
frosted surface ([The frosted surface](design-system.md#the-frosted-surface)).

- `FileViewer.tsx` owns the navbar and its menus. `ViewFrame.jsx`, the one frame every renderer mounts (2D or 3D), owns
  everything in the view: the panel, the strip and the row under it, the update line, the corner, the display column,
  Quick Edit and Preview's chrome. A renderer brings its canvas, tools, tool rows, tabs and document state, and the
  frame never looks inside a format ([cad-renderer.md](cad-renderer.md#kit)).
- A pick or a tool never opens the panel, and never closes the pinned panel.
- The navbar is always there, over a file and over the home, in every host. Only Preview (which draws its own bar) and
  a compact view are without it: a compact view (a small inline view) draws the model alone, with
  no navbar, panel, tools, corner or Quick Edit.
- Menus, tooltips and dialogs stand over the view controls ([Layering](design-system.md#layering)).

### The navbar

- One row, the control's height plus 12px (40px; 48px on a phone), the strip's height, on `bg-sidebar` with a rule
  under it, the same over every file and the home (`ViewerNavbar.jsx`, `navbarRow.js`).
- It is there from the first paint: the web page draws a static bar before its script runs, then `StartingView.tsx`
  draws the real frame, logo, toggle and name included; for the home, its sidebar too, open or shut and as wide as the
  tab kept it, with placeholder rows. Why: nothing appears or moves as the app takes over.
- **Left**, 4px apart (a phone's 8px): the logo; the panel toggle (over a file that has a panel, and over the home); Back and
  Forward where the host keeps the view's history (the CAD app; desktop only, disabled with nowhere to go); for a
  document in a project, the project's name and a slash, muted, which goes to that project's page on the home, at the
  folder the document is in (Figma's location before a file's name); the file's name (plain text, no glyph, no menu of
  its own); its ⋯ (on a phone, at the row's right end). Apart from the toggle (the strip's tile), they have no fill at rest, the accent fill on hover and
  while their menu is open; the name and the ⋯ have no tooltip, since each says what it is. The Tab key moves through
  them in that order.
- **The logo comes first.** Why: it is the way home, and a way somewhere stands in the same place on every page. The
  toggle is there only where the page has a panel, so first it would move the logo on every page that has none.
- **The logo is the way home**, wherever the host has a home: over a document, over one still loading or that failed
  to open, and over the home itself, where it goes to Recents. It is a real link where the host gives the home an
  address (the web page): a plain click goes home in this view, and ⌘ or Ctrl and a click, a middle click or the
  link's own menu open the home in a new tab. Elsewhere (the CAD app) it is a button. Its hint says "Home" (none on a
  phone). It opens no menu. Why: the mark in a page's corner is where people press to go home, and a menu there hid
  the way behind a second press.
- **A host with no home** (a view that shows one file alone, as the CAD app's file handler does): there the logo opens
  [Settings](#settings) itself, its hint "Settings".
- **The project's name** is a real link where the host gives the project's page an address (the web page): a plain
  click shows it in this view, and ⌘ or Ctrl and a click, a middle click or the link's own menu open it in a new tab. It
  truncates as the row narrows down to 80px; under that, and always on a phone, it is a control-sized folder tile named
  by the project (its name in a hint), so the way to the project is never lost, and the file's name keeps its width.
- **The file's name gives way next**: where the row is still short, it truncates, down to nothing on the narrowest
  phone, never a control at the right (a put-away alert's icon, the Settings cog, Preview, the ⋯ on a phone, the
  update button), which keep their room at every width from 320px. Why: the name is in the page's title too, and a control
  that cannot be pressed is lost.
- **A model's file reads without its `.xbf`** wherever a file's name is a label (`fileLabel`, `lib/fileLabel.ts`): the
  navbar, the page's title, Preview's bar, the home's cards and rows, the search's rows and what names them ("Open
  bracket", "Back to bracket"); every other file keeps its whole name ("bracket.step"). Where two names in one list
  would then read alike ("bracket" beside "bracket.xbf"), both keep their whole names. A path, a link, a download's
  name, what is copied and what an agent reads keep the real name, and a search still matches it. Why: the model is
  what the person works on, and `.xbf` is a format they need not know.
- **Right**, left to right: the file's own actions, only where it has some (a put-away alert's icon: red for an
  error, amber for a warning; a file's first, then a failed update's); Donate and Discord; Feedback, where the host
  takes reports; the account, where the host has one (below); the Settings cog; Preview; the host's actions (the "Not live" mark,
  below); then, outermost, the update button while it shows. Over the home: the home's own controls (the search and
  Import), a failed update's put-away icon, Donate, Discord, Feedback, the account, Settings, the host's actions, then the update button. Why: what
  the file says comes first, nearest the file's name; then what is always there and the same everywhere (the
  community's and the person's); then the view's; then the host's, at the edge. They are one row: each the control
  tall (28px; 36px on a phone; Discord the icon buttons' square, Donate as tall with its words; the update button its
  own 24px), and 4px apart, with 8px padding at the row's sides, every pair alike, with no margin round a group
  (`lib/navbarRow.js`). So the update button is always the navbar's top-right corner.
- **On a phone** the row keeps the logo, the toggle and the name (cut short with an ellipsis) at its left, and at its
  right the file's own actions, the account, the host's, then one ⋯ ("More"), the row's last control but the update
  button, which keeps the corner while it shows. The ⋯ holds first the view's Preview (where the view has it, with
  its play triangle; it opens Preview, which is no on/off state to show), then a rule,
  the file's ⋯ moved there, its file actions as on a desktop, then a rule, then Feedback, Settings, Discord and Donate,
  each a row with its icon (over the home, those rows alone). Discord and Donate are rows there even where the person
  put their buttons away in Settings, which only clears the row. Settings' key opens Settings from there too. The
  row's controls are 8px apart, each with 44px square to press (Apple's least target), invisibly, centred on its
  36px tile. Why: a phone's row has room for the name, not for five more buttons; one ⋯ at
  the edge, as Material's top app bar and Apple's toolbars keep it, holds what does not fit, and two ⋯ side by side
  would read as one.
- **"Not live"** (`NotLiveMark.jsx`): while the page does not hear its backend (the web page's socket lost), the
  words "Not live" in the row's muted text, among the host's actions, over a file and over the home; no icon, no
  colour, nothing to press, and a hint that says changes to files show again once CAD is back. It goes by itself when
  the socket is back, and the page catches up on what changed meanwhile. Everything on screen stays and keeps working.
  Why: the page reads and draws files itself, so a backend gone takes nothing off screen; the navbar is the one bar
  over every page, so the mark is where a person finds it again, and never over the model. An update's restart is the
  update button's to say: no mark meanwhile.
- **The update button** (`@cad/ui/update`), over every file and over the home, always the navbar's rightmost control:
  a 24px brand-blue icon and nothing else, in one look, automatic updates on or off; none where cad cannot
  update itself, and none on a shared file's page (cad.fun), which no cad serves. While a global install of cad is
  behind a newer release of its own major, as 0.11.1 had it, a download arrow, its tooltip "Update": a click updates cad in place and restarts onto it in one step, the icon a ring that fills
  a stage at a time (asked, the update underway, the server gone while it restarts), each step eased, then a spinner.
  The page then reloads into the new release once nothing on it is unsaved, and nothing opens: one click, no popover, no prompt. An
  automatic update underway shows the same. The button changes by itself as the engine says its update changed (its
  events, which a hidden web page hears again as it is shown), and the page asks nothing for it. Why: it is the one thing the chrome
  asks a person to act on, so it is always in the same corner; cad updates when the person asks, or by
  itself once no page of the viewer is in view and no `cad` command runs, never by how busy the server is: a page
  in view holds an automatic update off (it waits, the button still offering it), a hidden one does not, and a
  click updates at once. The CAD app shows no button. A failed update, automatic or
  not, is the viewer's alert card, the one every error is said in ([the alert card](#loading-and-status-screens)), and
  the button shows as it is offered; the card's Try again is its click. Why: automatic updates fail on some
  computers, and this is where the person learns why and what to do; nothing is blocked, and an error looks like every
  other error.
- The first glyph is always the logo's drawn mark, 16px in, on the page's gutter and the panel's 16px line (the row's
  8px, the tile's 6px and the artwork's 2px). The toggle follows 4px after it, its icon 46px in, off the panel's line.
  Why: the line is held by the mark, the one glyph on every page; an offset to bring the toggle onto it would move the
  logo.
- The panel toggle is a 28px tile with the sidebar glyph, the same neutral button open or shut (`aria-expanded` says
  which; the panel beside the model already shows it). Its tooltip, "Show panel" or "Hide panel" with ⌘\, opens to its
  right and hides while the panel peeks. Over the home it is the same tile, for the home's sidebar.
- Preview is a control-sized play triangle (28px, or 36px on a phone; [Icons](design-system.md#icons)), muted at rest,
  its tooltip below (none on a phone), where the view has a Preview (a 3D file, a GSL model, a board). Entering
  Preview replaces the navbar with Preview's own bar, transparent over the picture.
- **The Settings cog** (`navigation/SettingsButton.jsx`), over every file and the home, in both hosts, also while a
  file loads or after it failed: a control-sized tile with the cog glyph, muted at rest, in the accent fill while
  [Settings](#settings) is open, its tooltip "Settings" and its key below (⌘, or Ctrl+,; none on a phone). Why: a
  person looks for their settings at a page's top-right, and one way in is one place to learn. A file's view settings
  are never there, and neither is a way to another page: the logo goes home, and the search is a key and a
  document's ⋯.
- **Donate and Discord** (`navigation/CommunityButtons.jsx`), after the file's own actions, over every file and the
  home, each where the host links to it (`links.donate`, `links.discord`) and the person has not hidden it. Both are
  shown by default; a press opens the link the host's way.
  - **Donate** is a button the control tall in the viewer's one brand fill, the update button's blue, its glyph (a mug
    with a heart) and "Donate". With the update button showing too, Donate stays here and the update stays outermost:
    a worded blue button among the controls, and the one blue icon in the corner.
  - **Discord** is an icon the control square, its hint "Discord", filled in Discord's blurple under a white glyph.
  - **Neither has an X**: Settings' Community hides either. Why: one place to hide them, and no small target beside a
    link a person meant to press.
  - The choices are the person's, kept in `settings.json` and the same in every view and both apps. Why: the project
    lives on its community and its donors; a person who does not want to be asked says so once. A phone's navbar
    has neither ([A phone](#a-phone)).
- **The account**, just before the Settings cog, where the host's pages are a service's that a person signs in to
  (`ViewerHost.account`; `file-viewer/AccountMenu.jsx`): a round mark of the account's first letter in the cog's
  tile, its hint who it is (none on a phone). Its menu opens under it, at the row's end: who is signed in (the name,
  the username and the email, each where the host gives it), what the account used this month against what its plan allows (machine time and storage, each a
  line and a thin bar, drawn as a warning from 90%), then the account's page and Sign out. A sign-out that fails says
  so in the menu, which stays open. Why beside Settings: who is signed in, like Settings, is the person's and not a
  file's, the same on the home and over a document.
- **The ⋯ file menu**, from the document itself outwards: Copy path, Copy link; where it opens: Open in new tab (from
  an app's frame, Open in browser, left out where Open in's Browser already is it), Open in ▸ (Browser, the file
  manager, the source's apps, each export's apps, then Default app unless the host says the OS's own handler is not
  offered for the source: never for a script or a KiCad file); what is made of it: the host's items, Export ▸, and on
  a shared file document's page (cad.fun) alone Download files, the share's zip of the file and its assets, which
  anyone with the link may download (on a page cad serves the files are the person's own, and a shared model's, an
  `.xbf`'s or a STEP's share holds its file alone, which Export offers, so it is never there); last,
  after a rule, other documents and its project: Search documents with ⌘K (Ctrl+K) at the right (where the host has a
  library), then Previous in project and Next in project with `[` and `]` at the right (a folder of more than one
  document; each off at its end), or, for a document in no project, Import its folder as a project
  (the desktop's chooser opening at its folder, so the person picks the level). Each only where the host can do it. Apps
  are looked up as the menu opens.
- **Moving between documents** is the navbar's and the keys', never a tab in the panel: the project's name goes to its
  page on the home, at the document's folder; `[` and `]` step through the documents of that folder, in the order its page
  lists them (passing a file no page opens), stopping at its ends; and the search (⌘K) reaches the whole project and every document the library knows
  ([Search](#search)). The order is the one the folder's page listed as the person came to its documents (the page they
  opened one from, else the folder as first read), held while they stay among them, until they go home or to a
  document of another folder. Why: a tab of documents pushes the model's own tree aside on every document of a project, to
  offer what a key or the search does without taking room; and the documents beside one are those of its folder, as
  a file manager's are. Why held: opening a document moves it to the front under Last activity, the default order, so
  an order taken again at each step put the one just opened first, and the keys went back and forth between two
  documents.

#### Search

- One search of documents (`search/DocumentSearch.tsx`), over a document and over the home:
  ⌘K (Ctrl+K off a Mac) from anywhere but Preview, a text field too, or Search documents in a document's ⋯. Escape, a
  press outside or a pick closes it, and the focus goes back where it was. It never opens over another dialog.
- A card near the top of the page, about 560px wide, on the popups' surface, nothing dimmed behind it; on a phone a
  sheet the width of the view under the navbar, as the panel's is. Its input has the keyboard; under it the results; on
  a desktop a line of the keys (Move, Open, Open in new tab where the host can, Close).
- It reads the library as it opens. With nothing typed it lists the documents of the folder the document on screen is
  in (the latest documents on the home or for a standalone one); a folder's files that no page opens are its page's,
  never the search's. Typed words ask the host, once typing rests, for every file of the
  document's project, from its root, whose path holds them all, "In <project>"; then the library's other documents
  that hold them in a name or a path, "Other projects"; at most 50 rows and a line saying how many more there are.
  Why: the project on screen is searched whole, every level of it, which nothing else on screen does; other projects
  are reached through what the library knows of them, so one search never walks every project.
- A row: the document's picture (the kind's glyph until it loads, and where it has none), its name, and at its right its
  format in the project on screen ("Part" or "Assembly" for an `.xbf` file, "XBF", its format, where its parts are not
  known, as on a card), else its project's name, a dash for one in none. The document on screen's row is marked and opens
  nothing. While it reads, placeholder rows; a read that fails or finds nothing says so.
- Up and Down move, Home and End go to the ends, Enter opens the row here and ⌘Enter (Ctrl+Enter) in a new tab; typing
  always goes to the input. A click opens a row here; where the host gives a document an address the row is a real
  link (a modified click is the browser's), and the row under the pointer or the keys shows a small Open in new tab
  button at its right end.

#### Projects

- A folder becomes a project only when a person or an agent opens it as one: a folder imported on the home (the
  navbar's Import, or the "+" by Projects in the sidebar), a standalone document's Import its folder as a project, or
  `cad viewer <folder>`. Nothing else makes one: a run never does, and nothing is written to the folder. Removing one
  forgets it, and nothing on disk changes.
- **A project is its folder, linked.** Its page lists what is in the folder now, so a file another tool drops in
  appears, and one deleted in the file manager goes; nothing is recorded of a project but where its folder is. Why: the
  folder is what the person keeps their work in, and a second list of it would only fall behind.
- A document is in the nearest project above it: a file by its path as reached (a file in a linked folder inside a
  project's is that project's, as one stored there is), a model by its `.xbf`. A folder opened inside a
  project is that project (they do not nest by accident). Every other document is standalone.
- Nothing browses the disk outside a project: a document is picked up by a `cad` command or by Import.
- **A project has a page of its own on the home**, and a row in its sidebar. Why: a project is a place a person goes
  to, as a folder is; sections of one long page had to be scrolled past, and showed eight of each.
- **No document tabs in the viewer.** The browser already has tabs, so every document and every project opens in one:
  its card or row is a real link, and its ⋯ has Open in new tab ([The home](#the-home)). Why: a second strip of tabs
  inside a tab is two places to look for the same document.

#### The home

- The same navbar: the logo (which goes to Recents), the sidebar's toggle, and at the right the search and Import,
  where the host has a chooser, then Donate, Discord, the account, the Settings cog and the host's actions at the
  row's end ([The navbar](#the-navbar)). No ⋯, and no "Home" after the toggle: the place's title says where the person is, and
  the logo is the way home, so a name there said it twice. The search narrows the place on screen.
- **Import is the system's own chooser.** Where one chooser takes a file or a folder (a Mac's open panel), Import is
  one button that opens it, with no chevron and no menu: a folder chosen is opened as a project, a file is shown.
  Where the system has no such chooser (Windows' and Linux's take a file or a folder, never both), Import is a menu of
  File… and Folder…. The "+" by Projects is the folder chooser everywhere. Why: it is how VS Code does it, "Open…" for
  both on a Mac and "Open File…" and "Open Folder…" elsewhere; a menu in front of a chooser that takes either was a
  choice the system's own dialog already offers.
- **One place at a time** (`library/ModelLibrary.tsx`, the `.cad-library` rules): Recents (the default: every document
  opened lately, across projects), Starred, or one folder of a project. Why: each is a question a person asks ("what
  was I on?", "what is in this folder?"), and one list answers one question. A document in no project is found in
  Recents (and Starred, starred) and by the search, as in Drive's file browser, which has no place of files in no
  folder: a place of them was one more row for a question nobody asks.
- **The sidebar** lists the places (`library/LibraryPlaces.jsx`) and behaves as the viewer's panel does, because it is
  that panel over another page (`library/LibrarySidebar.jsx`, on `file-viewer/panelFrame.jsx` and `PanelSurface.jsx`):
  pinned it pushes the place, collapsed it leaves nothing, it peeks from its toggle, ⌘\ shows and hides it, its grip
  sets its width, and on a phone it is a sheet ([The panel](#the-panel)). Its rows are the panel's rows on the panel's
  16px inset, in the home's body size, not the panel's step: it is a page's navigation, as Figma's and Drive's
  sidebars are their body size. Why: one sidebar to learn, not two that look alike and differ.
  - Recents; Starred (lucide's star); "Projects", with a "+" that opens the system's folder chooser (where the host
    has a chooser; on a Mac too, where Import is one button: a "+" by Projects makes a project), over one row a
    project (its folder glyph and name, the latest activity first; one whose folder is gone muted). No
    row has a count, as Figma's and Drive's sidebars have none: a count is a number nobody acts on, and a project's
    would read every folder of it on every read of the sidebar.
  - The place on screen is marked as an open tab is (the accent fill, medium weight) and said (`aria-current`), a
    project's whichever of its folders is on screen; pressed there, it goes to the project's top. Up and Down move
    between the rows, Home and End to the first and the last.
  - Every row is always there, so the list keeps its shape: Starred with nothing starred is there too, and its page
    says how a file gets there.
- **A flat home** (`CadViewer`'s `library`, a `LibraryOptions` with `flat`), for a host whose documents are in no
  folders (a service's account): one place, Models (a box), every document its Recents' read lists, with no Starred,
  no projects and no star. Its documents' ⋯ add the host's own actions (`actions`, a destructive one after a
  separator, one past undoing asked first in a dialog that says what goes), its cards a word of their state at the
  host (`note`: Shared), and the home with nothing in it is the host's welcome (`welcome`) alone, with no title row
  and no search over it. Why: the same home, by
  configuration, not a second one.
- **The place** fills the rest, on the page's colour, padded by the panel's inset (16px) on all four sides, at every
  width and on a phone, its blocks (the head, the folders, the cards, a line) 16px apart. Why: the
  navbar's logo, the sidebar's rows and the place then stand on one 16px line, and a box padded alike across and down
  reads as meant; the 24px gutters and 20px top it had were on no scale.
- **Its head is one row**, the control tall, as Figma's file browser heads a place:
  - **At its left**, the place's title, the page's `h1`, a step over the body at medium weight
    ([the type scale](design-system.md#the-type-scale)): "Recents", "Starred", a project's name or its path; on a
    project's page its ⋯ after it. Why: the title says where the person is, the one larger text on the page, as
    Figma's "Recents" is.
  - **At its right**, "Back to <name>" where there is one, then Sort, then grid or list, each centred vertically on
    the title (their centres within a pixel of its). Sort and the layout are there wherever the place lists anything
    (and while it is read, and over a search that finds nothing); with nothing to list (an empty folder, nothing
    starred, the welcome) they are not, as there is nothing to order or lay out. The content starts 16px under the
    row.
  - **One row at every width.** On a phone the row does not wrap: the title (or the path) is the first to give way,
    and where the controls still do not fit Sort shows its glyph alone, keeping its accessible name ("Sort by Last
    activity") and its menu.
  - **The way back is its glyph alone where its name has no room.** Where "Back to <name>" would leave the title less
    than ten heading-sized characters (measured from what is drawn, not a breakpoint: a long name goes sooner), it is the
    back arrow the navbar's Back draws, a control wide, in the same outline button, keeping its accessible name ("Back
    to <name>"), its press and Escape; on a wide screen it is its name and its Esc hint. Why: a name cut to "Bac…" reads
    as broken, a label that is whole or a glyph that says what it is does not, and Sort already gives up its name the
    same way.
  - **Sort** is one control: a ghost button, its sort glyph, the sort's name and a chevron, its menu the four orders
    with the chosen one ticked, each an order of a column the list shows: Last activity (the default: the later of
    when a page last opened the file and when it last changed, which is what a card's line says); Name; Last viewed;
    Last edited. A file with no such time comes last. No "Sort" label stands beside it: as a label flush against the
    button, the button's fill ran into it. Sort and the layout are the tab's ([Settings memory](#settings-memory)); a
    kept order that no longer exists (Kind) reads as Last activity.
- **A project's title is the folder's path**: its folder glyph, then the project's name and each folder down to the
  one on screen (`gearbox / housing / v3`), every part at the title's size, as Drive's and Dropbox's paths are: each
  part but the last a link back up to its folder, regular and muted, the slashes regular and muted, and the last the
  folder on screen, medium in the foreground; then its ⋯: Open in new tab (this folder), Copy path, Reveal (this folder), then
  Remove from CAD (the project), which says nothing on disk changed and goes to Recents. Nothing beside the name says
  where the folder is on disk: Copy path and Reveal do, as Figma's and Drive's titles say none. A path too long for
  the row gives way from its start: its earliest folders fold into one "…" crumb before the rest (`… / v3`), as few as
  make it fit, and only when even that is too long does the folder's own name truncate, so the folder on screen is the
  last to go. The "…" is a button, "Parent folders", whose menu lists the folded folders, the project first, each going
  to that folder. Why: a path cut to a bare "/" before its last folder says nothing about where it is, and a "…" that
  opens what it hides is how Drive and Finder do it; it is the way a file browser says where you are, and the one way
  back up, with no Back button of its own.
- **A document is its file, one card.** Every row is a file: a model's document is its `.xbf` (every model has one:
  `<name>.xbf` beside its script, or the path `@xbf("arm.xbf")` gives it; a shape's handed over too), and its id is
  that file's: one file, one row, one card, in Recents, Starred, a folder's page and the search, named by
  its file's name. Opening the file opens the model, live while the engine holds its build, else read from the file.
  Why: one document, one identity, one "model" type; two Assembly cards of the same thing asked the person which to
  open. An `.xbf` exported to another path, or copied, is another file, so a card of its own, and STEP, GLB and the
  other exports always are. A file that is gone is gone from every list.
- **A folder's page** (`library.folder`): its subfolders first, then every file directly in it, the documents and then
  the files the viewer does not open, nothing below them flattened in; hidden files and folders are not listed. Why: a
  folder shows its direct children, folders and files together, as Finder, Explorer, Drive and a CAD data panel do; a
  flat list of everything below lost where each file was, and a tree is a second way to see the same thing. One way to
  see a project, with no setting or switch between ways. And a project's folder holds an engineer's other files too
  (datasheets, drawings, scripts, another tool's native files): the page shows the folder as it is and hands each file
  to the app that opens it.
  - A subfolder is its glyph and its name, drawn in the family of the files beside it. Among cards it is a tile of the
    cards' own: a card's box, corners and column, a card's 12px inset round one line inside a card's border (46px tall), its name a card's
    name in size and weight, its glyph where a card's name starts; the folders are a grid of their own, 16px over the
    cards (Drive's folders over its files). In the list it is a row of the list, its glyph on the picture tile where a
    file's picture stands, its Type "Folder" and a dash for each time. It has no picture, count, star or menu: it is a way into the
    folder, a real link where the host gives places an address. Why a tile of the cards' family: a folder and a file
    on one page are read as one set, so they share a box, a column and a name's type; the sidebar's row drawn among
    cards read as a different surface, its folders a line of small labels beside large cards.
  - **A file the viewer does not open** (a PDF, a script, notes, another CAD tool's native file) comes after the
    documents. In the grid it is a compact tile of the folders' family, in a grid of its own 16px under the cards: a
    folder tile's box, column, corners, 12px inset and 46px, its kind's glyph where a folder's glyph stands, its name
    (medium, truncating), and its ⋯ at its right end, centred in a square as tall as the tile's inside, there as a
    card's actions are (under the pointer, in focus, always where nothing hovers). In the list it is a row after the
    documents' rows: the plain tile with its kind's glyph, its name, its extension as its name writes it for its Kind,
    upper case (`PDF`, `PY`, `F3D`; a dash with no extension), then when it was last viewed and last edited. A search's results are
    grouped just so: the documents' cards or rows first, then these files as the same tiles (16px under the cards) or
    rows, each group in the Sort's order; it is never a card with an empty picture. Nothing about it is dimmed:
    it is a file of the folder. Why a tile: a file the viewer cannot picture has nothing to show in a picture's space,
    so it takes a folder's compact tile and comes after the files the viewer can show. **A press opens it**, as a
    press on a document opens the document: with no page for it, in an app of the computer's, chosen from what the
    host answers for the file as it is pressed: the OS's own handler where the host offers it; else the first app the
    host lists (an editor, for code); and where it lists neither, the place's line says no app here opens it, by its
    name. An open the host refuses is said on the same line, in the host's words; while it is asked for, a spinner
    stands where its glyph is. It is a button, not a link (it has no address), worked as a document's card is: the
    same ring, Enter and Space, the same pointer. Its ⋯ is a card's menu with what applies: Open in ▸ (each app the
    host lists, then Default app where it is offered; the rows the navbar's Open in draws), Copy path and the file
    manager; with no app and no handler, those two alone. It has no star and no Open in new tab, being in no library;
    `[` and `]` and the search of documents pass it by. A host that opens no apps shows it in its file manager on a
    press, and where it can do neither the tile is no control at all.
  - **No blank cell in the list.** A cell whose value is not known reads a dash ("—", as a folder's row does for each
    time): Type, Last viewed and Last edited alike, on a document's row and on another file's.
    Why: an empty cell reads as a fault or a column still loading; a dash says there is nothing to show.
  - Sort orders the documents, and then the other files, each group in its order; the folders stand first in the
    folder's own order. Nothing narrows them by kind.
- **A project's top page leads with its recent files.** At a project's top (its own folder, not one below it), where
  files of the project below the top were opened by someone or built by a run, a block labelled "Recent" comes first,
  then the listing under "All files". It holds the library's rows of the project whose folder is below its top (the
  list Recents shows; no folder is read for it), by last activity, newest first: in the grid one row of the cards' grid,
  as many cards as fit across at the width on screen (five at 1440px beside the sidebar), the rest left out, and a
  resize changes how many; in the list at most five rows, under a header of their own, the listing's columns, drawn at the same x as All files' at every
  width (a table is never wider than the place, so a long name truncates inside its column and moves no other). A
  search replaces it with the search's results. Each label is the body's size at medium weight in the foreground, 8px over what it labels, and All files
  stands 16px under the Recent row. With no such files there is no block and no label: the page is the folder. Why: in
  a project the files worked on are rarely in its top folder, and Google Drive, Dropbox, Box, Figma, Fusion and
  Onshape put recent or suggested files at the home or the root (Drive's Suggested row on its Home, Box's Recents on
  All Files), not on every folder's page; so a project's top, its root, leads with them, and a folder below it is that
  folder alone.
  - Every place -- Recents, Starred, a folder -- is read once as it is shown, and again only when the engine says it
    changed (a file written, opened, starred, a picture kept), so a file written meanwhile joins it and nothing is
    asked while nothing changes. Where the engine listed only part of a very large folder, or only the most recent of
    Recents, a line under its last row says so.
- **Its documents**, all of them, with no Show more: a folder lists at most what the host answers of it, and Recents a
  couple of hundred. Cards in columns at least 200px wide, 16px apart across and down, or rows.
  - **A card** is one box on the card's colour with a card's 10px corners: the picture edge to edge with its format's
    chip 8px in from its corner, then the caption on a card's 12px inset, the name (medium, a card's title) over one
    muted line in the small step. Why 200: the panel's narrowest width, a measure the page already has, on the 8px grid; it
    puts four or five across beside the sidebar on a laptop's page, a card about 200 to 250px wide, and one on a phone.
    232 made cards near 290px wide on a laptop, larger than a file's picture needs.
  - **A document's picture is 3:2 wherever it is drawn** (a card's, a row's, the search's), on the light viewport's
    gradient in both themes, and taken at 3:2 (480 × 320), so a card shows it whole; one taken earlier at 4:3 is fitted whole in the box. Why: one picture, one shape; a card's, a row's and the search's had three.
  - **A row** is the search's: the control + 16 tall (44px; a phone's 52), its picture the control + 4 tall, then its
    name and its facts in one size, the name in the foreground and the facts muted, under a header of muted labels the
    control tall with no rule under it. Its fill hangs 8px past the place's line, so the header's labels and the pictures,
    a folder's tile among them, stand on the line; its star and ⋯ float over its right end. A narrower place drops Type
    (under 560px), then Last viewed (440). Why that tall: a row with a picture is as tall as its
    picture needs, the same in the search; a list's emphasis is colour, never a second size.
  - An `.xbf` file is badged "Part" when its document holds one part and
  "Assembly" when it holds more (the row's `parts`: its parts' occurrences, as `cad inspect` counts them and the
  Model tree shows them), and "XBF", its format, where the host does not know for the file as it now is: never a
  guess, and never a read to find out. Why: desktop CAD names its own documents that way, a part or an assembly, and
  a person reads a card the same way; an xbf is the engine's own document saved as a file, the same thing a model's
  page shows, so it is named as a model is. STEP, STL, 3MF, GLB and the rest are other formats and keep their format's
  name, whatever they hold. Only the label: an xbf is still a file (its menu, its size and path, what Star does).
  - **A card's picture is the one its row names**, the one taken when a page last showed that file as it now is; a
    file with none shows its kind's glyph on the plain tile. The home draws no picture of its own. Why: a picture drawn out of sight
    reads a file nobody opened, on a timer, and a folder of a thousand files is a thousand reads.
  - A card's line is its last activity alone ("Edited now", "Viewed 7h ago"), as Figma's cards say "Edited 2 hours
    ago". A card has no glyph, place or size. Why: the picture and its badge say what it is. The list shows what a
    card shows, as columns to read down, and nothing more: **Name** (its picture or glyph, and its name), **Type** (the
    card's badge: "Part", "Assembly", "STEP", "KiCad PCB", a file's extension; a folder's row says "Folder"), **Last
    viewed** (when a page last opened the file, the age the card's "Viewed …" says, with no verb) and **Last edited**
    (the file's modified time, the card's "Edited …"), then the star and ⋯. The same four columns in a folder's page,
    a project's top Recent, Recents, Starred and a search. A value that is not known is a dash.
  - Each has a star and a ⋯ (Open, Open in new tab, Open in ▸, Copy path, Copy link, Reveal, then Star or Unstar,
    then, after a rule, Delete…),
    shown on hover or focus and always on touch; a starred document keeps its star, filled in the foreground. The star
    says "Star" or "Unstar" in its hint and its name. Open in is the navbar's: the apps the host lists for the
    document's files and Default app, looked up as the menu opens, and there only where it lists one. **Delete…**
    deletes the document, on every service, and asks first in a dialog that names what goes: on a computer the
    document's file, by the path where it really is (a file reached through a linked folder is removed where it
    is), removed from the disk and not moved to the trash, and of a model that it is the model's file alone, which
    a script that built it makes again; on an account, every revision of the document and its share. Cancel and
    Escape delete nothing. Once deleted its row leaves and the place says so ("bracket.step deleted."); a refusal
    is said in the place's line (a file the home does not list; a file the computer would not remove). A file that
    is gone has no Delete: there is nothing of it to remove. Nothing on the home forgets a file and leaves it:
    there is no Remove from Recents. Why: a document is its file, so deleting the document is deleting the file,
    said plainly, and the list of what was opened needs no pruning by hand. A starred document is not
    listed first: Starred is its own place, its own read, its placeholders while it is read. A starred file that is not
    there any more stays listed, said unavailable ("File unavailable"), with no picture and no star to press until it
    is back; so is one in Recents. Starred is Figma's, Drive's and Dropbox's word; the place's address keeps the word
    it shipped with, `pinned`.
- **Links.** Where the host gives a target an address (the web page), a card's or a row's main press and every row of
  the sidebar is a real link: a plain click shows it in this view, and ⌘ or Ctrl and a click, a middle click and the
  browser's own link menu open it in a new tab. Where the host can open a target beside the view, every document's ⋯
  has Open in new tab directly after Open, and a project's ⋯ has it first; in an app's frame (the CAD app) the words
  are Open in browser, on a document's ⋯ alone. A project's file no page has opened yet is a link as the rest are, and
  so is each folder of a project and each part of its path: a folder's address is the project's and its path below
  the project's root.
- **Coming from a document.** The navbar's project name, pressed over a document, shows that project's page at the
  folder the document is in, with the document remembered: its card or row ringed in the brand's colour and brought
  into view, and "Back to <name>", with an Esc hint, at the title row's right end. Escape returns to the document while no menu,
  dialog or field has the keyboard. It lasts until another document is opened or the person goes to another place.
  From the sidebar a project opens at its top. Why: the document's folder is where the documents beside it are, and
  the way back should cost nothing. "Back to <name>" is the scale's outline button, as tall as the row's other
  controls, its arrow alone where its name has no room ([the head](#the-home)): never a name cut short.
- **Search** narrows the place on screen. Recents and Starred narrow the rows in hand. A folder's page asks
  the engine, once typing rests, for every file anywhere below the folder on screen whose path below it holds every
  word, and lists them flat, with no folders. Why: a search is the one place
  a person wants every level at once, and it is the one place they are flattened.
- **After a folder is imported** (Import's Folder, a folder in its one chooser, or the "+") the home goes to that
  project's page, at the folder chosen where it is inside the project, with a line saying what came of it (made,
  already a project, or inside another). A file imported is shown, as a document is opened. **After Remove from CAD**
  it goes to Recents and says so.
- **Every state stands where its content will**: placeholder cards or rows while the list is read, placeholder rows
  where the projects will be; "No projects yet." under Projects; one muted line, where the place's first row would
  stand, in a place with nothing to list (an empty folder, nothing starred, a project whose folder is gone, one no
  longer in CAD, a folder that could not be read: the path above it still leads back up), and under a place's last
  file when the engine listed only part of it. What came of a folder imported or a Remove from CAD, and an action that
  failed, are a line there too, the failure in the destructive colour: no box, no tint. With nothing at all yet,
  Recents shows the C mark (two controls tall, with no stage under it: it is a mark, not a picture), "Nothing here
  yet" in the body's size at medium weight (the title's size is the page's title's alone), one muted line, the ways
  in (Import, one button, where the system's chooser takes either; else Import file and Import folder), and the
  formats the viewer opens, muted, 16px apart in a column centred in the place.
- **On a phone and in a narrow home** nothing of the place's own changes: the same 16px inset, one card across on a
  phone, as many as fit elsewhere; Import is its icon in a navbar under 480px. The sidebar is collapsed there until the
  person opens it (the panel's rule, from 856px down), and a phone's is the sheet. The width is the home's, never the
  window's.

### Settings

The person's own settings, the same in every file and every view, in one dialog (`navigation/SettingsDialog.jsx`, its
rows as data in `navigation/settingsSections.js`), opened by the navbar's Settings cog (⌘, or Ctrl+,) over every file
and the home, in both hosts, and by the logo where the host has no home.

- **The card**: 85% of the window each way, at most 60rem by 44rem, centred over the page dimmed; a phone's is the whole
  window. Its header is the title and an X over a hairline. No footer: a change is made, and kept, as it is made.
- **At its left** (a quarter of its width), a search, then the sections, each a glyph and a name, a hairline between
  their groups and a soft fill on the one shown: Appearance and Language; Privacy and Community; Updates, Help and About. On
  a phone the sections are a row under the search.
- **At its right**, the section's name and its rows, a hairline between them, under sub-headings where a section has
  more than one kind of row. A row is a label, one muted sentence saying what it does, and ONE control: a switch, a
  segmented control, a dropdown, a link out, or a button that opens a dialog of its own (Send feedback's). Help's
  rows set nothing: each shows a key or a gesture, on a keycap, where a control would be.

  | Section | Rows |
  |---|---|
  | Appearance | Interface: Theme (System, Light, Dark). Model view: Background (System, Light, Dark), Navigation (Axis balls, View cube), Show grid |
  | Language | Language: Automatic (naming what it infers), then each language in its own name |
  | Privacy | Telemetry; Share by link (where the engine says) |
  | Community | Show Donate button, Show Discord button, each where the host links to it |
  | Updates | Automatic updates (only where cad updates itself: a global install, the check on; never in the CAD app) |
  | Help | Documentation (the viewer's page, where the host links to it). Mouse: Orbit, Pan, Zoom, View menu. Tools: Select, Measure and each drawing tool, with its letter. View: the zoom's keys, Projection, the panel, its search, Settings. Edit: Undo, Redo, Copy, Delete. On a phone, Touch alone: Orbit, Pan and zoom, Select, View menu |
  | About | Version and its Release notes; Send feedback (the [feedback dialog](#feedback), over Settings); GitHub (the source). Send feedback is where the host sends reports, GitHub where it links to it |

- A row is there only where the host keeps that setting, and a section with no row is left out. A share's page has no
  engine: Theme is its tab's, Language this browser's, and the Model view's rows hold for the page alone.
- **Help** is the viewer's controls, the same list over every file: a key does something only in a view that has
  what it is for. Each key is read from the table that binds it (`lib/shortcuts.js`), for the host's platform, so the
  list and a tooltip cannot say different keys. Why here and not a panel of its own: it is read rarely, it is
  sections of short rows, and Settings' search then finds a control by its name or its key ("orbit", "Ctrl+Z").
- **The search** narrows every section to the rows whose label, sentence or key holds its words, each under its section's
  name; Enter takes the first row's control, and Escape in it empties it before it closes the dialog.
- **Keys**: the dialog holds the focus until it closes, and gives it back to what opened it; Escape closes it. The
  sections are one Tab stop, ↑ and ↓ (← and → on a phone), Home and End showing the section reached. It opens on its
  search, but on a phone, where the keyboard is not raised. Where motion is not welcome it does not zoom in or out.
- **Not here**: a file's own settings (the display column), actions, and a way to another page (the logo's).
- Why a dialog and not a menu: what is visited rarely and holds sections, sentences and a search does not fit
  a 12rem menu, and a dialog's focus trap and Escape are the platform's.

### The panel

One panel at the page's left, the same over a document and over the home. Over a document it holds the file's structure
and settings (`FlatPanel.jsx`); over the home, the places ([The home](#the-home)); both end in their scroller. How it shares the page
is one frame for both (`file-viewer/panelFrame.jsx`, `PanelSurface.jsx`, `panelToggles.js`, `panelPeek.js`), so every
rule below holds on both pages, but where the home's is said apart; "the view" is the page it stands beside, "the model" the picture or the place.

- One panel, docked over the picture's left edge at the view's full height, on the frosted surface with a rule on its
  right: it reads as the navbar beside it, with a soft hint of the model through it (`FlatPanel.jsx`,
  `PanelSurface.jsx`, `sidebars.js`). It takes every press over it. The home's sidebar is opaque, on `bg-sidebar` with
  the rule, and takes its width beside the place on screen, which is drawn in the room it leaves.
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
  press on the model (on the home, on the place). Only a click on the toggle or ⌘\ pins it; nothing done inside it
  does (a place chosen in the home's is shown under it), and a peek is never kept.
  There is no peek for a finger, a held button or keyboard focus.
- **Width.** 216px at first (`DEFAULT_PANEL_WIDTH`), 200 to 480 by its grip, the same at every desktop width. Why 216:
  the least width on the 8px grid where any three tabs fit beside the search icon, so the panel covers no more of the
  model than three tabs need.
- **It opens by itself only until the person chooses.** Until they open or close it on a file, the view decides: open
  where the view is at least 856px wide (`MIN_MODEL_WIDTH`, 640, plus 216), collapsed below, following resizes. Once
  they open, close or pin it on that file, their choice holds at any width. A peek is no choice.
- Its open state, width and tab are kept per file for the session, never globally ([Settings memory](#settings-memory)).
  Why: everything else about a file is kept per file, and forgotten with the tab. The home's open state and width are
  kept the same way, the home in the file's place: with the tab's settings, where its layout and Sort are.
- **From the first frame** the toggle and the name are in the navbar and the panel is open or shut as it will be, its
  tab showing placeholder rows. Neither arrives late. The home's is there with its places
  from its first frame too.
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
  Reset at the right ([A tab's actions](design-system.md#a-tabs-actions)).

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

**The corner** holds the camera controls; `viewportLayout.js` places it, and the display column under it at the view's mid-height.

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
  - **The view cube** (`ViewPlaneControl.js`), fitted to the axis balls' area (`AXIS_GIZMO_AREA`), so either choice
    stands in the same place at the same size. A click on a face, edge or corner turns the view there; a drag across
    it orbits.
- A flat view (a drawing, a schematic, a board): one zoom control, the zoom as a percentage ("100%"), 28px tall,
  centred on the strip's middle line, 8px in, on the display column's line (`ZoomControl.jsx`). Its menu opens to its
  left: Zoom in, Zoom out, Zoom to 100%, then Zoom to fit and Zoom to selection (off with nothing picked), each with its
  key. It is there on a phone too.
- Nothing else, ever: no +/−, no setting, no tool. A 3D view's corner is empty on a phone and on a device with touch
  alone (a pinch zooms; a long press opens the view's menu, with its framing; the axis balls' and the cube's targets
  are too small for a finger), and the corner is empty in Preview, while the file loads or after it failed, and in a
  compact view.
- A host whose own control floats over that corner may lower it, or move it in from the right edge: the axis balls,
  the cube and the zoom all follow ([viewer-host.md](viewer-host.md)).

### The display column

How the file is drawn (`DisplayColumn.jsx`): one bare button a row, the group centred on the viewport's height, 8px in
from its right edge. Each button shows its setting or the current choice; its tooltip opens to its left (none on a
phone). Its rows are the file's own, kept with the file's view in this tab ([Settings memory](#settings-memory)). The
person's (Background, Navigation, Show grid: the same in every file and every CAD view) are Settings' Appearance. Why:
a choice that follows the person is made once, in one place, and the column never mixes it with the file's. It is
there on a phone too, and not in Preview, while the file loads, after it failed or in a compact view.

| File | Buttons, top to bottom |
|---|---|
| 3D: STEP, .xbf, GLB, STL, 3MF, robot | Style, Projection, then Clip and Explode where the file offers them |
| GSL model | Detail, Projection, Clip |
| KiCad board | Side, Style |
| Drawing (DXF), schematic | no column |

- **Style** opens a menu to its left, the current mode checked, its button the mode's glyph. A 3D file's: Solid (the
  default: shaded, with CAD edges), Shaded, Parts, X-ray, Hidden line, Wireframe, Scribble (the model as an ink
  sketch), each where the file can draw it. A STEP assembly has all seven, a STEP part all but Parts, and a file without CAD edges (STL, 3MF, GLB, robot) Solid, plus
  Parts where it has several. Render is Preview's, never a Style.
- **Projection** switches between Orthographic (the default) and Perspective with one press, or the **5** key.
- **Clip and Explode** open a popover to the left of their button. A second press, Escape, or a press outside closes
  it. The tool in hand stays, and a dot marks each effect applied. Each has its own Reset.
- **A board's Side** (Top or Bottom, **⇧F**) shows it from the back, mirrored. Its **Style** is the Board, Copper,
  Assembly and Placement presets (KiCad's), and a disabled "Custom" while the Layers tab's eyes have left the preset;
  choosing a preset goes back to it.
- **A GSL model's Detail** is a fixed horizontal-sliders glyph; its menu lists the levels under Quality and checks the
  current one. Detail controls how much of the field each ray asks gsl's march for. Full asks for all of it; Balanced
  (the default) lets go what a pixel cannot show, at the sizes on screen gsl's own viewer uses (a displacement narrower
  than 128 pixels, a texture finer than 16, a body smaller than 32 drawn as its `.simple` stand-in where it has one,
  one smaller than 4 left out); Fast lets go twice as much and takes fewer steps a ray. Preview's settings have the
  same row.
- **No camera reset.** The camera comes back by Zoom to fit (F, a double-click on empty space, the view's menu, the
  zoom menu) and by the axis balls' Home (the yellow centre ball) or the cube's home corner.
- **Behaviour.** A change applies at once (a costly one is prepared behind the frame on screen, `viewUpdatePlan.js`).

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
  the note has gone, and put the Params chip away (the values stay on screen). A failure keeps the note and says why under it.
- **Chips** ([Chips](design-system.md#chips)): all the geometry picked is ONE chip, a single pick by its name and
  several by their count ("5 refs"); the Annotation chip (the pen) and the Params chip stand apart. One row, then "+N more". A press on
  the refs chip (or a short mouse rest) opens its list: each pick's name, kind, X and key facts; a press on a name
  copies it. Why one chip: a chip per kind crowded the note and said no more than a count.
- **The keyboard**: on a desktop the note takes it after the person's own pick in the view (within 1.5s of their
  press) or their first ink stroke; never for an agent's selection, and never on a phone, where it would raise the
  keyboard. Until the person writes in the note or presses in it, `[` and `]` there are still the view's (the folder's
  previous and next document); after that, a bracket is typed. Why: a pick lends the keyboard, and the person who has
  not taken it up is still moving through the folder. Escape in a written note gives the focus back to the view; in an
  empty note it also does the viewer's.
- **What goes**: the note, the file's path, the references one a line, and a snapshot of the view and any views with
  ink, made only when Copy, Queue or Send is pressed. The Params chip adds its line ([Parameters](#parameters)).

### A phone

- **One breakpoint.** A phone is a viewer narrower than 600px (`VIEWER_MOBILE_BREAKPOINT`), measured on the viewer and
  never the window, so a narrow desktop window works as a phone. Its sizes are the phone scale
  ([Two scales](design-system.md#two-scales)); what changes in the layout is below.
- **The page is pinned** (`fixed inset-0`) and never scrolls.
- **The navbar** is 48px tall, with no Back or Forward (no room), and the project's name a folder tile. Its ⋯ at the
  right end holds Preview, the file's actions, Feedback, Settings, Discord and Donate ([The navbar](#the-navbar)); the ⋯
  and the account are 36px tiles without tooltips, with 44px to press. Over the home the search folds to its icon.
  Settings' Community switches still hold for a wider view.
- **Settings** is the whole window, its sections a row under the search, and it does not raise the keyboard as it
  opens.
- **The panel is a sheet** from the left, under the navbar and over the model: 85% of the width, at most
  20rem, with no scrim, on the frosted surface (a frost layer of its own, always mounted, that slides with it: WebKit
  dropped a frost carried by the sheet's own mount and slide on alternate opens). It slides in over 100ms and out over
  80ms, starts closed, is never kept open, and has no grip and no peek. The strip and Quick Edit are hidden while it is
  open, and back once it has slid away. Inside are the same tabs, search and rows, with row actions always shown. The home's sidebar is the same sheet, with its places; a place chosen in it closes it.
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
- **The search** is a sheet the width of the view under the navbar, with no line of keys.
- **Preview**: a tap shows its bar for 2s. What a tap, a double tap and a long press do on the picture is in
  [Selection and gestures](#selection-and-gestures).

## What each file shows

| File | Panel tabs | Tool strip | Display column, top to bottom | Navigation | Preview |
|---|---|---|---|---|---|
| STEP, .xbf | Model; Params (where it declares parameters); Joints (movable joints, its motion on top) or Motion (motions without joints) | Select ⌄, Draw, Measure ⌄ | Style (six for an assembly, five for a part), Projection, Clip, Explode (an assembly) | Axis balls or cube | Yes |
| GLB | Model (its nodes); Animation (where it has animations) | Select, Draw, Measure | Style (Solid; Parts where it has several), Projection, Clip, Explode (two or more rigid parts) | Axis balls or cube | Yes |
| STL | Model (its bodies) | Select, Draw | Style, Projection, Clip | Axis balls or cube | Yes |
| 3MF | Model (its objects) | Select, Draw, Measure | Style, Projection, Clip | Axis balls or cube | Yes |
| URDF, SRDF | Links; Joints (drivable joints) | Select ⌄ (while it can be posed), Draw, Measure | Style, Projection, Clip | Axis balls or cube | Yes |
| GSL (.gsl) | Model (its bodies); Params and Motion where it declares them | Select, Draw, Measure | Detail, Projection, Clip | Axis balls or cube | Yes |
| KiCad board | Parts, Nets, Layers | Select ⌄, Draw, Measure | Side, Style | Zoom | Yes |
| KiCad schematic | Parts, Nets; Hierarchy (more than one sheet) | Select ⌄, Draw, Measure | none | Zoom | No |
| DXF | Layers | Select, Draw, Measure | none | Zoom | No |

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
  environment and the view's look reach it, and Preview draws it in Render's studio, at the values on screen.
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
  `cad snapshot FILE.gsl OUT.png`, `cad export FILE.gsl OUT.glb`). It retries nothing by itself and draws nothing around it (no fewer pixels or
  steps, no other shader); its one button, Try again, reloads the view. Why: a phone whose GPU gives up on the shader
  gives up again, and a picture drawn some other way would not be the model's (`field/FieldDevice.jsx`).
- A GSL model is the local engine's to compile: the page reads its field from the document's `field` (and each
  texture from `field/textures/<name>`), answered while the program compiles with a wait and a retry. Only a page
  served from the person's own computer has it; a hosted page compiles no GSL model and draws none.

### A board

- **It is drawn flat, from its project's files alone**, as KiCad's PCB editor draws it; it asks a backend for nothing
  else, so a shared board is the same view. **Side** in the display column (or ⇧F) shows it from the back, mirrored.
  The home's picture of a board is the flat board. Its Preview, the board as it is made in 3D:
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
- **A board's Parts** are grouped by the schematic block each footprint records (else by kind: ICs, Resistors…). Its
  **Nets** are flat, with pad and pin counts, and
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

The Params tab (`kit/inspector/ParametersSection.jsx`) of an engine document (`XbfParametersSection.jsx`) and of a
GSL model (`.gsl`), after Model and before Joints, on a phone too, wherever the model declares parameters. An engine
document's is there while a live worker holds the model's build (its read's `parameters`). With no worker (an `.xbf`
opened as a file, a model whose worker went, a page with no engine) there is no tab, never read-only rows; it comes
when the page reads the document with a worker's rows, and goes when a preview finds the worker gone. It changes no
design: as a pose of the Joints, it shows the model at other values, and the values chosen go to the agent, who sets
them in the code (a GSL model's: see its bullet below).

- **Edits are drafts.** While a draft differs, the view shows the model built at the drafts (a preview, for this page
  alone); nothing is written. There is no Save. Why: the code is the one source of a design, and an agent sets a
  value in it as it sets any other.
- **Rows**: a parameter with a range is the slider control, filled from the left end; any other is its name and a
  number field ([Number fields](design-system.md#number-fields)). Values carry their unit. Integers step by one, floats
  by their declared step, else by a power of ten giving 100 to 1,000 steps. Parameters from other files follow the
  model's own, each file under a muted heading.
- **The foot** is the tab's actions row: a status right-aligned above Reset (it drops the drafts, and the view draws
  the document again), which is off while nothing differs.
- **The status** says why the tab cannot work, or why the preview on screen is not the drafts, else nothing; never a
  count of changed values.
  - "Script changed. Run it again." (the file was edited by hand since it ran).
  - "These values don't build.", and the like: one short line, never the engine's message, which can run to many lines.
  - A parameter that cannot be previewed is off and says why ("Set in lib/spec.py.", "Calculated in the code.").
- **The preview** follows the slider on a fast model (one that answers within 250ms). A slower one is built only at the
  value the slider comes to: released, stepped by a key, typed, or still for 300ms. Each answer draws in place, the
  camera kept and the update line silent; controls never lock or snap back. Why: a build cannot be stopped, so none is
  spent on a value already passed.
- **The agent learns of the values** from Quick Edit: while drafts differ, its row of attachments has a Params chip
  (the tab's icon; its X is Reset), and the message carries one line naming each value in the code and the one chosen,
  asking the agent to set them in the code and run the script. Copy keeps the chip; once the message is queued or sent
  the chip goes until a value changes again, and the preview stays until the agent's run makes a version that holds
  the values. How the tab works: [cad-renderer.md](cad-renderer.md#engine-document-panels).
- **A GSL model's sliders** are the names it ranges (`@range(2, 15)` over `r = 8.0;`), each a slider, read with the
  field: the tab is there before the field's program has compiled (seconds, the first time), and a value set then is
  the one it is first drawn at; the panel itself, its Model tab first, is there from the view's first frame. A draft is drawn
  at once: the field's own number moves, with no build and no request. A count, a slider whose range's ends and value
  the file writes as whole numbers (`@range(6, 40)` over `teeth = 20;`), shows as one (20, not 20.0) and steps by one.
  Reset drops the drafts. Quick Edit carries them as it carries an engine document's (the Params chip and its line),
  so the agent can write them into the file.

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
- **Layer display**, under one hairline and its heading: Others (Shown, Dimmed or Hidden; ⌘H cycles it), Pours (a
  switch, only while copper is drawn), and the Zones (60%) and Tracks (100%) opacities. Why: they are changed now and
  then, so they are the panel's, as in KiCad's Appearance panel; how the board is drawn as a whole (Side,
  Style) is the display column's.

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
not open, a replaced link, a server that does not answer as the page starts. A backend that goes while a page is up
is none of them: the page keeps what it shows, marked "Not live" ([The navbar](#the-navbar)).

- One quiet column, 22rem wide, centred and left-aligned: the title, the explanation 4px under it in muted text, then
  one small outline button 12px under that (`StatusAction`). No icon, no tinted tile, no colour for the tone, in the
  app's theme. Why: the words say how serious it is, and a page state has no picture to take a Background from.
- A file that will not open shows under the navbar ("File does not exist" with its path, "Could not open that file"
  with the reason), with Go home where the host has a home. A document's id that names nothing here says "This
  document is not known", never the engine's words.
- **A file deleted or moved while it is on screen is gone at once**, whatever its kind (a model's `.xbf`, an STL, a
  STEP): as the engine says it is gone (its events) the view gives way to the same "File does not exist" with its
  path, the project's name still before the file's (the way back to its folder), and no Report bug: nothing of
  cad's failed. Put back at that path (a model's script run again), it opens again by itself. Why: a document is its
  file, so its page says what became of the file, in the one place it says so for a file that will not open, and not
  as a fault of the view's. A replaced link ("This link no longer works", an engine that answers and refuses the
  page's token) covers the whole page, and the page under it is inert, so no tools or panel show: nothing on it can
  reach the backend, and the new link is the way back.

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
  at most 2560px on its longest side, and made to fit its share of a report, a third of 4 MiB (what one request on
  AWS carries, as base64, with the text): a PNG where it fits, else a JPEG, else the JPEG smaller, step by step, until
  it fits. None is refused for its size, so Send never fails for it. A fourth, or one that is no PNG, JPEG or WebP, or
  cannot be read, is said under them, and not added.
- **Marking one up**: a press on a thumbnail opens it in the dialog (`ScreenshotEditor.tsx`), 48rem wide at most,
  the picture fitted to it with Done always in sight: Box (a rectangle round what matters), Pen (a line by hand) and
  Crop (what is cut away dimmed), in one red that reads on light and dark, Undo (⌘/Ctrl+Z), then Cancel or Done,
  which draws the marks into the picture sent (made afresh, as an added one is). A finger draws as a mouse does. From
  the keyboard, on the picture, Enter adds a box (or a crop) in the middle, the arrows move it and Shift with them
  resizes it; Escape goes back to the form, the report as it was.
- **What's sent**, under Include diagnostics (on), shows each value as it will go before it goes: the version, the
  platform, the agent app and the language, and for a bug the card's title, message, reason, file name and Details,
  with no path of the computer (a file is its name, and so is any other path). Off, only what they write and add goes. The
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
  every view, 2D and 3D.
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
  Isolate, Exit all isolates; Hide others, Show all, Hide; the view's own items; and last, Zoom to fit and Zoom to selection.
- **Touch.** One finger orbits a 3D view, two fingers pan and zoom, and a tap picks. A tap adds to the selection (a
  finger has no Shift), a tap on a selected item takes it out (after the double-tap window), and a tap on empty space
  clears at once, in every view. A tap takes a measurement or ink the same way. A double tap is a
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
- **Undo** (⌘Z, ⇧⌘Z) walks the view's one history: ink and measurements. The camera, the selection, Style, Projection,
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
- Projection is Orthographic unless the person picks Perspective. A change in the display column never refits and never touches the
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
- **A board's Preview** draws the whole board in 3D, a lit slab with the default Style on its faces, whatever the
  Layers tab shows, with no highlight, isolation, ink or measurements. Its parts' 3D models are KiCad's to draw
  (`cad export` a board to a GLB or a STEP).

## Settings memory

The server keeps the person's settings (Settings': Theme, Background, Navigation, Show grid, Language, and the host's
switches) across viewers. Each viewer keeps its own tab and file state
(the web page in sessionStorage, the CAD app in memory).

- **Tab-wide**: the appearance (System, Light or Dark; a new tab follows the system), the home's layout and its Sort,
  the home's sidebar (the person's choice of open or closed, and the width they dragged it to; nothing until they
  choose), and the tool stack's layout. The home's place is the host's: the page's address in the web page, a step of
  the view's history in the CAD app.
- **Per file**, by its path and its view: the panel's open state, width and tab; Style and Projection; the
  camera; Explode and Clip; the pose; hidden and isolated parts and the tree's folds; a board's layers, side, mode and
  3D projection; Preview's settings; Speed and Loop.
- A reload brings back the file on screen. The page keeps the views of up to 32 files it has left, in memory, and
  gives one back when its file is shown again. A file not yet shown opens fitted, at the defaults.
- **Never kept**: the tool in hand (every open starts in Select), the selection, measurements, ink, an open card, menu
  or peek, the phone's sheet, Orbit, where a routine was, and the home's search and its kind's chip.
- **The person's own settings** (the theme, the language, the telemetry and sharing switches, automatic updates, the
  What's new already seen, the Background, the Navigation and Show grid, whether the navbar shows Donate and Discord)
  are the host's, kept in `settings.json` in the state folder and the same everywhere. Settings changes them all but
  What's new; a file's view settings are never there. The tab's record keeps a copy of the theme for the page's first
  paint; a theme an earlier release kept only in the tab is carried over to the person's settings once, where they
  have chosen none.

## Keyboard

Keys belong to one viewer: the one with the focus, or the one last pressed in; a field being typed in keeps its own.
A file shown in a page of its own takes the keyboard where nothing else has it, so its keys work without a click.

- **Single keys** need no ⌘, Ctrl or Alt, do not repeat, and never fire in a text field or in Preview: V Select,
  M Measure, F Zoom to fit, and Draw's tools, each taking Draw up with that tool: P Pen, ⇧P Highlighter, E Eraser,
  L Line, ⇧L Arrow, R Rectangle, O Ellipse, T Text; and `[` and `]`, the previous and next file of the folder the
  document is in, in its page's order (nothing at its ends), through the same keys of the view
  (`file-viewer/projectKeys.js`).
- **⌘K** (Ctrl+K) opens the search from anywhere but Preview, a field included, and closes it again; it waits while
  another dialog is up. Inside it, its own keys ([Search](#search)).
- **Zoom**: + (or =) in and − out, by half again (also with ⌘ or Ctrl, which then zoom the view, not the page); ⇧1
  fit, ⇧2 the selection, ⇧0 100%. These repeat.
- **The arrow keys** orbit the viewer that has the focus or the pointer; never in Preview, a text field or a tree row,
  or with ⌘, Ctrl or Alt held.
- **The panel**: ⌘\ (Ctrl+\) shows or hides it, and pins a peek, over a document and over the home (there, from
  anywhere but a field being typed in). "/" opens a document's on its search (a peek searches where it is). On a phone
  ⌘\ opens and shuts the sheet, and "/" does nothing. Neither works in Preview. Tabs, tree rows and the grip keep the
  keys in [Keyboard focus](design-system.md#keyboard-focus).
- **⌘C** (Ctrl+C) copies the view with its ink as a picture under Draw, else the selection's references; never while
  text is selected or a field has the focus. **⌘Z, ⇧⌘Z** (Ctrl+Z, Ctrl+Y) undo and redo ink and measurements.
  **Delete** or Backspace deletes picked ink and measurements.
- **The axis balls** are buttons in the Tab order Home, X, Y, Z, −X, −Y, −Z, each named by the view it turns to
  ("Jump to right view"); Enter or Space presses one, and the focused ball is lit as under the pointer.
- **A board**, while it has the keyboard: ⌘H (Ctrl+H) cycles Others, ⇧F flips the board.
- **The home**: Up and Down move between the sidebar's places, Home and End to its ends, and Enter goes to one. Escape
  goes back to the document just left, where there is one ([The home](#the-home)), after any open menu or dialog has
  spent it, and never from the search field.
- **Escape** undoes the innermost thing first: the search, an open menu, dropdown or popover (Clip's, Explode's), the panel's
  search or its peek, a failed update's card; then Preview; then the view's own steps, one a press and in the same order in every view: picked
  ink, a box being drawn or a measurement under way, the tool in hand going back to Select (its effect kept), the
  measurements picked, then the selection, then (in a view that isolates) the isolation. Why: Escape leaves the tool first, as in design tools, and the
  selection, which feeds Quick Edit's chips, survives it. The pinned panel never closes on Escape. Quick Edit's note has its own Enter and Escape ([Quick Edit](#quick-edit)).

## Tooltips and feedback

- Every hint is the one `TooltipHint` ([Tooltips](design-system.md#tooltips)); below is which controls have one.
- **Which side**: above the strip's tools and Quick Edit's buttons; below Draw's row, the effects' Resets, the
  navbar's logo ("Home", or "Settings" where the host has no home), Discord, Feedback, the account, Settings and
  Preview, the
  "Not live" mark and Preview's bar; to the right of the panel toggle; to the left of the zoom and the display
  column's buttons.
- **No hint** where the control says what it is: Back, Forward, the project's name, the name, the ⋯, Donate, the X on
  a chip, a card or a navbar button, Play/Pause, the scrubber, the Playback menu, Clip's axis, Colour, Clear, and buttons with words.
  Exit preview is the one X with a hint; the project's folder tile names its project in one, and a search row's Open
  in new tab says so in one. A finger never raises a hint, and the navbar's logo, account and ⋯ have
  none on a phone.
- **The hover tip** names what a press would pick. Every picking view's frame owns one (`HoverTip.jsx`): under Select,
  after a 450ms rest, a small tip near where the pointer stopped gives the thing's name and a short kind. It goes on
  leaving, on a press or when Select is put down, and takes no pointer. The panel never shows a pick's details.
- **Feedback is quiet.** Copy and the other clipboard actions work silently, their button showing a tick for a moment.
- **What needs the backend, while it does not answer**, says so where it was tried, in one line: "This needs CAD,
  which this page can't reach right now." (`file-viewer/unreachable.jsx`). Beside the control used (the ⋯ after its
  menu closes), on a hint's surface under it, until the next press or key, or six seconds;
  a second replaces the first. The home says it in its place's line, Export in its toast. Nothing is tried again, and
  nothing that works without the backend says anything.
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

- **A cluster of view controls in the corner.** The corner navigates the camera; how the picture is drawn is the
  display column's, at the middle of the right edge, the same place for every file.
- **A board's Side in the Layers tab, or as a navbar switch.** It is how the board is drawn, so it is the display
  column's beside Style; the Layers tab holds individual layers, and the navbar is the same for every file.
- **Tools other than zoom in the "100%" menu.** A zoom menu that does other things is a surprise.
- **+/− buttons in the corner.** The zoom menu and its keys already do their work.
- **A Home button of the corner's own.** Zoom to fit already frames the model; Home is the axis balls' own (their
  yellow centre ball), and the cube's is its home corner.
- **A corner control on a phone.** The cube's faces, edges and corners and the axis balls are a few pixels each under
  a finger; a pinch, a drag and the view's menu (its framing) turn and frame the model instead.
- **A camera "Reset view" in the display column.** It would read as an effect's Reset; F, a double-click and the menus
  fit.
- **Search as a row above the tabs.** Tabs mean nothing while searching, and a second row pushes the list down.
- **A Project tab leading the panel.** It hid the model's own tree on every document of a project; the project's name,
  `[` and `]` and the search move between documents without taking the panel.
- **Document tabs in the page.** The browser already has tabs: every document and project offers a new one instead.
- **A loading animation.** The animated 3D mark looked dated, cost time, and said nothing the step line does not.
- **Icons on status screens.** The words carry the state; an icon on an empty page is noise.
- **"CAD is not running" over the page.** The owner: the message "is definitely not necessary anymore". The page reads
  and draws its files itself, so a cover over a backend gone hid a model that was still there and still worked; the
  page keeps it, the navbar says it is not live, and an action that needs the backend says so when it is tried.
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
- **The home as one long page of sections, a project each.** A project deep in the page was a scroll away, and each
  showed eight documents until asked. A place at a time, from a sidebar, puts each one click away, whole.
- **Document tabs inside the viewer.** The browser has tabs; every document and project opens in one.
- **A sidebar of the home's own, and a menu of places on a narrow home's heading.** Two sidebars that looked alike and
  behaved differently; the home's is the viewer's panel, collapsed, peeking and a sheet as that one is.
- **The app menu on the logo, where there is a home.** It put the way home behind a second press. The logo goes
  home; the links and Settings are the navbar's, at its right, on the home and over a document.
- **Settings as a row of words, with the links inside its menu.** Three links one press deep in a menu named for
  something else; Donate and Discord are the navbar's, Send feedback and GitHub
  rows of Settings' About, and Settings holds nothing else of the app's.
- **Settings as a dropdown menu.** It grew past what a menu holds (a theme, a language, switches of three kinds, the
  version), had no room for a sentence saying what a switch does, and could not be searched. It is a dialog of
  sections. **The person's Background, Navigation and Show grid in each file's own display settings**, under a hairline: the
  same three rows repeated on every file, beside what belonged to that file alone; they are Settings' Appearance.
- **A project as one flat grid of everything below it, a tree, or a setting or switch between ways.** A flat grid
  lost where each file was; a tree is a second way to see one folder; a switch asks the person to choose how to look
  before they look. A project's page is one folder of it, and the search is where levels are flattened.
- **Pictures drawn out of sight for cards.** The home read and drew files nobody had opened, on a timer. A card shows
  the picture of its file drawn when a page showed it (by the engine, or by the page of a board or a schematic), or its
format's tile.
- **Remove from Recents.** The list of what was opened needs no pruning by hand: the item was one more line in every
  card's menu. (Delete is there: it deletes the document, its file with it, asked first.)
- **A place of the documents in no project (Standalone).** Drive has no place of files in no folder: such a document is
  in Recents, Starred when starred, and the search.
- **Counts in the sidebar.** Figma's and Drive's have none: a count is a number nobody acts on.
- **Where a card is, before its activity, and a project's folder from `~` beside its name.** A card's line is its
  activity, as Figma's is; where a file is, is Copy path's.
- **Kind tabs (All, 3D models, Drawings, Boards, Robots) over a place.** The owner asked "what is the utility of the
  doc type filters? It feels unnecessary": a place is short enough to scan, the search narrows it, and a second row of
  filters pushed the content down. The head is one row, with Sort and the layout at its right.
- **Where, Size, Created and Updated columns in the list, and Sort by size, created or kind.** The owner asked "what
  is the purpose of 'Where'? I would strip this down to its minimum in terms of what is actually useful, same info as
  what is in the card": the list shows a card's own facts (name, type, last viewed, last edited), and Sort orders only
  what the list shows. Where a file is is Copy path's; its size and the day the library first knew it are nobody's
  question on a home.
- **"Home" in the navbar over the home, and the place's name at the navbar's size.** The logo is the way home and the
  place's title says where the person is: a name after the toggle said it twice, and a title the body's size read as
  no title. Figma's file browser titles a place one step over its body.
- **A "Sort" label beside a dropdown.** The dropdown's fill ran into the label; Sort is one control, its glyph saying
  what it is, as Figma's is.
- **A second small size for a card's line, the formats or the sidebar.** Figma's file browser is one body size told
  apart by weight and colour; the sidebar is a page's navigation, at the page's body size.
- **Recent files on every folder's page.** A folder's page is the folder; recent files lead at a project's root, as
  Drive's and Box's lead at theirs.
- **A card for a file the viewer does not open.** Its picture's space held only a glyph on an empty gradient, a
  picture's room with no picture in it; it is a folder's compact tile, after the cards.
- **A File… and Folder… menu in front of a chooser that takes either.** A Mac's open panel takes a file or a folder,
  so the menu asked what the system's own dialog asks; Import there is one button, as VS Code's "Open…" is.
