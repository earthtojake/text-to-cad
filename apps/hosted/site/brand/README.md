# cad.fun's logo

cad.fun's logo is text-to-cad's own block letters (`apps/docs/public/brand/logo-cad.svg`) in the product's brand
blue: each letter its front outline pushed back up and to the right, a face for every edge that looks that way, a
dark line round each face, a light line inside the upper and the front ones, and a soft shadow under the whole. C, A
and D are the letters of `models/branding/src/profiles.json`, so CAD here is that file's drawing in another colour;
the dot, F, U and N are drawn to the same rules. The mark is the C alone; the word keeps its dot, which is part of
the name. `generate.mjs` draws every other file here; none is edited by hand.

```sh
node apps/hosted/site/brand/generate.mjs           # writes every file again, the same bytes each run
node apps/hosted/site/brand/generate.mjs --check   # fails where a file here is not what it draws, or is not drawn
```

It needs Node alone: no dependency, no network.

## The files

| File | What it is |
| --- | --- |
| `cadfun-mark.svg` | The mark: the C alone, in the middle of its square, the shape of `logo-c.svg` |
| `cadfun-mark-small.svg`, `favicon.svg` | The mark for 16 and 32 px: the same C filling its square, each face one colour, no lines and no shadow |
| `cadfun-word.svg` | The word CAD.FUN, 23.56 by 5.56 units: sized by its height |
| `cadfun-word-animated.svg` | The word building itself, then moving for as long as it is shown (below) |
| `favicon-16.png`, `favicon-32.png`, `favicon.ico` (16, 32 and 48 px) | The small mark, for a browser's tab |
| `apple-touch-icon.png` (180 px), `icon-192.png`, `icon-512.png` | The mark on the viewer's dark ground, filling the square, for a home screen |

The mark is what a page's header shows, top left; the word is for a hero or a card.

## Colours

The brand blue (`--brand` of `packages/ui/src/styles/palette.css`) for C, A and D, and its lighter blue
(`--brand-text` on the dark theme) for the dot and F, U and N. A face is a gradient between two of these.

| | Front faces | Top faces | Side faces | Lines round a face | Light line inside |
| --- | --- | --- | --- | --- | --- |
| Blue (C, A, D) | `#43a0fd` to `#3b8cf0` to `#2f75cf` | `#96cdff` to `#579ff1` | `#377cd5` to `#204a91` | `#16345d` | `#d3e9ff` |
| Lighter blue (the dot, F, U, N) | `#b6dcff` to `#6aaeff` | `#eaf6ff` to `#b6dcff` | `#67b0ff` to `#4384dd` | `#24416a` | `#ffffff` |

The shadow is `#0a244c` at 22%. The dark line round every face is what holds the lighter letters on a white page:
one drawing serves a light page and a dark one. The small mark's faces are `#3b8cf0`, `#96cdff` and `#285fad`; the
icons' ground is `#282b33`.

## The letters

A letter is 3 units wide and 4 high, the next half a unit on, and its depth shows 0.84 to the right and 0.84 up.
Strokes are 1 or 1.5 wide, corners cut by 0.5, every point on the half unit. The F is the profiles' E without its
foot, the U their A upside down without its bar, the N two stems and a diagonal a stroke wide, and the dot one unit
square on the baseline.

## The animation

`cadfun-word-animated.svg` builds the word as a part is modelled, in 2.7 seconds: the sketch's grid and its two
guides, each letter's outline drawn round and filled (the next letter 0.08 s behind), each then pushed back from its
front face, and the grid gone. What it ends as is `cadfun-word.svg`. After that the depth leans to one side and the
other and back, once every 8 seconds, for as long as the drawing is shown.

It is SMIL, inside the file, so a page may show it as an image. A page that carries the drawing as its own markup
can move it: every face is a `path` with `data-face`, its edge's two ends, and is that edge pushed along the depth,
which the drawing gives as `data-depth` (with `data-built`, the seconds the build takes, and `data-sway`, the lean's
period and reach). A page that takes the faces over removes their `animate` children and sets each `d` itself; the
same markup put in again builds itself again.

The file cannot turn its animation off for a reader who prefers reduced motion. A page that shows it says so itself:

```html
<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="cadfun-word.svg">
  <img src="cadfun-word-animated.svg" height="72" alt="cad.fun">
</picture>
```

## Where they are served

The site's build (`apps/hosted/aws/site.mjs`) copies every drawn file (`.svg`, `.png`, `.ico`) into the site at
`/brand/`, and `favicon.ico` to the root as well, which a browser asks for on any page, the viewer's among them (its
client names no icon of its own). The service's pages name `favicon.svg`, `favicon.ico` and `apple-touch-icon.png` in
their head (`../pages/page.ts`); their header shows `cadfun-mark.svg` (`../pages/logo.ts`), the viewer's navbar
`cadfun-mark-small.svg`, and the landing page's hero and the home's Get started screen the word, building itself
unless the reader prefers less motion (`apps/docs/src/cad-fun/landing.tsx`, `apps/web/src/GetStarted.tsx`).
The site keeps them a day (`Cache-Control`, as `site.mjs`'s `keptFor` gives it).
