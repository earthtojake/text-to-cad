---
title: The viewer
description: How to open the viewer, what it shows for each kind of file, how it follows rebuilds, and how to export from it.
---

The viewer is where you look at what your agent builds. It runs on your computer, in your browser, and shows models, meshes, drawings, robots and boards. Your agent normally opens it.

## Opening it

When your agent shows a model, it gives you the model's page or opens it in your app. A model's page is `/<id>` on the viewer's address, and `cad viewer FILE` (or `cad viewer <id>`) prints it, starting the viewer where none runs. A run starts no viewer and prints only the model's `id:`.

To open the viewer yourself, run:

```bash
cad viewer
```

With no file it opens the home in your browser. With a file it opens that file's page, as in `cad viewer part.step`. With a folder it opens the folder as a project, on the home, as in `cad viewer .`. It prints each page's URL, and `--no-open` prints the URL without opening a browser. One server serves the viewer for your whole computer: `cad server start` starts it and `cad server stop` stops it. `cad viewer` starts that server where none runs. A page's link carries a token for your session, so keep it private. If a link has expired or is refused, ask your agent to open the model again.

## What it shows

Each kind of file gets its own tools, on a strip at the top of the view. How you look at the file is the **Display** card, opened by the cube at the right end of the navbar, left of **Preview**: it slides in at the right of the view and stays open while you work (for a 3D view: projection, style, background and show grid; for a board: side, style and background), with a Reset that puts the file's own settings back. The top right of the view keeps only the camera: a 3D view's view cube, or a flat view's zoom, one "100%" menu.

- **Models, STEP and xbf**: select faces, edges and parts, measure, explode an assembly, clip it, and read its structure in the view's panel. Selection and measurement are exact because the server holds the B-rep (the solid's exact surfaces).
- **Meshes (GLB, STL, 3MF)**: orbit and clip, and hide or isolate parts from the panel or the view's menu; an STL lists its bodies, Body 1 to Body N. A GLB or 3MF can also be measured, but only approximately, on triangles.
- **Drawings (DXF)**: a flat 2D canvas with pan and zoom, and a Layers tab where the file has layers.
- **Robots (URDF, SRDF)**: the links, and a Joints tab to pose the joints.
- **Boards (KiCad)**: a board drawn as KiCad draws it, with Preview (the board rendered in 3D, as it is made), and a schematic you can enter sheet by sheet. You do not need KiCad installed to view one.

Every file has a panel on the left, with tabs: the file's structure first (a model's **Model**, a robot's **Links**, a board's **Parts**, **Nets** and **Layers**), then, where the file has them, **Params**, **Joints** and **Motion** (**Animation** in a GLB). The panel button at the left of the navbar shows or hides it, as does `⌘\` (`Ctrl+\` on Windows and Linux).

Preview is a full-page mode that draws the model rendered and plays its animations from a bar under it. Every 3D file has it, and so does a board.

Quick Edit is the bar at the bottom of the view. Pick something or draw, and what goes with your note appears as chips above it. Write a note, use Copy Prompt and paste it into your agent: the prompt names the file and what you picked.

## Live updates

A model's page follows its document. When your agent edits the script and runs `cad run` again, the page you have open updates, and only the parts that changed are fetched. The camera stays where you put it. If a build fails, the page says so, and you can dismiss the message to inspect the previous version.

If the server restarts, the page shows the model as last built. If its saved build is gone, the page names the `cad run` command that rebuilds it.

## The home and projects

The bare address is the home: your projects, each with its models and files, then the models and files you have opened that are in no project, pinned ones first and then by latest activity, as tiles or a list. You can filter, search and pin them. **Import** picks a file from your computer, or a folder to open as a project, where the system has a chooser. A tile's menu can delete a model: that removes the server's record and its saved build, and leaves your script and exported files alone.

A project is a folder you opened as one: **Import › Folder…** on the home, **Import its folder as a project…** in a file's **⋯** menu, or `cad viewer <folder>`. Nothing is written to the folder, and **Remove from CAD** in a project's menu forgets it without touching your files. A document in a project shows the project's name before its own, which leads back to the project on the home, and the project's models and files in the **Project** tab beside the model, one click from each other.

## Exporting from the viewer

Export is in the **⋯** menu beside the file's name. It lists the formats that page can write. A model, STEP or xbf offers STEP, STL, 3MF, GLB and xbf, and DXF where the view is flat. A GLB, STL or 3MF page converts to the other two mesh formats.

The file arrives as an ordinary browser download, so where it goes is your browser's setting. The viewer writes the model as its code built it; a posed or partial file is a different model. [Exports](repo:skills/cad/references/exports.md) covers the command-line route.

## Updating

cad updates itself to each new release of its major version, once no `cad` command is running and no viewer page is in view, and `cad update` does it now. While a newer release of your major is out, a blue update button sits at the right end of the viewer's navbar: click it to update now. If an update fails, automatic or not, the viewer says why and what to do in its usual error card, with Try again and, under Details, `cad update` to copy into a terminal; close it and it waits behind its icon in the navbar until the next attempt. The plugin in your agent apps follows where the install command turned that on. [Updating](/docs/install#updating) has the details.

## The CAD app

The Codex app shows the same viewer inside the app: **CAD** in the sidebar, a **CAD** tab beside each thread and *Open with CAD* for model files. It is the only app that gets it. It has the same navbar, tools and view cube as the browser page, but no Export, because it has no downloads. Use the browser page or `cad` for files. See [supported agents](/docs/agents) for what each app shows.
