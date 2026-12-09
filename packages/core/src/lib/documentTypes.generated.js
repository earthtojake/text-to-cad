// GENERATED from the library's document type registry (cad.registry): do not edit.
// Regenerate with `python -m cad.registry --js > packages/core/src/lib/documentTypes.generated.js`;
// tests/python/packages/cad/test_registry.py fails when this file and the registry differ.
export const DOCUMENT_TYPE_REGISTRY = Object.freeze({
  "operations": [
    "export",
    "snapshot",
    "inspect",
    "dfm",
    "interference",
    "solve",
    "ranges",
    "validate"
  ],
  "views": [
    "document",
    "mesh",
    "drawing",
    "robot",
    "plot",
    "field"
  ],
  "documentTypes": [
    {
      "id": "xbf",
      "title": "XBF",
      "wire": "xbf",
      "extensions": [
        ".xbf"
      ],
      "mime": "application/octet-stream",
      "view": "document",
      "operations": [
        "export",
        "snapshot",
        "inspect",
        "dfm",
        "interference",
        "solve",
        "ranges"
      ],
      "decorator": true,
      "held": true
    },
    {
      "id": "step",
      "title": "STEP",
      "wire": "step",
      "extensions": [
        ".step",
        ".stp"
      ],
      "mime": "application/step",
      "view": "document",
      "operations": [
        "export",
        "snapshot",
        "inspect",
        "dfm",
        "interference",
        "solve",
        "ranges"
      ],
      "decorator": true,
      "held": false
    },
    {
      "id": "stl",
      "title": "STL",
      "wire": "stl",
      "extensions": [
        ".stl"
      ],
      "mime": "model/stl",
      "view": "mesh",
      "operations": [
        "export",
        "snapshot",
        "dfm"
      ],
      "decorator": true,
      "held": false
    },
    {
      "id": "glb",
      "title": "GLB",
      "wire": "glb",
      "extensions": [
        ".glb"
      ],
      "mime": "model/gltf-binary",
      "view": "mesh",
      "operations": [
        "export",
        "snapshot",
        "inspect",
        "dfm"
      ],
      "decorator": true,
      "held": false
    },
    {
      "id": "threemf",
      "title": "3MF",
      "wire": "3mf",
      "extensions": [
        ".3mf"
      ],
      "mime": "model/3mf",
      "view": "mesh",
      "operations": [
        "export",
        "snapshot",
        "dfm"
      ],
      "decorator": true,
      "held": false
    },
    {
      "id": "dxf",
      "title": "DXF",
      "wire": "dxf",
      "extensions": [
        ".dxf"
      ],
      "mime": "application/dxf",
      "view": "drawing",
      "operations": [
        "snapshot",
        "dfm",
        "validate"
      ],
      "decorator": true,
      "held": false
    },
    {
      "id": "urdf",
      "title": "URDF",
      "wire": "urdf",
      "extensions": [
        ".urdf"
      ],
      "mime": "application/xml; charset=utf-8",
      "view": "robot",
      "operations": [
        "snapshot",
        "validate"
      ],
      "decorator": false,
      "held": false
    },
    {
      "id": "srdf",
      "title": "SRDF",
      "wire": "srdf",
      "extensions": [
        ".srdf"
      ],
      "mime": "application/xml; charset=utf-8",
      "view": "robot",
      "operations": [
        "snapshot",
        "validate"
      ],
      "decorator": false,
      "held": false
    },
    {
      "id": "kicad_pcb",
      "title": "KiCad PCB",
      "wire": "kicad_pcb",
      "extensions": [
        ".kicad_pcb"
      ],
      "mime": "text/plain; charset=utf-8",
      "view": "plot",
      "operations": [
        "export"
      ],
      "decorator": false,
      "held": false
    },
    {
      "id": "kicad_sch",
      "title": "KiCad schematic",
      "wire": "kicad_sch",
      "extensions": [
        ".kicad_sch"
      ],
      "mime": "text/plain; charset=utf-8",
      "view": "plot",
      "operations": [
        "export"
      ],
      "decorator": false,
      "held": false
    },
    {
      "id": "gsl",
      "title": "GSL",
      "wire": "gsl",
      "extensions": [
        ".gsl"
      ],
      "mime": "text/plain; charset=utf-8",
      "view": "field",
      "operations": [
        "export",
        "snapshot",
        "validate"
      ],
      "decorator": false,
      "held": false
    }
  ],
  "aliases": {
    "model": "xbf"
  },
  "kept": {
    "local": [
      "xbf",
      "step",
      "stl",
      "glb",
      "threemf",
      "dxf",
      "urdf",
      "srdf",
      "kicad_pcb",
      "kicad_sch",
      "gsl"
    ],
    "hosted": [
      "xbf",
      "step",
      "stl",
      "threemf",
      "glb",
      "dxf"
    ]
  }
});
