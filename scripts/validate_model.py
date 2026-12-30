#!/usr/bin/env python3
"""
Automated Red/Green compliance validator for Minecraft Blockbench models (.bbmodel & optional .json).

Architecture:
  Dispatches by --format so new formats (entity / geckolib) can plug in cleanly without
  entangling java_block rules.

Currently implemented: --format java_block
Checks:
  1. Java coordinate bounds [-16, 32]
  2. Zero 3D Mixels (integer >= 1px dimensions; clean 2-face planes with 4 zero-area edge faces disabled)
  3. Classic vanilla single-axis rotations in {-45, -22.5, 0, 22.5, 45}
  4. Strict 1:1 (16x) texel density, project UV resolution match, integer pixel UVs, bounds & alpha hygiene
  5. Axis-aligned coplanar Z-fighting detection
  6. Multi-block grid alignment check (flags 2-block models straddling 3 cells like [-8..24] instead of [0..32])
  7. Occluded static internal face culling check (warns when a solid cube face is 100% covered by flush neighbor cubes)
  8. Optional Java .json cross-check (--json) and optional display slots (--check-display)
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import math
import sys
from pathlib import Path
from typing import Any

from PIL import Image

EPS = 1e-4
VALID_VANILLA_ANGLES = (-45.0, -22.5, 0.0, 22.5, 45.0)
VALID_THIN_THICKNESSES = (0.25, 0.5)
ALL_FACES = ("north", "south", "east", "west", "up", "down")
REQUIRED_DISPLAY_SLOTS = (
    "gui",
    "ground",
    "fixed",
    "firstperson_righthand",
    "thirdperson_righthand",
)


def is_close_int(v: float, tol: float = EPS) -> bool:
    return abs(v - round(v)) <= tol


def is_close_half(v: float, tol: float = EPS) -> bool:
    return abs(v * 2.0 - round(v * 2.0)) <= tol


def is_close_quarter(v: float, tol: float = EPS) -> bool:
    return abs(v * 4.0 - round(v * 4.0)) <= tol


def is_thin_thickness(d: float, tol: float = EPS) -> bool:
    return any(abs(d - tv) <= tol for tv in VALID_THIN_THICKNESSES)


def face_geom_dims(face: str, dx: float, dy: float, dz: float) -> tuple[float, float]:
    if face in ("north", "south"):
        return dx, dy
    if face in ("east", "west"):
        return dz, dy
    return dx, dz


def plane_valid_faces(zero_axis: int) -> tuple[str, str]:
    if zero_axis == 0:
        return ("east", "west")
    if zero_axis == 1:
        return ("up", "down")
    return ("north", "south")


def decode_texture_image(tex: dict[str, Any], base_dir: Path) -> Image.Image | None:
    src = tex.get("source")
    if isinstance(src, str) and src.startswith("data:image/"):
        try:
            _, b64 = src.split(",", 1)
            return Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGBA")
        except Exception:
            return None
    for key in ("path", "relative_path", "name"):
        p = tex.get(key)
        if isinstance(p, str) and p:
            cand = Path(p) if Path(p).is_absolute() else base_dir / p
            if cand.exists():
                try:
                    return Image.open(cand).convert("RGBA")
                except Exception:
                    pass
    return None


def resolve_texture(ref: Any, textures: list[dict[str, Any]]) -> tuple[int | None, dict[str, Any] | None]:
    if ref is None or ref is False:
        return None, None
    if isinstance(ref, int) and 0 <= ref < len(textures):
        return ref, textures[ref]
    if isinstance(ref, str):
        for idx, t in enumerate(textures):
            if ref in (str(idx), t.get("id"), t.get("uuid"), t.get("name")):
                return idx, t
    return None, None


def face_is_enabled(face_data: Any) -> bool:
    if not isinstance(face_data, dict):
        return False
    tex = face_data.get("texture")
    return tex is not None and tex is not False


def check_aabb_zfighting(
    cubes: list[dict[str, Any]], errors: list[str]
) -> None:
    # Check pairs of unrotated cubes for coplanar overlapping enabled faces
    aligned: list[tuple[str, list[float], list[float], set[str]]] = []
    for c in cubes:
        rot = c.get("rotation") or [0.0, 0.0, 0.0]
        if any(abs(float(a)) > EPS for a in rot):
            continue
        f = [float(v) for v in c.get("from", [0, 0, 0])]
        t = [float(v) for v in c.get("to", [0, 0, 0])]
        inf = float(c.get("inflate", 0.0))
        lo = [min(f[i], t[i]) - inf for i in range(3)]
        hi = [max(f[i], t[i]) + inf for i in range(3)]
        faces = c.get("faces", {})
        enabled = {fn for fn in ALL_FACES if face_is_enabled(faces.get(fn))}
        aligned.append((str(c.get("name", "unnamed")), lo, hi, enabled))

    # Each face maps to (axis, use_hi, u_axis, v_axis)
    face_plane = {
        "west": (0, False, 1, 2),
        "east": (0, True, 1, 2),
        "down": (1, False, 0, 2),
        "up": (1, True, 0, 2),
        "north": (2, False, 0, 1),
        "south": (2, True, 0, 1),
    }

    for i in range(len(aligned)):
        n1, lo1, hi1, en1 = aligned[i]
        for j in range(i + 1, len(aligned)):
            n2, lo2, hi2, en2 = aligned[j]
            for fn in en1.intersection(en2):
                ax, is_hi, uax, vax = face_plane[fn]
                coord1 = hi1[ax] if is_hi else lo1[ax]
                coord2 = hi2[ax] if is_hi else lo2[ax]
                if abs(coord1 - coord2) <= EPS:
                    ou = min(hi1[uax], hi2[uax]) - max(lo1[uax], lo2[uax])
                    ov = min(hi1[vax], hi2[vax]) - max(lo1[vax], lo2[vax])
                    if ou > EPS and ov > EPS:
                        errors.append(
                            f"Coplanar Z-fighting on '{fn}' face (coord={coord1:g}) between '{n1}' and '{n2}' (overlap {ou:.2f}x{ov:.2f})."
                        )


def rect_covered_by_union(
    target: tuple[float, float, float, float],
    coverers: list[tuple[float, float, float, float]],
) -> bool:
    """Return True iff target 2D rectangle (u0, v0, u1, v1) is 100% covered by union of coverers."""
    tu0, tv0, tu1, tv1 = target
    if tu1 - tu0 <= EPS or tv1 - tv0 <= EPS or not coverers:
        return False
    clipped: list[tuple[float, float, float, float]] = []
    us = {tu0, tu1}
    vs = {tv0, tv1}
    for cu0, cv0, cu1, cv1 in coverers:
        u0, u1 = max(tu0, cu0), min(tu1, cu1)
        v0, v1 = max(tv0, cv0), min(tv1, cv1)
        if u1 - u0 > EPS and v1 - v0 > EPS:
            clipped.append((u0, v0, u1, v1))
            us.add(u0)
            us.add(u1)
            vs.add(v0)
            vs.add(v1)
    if not clipped:
        return False

    def dedup_sorted(vals: set[float]) -> list[float]:
        out: list[float] = []
        for x in sorted(vals):
            if not out or x - out[-1] > EPS:
                out.append(x)
        return out

    u_grid = dedup_sorted(us)
    v_grid = dedup_sorted(vs)
    for i in range(len(u_grid) - 1):
        mu = (u_grid[i] + u_grid[i + 1]) / 2.0
        for j in range(len(v_grid) - 1):
            mv = (v_grid[j] + v_grid[j + 1]) / 2.0
            if not any(cu0 - EPS <= mu <= cu1 + EPS and cv0 - EPS <= mv <= cv1 + EPS for cu0, cv0, cu1, cv1 in clipped):
                return False
    return True


def check_occluded_fused_faces(
    cubes: list[dict[str, Any]], warnings: list[str], strict_cull: bool, errors: list[str]
) -> None:
    """Detect enabled faces of solid unrotated cubes that are 100% occluded by flush solid neighbor cubes."""
    solids: list[tuple[str, list[float], list[float], set[str]]] = []
    for idx, c in enumerate(cubes):
        rot = c.get("rotation") or [0.0, 0.0, 0.0]
        if any(abs(float(a)) > EPS for a in rot):
            continue
        f = [float(v) for v in c.get("from", [0, 0, 0])]
        t = [float(v) for v in c.get("to", [0, 0, 0])]
        inf = float(c.get("inflate", 0.0))
        lo = [min(f[i], t[i]) - inf for i in range(3)]
        hi = [max(f[i], t[i]) + inf for i in range(3)]
        if any(hi[i] - lo[i] <= EPS for i in range(3)):
            continue
        faces = c.get("faces", {})
        enabled = {fn for fn in ALL_FACES if face_is_enabled(faces.get(fn))}
        solids.append((str(c.get("name", f"cube_{idx}")), lo, hi, enabled))

    # For each face: (axis, is_hi_of_A, u_axis, v_axis)
    # A solid neighbor B sits flush outside A's face if B's opposite side equals A's face plane
    face_spec = {
        "west": (0, False, 1, 2),
        "east": (0, True, 1, 2),
        "down": (1, False, 0, 2),
        "up": (1, True, 0, 2),
        "north": (2, False, 0, 1),
        "south": (2, True, 0, 1),
    }

    target_list = errors if strict_cull else warnings
    for i, (name_a, lo_a, hi_a, en_a) in enumerate(solids):
        for fn in ALL_FACES:
            if fn not in en_a:
                continue
            ax, is_hi, uax, vax = face_spec[fn]
            plane_a = hi_a[ax] if is_hi else lo_a[ax]
            rect_a = (lo_a[uax], lo_a[vax], hi_a[uax], hi_a[vax])
            coverers: list[tuple[float, float, float, float]] = []
            by_names: list[str] = []
            for j, (name_b, lo_b, hi_b, _) in enumerate(solids):
                if i == j:
                    continue
                # B covers A's face if B touches flush on the outside (lo_b == hi_a for is_hi; hi_b == lo_a for not is_hi)
                # OR B strictly encloses the plane (lo_b < plane_a < hi_b)
                touches_outside = abs((lo_b[ax] if is_hi else hi_b[ax]) - plane_a) <= EPS
                encloses_plane = lo_b[ax] < plane_a - EPS and hi_b[ax] > plane_a + EPS
                if touches_outside or encloses_plane:
                    ou = min(rect_a[2], hi_b[uax]) - max(rect_a[0], lo_b[uax])
                    ov = min(rect_a[3], hi_b[vax]) - max(rect_a[1], lo_b[vax])
                    if ou > EPS and ov > EPS:
                        coverers.append((lo_b[uax], lo_b[vax], hi_b[uax], hi_b[vax]))
                        by_names.append(name_b)
            if rect_covered_by_union(rect_a, coverers):
                target_list.append(
                    f"Occluded internal face: cube '{name_a}' face '{fn}' is 100% covered by flush neighbor(s) "
                    f"{sorted(set(by_names))} (set texture: null unless detachable/animatable)."
                )


def check_multiblock_alignment(
    cubes: list[dict[str, Any]], errors: list[str], allow_centered: bool
) -> None:
    if allow_centered or not cubes:
        return
    min_v = [1e9, 1e9, 1e9]
    max_v = [-1e9, -1e9, -1e9]
    for c in cubes:
        f = [float(v) for v in c.get("from", [0, 0, 0])]
        t = [float(v) for v in c.get("to", [0, 0, 0])]
        for k in range(3):
            min_v[k] = min(min_v[k], f[k], t[k])
            max_v[k] = max(max_v[k], f[k], t[k])
    for ax_name, lo, hi in zip(("X", "Z"), (min_v[0], min_v[2]), (max_v[0], max_v[2])):
        span = hi - lo
        if 16.0 + EPS < span <= 32.0 + EPS and lo < -EPS and hi > 16.0 + EPS:
            errors.append(
                f"2-block model straddles 3 cells on {ax_name} ([{lo:g}..{hi:g}], span={span:g}px). "
                f"Anchor main block in [0..16] and extend to [16..32] (e.g. [0..32]) instead of centering across [-8..24]."
            )


def validate_java_block_bbmodel(
    data: dict[str, Any],
    base_dir: Path,
    allow_semi: bool,
    allow_modern_rot: bool,
    check_display: bool,
    strict_cull: bool = False,
    allow_centered_multiblock: bool = False,
    allow_nonsquare: bool = False,
) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []

    meta = data.get("meta", {})
    fmt = meta.get("model_format")
    if fmt and fmt != "java_block":
        warnings.append(f"Model format in .bbmodel is '{fmt}', expected 'java_block'.")

    res = data.get("resolution", {})
    res_w = float(res.get("width", 16))
    res_h = float(res.get("height", 16))
    if not allow_nonsquare and abs(res_w - res_h) > EPS:
        errors.append(
            f"Project UV resolution is non-square ({res_w:g}x{res_h:g}). Java block models require square "
            f"power-of-two textures (e.g. 16x16, 32x32, 64x64) unless --allow-nonsquare is passed."
        )

    textures = data.get("textures", [])
    decoded_imgs: dict[int, Image.Image | None] = {}
    for idx, tex in enumerate(textures):
        img = decode_texture_image(tex, base_dir)
        decoded_imgs[idx] = img
        if img is None:
            warnings.append(f"Texture[{idx}] ('{tex.get('name', 'unnamed')}') image could not be decoded for pixel checks.")
        else:
            if not allow_nonsquare and img.width != img.height:
                errors.append(
                    f"Texture[{idx}] ('{tex.get('name', 'unnamed')}') bitmap is non-square ({img.width}x{img.height}); "
                    f"use a square power-of-two atlas (e.g. 16x16, 32x32, 64x64) unless --allow-nonsquare is passed."
                )
            if abs(img.width - res_w) > EPS or abs(img.height - res_h) > EPS:
                errors.append(
                    f"Texture[{idx}] ('{tex.get('name', 'unnamed')}') bitmap is {img.width}x{img.height} "
                    f"but project UV resolution is {res_w:g}x{res_h:g} (breaks 1:1 16x density / causes 2D Mixels)."
                )

    elements = data.get("elements", [])
    cubes = [e for e in elements if e.get("type", "cube") == "cube"]
    if not cubes:
        errors.append("Model has no cube elements.")
        return errors, warnings

    for idx, c in enumerate(cubes):
        cname = str(c.get("name", f"cube_{idx}"))
        f = [float(v) for v in c.get("from", [0, 0, 0])]
        t = [float(v) for v in c.get("to", [0, 0, 0])]
        dims = [abs(t[i] - f[i]) for i in range(3)]
        dx, dy, dz = dims
        zero_axes = [i for i, d in enumerate(dims) if d <= EPS]

        # Single-axis thin trim/plate check: exactly 1 axis in {0.25, 0.5}, other 2 axes integer >= 1
        thin_axes = [i for i, d in enumerate(dims) if is_thin_thickness(d)]
        is_single_thin = (
            len(zero_axes) == 0
            and len(thin_axes) == 1
            and all(
                is_close_int(dims[i]) and dims[i] >= 1.0 - EPS
                for i in range(3)
                if i != thin_axes[0]
            )
        )
        thin_axis = thin_axes[0] if is_single_thin else None

        # 1. Java coordinate bounds [-16, 32]
        for ax_idx, (ax_name, fv, tv) in enumerate(zip(("X", "Y", "Z"), f, t)):
            if fv < -16.0 - EPS or fv > 32.0 + EPS or tv < -16.0 - EPS or tv > 32.0 + EPS:
                errors.append(f"Cube '{cname}' {ax_name} range [{fv:g}, {tv:g}] exceeds Java bounds [-16, 32].")
            if ax_idx == thin_axis:
                if not (is_close_quarter(fv) and is_close_quarter(tv)):
                    warnings.append(
                        f"Thin cube '{cname}' {ax_name} coordinates [{fv:g}, {tv:g}] are off the .25/.5 pixel grid."
                    )
            else:
                if not (is_close_half(fv) and is_close_half(tv)):
                    warnings.append(f"Cube '{cname}' {ax_name} coordinates [{fv:g}, {tv:g}] are off the .0/.5 pixel grid.")

        # 2. Zero 3D Mixels & 2-face planes (allowing single-axis 0.25/0.5px thin trims)
        faces = c.get("faces", {})

        is_plane = False
        if len(zero_axes) >= 2:
            errors.append(f"Cube '{cname}' is degenerate with dimensions ({dx:g}, {dy:g}, {dz:g}).")
            continue
        elif len(zero_axes) == 1:
            is_plane = True
            z_ax = zero_axes[0]
            valid_pair = set(plane_valid_faces(z_ax))
            for i, d in enumerate(dims):
                if i != z_ax and (not is_close_int(d) or d < 1.0 - EPS):
                    errors.append(
                        f"Plane '{cname}' has non-integer or <1px visible dimension {d:g} (3D Mixel)."
                    )
            for fn in ALL_FACES:
                if fn not in valid_pair and face_is_enabled(faces.get(fn)):
                    errors.append(f"Plane '{cname}' has zero-area edge face '{fn}' enabled (must set texture: null).")
            if not any(face_is_enabled(faces.get(fn)) for fn in valid_pair):
                warnings.append(f"Plane '{cname}' has no visible face enabled.")
        elif not is_single_thin:
            for ax_name, d in zip(("X", "Y", "Z"), dims):
                if not is_close_int(d) or d < 1.0 - EPS:
                    errors.append(
                        f"Cube '{cname}' {ax_name} size {d:g} is not an integer >= 1 (3D Mixel; only single-axis 0.25/0.5px thin trims are exempt)."
                    )

        inflate = float(c.get("inflate", 0.0))
        if abs(inflate) > 0.25 + EPS:
            warnings.append(f"Cube '{cname}' has large inflate={inflate:g} (> 0.25 may create Mixel distortion).")

        # 3. Vanilla rotation rules
        rot = [float(v) for v in (c.get("rotation") or [0.0, 0.0, 0.0])]
        nonzero_rot = [(ax, a) for ax, a in zip(("X", "Y", "Z"), rot) if abs(a) > EPS]
        if not allow_modern_rot:
            if len(nonzero_rot) > 1:
                errors.append(f"Cube '{cname}' uses multi-axis rotation {rot} (vanilla java_block allows 1 axis).")
            for ax, ang in nonzero_rot:
                if not any(abs(ang - va) <= EPS for va in VALID_VANILLA_ANGLES):
                    errors.append(
                        f"Cube '{cname}' {ax} rotation {ang:g} is outside vanilla angles {{-45, -22.5, 0, 22.5, 45}}."
                    )

        # 4. 1:1 (16x) UV & pixel hygiene checks
        for fn in ALL_FACES:
            fdata = faces.get(fn)
            if not face_is_enabled(fdata):
                continue
            uv = fdata.get("uv")
            if not (isinstance(uv, list) and len(uv) == 4):
                errors.append(f"Cube '{cname}' face '{fn}' is missing a valid 4-number UV rectangle.")
                continue

            tex_idx, tex_obj = resolve_texture(fdata.get("texture"), textures)
            if tex_idx is None or tex_obj is None:
                errors.append(f"Cube '{cname}' face '{fn}' references missing texture {fdata.get('texture')!r}.")
                continue

            img = decoded_imgs.get(tex_idx)
            tex_w = float(img.width) if img else res_w
            tex_h = float(img.height) if img else res_h
            sx = tex_w / res_w
            sy = tex_h / res_h

            fw, fh = face_geom_dims(fn, dx, dy, dz)
            uv_rot = int(fdata.get("rotation", 0) or 0) % 360
            exp_u, exp_v = (fh, fw) if uv_rot in (90, 270) else (fw, fh)
            u_is_thin = is_single_thin and is_thin_thickness(exp_u)
            v_is_thin = is_single_thin and is_thin_thickness(exp_v)

            u1, v1, u2, v2 = float(uv[0]) * sx, float(uv[1]) * sy, float(uv[2]) * sx, float(uv[3]) * sy
            u_ok = (is_close_quarter(u1) and is_close_quarter(u2)) if u_is_thin else (is_close_int(u1) and is_close_int(u2))
            v_ok = (is_close_quarter(v1) and is_close_quarter(v2)) if v_is_thin else (is_close_int(v1) and is_close_int(v2))
            if not (u_ok and v_ok):
                errors.append(
                    f"Cube '{cname}' face '{fn}' UV {[round(u1,3), round(v1,3), round(u2,3), round(v2,3)]}px is not properly pixel-aligned."
                )

            lo_u, hi_u = min(u1, u2), max(u1, u2)
            lo_v, hi_v = min(v1, v2), max(v1, v2)
            if lo_u < -EPS or lo_v < -EPS or hi_u > tex_w + EPS or hi_v > tex_h + EPS:
                errors.append(
                    f"Cube '{cname}' face '{fn}' UV [{lo_u:g}, {lo_v:g}, {hi_u:g}, {hi_v:g}] exceeds texture {tex_w:g}x{tex_h:g}."
                )

            uv_w, uv_h = hi_u - lo_u, hi_v - lo_v
            if abs(uv_w - exp_u) > EPS or abs(uv_h - exp_v) > EPS:
                errors.append(
                    f"Cube '{cname}' face '{fn}' UV size {uv_w:g}x{uv_h:g}px != face size {exp_u:g}x{exp_v:g} (breaks 1:1 16x density)."
                )

            # Check actual pixels in mapped rectangle
            if img is not None and lo_u >= -EPS and lo_v >= -EPS and hi_u <= img.width + EPS and hi_v <= img.height + EPS:
                iu0 = max(0, int(math.floor(lo_u + EPS)))
                iv0 = max(0, int(math.floor(lo_v + EPS)))
                iu1 = min(img.width, int(math.ceil(hi_u - EPS)))
                iv1 = min(img.height, int(math.ceil(hi_v - EPS)))
                if iu1 > iu0 and iv1 > iv0:
                    crop = img.crop((iu0, iv0, iu1, iv1))
                    pixels = crop.get_flattened_data() if hasattr(crop, "get_flattened_data") else crop.getdata()
                    alphas = [p[3] for p in pixels]
                    if not allow_semi and any(0 < a < 255 for a in alphas):
                        errors.append(
                            f"Cube '{cname}' face '{fn}' maps to semi-transparent pixels (use strict binary alpha 0/255)."
                        )
                    if not is_plane and all(a == 0 for a in alphas):
                        warnings.append(
                            f"Cube '{cname}' face '{fn}' maps to a 100% transparent texture region."
                        )

    # 5. Coplanar Z-fighting
    check_aabb_zfighting(cubes, errors)

    # 6. Multi-block 2-cell grid alignment ([0..32], not [-8..24])
    check_multiblock_alignment(cubes, errors, allow_centered_multiblock)

    # 7. Occluded internal face culling check
    check_occluded_fused_faces(cubes, warnings, strict_cull, errors)

    # 8. Optional display checks
    if check_display:
        disp = data.get("display", {})
        for slot in REQUIRED_DISPLAY_SLOTS:
            if slot not in disp:
                warnings.append(f"Missing display transform slot '{slot}'.")

    return errors, warnings


def validate_java_json(
    json_path: Path, allow_modern_rot: bool, check_display: bool
) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    data = json.loads(json_path.read_text(encoding="utf-8"))

    textures = data.get("textures", {})
    if not isinstance(textures, dict) or not textures:
        errors.append(f"[JSON] Missing 'textures' map in {json_path.name}.")

    elements = data.get("elements", [])
    if not isinstance(elements, list) or not elements:
        errors.append(f"[JSON] Missing 'elements' list in {json_path.name}.")
        return errors, warnings

    for idx, el in enumerate(elements):
        f = [float(v) for v in el.get("from", [0, 0, 0])]
        t = [float(v) for v in el.get("to", [0, 0, 0])]
        for ax_name, fv, tv in zip(("X", "Y", "Z"), f, t):
            if fv < -16.0 - EPS or fv > 32.0 + EPS or tv < -16.0 - EPS or tv > 32.0 + EPS:
                errors.append(f"[JSON] Element[{idx}] {ax_name} [{fv:g}, {tv:g}] exceeds [-16, 32].")
        rot = el.get("rotation")
        if isinstance(rot, dict) and not allow_modern_rot and "angle" in rot:
            ang = float(rot["angle"])
            if not any(abs(ang - va) <= EPS for va in VALID_VANILLA_ANGLES):
                errors.append(f"[JSON] Element[{idx}] rotation angle {ang:g} is not a valid vanilla angle.")
        for fn, fdata in (el.get("faces") or {}).items():
            uv = fdata.get("uv")
            if isinstance(uv, list) and len(uv) == 4:
                if any(v < -EPS or v > 16.0 + EPS for v in uv):
                    errors.append(f"[JSON] Element[{idx}] face '{fn}' UV {uv} exceeds Java JSON [0, 16] range.")

    if check_display:
        disp = data.get("display", {})
        for slot in REQUIRED_DISPLAY_SLOTS:
            if slot not in disp:
                warnings.append(f"[JSON] Missing display slot '{slot}'.")

    return errors, warnings


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate Minecraft Blockbench model compliance (Red/Green gate).")
    parser.add_argument("bbmodel", help="Path to .bbmodel file")
    parser.add_argument(
        "--format",
        dest="model_format",
        choices=["java_block"],
        default="java_block",
        help="Target validation format (extensible to entity/geckolib later)",
    )
    parser.add_argument("--json", dest="java_json", help="Optional exported Java .json path to cross-check")
    parser.add_argument("--allow-semi-transparent", action="store_true", help="Allow 0 < alpha < 255 pixels (glass/ice)")
    parser.add_argument("--allow-modern-rotation", action="store_true", help="Allow MC 1.21.11+ multi-axis/arbitrary rotations")
    parser.add_argument("--check-display", action="store_true", help="Warn if core Java display slots are missing")
    parser.add_argument("--strict-cull", action="store_true", help="Treat 100%% occluded static internal faces as ERROR instead of WARNING")
    parser.add_argument("--allow-centered-multiblock", action="store_true", help="Allow 2-block models centered across [-8..24]")
    parser.add_argument("--allow-nonsquare", action="store_true", help="Allow non-square textures for java_block models")
    args = parser.parse_args()

    bb_path = Path(args.bbmodel)
    if not bb_path.exists():
        print(f"ERROR: .bbmodel file not found: {bb_path}", file=sys.stderr)
        return 1

    data = json.loads(bb_path.read_text(encoding="utf-8"))
    errors: list[str] = []
    warnings: list[str] = []

    if args.model_format == "java_block":
        e, w = validate_java_block_bbmodel(
            data,
            bb_path.parent,
            args.allow_semi_transparent,
            args.allow_modern_rotation,
            args.check_display,
            args.strict_cull,
            args.allow_centered_multiblock,
            args.allow_nonsquare,
        )
        errors.extend(e)
        warnings.extend(w)

    if args.java_json:
        jp = Path(args.java_json)
        if not jp.exists():
            errors.append(f"Exported .json file not found: {jp}")
        else:
            e, w = validate_java_json(jp, args.allow_modern_rotation, args.check_display)
            errors.extend(e)
            warnings.extend(w)

    for msg in errors:
        print(f"ERROR: {msg}")
    for msg in warnings:
        print(f"WARNING: {msg}")

    status = "PASS (GREEN)" if not errors else "FAIL (RED)"
    print(f"\nSUMMARY: ERRORS={len(errors)}, WARNINGS={len(warnings)} -> {status}")
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
