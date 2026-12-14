# Desert sandworm

An implicit model: a desert sandworm rearing out of a sandstone plinth, its maw open toward the viewer,
with ten weathered hoodoos round its base. It is one file, [`sandworm.gsl`](sandworm.gsl), and no
mesh: one signed-distance field with its paint, which the viewer draws on the GPU as it is written.

```bash
cad viewer --json models/sandworm/sandworm.gsl   # its page, with a slider for each parameter
```

## What is in it

About 500 lines (364 of code). Every detail is procedural, built from the field's own functions:

- **The maw:** 1,214 baleen needles in 14 layers that stack down the throat, from 104 in the outer ring
  to 67 deep inside. Each needle has its own length, thickness, sweep and hooked tip.
- **The hide:** about 17 shingled segment rings, broken into about 220 tilted, worn plates, with cracks at
  the seams, patches of fine crazing (a wrapped 2D Voronoi network) and two layers of grain.
- **The rim:** 90 fractured stone blocks round the mouth, from a second Voronoi network.
- **The base:** a plinth with sand ripples and ten hoodoos, each with a flared foot, a waist, a cap rock,
  wind flutes and uneven bedding.

The texture noise is made of cosine wavefields rather than the library's hashed noise, which costs
about forty times as much.

## Sliders

| Parameter | Range | Default | What it does |
| --- | --- | --- | --- |
| `height` | 150 to 200 mm | 180 | the whole piece's height; everything scales with it |
| `lean` | -8 to 8° | 5 | the body's sideways lean |
| `headTilt` | 70 to 100° | 90 | how far the neck bends toward the viewer |
| `mawOpen` | 0.60 to 0.84 | 0.78 | the maw's opening as a share of the head's radius |
| `spineCount` | 40 to 160 | 104 | needles in the outer ring (the inner layers keep their share) |
| `roughness` | 0 to 1.5 | 1 | the hide's relief, from smooth clay to deep plates |
| `build` | 0 to 6 | 6 | builds the piece up: 0 is an empty stage, 6 the finished model |

`build` animates the design. From 0 to 2.6 the plinth, the body, the hoodoos (one at a time) and the rim
each swell from a point and fuse, and the maw opens like an iris to uncover the needles. From 2.6 to 4.1
the hide gains its rings, plates, cracks and grain, and from 4.1 to 5.6 the hoodoos weather and the
sand ripples. Grey clay warms to sandstone along the way. Every value in between is a whole, clean shape,
and at 6 the field is the finished model.

## Limits

- **A heavy field.** omega's CPU renderer takes about 1.5 to 6 minutes for a 1200 px view. On an RTX
  4090 the viewer's path tracer takes about 2 s a sample at 1920 × 1080 (a clean frame is about 64
  samples). The live view on a modest GPU will be slow.
- **Never meshed.** `cad gsl validate` and `cad gsl export` mesh the field, and at this much detail
  that has not finished: a GLB of an earlier version ran 42 minutes at octree depth 8 without
  ending. This is a model to look at, not a print part.
- **A distance bound, not an exact distance.** The value shrinks toward the surface the way a distance
  does, and the zero surface is exact, but away from it the number is not a true distance in millimetres.
