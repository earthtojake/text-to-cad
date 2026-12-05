"""The regular display modes' finish, as the look (``look.py``) draws them: the look's environment
image and each face's material, which the software renderer's scene (``core.py``) draws; the viewer
draws the same record through three's physical materials (core's ``lib/xbf/xbfLook.js``). Preview
draws a part with a material in the same material (under its own studio's light), so a material
looks one material in every look.

- **The environment** is the look's image (``studio.hdr``: equirectangular, the document's frame,
  decoded as three's HDRLoader decodes it), sampled onto a cube map's six faces (``cube_faces``).
- **A face's material** (``finish``): a part without a material is the look's plain finish over its
  colour raised to the look's power, as is every fill (Parts); a part with one is its colour as
  authored, its metallic, roughness, IOR, emission (colour times strength) and alpha. What the
  raster has no term for is approximated: a clear coat is drawn as the base's roughness eased toward
  the coat's (``COAT_ROUGHNESS``), anisotropy is dropped, and transmission is drawn as what draws
  none draws it: the part at its preview alpha, once (``formats/gltf.py``'s ``drawn_alpha``:
  ``preview_alpha`` of its PBR ``opacity``, ``max(0.15, 1 - 0.7 transmission)`` unless that fades it
  below 1), over the base colour tinted by the transmission colour -- as the viewer's looks without
  transmission and a 3MF draw it.
- **X-ray** is not drawn by this: it is the look's colour-only model (``look.py``).
"""

from __future__ import annotations

import math
from functools import lru_cache
from typing import Any

import numpy as np

from cad._engine.render.look import LOOK

CUBE_SIZE = 256
# A clear coat over a rougher base: the base's roughness moved this far toward the coat's.
COAT_ROUGHNESS = 0.5


def decode_hdr(data: bytes) -> np.ndarray:
    """A Radiance RGBE image (flat or new run-length scanlines) as float32 (H, W, 3), each pixel
    ``m / 255 * 2 ** (e - 128)`` as three's HDRLoader decodes it, rows top first."""
    end = data.index(b"\n\n") + 2
    line = data.index(b"\n", end)
    axes = data[end:line].split()
    if len(axes) != 4 or axes[0] != b"-Y" or axes[2] != b"+X":
        raise ValueError("an environment image is a -Y H +X W Radiance file")
    height, width = int(axes[1]), int(axes[3])
    at = line + 1
    out = np.zeros((height, width, 4), np.uint8)
    for row in range(height):
        if data[at] == 2 and data[at + 1] == 2 and (data[at + 2] << 8 | data[at + 3]) == width:
            at += 4
            for channel in range(4):
                x = 0
                while x < width:
                    count = data[at]
                    at += 1
                    if count > 128:
                        count -= 128
                        out[row, x:x + count, channel] = data[at]
                        at += 1
                    else:
                        out[row, x:x + count, channel] = np.frombuffer(data, np.uint8, count, at)
                        at += count
                    x += count
        else:
            out[row] = np.frombuffer(data, np.uint8, width * 4, at).reshape(width, 4)
            at += width * 4
    scale = np.where(out[..., 3:4] > 0, np.ldexp(1.0, out[..., 3:4].astype(np.int32) - 128) / 255.0, 0.0)
    return (out[..., :3].astype(np.float64) * scale).astype(np.float32)


@lru_cache(maxsize=1)
def environment() -> np.ndarray:
    """The look's environment, its radiance per pixel (H, W, 3)."""
    return decode_hdr(LOOK.environment_path.read_bytes())


def sample(image: np.ndarray, directions: np.ndarray) -> np.ndarray:
    """The equirectangular ``image`` along unit ``directions`` (..., 3), bilinear: columns once
    around +Z from -X through +Y, +X and -Y, rows from +Z to -Z (``look.py``)."""
    height, width = image.shape[:2]
    x, y, z = directions[..., 0], directions[..., 1], directions[..., 2]
    u = 0.5 - np.arctan2(y, x) / (2 * math.pi)
    v = 0.5 - np.arcsin(np.clip(z, -1, 1)) / math.pi
    fx, fy = u * width - 0.5, v * height - 0.5
    x0, y0 = np.floor(fx).astype(int), np.floor(fy).astype(int)
    tx, ty = (fx - x0)[..., None], (fy - y0)[..., None]
    y1 = np.clip(y0 + 1, 0, height - 1)
    y0 = np.clip(y0, 0, height - 1)
    x1, x0 = (x0 + 1) % width, x0 % width
    top = image[y0, x0] * (1 - tx) + image[y0, x1] * tx
    bottom = image[y1, x0] * (1 - tx) + image[y1, x1] * tx
    return top * (1 - ty) + bottom * ty


