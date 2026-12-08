# Asking the field

Read this to answer a question about a model with a number or a proof: a size, a wall, a clearance,
whether two bodies meet, a volume or a mass, or whether something holds at every value of a
parameter.

- [A request](#a-request)
- [A point, a face, a size](#a-point-a-face-a-size)
- [Clearance and interference](#clearance-and-interference)
- [Wall thickness](#wall-thickness)
- [Volume and mass](#volume-and-mass)
- [In a script](#in-a-script)

## A request

A request is one JSON object, in a file for `cad run gsl eval FILE` or on a line of
`cad run gsl eval --stdio`. Beside its `op`:

| Field | Is |
| --- | --- |
| `source` | The `.gsl`, by its path |
| `expr`, or `exprs` for `eval` | Any GSL in the model's scope: a name (`pin`), or an expression of names (`max(housing, pin)`, `body + 1`). Left out, the union of the model's returns (`eval`: each return) |
| `region` | A box `[x0, y0, z0, x1, y1, z1]` in mm. Give the `@scene` box: a tighter one leaves out, silently, what a blend adds outside it |
| `defs` | GSL statements that give names other values for this request: `"pinR = 5.5;"` |

The answer is one line of JSON: `"ok": true` and the op's fields, or `"ok": false` with `gsl`'s
`"error"` (a name the model does not have, an op that does not exist). The examples ask `fit.gsl`:

```gsl
@scene(80)

// A pin standing in a housing's bore: two bodies, each asked about by its name.
@range(4.0, 5.6) pinR = 5.0;
boreR = 6.0;

housing = differenceSharp(boxCentered([0, 0, 10], [30, 30, 20]), cylinderZ(vector.zero, boreR));
pin = cylinderCapped([0, 0, 2], [0, 0, 18], pinR);

return housing, pin;
```

## A point, a face, a size

```json
{"op": "eval", "source": "fit.gsl", "exprs": ["housing", "pin"], "points": [[5.5, 0, 10], [10, 0, 10]]}
{"op": "surface", "source": "fit.gsl", "expr": "housing", "points": [[20, 0, 10]]}
{"op": "bounds", "source": "fit.gsl", "expr": "pin"}
```

- **`eval`** gives each expression's value and gradient at each point: negative inside, positive
  outside, and where the field is a true distance, how far from the nearest surface. Here `housing`
  reads 0.5 and -4, and `pin` 0.5 and 5: the first point is in the gap, 0.5 mm from each body. A
  blend, a lattice and a field scaled or summed by hand are not true distances: their sign holds,
  their size does not.
- **`surface`** moves each point onto the surface and gives the normal there: `[20, 0, 10]` lands on
  `[15, 0, 10]`, the housing's side, with normal `[1, 0, 0]`.
- **`bounds`** gives a box, `bboxMin` and `bboxMax`. With `"proven": true` it holds the whole part and
  stands off it by at most `cellSize` (0.006 mm here), so a box larger than the part by more is
  material where none was meant. With `"proven": false` (a lattice, and some library shapes) it is a
  fit on a coarse grid, out by millimetres either way: read no size from it. Ask for a plainer body of
  the model, or probe its faces with `eval`.

## Clearance and interference

Where two bodies are apart, `max(a, b)` is positive everywhere, and its least value is half the gap
between them. Where they overlap, it is negative inside the overlap.

```json
{"op": "certify", "source": "fit.gsl", "expr": "max(housing, pin)", "region": [-40, -40, -40, 40, 40, 40], "threshold": 0.45}
{"op": "certify", "source": "fit.gsl", "expr": "max(housing, pin)", "region": [-40, -40, -40, 40, 40, 40], "threshold": 0.25, "overSliders": true}
{"op": "extremum", "source": "fit.gsl", "expr": "max(housing, pin)", "region": [-40, -40, -40, 40, 40, 40], "defs": "pinR = 6.5;"}
```

- **`certify`** proves that `expr` stays at or above `threshold` over the whole region. The first
  request answers `"verdict": "proven"`: the gap is at least 0.9 mm. A threshold of 0 asks only that
  the bodies never overlap.
- **`"overSliders": true`** asks it for every value of every parameter at once. The second answers
  `"disproven"`, with `"counterParams": {"pinR": [5.55, 5.6]}` and a `counterBox`: a gap of 0.5 mm is
  not kept once `pinR` passes 5.55, and the box is where. At a threshold of 0.15 it is `proven`.
- **`indeterminate` is no answer.** It comes of a threshold at the very value the field reaches (0.5
  here, the gap being 1.0 exactly) and of a large region of a lattice. Ask a little under the value,
  over a small box where a lattice is in it, or measure with `extremum` and `eval`.
- **`extremum`** finds the least value and where. The third request answers a `min` of -0.249 at
  `minAt` (5.9, -2.1, 12.2): with a 6.5 mm pin the bodies overlap there, by twice that depth. `min` is
  a value the search found, so the true least is no higher; `minLower` is the bound below it, which
  holds for true distances; `"minConverged": false` says the two had not met when the search stopped.
  At `pinR = 5` its `min` is 0.501: half the 1.0 mm gap.

## Wall thickness

- **A wall the model makes by `shell(d, t, bias)`** is `t` thick where `d` is a true distance.
- **At a place, in any field**: `surface` puts a point on the wall's face and gives the normal;
  `eval` at steps along the inward normal finds where the field turns positive again, which is the
  far side ([In a script](#in-a-script)). On the housing's side the wall is 9 mm, out to the bore.
- **The thinnest wall anywhere** is measured on the mesh, by the cad skill's printing check
  (`cad glb dfm part.glb --process printing --technology fdm`, its `walls min`).

## Volume and mass

```json
{"op": "volume", "source": "fit.gsl", "expr": "pin", "region": [-40, -40, -40, 40, 40, 40]}
```

`volume` brackets the volume where `expr` is negative: `lowerMm3` 1225.3 and `upperMm3` 1287.2 for
the pin, whose volume is 1256.6. The bracket is a few percent wide on a plain body
(`relativeTolerance` narrows it a little), and `"converged": false` with `"reason": "time"` means it
stopped after 10 seconds (`timeLimit`) with a bracket wider than asked: on a lattice, too wide to use.

For a mass, multiply by the material's density (mm3 times g/cm3, over 1000, is grams). Where the
bracket is too wide, take the volume of the checked mesh (`cad gsl validate part.gsl --json`,
`measurements.volume_mm3`), and say which of the two the figure is. A model's returns are separate
bodies: ask for each by name.

## In a script

`omega_core.Session` asks the same questions from Python, for a loop or a sum over the answers:

```python
# ask.py, run with: cad run ask.py
from omega_core import Session

with Session() as gsl:
    part = gsl.document("fit.gsl")
    scene = (-40, -40, -40, 40, 40, 40)   # the @scene box: x0, y0, z0, x1, y1, z1

    # Is the gap at least 0.3 mm at every value of every parameter?
    proof = part.certify("max(housing, pin)", region=scene, threshold=0.15, over_sliders=True)
    print(proof.verdict, proof.counter_params, proof.counter_box)

    # The housing's wall at a place: onto its surface, then inward along the normal to the far side.
    hit = part.surface([(20, 0, 10)], "housing")[0]
    steps = [0.01 * i for i in range(1, 3001)]
    inward = [[hit.point[k] - hit.normal[k] * s for k in range(3)] for s in steps]
    values = part.eval("housing", inward)["housing"].values
    print(hit.point, next(s for s, v in zip(steps, values) if v > 0))
```

```text
proven None None
(15, 0, 10) 9.01
```

Its methods are the ops (`describe`, `eval`, `surface`, `bounds`, `certify`, `extremum`, `volume`),
with the request's fields as arguments in snake case.
