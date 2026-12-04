# Saved-format fixtures

`xbf8_materials.xbf` is a 15.9 KiB BinXCAF file written by **published cadgen
0.8.0**, build123d 0.11.1 and cadquery-ocp-novtk 7.9.3.1.1, in the format `xbf/8`:
two small boxes and a cylinder in a nested assembly, with materials. The engine reads
`xbf/10` alone, so both its readers refuse this file in one line; the tests hold that
refusal on the bytes an earlier release wrote, which this checkout cannot write. It
also serves as a small whole `.xbf` to cut short. Tests read its saved bytes and never
regenerate it.

`xbf9_materials.xbf` is a 24.4 KiB BinXCAF file written by the engine of release
**0.11.22** (its tagged source), build123d 0.13.0 and cadquery-ocp-novtk 8.0.1.1, in the
format `xbf/9`, its parts keyed by the rule of one read: a box of a material, and a
nested assembly of a painted box and a cylinder of another material. The engine's
kernel reader refuses it in one line, and libcad reads it by that rule; the tests hold
both on the bytes the release before this format wrote, which this checkout cannot
write. Tests read its saved bytes and never regenerate it.