def cube_faces(image: np.ndarray, size: int = CUBE_SIZE) -> np.ndarray:
    """The six faces (+X, -X, +Y, -Y, +Z, -Z) side by side, (size, 6 size, 3), each in OpenGL's
    orientation of a cube map face, rows top first. OCCT reads a cube map's direction ``c`` as the
    document's ``(c.z, c.x, c.y)`` (measured: its +Y is up), so each texel holds the image there."""
    a = (np.arange(size) + 0.5) / size * 2 - 1
    s, t = np.meshgrid(a, a)
    one = np.ones_like(s)
    faces = [(one, -t, -s), (-one, -t, s), (s, one, t), (s, -one, -t), (s, -t, one), (-s, -t, -one)]
    strips = []
    for face in faces:
        directions = np.stack(face, -1)
        directions /= np.linalg.norm(directions, axis=-1, keepdims=True)
        strips.append(sample(image, directions[..., [2, 0, 1]]))
    return np.concatenate(strips, axis=1)


def linear(value: Any) -> tuple[float, float, float]:
    """A colour as linear RGB: a ``#rrggbb`` (sRGB, as CSS) decoded, an rgb(a) tuple as it is."""
    if isinstance(value, str):
        encoded = [int(value.lstrip("#")[at:at + 2], 16) / 255 for at in (0, 2, 4)]
        return tuple(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in encoded)
    return tuple(float(c) for c in value[:3])


def finish(rgba: Any, material: dict[str, Any] | None) -> dict[str, Any]:
    """What a face is drawn as: ``rgba`` its colour (linear, as the structure holds it, or a
    ``#rrggbb`` fill), ``material`` the structure's material for it, or None. Base colour, alpha,
    metallic, roughness, IOR and emission, every approximation applied: its scalar look, its texture
    maps left out (the mesh has no UVs; the structure names them, ``untextured``), as the viewer's
    scene (``xbfLookParameters``) and a GLB (``export/glb.py``) leave them out."""
    colour = linear(rgba if rgba is not None else LOOK.fill)
    alpha = float(rgba[3]) if isinstance(rgba, (tuple, list)) and len(rgba) > 3 else 1.0
    if material is None:
        return {"color": tuple(value ** LOOK.colour_power for value in colour), "alpha": alpha,
                "metallic": LOOK.plain.metallic, "roughness": LOOK.plain.roughness, "ior": LOOK.plain.ior,
                "emission": (0.0, 0.0, 0.0)}
    material = material["pbr"]["values"]
    roughness = float(material.get("roughness") if material.get("roughness") is not None else 0.5)
    coat = float(material.get("clearcoat") or 0.0)
    if coat > 0:
        target = float(material.get("clearcoatRoughness") or 0.0)
        roughness += (target - roughness) * COAT_ROUGHNESS * coat
    transmission = float(material.get("transmission") or 0.0)
    if transmission > 0:
        from cad._engine.formats.gltf import drawn_alpha

        tint = material.get("attenuationColor") or (1.0, 1.0, 1.0)
        colour = tuple(c * float(t) for c, t in zip(colour, tint))
        # Drawn with no transmission, so at its preview, once: its PBR fade where it has one, else the
        # alpha build123d's setter infers from the transmission. Its colour's alpha is that inference
        # already, or a value that cannot be told from one, so it is not applied again (``drawn_alpha``).
        alpha = drawn_alpha(alpha, material)
    strength = float(material.get("emissiveIntensity") if material.get("emissiveIntensity") is not None else 1.0)
    emission = tuple(float(value) * strength for value in (material.get("emissive") or (0.0, 0.0, 0.0)))
    return {"color": colour, "alpha": alpha, "metallic": float(material.get("metalness") or 0.0),
            "roughness": roughness, "ior": float(material.get("ior") or 1.5), "emission": emission}
