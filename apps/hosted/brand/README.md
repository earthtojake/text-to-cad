# cad.fun's logos

Three candidates for cad.fun's logo, in whole pixels: the block logo `cad plugin install` builds in a terminal
(`packages/cad/src/cad/_plugin/terminal.py`), with its letters, its view, its colours and its shading, and an F, a U,
an N and a dot drawn to the letters' rules. `generate.mjs` draws every other file here; none is edited by hand.

```sh
node apps/hosted/brand/generate.mjs           # writes every file again, the same bytes each run
node apps/hosted/brand/generate.mjs --check   # fails where a file here is not what it draws
```

It needs Node alone: no dependency, no network.

## The candidates

| Name | What it is |
| --- | --- |
| `blocks` | The terminal logo carried on through the dot and FUN: every letter extruded, in the logo's one blue, the dot in its lighter tints |
| `sketch` | CAD built, an orange dot, and FUN still the outline the terminal logo starts from; its mark stands on the terminal's dark ground and the sketch's grid. The recommended one: the icons below are its |
| `twotone` | CAD in the logo's blue, the dot and FUN extruded in orange; its mark is the word on two lines |

Each candidate has the same six drawings:

| File | What it is |
| --- | --- |
| `<name>-mark.svg` | The square mark: the C and the dot, 32 pixels a side (`twotone`'s is the word, 64 a side) |
| `<name>-mark-small.svg` | The mark for 16 and 32 px, 16 pixels a side: the C and the dot redrawn with each face one colour and the outer edge alone |
| `<name>-lockup-light.svg`, `<name>-lockup-dark.svg` | The word CAD.FUN, 29 pixels high: a header's logo, for a light and for a dark page. Only `sketch`'s two differ (the sketch's line is darker on a light page); the others are one drawing under both names |
| `<name>-hero-light.svg`, `<name>-hero-dark.svg` | The word on the sketch's grid, a unit of room around it, 41 pixels high: for a page's hero. The grid's dots are lighter on a light page |

`sketch`'s icons and its animation:

| File | What it is |
| --- | --- |
| `favicon.svg`, `favicon-16.png`, `favicon-32.png`, `favicon.ico` (16, 32 and 48 px) | The small mark, for a browser's tab |
| `apple-touch-icon.png` (180 px), `icon-192.png`, `icon-512.png` | The mark with its ground filling the square, for a home screen |
| `sketch-mark-animated.svg` | The mark built as the terminal builds its logo, in about a second, once: the grid, the outlines sketched round, the faces filled, the letters extruded. A reader who prefers reduced motion gets the finished mark |

## Colours

The terminal logo's: front faces `#39b0e9` to `#249ddd` to `#1785bf`, top faces `#94d9fa` to `#51ade1`, side faces
`#258cc5` to `#0b5887`, edges `#123e59`, the grid's dots `#3b6e8c`. cad.fun's own: the orange dot (front `#ffb347` to
`#ff9a2e` to `#ec7d12`, top `#ffe0a6` to `#ffc163`, side `#d96c0c` to `#9c4504`, edges `#5a2a06`), the dark ground
`#071924`, and the grid's dots on a light page, `#a9c3d2`.

## Showing one

A drawing's pixel is one unit of its SVG's box, and the SVG's `width` and `height` are its size in pixels. Show it at
that size or a whole multiple of it (the lockup at 29, 58 or 87 px high), where every pixel is as large as the next.
At any other size `shape-rendering="crispEdges"` keeps the edges hard, and pixels differ by a screen pixel.

## Not served yet

No page names these files and no deploy carries them. The Worker's static assets are `apps/hosted/viewer/`, which
`build.mjs` makes from the viewer's built client: to serve a file of this folder, `build.mjs` copies it there, where
a path that is a file, and not an HTML one, is served as it is with the headers of `_headers`. `favicon.ico` at the
root of `viewer/` takes the place of the viewer's own.
