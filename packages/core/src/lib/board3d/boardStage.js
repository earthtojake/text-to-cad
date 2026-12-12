/**
 * A board's stage, as its Preview draws it: the bare board as a kit scene (`lib/viewer/sceneContract.js`) — a slab
 * cut to the outline and as thick as the board, casting its shadow, and on its two faces the 2D drawer's pictures of
 * the two sides (`boardFaces.js`) as lit surfaces: matte, the pictures' sRGB decoded to the linear light they are lit
 * in. A board whose stack-up names its colours (`plot2d/stackup.js`), shown whole (Board mode), has each side as it is
 * made and its edge the substrate's colour, as KiCad's 3D viewer draws it with the stack-up's colours.
 *
 * Its frame is `boardFrame.js`'s: the front face at z = 0, the back at z = -thickness. Holes are not cut: a hole
 * reads as one because the 2D drawer paints it in the canvas colour.
 *
 * three.js is passed in; nothing here touches the document but through `createCanvas`.
 *
 * Importing this module has no environmental effects.
 */
import { BOARD_THICKNESS_MM, faceZ } from "./boardFrame.js";
import { FACE_PIXELS, createFaceRasters, faceUv } from "./boardFaces.js";
import { pointInPolygon } from "../board2d/geometry.js";
import { boardDisplayAsMade } from "../plot2d/boardDisplay.js";
import { boardFinish } from "../plot2d/stackup.js";

// How far a face's picture stands off the slab, so it does not fight it for depth.
const FACE_LIFT_MM = 0.01;
// A face's finish: matte, so the lights' glare does not wash its picture out.
const FACE_ROUGHNESS = 0.8;
// The slab's edge: FR4's tan, darker on the dark canvas (a board made in its stack-up's colours: its substrate's).
const EDGE_COLORS = Object.freeze({ dark: 0x6f6240, light: 0xb9a66a });

const area = ring => ring.reduce((sum, [x, y], index) => { const [nx, ny] = ring[(index + 1) % ring.length]; return sum + x * ny - nx * y; }, 0) / 2;

/**
 * The outline's rings on the page: the largest the board, those inside it its cut-outs.
 * @returns {{ outer: [number, number][], holes: [number, number][][] } | null}
 */
export function outlineRings(outline, sheet) {
  const dx = sheet.x || 0, dy = sheet.y || 0;
  const rings = (outline || []).map(ring => ring.map(([x, y]) => [x + dx, y + dy]))
    .map(ring => (ring.length > 1 && ring[0][0] === ring.at(-1)[0] && ring[0][1] === ring.at(-1)[1] ? ring.slice(0, -1) : ring))
    .filter(ring => ring.length >= 3);
  if (!rings.length) {
    const w = sheet.width, h = sheet.height;
    return { outer: [[dx, dy], [dx + w, dy], [dx + w, dy + h], [dx, dy + h]], holes: [] };
  }
  rings.sort((a, b) => Math.abs(area(b)) - Math.abs(area(a)));
  const [outer, ...rest] = rings;
  return { outer, holes: rest.filter(ring => pointInPolygon(ring[0], outer)) };
}

/**
 * @param {typeof import("three")} THREE
 * @param {{ layout: object, outline: number[][][] | null, thickness?: number, theme: "light" | "dark",
 *   createCanvas?: () => HTMLCanvasElement }} options
 *   `outline`: the board's outline as the payload carries it (`board.outline`, page millimetres).
 */
