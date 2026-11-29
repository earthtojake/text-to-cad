# Saved-format fixtures

`xbf8_materials.xbf` is a 15.9 KiB BinXCAF file written by **published cadgen
0.8.0**, build123d 0.11.1 and cadquery-ocp-novtk 7.9.3.1.1, in the format `xbf/8`:
two small boxes and a cylinder in a nested assembly, with materials. The engine reads
`xbf/9` alone, so both its readers refuse this file in one line; the tests hold that
refusal on the bytes an earlier release wrote, which this checkout cannot write. It
also serves as a small whole `.xbf` to cut short. Tests read its saved bytes and never
regenerate it.
