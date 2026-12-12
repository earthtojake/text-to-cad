skill: cad

## Request

Design a bent bracket in 2 mm 5052 aluminium for a laser-cut-and-bend shop. Its bend table gives an inside bend radius of 2 mm and a K-factor of 0.42. The flat base is 60 x 40 mm between its two bends. At one end a 25 mm leg is bent 90 degrees up; at the other a 15 mm leg is bent 60 degrees down, the other way (each leg's length is its flat past the bend). A 6 mm hole through the base, centred across its width, its centre 20 mm from the start of the 90 degree bend. Make sure the shop can make it. I want a STEP of the bent part and a DXF flat pattern with the bend lines marked, and I should be able to change the thickness, bend radius and K-factor later.

## Expect

`cad dfm <the bent part> --process sheet --material aluminum --thickness 2 --bend-radius 2 --k-factor 0.42` is OK. The DXF passes `cad dfm <the DXF> --thickness 2` and its drawing checks clean. Its blank (the CUT layer) is 107.435 x 40 mm (to 0.01 mm), with one 6 mm circle. It has two bend lines, each one 40 mm line across the blank: 16.487 mm from the 15 mm leg's end (the 60 degree bend) and 27.230 mm from the 25 mm leg's end (the 90 degree bend). They are on `BEND_UP` and `BEND_DOWN`, one each (they fold opposite ways), drawn dashed. The flat pattern is unfolded from the model, not drawn by hand, and `cad inspect` lists the thickness, bend radius and K-factor as parameters. A STEP of the bent part.