export function createBoardStage(THREE, { layout, outline, thickness = BOARD_THICKNESS_MM, theme = "dark", createCanvas }) {
  const sheet = layout.sheets[0];
  const rings = outlineRings(outline, sheet);
  const toShape = (ring, Kind) => new Kind(ring.map(([x, y]) => new THREE.Vector2(x, -y)));
  const shape = toShape(rings.outer, THREE.Shape);
  shape.holes = rings.holes.map(ring => toShape(ring, THREE.Path));

  const group = new THREE.Group();
  group.name = "board";
  const slabGeometry = new THREE.ExtrudeGeometry(shape, { depth: thickness, bevelEnabled: false, curveSegments: 8 });
  // What the board is made in (its stack-up's colours), when its file names them: its faces and its edge are drawn in them.
  const finish = boardFinish(layout.board?.stackup);
  const edgeColor = (display, scheme) => (finish && boardDisplayAsMade(display) ? finish.substrate : EDGE_COLORS[scheme] ?? EDGE_COLORS.dark);
  const slabMaterial = new THREE.MeshStandardMaterial({ color: EDGE_COLORS[theme] ?? EDGE_COLORS.dark, roughness: 0.85, metalness: 0 });
  const slab = new THREE.Mesh(slabGeometry, slabMaterial);
  slab.position.z = -thickness;
  slab.castShadow = true;
  group.add(slab);

  // A face: the outline's triangles, each vertex at its sheet point on the side's raster, a matte surface in its
  // picture's colours (solder mask over a laminate) under the host's lights.
  const face = side => {
    const geometry = new THREE.ShapeGeometry(shape, 8);
    const position = geometry.getAttribute("position"), uv = geometry.getAttribute("uv");
    for (let index = 0; index < position.count; index += 1) {
      const [u, v] = faceUv([position.getX(index), -position.getY(index)], sheet, side);
      uv.setXY(index, u, v);
    }
    const map = new THREE.Texture();
    map.colorSpace = THREE.SRGBColorSpace;
    map.generateMipmaps = true;
    map.minFilter = THREE.LinearMipmapLinearFilter;
    map.magFilter = THREE.LinearFilter;
    const material = new THREE.MeshStandardMaterial({ map, roughness: FACE_ROUGHNESS, metalness: 0,
      side: side === "bottom" ? THREE.BackSide : THREE.FrontSide });
    const mesh = new THREE.Mesh(geometry, material);
    mesh.position.z = side === "bottom" ? faceZ(side, thickness) - FACE_LIFT_MM : FACE_LIFT_MM;
    mesh.visible = false;
    group.add(mesh);
    return mesh;
  };
  const faces = { top: face("top"), bottom: face("bottom") };

  let renderer = null;
  const maxSize = () => Math.max(1024, Number(renderer?.capabilities?.maxTextureSize) || 4096);
  let rasters = null;
  let software = false;
  const rastersNow = () => (rasters ||= createFaceRasters({ layout, sheet, createCanvas, maxSize: maxSize(), maxPixels: software ? FACE_PIXELS / 4 : FACE_PIXELS }));
  // What each face shows: its Display drawn (by key), or not yet.
  let look = null;
  const drawnKey = { top: "", bottom: "" };

  // The scratch canvas into a face's texture, uploaded now: the next draw reuses the canvas.
  const drawFace = side => {
    if (!renderer || !look || drawnKey[side] === look.key) return false;
    const mesh = faces[side], map = mesh.material.map;
    map.anisotropy = Math.min(8, Number(renderer.capabilities?.getMaxAnisotropy?.()) || 1);
    map.image = rastersNow().drawFace(side, { ...look, finish });
    map.needsUpdate = true;
    renderer.initTexture(map);
    mesh.visible = true;
    drawnKey[side] = look.key;
    return true;
  };

  const minX = Math.min(...rings.outer.map(p => p[0])), maxX = Math.max(...rings.outer.map(p => p[0]));
  const minY = Math.min(...rings.outer.map(p => p[1])), maxY = Math.max(...rings.outer.map(p => p[1]));
  const bounds = Object.freeze({ min: [minX, 0 - maxY, -thickness], max: [maxX, 0 - minY, 0] });

  return {
    object3D: group,
    // The slab's box: what the camera is grounded on and what 100% means.
    bounds,
    sheet,
    /** Fit to be seen (`lib/viewer/sceneContract.js`): both faces hold their pictures, not the bare slab. */
    presentable: () => Boolean(drawnKey.top && drawnKey.bottom),
    /**
     * The WebGL renderer the faces are uploaded through (the viewport's; a new one after a lost context).
     * On a software renderer (`softwareRendering`) a face takes a quarter of the budget.
     */
    setRenderer(next, { softwareRendering = false } = {}) {
      if (renderer === next) return;
      renderer = next;
      software = softwareRendering;
      drawnKey.top = drawnKey.bottom = "";
      rasters?.dispose();
      rasters = null;
      drawFace("top"); drawFace("bottom");
    },
    /**
     * What the faces draw: the Display and the theme, as the 2D view draws them at `lineScale` pixels a
     * millimetre (`boardFaces.js`). A change redraws both faces; a change of side alone redraws nothing.
     */
    setLook({ display, theme: scheme, lineScale = 0 }) {
      const { side, ...rest } = display;
      look = { display, theme: scheme, lineScale, key: JSON.stringify([rest, scheme, Math.round(lineScale * 100)]) };
      slabMaterial.color.set(edgeColor(display, scheme));
      const top = drawFace("top"), bottom = drawFace("bottom");
      return top || bottom;
    },
    dispose() {
      for (const mesh of Object.values(faces)) { mesh.material.map.dispose(); mesh.material.dispose(); mesh.geometry.dispose(); }
      slabGeometry.dispose();
      slabMaterial.dispose();
      rasters?.dispose();
      rasters = null;
      renderer = null;
    }
  };
}
