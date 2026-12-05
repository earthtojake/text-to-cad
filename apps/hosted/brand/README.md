# cad.fun's logo

cad.fun's logo, in whole pixels: the block logo `cad plugin install` builds in a terminal
(`packages/cad/src/cad/_plugin/terminal.py`), with its letters, its view, its colours and its shading, and a dot, an
F, a U and an N drawn to the letters' rules. CAD is the terminal logo's blue; the dot and FUN are its lighter blue.
The mark is the C alone; the word keeps its dot, which is part of the name. `generate.mjs` draws every other file
here; none is edited by hand.

```sh
node apps/hosted/brand/generate.mjs           # writes every file again, the same bytes each run
node apps/hosted/brand/generate.mjs --check   # fails where a file here is not what it draws, or is not drawn
```

It needs Node alone: no dependency, no network.

## The files

| File | What it is |
| --- | --- |
| `cadfun-mark.svg` | The square mark: the C alone, 23 by 29 pixels in the middle of its 32 a side, a pixel the lockup's |
| `cadfun-mark-small.svg` | The mark for 16 and 32 px, 16 pixels a side: the C redrawn 9 by 12, each face one colour and the outer edge alone |
| `cadfun-lockup.svg` | The word CAD.FUN, 140 by 29 pixels: a header's logo, on a light page and on a dark one |
| `cadfun-hero-light.svg`, `cadfun-hero-dark.svg` | The word on the sketch's grid, a unit of room around it, 152 by 41 pixels: for a page's hero. The two differ in the grid's dots alone, lighter for a light page |
| `cadfun-mark-animated.svg`, `cadfun-lockup-animated.svg` | The same drawings, building themselves once as the terminal builds its logo (below) |
| `cadfun-hero-light-animated.svg`, `cadfun-hero-dark-animated.svg` | The heroes building themselves, then moving for as long as they are shown (below) |
| `favicon.svg`, `favicon-16.png`, `favicon-32.png`, `favicon.ico` (16, 32 and 48 px) | The small mark, for a browser's tab |
| `apple-touch-icon.png` (180 px), `icon-192.png`, `icon-512.png` | The mark on the terminal's dark ground and the sketch's grid, filling the square, for a home screen |

## Colours

| | Front faces | Top faces | Side faces | Edges |
| --- | --- | --- | --- | --- |
| Blue (CAD) | `#39b0e9` to `#249ddd` to `#1785bf` | `#94d9fa` to `#51ade1` | `#258cc5` to `#0b5887` | `#123e59` |
| Lighter blue (the dot and FUN) | `#94d9fa` to `#51ade1` | `#d1f1ff` to `#94d9fa` | `#39b0e9` to `#1785bf` | `#123e59` |

The blue is the terminal logo's. The lighter blue is a step up the same colours: its front faces are the blue's top
faces and its side faces the blue's front faces. Both keep the blue's dark edge, a pixel wide, round every face,
which is what holds the lighter letters on a white page: one lockup serves a light page and a dark one. The grid's
dots are `#3b6e8c`, and `#a9c3d2` on a light page; the icons' ground is `#071924`.

## Showing one

A drawing's pixel is one unit of its SVG's box, and the SVG's `width` and `height` are its size in pixels. Show it at
that size or a whole multiple of it (the lockup at 29, 58 or 87 px high), where every pixel is as large as the next.
At any other size `shape-rendering="crispEdges"` keeps the edges hard, and pixels differ by a screen pixel.

## The animations

An animated file is its drawing built in the terminal logo's steps, at its pace: the grid's dots, the front faces'
outlines sketched round (0.45 s), the faces filled (0.15 s), the letters extruded from the front back (0.55 s) and a
glint across them (0.47 s), 1.62 seconds in all. The mark's and the lockup's dots go as the letters rise; a hero's
stay, as they are in its still. The mark and the lockup play once as the file loads and end as the still drawing,
pixel for pixel: a header's logo stays calm.

A hero then keeps moving for as long as it is shown, in the same steps: 4.5 seconds after it loads and every 7 seconds
after, each letter in turn sinks flat into the page and is extruded again (0.7 s a letter, the next 0.09 s behind),
and the glint crosses them as the last one is up. Between two rounds it is the still drawing.

It is CSS alone, inside the file, its classes and keyframes named `cf-`: a page may show a file as an image, or carry
its markup as its own and so play it again (the same markup put in again builds itself again) or move its glint
(the group `.cf-s`, a whole number of pixels along x).

Each file turns its animation off for a reader who prefers reduced motion, but a browser may not pass that
preference to a file it shows as an image. A page that shows one says so itself:

```html
<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="cadfun-lockup.svg">
  <img src="cadfun-lockup-animated.svg" width="140" height="29" alt="cad.fun">
</picture>
```

## Where they are served

`build.mjs` copies every drawn file (`.svg`, `.png`, `.ico`) into the Worker's static assets at `/brand/`, and
`favicon.ico` to the root as well, which a browser asks for on any page, the viewer's among them (its client names no
icon of its own). The service's pages name `favicon.svg`, `favicon.ico` and `apple-touch-icon.png` in their head
(`src/pages/page.ts`); their header shows `cadfun-lockup.svg` (`src/pages/logo.ts`), and the landing page's hero
`cadfun-hero-light` or `-dark`, animated unless the reader prefers less motion
(`apps/docs/src/cad-fun/landing.tsx`). `_headers` keeps them a day.
