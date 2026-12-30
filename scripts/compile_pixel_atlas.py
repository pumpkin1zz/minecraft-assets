#!/usr/bin/env python3
"""
Declarative 16x pixel-grid & atlas compiler, visual auditor, and 5-stage process sheet generator
for Minecraft assets (blocks, items, and 3D models).

100% backward-compatible with all island modes in the same JSON spec:
  1. Flat base-color mode (3D modeling stage):
     {"name": "barrel_side", "size": [6, 6], "fill": "oak"}
  2. Direct pixel-grid mode (2-face plane cutouts or manual pixel painting):
     {"name": "chain", "grid": ["..I..", ".I.I.", "..I.."]}
  3. Material x Value dual-layer mode (6-step structured texture pipeline):
     Top-level "materials": {
       "B": {"part": "Blade", "material": "Forged Iron", "base": "#9BA4B5", "ramp": ["#353D4F", ..., "#EDF2F7"]}
     }
     Island (or top-level shorthand for single 16x16 texture):
     {
       "name": "iron_dagger",
       "material_grid": ["...B..."],
       "value_grid":    ["...4..."],
       "polish_grid":   ["......."],   # optional char overrides from palette/materials
       "overrides": [{"x": 3, "y": 4, "color": "#262C3A"}]  # optional per-pixel overrides
     }

Outputs:
  - --out <path>.png          Exact power-of-two RGBA PNG at 1:1 (16x) density
  - --uv-out <path>_uv.json   Exact [u1, v1, u2, v2] (+ mirrored variants) per island
  - --audit-out <path>.png    Multi-panel audit (1x light/dark, MC slot / 3x3 tile / 3D iso block, zoomed grid, grayscale)
  - --process-out <path>.png  Full 5-stage process sheet (Silhouette -> Parts/Base/Ramps -> Value Map -> LUT Base -> Final Polish)
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

VALUE_PREVIEW_GRAYS = [
    (28, 32, 38, 255),
    (82, 88, 98, 255),
    (138, 145, 156, 255),
    (194, 200, 210, 255),
    (244, 247, 251, 255),
]


def load_font(size: int = 13) -> ImageFont.ImageFont:
    # Prefer CJK-capable system fonts across Windows / macOS / Linux so labels render crisply
    for cand in (
        # Windows
        "C:/Windows/Fonts/msyh.ttc",
        "C:/Windows/Fonts/msyhbd.ttc",
        "C:/Windows/Fonts/simhei.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/arial.ttf",
        # macOS
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/STHeiti Medium.ttc",
        "/System/Library/Fonts/Helvetica.ttc",
        # Linux
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        p = Path(cand)
        if p.exists():
            try:
                return ImageFont.truetype(str(p), size)
            except Exception:
                pass
    return ImageFont.load_default()


def is_power_of_two(n: int) -> bool:
    return n >= 16 and (n & (n - 1)) == 0


def parse_rgba(val: Any, key: str) -> tuple[int, int, int, int]:
    if val is None or (isinstance(val, str) and val.strip().lower() in ("", "none", "transparent")):
        return (0, 0, 0, 0)
    if isinstance(val, list) and len(val) in (3, 4):
        nums = [int(v) for v in val]
        if len(nums) == 3:
            nums.append(255)
        if any(c < 0 or c > 255 for c in nums):
            raise ValueError(f"Color '{key}' RGBA out of 0..255: {val}")
        return (nums[0], nums[1], nums[2], nums[3])
    if isinstance(val, str):
        s = val.strip()
        if s.startswith("#"):
            h = s[1:]
            if len(h) == 3:
                return (int(h[0] * 2, 16), int(h[1] * 2, 16), int(h[2] * 2, 16), 255)
            if len(h) == 6:
                return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 255)
            if len(h) == 8:
                return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), int(h[6:8], 16))
    raise ValueError(f"Unsupported color format for '{key}': {val!r}")


def rgba_to_hex(rgba: tuple[int, int, int, int]) -> str:
    return f"#{rgba[0]:02X}{rgba[1]:02X}{rgba[2]:02X}"


def auto_pack_islands(
    canvas_w: int,
    canvas_h: int,
    fixed_rects: list[tuple[int, int, int, int]],
    to_pack: list[tuple[str, int, int] | tuple[str, int, int, bool]],
    allow_rotate: bool = False,
) -> dict[str, tuple[int, int] | tuple[int, int, bool]]:
    def try_pack(
        items: list[tuple[str, int, int, bool]],
        sort_key_mode: str,
        prefer_min_y_orient: bool,
    ) -> dict[str, tuple[int, int, bool]] | None:
        occupied = [[False] * canvas_w for _ in range(canvas_h)]
        for x0, y0, w, h in fixed_rects:
            for yy in range(y0, y0 + h):
                for xx in range(x0, x0 + w):
                    occupied[yy][xx] = True

        if sort_key_mode == "max_side":
            ordered = sorted(items, key=lambda it: (-max(it[1], it[2]), -(it[1] * it[2]), it[0]))
        else:
            ordered = sorted(items, key=lambda it: (-it[2], -it[1], it[0]))

        def find_spot(pw: int, ph: int) -> tuple[int, int] | None:
            if pw > canvas_w or ph > canvas_h:
                return None
            for y in range(0, canvas_h - ph + 1):
                for x in range(0, canvas_w - pw + 1):
                    fits = True
                    for yy in range(y, y + ph):
                        row = occupied[yy]
                        for xx in range(x, x + pw):
                            if row[xx]:
                                fits = False
                                break
                        if not fits:
                            break
                    if fits:
                        return (x, y)
            return None

        placed_map: dict[str, tuple[int, int, bool]] = {}
        for name, w, h, can_rot in ordered:
            cands: list[tuple[int, int, int, int, bool]] = []
            s0 = find_spot(w, h)
            if s0 is not None:
                cands.append((s0[0], s0[1], w, h, False))
            if can_rot and w != h and (prefer_min_y_orient or s0 is None):
                s1 = find_spot(h, w)
                if s1 is not None:
                    cands.append((s1[0], s1[1], h, w, True))
            if not cands:
                return None
            if prefer_min_y_orient and len(cands) > 1:
                cands.sort(key=lambda c: (c[1] + c[3], c[1], c[0], 1 if c[4] else 0))
            px, py, pw, ph, is_rot = cands[0]
            for yy in range(py, py + ph):
                for xx in range(px, px + pw):
                    occupied[yy][xx] = True
            placed_map[name] = (px, py, is_rot)
        return placed_map

    norm_items: list[tuple[str, int, int, bool]] = []
    has_4tuple = False
    for it in to_pack:
        if len(it) == 4:
            has_4tuple = True
            norm_items.append((it[0], int(it[1]), int(it[2]), bool(it[3]) and allow_rotate))
        else:
            norm_items.append((it[0], int(it[1]), int(it[2]), allow_rotate))

    res = try_pack(norm_items, "height", False)
    if res is None and allow_rotate:
        res = try_pack(norm_items, "max_side", True)
    if res is None and allow_rotate:
        res = try_pack(norm_items, "height", True)

    if res is None:
        tip = (
            ""
            if allow_rotate
            else " (tip: retry with --allow-rotate or \"allow_rotate\": true for 90-degree rotation packing)"
        )
        raise ValueError(
            f"Auto-pack failed: islands do not fit in {canvas_w}x{canvas_h} canvas.{tip}"
        )

    if not allow_rotate and not has_4tuple:
        return {k: (v[0], v[1]) for k, v in res.items()}
    return res


def render_checker_bg(w: int, h: int, cell: int, c1: tuple[int, int, int], c2: tuple[int, int, int]) -> Image.Image:
    bg = Image.new("RGB", (w, h), c1)
    draw = ImageDraw.Draw(bg)
    for y in range(0, h, cell):
        for x in range(0, w, cell):
            if ((x // cell) + (y // cell)) % 2 == 1:
                draw.rectangle([x, y, min(w - 1, x + cell - 1), min(h - 1, y + cell - 1)], fill=c2)
    return bg


def to_luminance_image(atlas: Image.Image) -> Image.Image:
    out = Image.new("RGBA", atlas.size, (0, 0, 0, 0))
    src = atlas.load()
    dst = out.load()
    for y in range(atlas.height):
        for x in range(atlas.width):
            r, g, b, a = src[x, y]
            if a == 0:
                dst[x, y] = (0, 0, 0, 0)
            else:
                lum = int(round(0.2126 * r + 0.7152 * g + 0.0722 * b))
                dst[x, y] = (lum, lum, lum, a)
    return out


def render_mc_inventory_slot(item_img: Image.Image, scale: int = 1) -> Image.Image:
    """Render classic Minecraft inventory grey slot (18x18 logical px -> 16x16 item centered inside 1px bevel)."""
    w, h = item_img.size
    slot_w = (w + 4) * scale
    slot_h = (h + 4) * scale
    slot = Image.new("RGB", (slot_w, slot_h), (198, 198, 198))
    d = ImageDraw.Draw(slot)
    b = scale
    # Outer light panel margin, inner classic MC dark-top-left / white-bottom-right recessed slot
    d.rectangle([b, b, slot_w - b - 1, slot_h - b - 1], fill=(139, 139, 139))
    d.rectangle([b, b, slot_w - b - 1, 2 * b - 1], fill=(55, 55, 55))
    d.rectangle([b, b, 2 * b - 1, slot_h - b - 1], fill=(55, 55, 55))
    d.rectangle([b, slot_h - 2 * b, slot_w - b - 1, slot_h - b - 1], fill=(255, 255, 255))
    d.rectangle([slot_w - 2 * b, b, slot_w - b - 1, slot_h - b - 1], fill=(255, 255, 255))
    # Corner neutral bevel pixels
    d.rectangle([slot_w - 2 * b, b, slot_w - b - 1, 2 * b - 1], fill=(139, 139, 139))
    d.rectangle([b, slot_h - 2 * b, 2 * b - 1, slot_h - b - 1], fill=(139, 139, 139))
    scaled_item = item_img.resize((w * scale, h * scale), Image.Resampling.NEAREST)
    slot.paste(scaled_item, (2 * b, 2 * b), scaled_item)
    return slot


def render_isometric_block(
    top_img: Image.Image,
    left_img: Image.Image | None = None,
    right_img: Image.Image | None = None,
    size: int = 160,
) -> Image.Image:
    """Render a crisp pixel-art 3D isometric cube preview from top/left/right block face textures."""
    left_tex = (left_img or top_img).convert("RGBA")
    right_tex = (right_img or top_img).convert("RGBA")
    top_tex = top_img.convert("RGBA")

    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    px = canvas.load()
    cx = size / 2.0
    cy = size * 0.50
    half_w = size * 0.39
    half_h = half_w * 0.50
    vert_h = half_w * 1.08

    # Vertices of isometric cube
    # Top diamond: T=(cx, cy - vert_h), R=(cx + half_w, cy - vert_h + half_h),
    #              C=(cx, cy - vert_h + 2*half_h), L=(cx - half_w, cy - vert_h + half_h)
    # Adjust vertical centering
    top_y = (size - (2 * half_h + vert_h)) / 2.0
    v_top = (cx, top_y)
    v_right = (cx + half_w, top_y + half_h)
    v_mid = (cx, top_y + 2 * half_h)
    v_left = (cx - half_w, top_y + half_h)
    v_bot_r = (cx + half_w, top_y + half_h + vert_h)
    v_bot = (cx, top_y + 2 * half_h + vert_h)
    v_bot_l = (cx - half_w, top_y + half_h + vert_h)

    def raster_parallelogram(
        tex: Image.Image,
        p00: tuple[float, float],
        p10: tuple[float, float],
        p01: tuple[float, float],
        shade: float,
    ) -> None:
        tw, th = tex.size
        src = tex.load()
        ux, uy = p10[0] - p00[0], p10[1] - p00[1]
        vx, vy = p01[0] - p00[0], p01[1] - p00[1]
        det = ux * vy - uy * vx
        if abs(det) < 1e-6:
            return
        xs = [p00[0], p10[0], p01[0], p10[0] + vx]
        ys = [p00[1], p10[1], p01[1], p10[1] + vy]
        x_lo = max(0, int(math.floor(min(xs))))
        x_hi = min(size - 1, int(math.ceil(max(xs))))
        y_lo = max(0, int(math.floor(min(ys))))
        y_hi = min(size - 1, int(math.ceil(max(ys))))
        for py in range(y_lo, y_hi + 1):
            for pxx in range(x_lo, x_hi + 1):
                dx = (pxx + 0.5) - p00[0]
                dy = (py + 0.5) - p00[1]
                u = (dx * vy - dy * vx) / det
                v = (ux * dy - uy * dx) / det
                if 0.0 <= u < 1.0 and 0.0 <= v < 1.0:
                    su = min(tw - 1, int(u * tw))
                    sv = min(th - 1, int(v * th))
                    r, g, b, a = src[su, sv]
                    if a > 0:
                        px[pxx, py] = (
                            int(round(r * shade)),
                            int(round(g * shade)),
                            int(round(b * shade)),
                            a,
                        )

    # Vanilla directional shading: top 1.0, left 0.84, right 0.66
    raster_parallelogram(top_tex, v_top, v_right, v_left, 1.0)
    raster_parallelogram(left_tex, v_left, v_mid, v_bot_l, 0.84)
    raster_parallelogram(right_tex, v_mid, v_right, v_bot, 0.66)
    return canvas


def resolve_color_ref(
    val: Any,
    palette: dict[str, tuple[int, int, int, int]],
    materials: dict[str, dict[str, Any]],
    allow_semi: bool,
    ctx: str,
) -> tuple[int, int, int, int]:
    if isinstance(val, str):
        if val in palette:
            return palette[val]
        if val in materials:
            return materials[val]["base_rgba"]
    rgba = parse_rgba(val, ctx)
    if not allow_semi and 0 < rgba[3] < 255:
        raise ValueError(f"{ctx} has semi-transparent alpha={rgba[3]} (set allow_semi_transparent: true if intentional).")
    return rgba


def compile_atlas(
    spec: dict[str, Any],
    allow_nonsquare_override: bool = False,
    allow_rotate_override: bool = False,
) -> tuple[Image.Image, dict[str, dict[str, Any]], list[str], dict[str, Any]]:
    errors: list[str] = []
    warnings: list[str] = []

    canvas = spec.get("canvas", [16, 16])
    if not (isinstance(canvas, list) and len(canvas) == 2 and all(isinstance(v, int) for v in canvas)):
        raise ValueError("'canvas' must be [width, height] integers.")
    canvas_w, canvas_h = canvas[0], canvas[1]
    if not (is_power_of_two(canvas_w) and is_power_of_two(canvas_h)):
        errors.append(f"Canvas size {canvas_w}x{canvas_h} is not a power of two >= 16 (e.g. 16, 32, 64).")

    allow_semi = bool(spec.get("allow_semi_transparent", False))
    allow_nonsquare = bool(spec.get("allow_nonsquare", False)) or allow_nonsquare_override
    allow_rotate = bool(spec.get("allow_rotate", False)) or allow_rotate_override
    mode = str(spec.get("mode", "auto")).lower()
    kind = str(spec.get("kind", "model")).lower()
    if kind == "model" and canvas_w != canvas_h and not allow_nonsquare:
        errors.append(
            f"Canvas size {canvas_w}x{canvas_h} is non-square. Java block model atlases must be square power-of-two "
            f"(e.g. 16x16, 32x32, 64x64) to avoid UV aspect distortion or animated-strip misdetection "
            f"(pass --allow-nonsquare or set 'allow_nonsquare': true only if intentional)."
        )
    light_dir = str(spec.get("light_dir", "Top-Left" if kind == "item" else "Top / Soft"))
    title = str(spec.get("title", "texture"))

    raw_palette = spec.get("palette", {})
    if not isinstance(raw_palette, dict):
        raise ValueError("'palette' must be an object mapping names/symbols to colors.")

    palette: dict[str, tuple[int, int, int, int]] = {}
    for k, v in raw_palette.items():
        if not isinstance(k, str) or not k:
            errors.append(f"Palette key {k!r} must be a non-empty string.")
            continue
        rgba = parse_rgba(v, k)
        if not allow_semi and 0 < rgba[3] < 255:
            errors.append(
                f"Palette key '{k}' has semi-transparent alpha={rgba[3]} (set allow_semi_transparent: true if intentional)."
            )
        palette[k] = rgba
    # Match render_blueprint.py convention: '.' and ' ' default to transparent unless explicitly overridden
    palette.setdefault(".", (0, 0, 0, 0))
    palette.setdefault(" ", (0, 0, 0, 0))

    # Parse optional structured materials (Part + Physical Material + Base + Hue-shifted Ramp)
    raw_materials = spec.get("materials", {})
    if not isinstance(raw_materials, dict):
        raise ValueError("'materials' must be an object mapping single-char keys to material definitions.")
    materials: dict[str, dict[str, Any]] = {}
    for mk, mdef in raw_materials.items():
        if not isinstance(mk, str) or len(mk) != 1 or mk in (".", " "):
            errors.append(f"Material key {mk!r} must be a single non-transparent character.")
            continue
        if not isinstance(mdef, dict):
            errors.append(f"Material '{mk}' must be an object with 'part', 'material', 'ramp' (and optional 'base').")
            continue
        raw_ramp = mdef.get("ramp")
        if not isinstance(raw_ramp, list) or len(raw_ramp) < 2:
            errors.append(f"Material '{mk}' must define 'ramp' as a list of >= 2 colors (dark -> light).")
            continue
        ramp_rgba: list[tuple[int, int, int, int]] = []
        for ri, rv in enumerate(raw_ramp):
            try:
                rgba = parse_rgba(rv, f"materials.{mk}.ramp[{ri}]")
            except ValueError as exc:
                errors.append(str(exc))
                continue
            if not allow_semi and 0 < rgba[3] < 255:
                errors.append(f"Material '{mk}' ramp[{ri}] has semi-transparent alpha={rgba[3]}.")
            ramp_rgba.append(rgba)
        if not ramp_rgba:
            continue
        if "base" in mdef and mdef["base"] is not None:
            base_rgba = parse_rgba(mdef["base"], f"materials.{mk}.base")
        else:
            base_rgba = ramp_rgba[len(ramp_rgba) // 2]
        materials[mk] = {
            "key": mk,
            "part": str(mdef.get("part", mk)),
            "material": str(mdef.get("material", "Unspecified")),
            "base_rgba": base_rgba,
            "ramp_rgba": ramp_rgba,
        }

    # Support shorthand single-texture spec without wrapping in "islands"
    islands = spec.get("islands")
    if islands is None and any(k in spec for k in ("material_grid", "grid", "fill")):
        shorthand: dict[str, Any] = {"name": title, "pos": [0, 0]}
        for k in ("material_grid", "value_grid", "polish_grid", "overrides", "grid", "fill", "size"):
            if k in spec:
                shorthand[k] = spec[k]
        islands = [shorthand]

    if not isinstance(islands, list) or not islands:
        raise ValueError("'islands' must be a non-empty list (or specify top-level 'material_grid'/'grid').")

    parsed_islands: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    fixed_rects: list[tuple[int, int, int, int]] = []
    to_pack: list[tuple[str, int, int]] = []
    used_detailed_grid = False
    used_dual_layer = False
    total_overrides = 0

    for idx, isl in enumerate(islands):
        name = str(isl.get("name", f"island_{idx}"))
        if name in seen_names:
            errors.append(f"Duplicate island name: '{name}'.")
        seen_names.add(name)

        has_dual = "material_grid" in isl and isl["material_grid"] is not None
        has_grid = "grid" in isl and isl["grid"] is not None
        has_fill = "fill" in isl
        mode_count = int(has_dual) + int(has_grid) + int(has_fill)
        if mode_count != 1:
            errors.append(
                f"Island '{name}' must specify exactly one of: 'fill' (+'size'), 'grid', or 'material_grid' (+'value_grid')."
            )
            continue

        final_2d: list[list[tuple[int, int, int, int]]] = []
        sil_2d: list[list[tuple[int, int, int, int]]] = []
        mat_2d: list[list[tuple[int, int, int, int]]] = []
        val_2d: list[list[tuple[int, int, int, int]]] = []
        lut_2d: list[list[tuple[int, int, int, int]]] = []
        pid_2d: list[list[str | None]] = []

        if has_fill:
            size = isl.get("size")
            if not (isinstance(size, list) and len(size) == 2 and all(isinstance(v, int) and v >= 1 for v in size)):
                errors.append(f"Island '{name}' using 'fill' must specify integer 'size': [w, h] (>= 1).")
                continue
            w, h = size[0], size[1]
            try:
                rgba = resolve_color_ref(isl["fill"], palette, materials, allow_semi, f"{name}.fill")
            except ValueError as exc:
                errors.append(str(exc))
                continue
            sil_c = (24, 28, 34, 255) if rgba[3] > 0 else (0, 0, 0, 0)
            gray_c = VALUE_PREVIEW_GRAYS[2] if rgba[3] > 0 else (0, 0, 0, 0)
            final_2d = [[rgba] * w for _ in range(h)]
            sil_2d = [[sil_c] * w for _ in range(h)]
            mat_2d = [[rgba] * w for _ in range(h)]
            val_2d = [[gray_c] * w for _ in range(h)]
            lut_2d = [[rgba] * w for _ in range(h)]
            pid_c = str(isl["fill"]) if rgba[3] > 0 else None
            pid_2d = [[pid_c] * w for _ in range(h)]

        elif has_grid:
            grid = isl["grid"]
            if not isinstance(grid, list) or not grid or not all(isinstance(r, str) for r in grid):
                errors.append(f"Island '{name}' must have a non-empty string list 'grid'.")
                continue
            h = len(grid)
            w = len(grid[0])
            if w < 1:
                errors.append(f"Island '{name}' has empty grid rows.")
                continue
            row_ok = True
            grid_opaque_syms: set[str] = set()
            for ri, row in enumerate(grid):
                if len(row) != w:
                    errors.append(f"Island '{name}' row {ri} has length {len(row)}, expected {w}.")
                    row_ok = False
                    continue
                f_row, s_row, m_row, v_row, l_row, p_row = [], [], [], [], [], []
                for ci, ch in enumerate(row):
                    if ch in palette:
                        rgba = palette[ch]
                    elif ch in materials:
                        rgba = materials[ch]["base_rgba"]
                    else:
                        errors.append(f"Island '{name}' row {ri} col {ci} uses undefined symbol {ch!r}.")
                        row_ok = False
                        continue
                    if rgba[3] > 0:
                        grid_opaque_syms.add(ch)
                        lum = int(round(0.2126 * rgba[0] + 0.7152 * rgba[1] + 0.0722 * rgba[2]))
                        s_row.append((24, 28, 34, 255))
                        v_row.append((lum, lum, lum, 255))
                        p_row.append(ch)
                    else:
                        s_row.append((0, 0, 0, 0))
                        v_row.append((0, 0, 0, 0))
                        p_row.append(None)
                    f_row.append(rgba)
                    m_row.append(rgba)
                    l_row.append(rgba)
                final_2d.append(f_row)
                sil_2d.append(s_row)
                mat_2d.append(m_row)
                val_2d.append(v_row)
                lut_2d.append(l_row)
                pid_2d.append(p_row)
            if not row_ok:
                continue
            if len(grid_opaque_syms) > 1:
                used_detailed_grid = True

        else:
            # Dual-layer Material Map x Value Map -> Hue-shifted LUT (+ optional polish_grid & overrides)
            used_dual_layer = True
            used_detailed_grid = True
            mgrid = isl["material_grid"]
            vgrid = isl.get("value_grid")
            if not isinstance(mgrid, list) or not mgrid or not all(isinstance(r, str) for r in mgrid):
                errors.append(f"Island '{name}' 'material_grid' must be a non-empty list of strings.")
                continue
            h = len(mgrid)
            w = len(mgrid[0])
            if w < 1:
                errors.append(f"Island '{name}' has empty 'material_grid'.")
                continue
            if vgrid is not None:
                if not isinstance(vgrid, list) or len(vgrid) != h or not all(isinstance(r, str) and len(r) == w for r in vgrid):
                    errors.append(f"Island '{name}' 'value_grid' dimensions must match 'material_grid' ({w}x{h}).")
                    continue

            row_ok = True
            for ri in range(h):
                mrow = mgrid[ri]
                if len(mrow) != w:
                    errors.append(f"Island '{name}' material_grid row {ri} length {len(mrow)} != {w}.")
                    row_ok = False
                    continue
                vrow = vgrid[ri] if vgrid is not None else None
                f_row, s_row, m_row, v_row, l_row, p_row = [], [], [], [], [], []
                for ci in range(w):
                    mc = mrow[ci]
                    vc = vrow[ci] if vrow is not None else None
                    if mc in (".", " "):
                        if vc is not None and vc not in (".", " "):
                            errors.append(
                                f"Island '{name}' pixel ({ci},{ri}) is transparent in material_grid but '{vc}' in value_grid."
                            )
                            row_ok = False
                        f_row.append((0, 0, 0, 0))
                        s_row.append((0, 0, 0, 0))
                        m_row.append((0, 0, 0, 0))
                        v_row.append((0, 0, 0, 0))
                        l_row.append((0, 0, 0, 0))
                        p_row.append(None)
                        continue
                    if mc not in materials:
                        errors.append(f"Island '{name}' material_grid ({ci},{ri}) uses undefined material {mc!r}.")
                        row_ok = False
                        continue
                    mdef = materials[mc]
                    ramp = mdef["ramp_rgba"]
                    base_c = mdef["base_rgba"]
                    if vc is None:
                        v_idx = len(ramp) // 2
                    else:
                        if vc in (".", " "):
                            errors.append(
                                f"Island '{name}' pixel ({ci},{ri}) has material '{mc}' but transparent in value_grid."
                            )
                            row_ok = False
                            continue
                        if not vc.isdigit():
                            errors.append(
                                f"Island '{name}' value_grid ({ci},{ri}) must be digit 0..{len(ramp)-1}, got {vc!r}."
                            )
                            row_ok = False
                            continue
                        v_idx = int(vc)
                        if v_idx < 0 or v_idx >= len(ramp):
                            errors.append(
                                f"Island '{name}' value_grid ({ci},{ri})={v_idx} out of ramp range 0..{len(ramp)-1} for '{mc}'."
                            )
                            row_ok = False
                            continue
                    lut_c = ramp[v_idx]
                    gray_idx = int(round(v_idx / max(1, len(ramp) - 1) * (len(VALUE_PREVIEW_GRAYS) - 1)))
                    gray_c = VALUE_PREVIEW_GRAYS[gray_idx]
                    s_row.append((24, 28, 34, 255))
                    m_row.append(base_c)
                    v_row.append(gray_c)
                    l_row.append(lut_c)
                    f_row.append(lut_c)
                    p_row.append(mc)
                final_2d.append(f_row)
                sil_2d.append(s_row)
                mat_2d.append(m_row)
                val_2d.append(v_row)
                lut_2d.append(l_row)
                pid_2d.append(p_row)
            if not row_ok:
                continue

            # Optional Step 4 polish_grid ('.' keeps LUT pixel; other char resolves from palette/materials)
            pgrid = isl.get("polish_grid")
            if pgrid is not None:
                if not isinstance(pgrid, list) or len(pgrid) != h or not all(isinstance(r, str) and len(r) == w for r in pgrid):
                    errors.append(f"Island '{name}' 'polish_grid' dimensions must match ({w}x{h}).")
                    continue
                for ri in range(h):
                    for ci in range(w):
                        pc = pgrid[ri][ci]
                        if pc in (".", " "):
                            continue
                        if pc in palette:
                            new_c = palette[pc]
                        elif pc in materials:
                            new_c = materials[pc]["base_rgba"]
                        else:
                            errors.append(f"Island '{name}' polish_grid ({ci},{ri}) uses undefined symbol {pc!r}.")
                            continue
                        if new_c != final_2d[ri][ci]:
                            total_overrides += 1
                            final_2d[ri][ci] = new_c

            # Optional Step 4 per-pixel overrides list
            overrides = isl.get("overrides")
            if overrides is not None:
                if not isinstance(overrides, list):
                    errors.append(f"Island '{name}' 'overrides' must be a list of {{x, y, color}}.")
                    continue
                for oi, ov in enumerate(overrides):
                    ox, oy = ov.get("x"), ov.get("y")
                    if not (isinstance(ox, int) and isinstance(oy, int) and 0 <= ox < w and 0 <= oy < h):
                        errors.append(f"Island '{name}' overrides[{oi}] coordinates ({ox},{oy}) out of bounds {w}x{h}.")
                        continue
                    try:
                        new_c = resolve_color_ref(
                            ov.get("color"), palette, materials, allow_semi, f"{name}.overrides[{oi}]"
                        )
                    except ValueError as exc:
                        errors.append(str(exc))
                        continue
                    if new_c != final_2d[oy][ox]:
                        total_overrides += 1
                        final_2d[oy][ox] = new_c

        pos = isl.get("pos")
        can_rot_island = bool(isl.get("allow_rotate", True))
        if pos is not None:
            if not (isinstance(pos, list) and len(pos) == 2 and all(isinstance(v, int) for v in pos)):
                errors.append(f"Island '{name}' 'pos' must be [u, v] integers.")
                continue
            u, v = pos[0], pos[1]
            if u < 0 or v < 0 or u + w > canvas_w or v + h > canvas_h:
                errors.append(
                    f"Island '{name}' ({w}x{h} at [{u}, {v}]) exceeds canvas bounds {canvas_w}x{canvas_h}."
                )
            else:
                fixed_rects.append((u, v, w, h))
        else:
            to_pack.append((name, w, h, can_rot_island))

        parsed_islands.append(
            {
                "name": name,
                "w": w,
                "h": h,
                "pos": pos,
                "final": final_2d,
                "sil": sil_2d,
                "mat": mat_2d,
                "val": val_2d,
                "lut": lut_2d,
                "pid": pid_2d,
            }
        )

    if errors:
        raise ValueError("\n".join(f"ERROR: {e}" for e in errors))

    packed_positions = (
        auto_pack_islands(canvas_w, canvas_h, fixed_rects, to_pack, allow_rotate=allow_rotate)
        if to_pack
        else {}
    )

    atlas = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    sil_img = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    mat_img = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    val_img = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    lut_img = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))

    p_fin, p_sil, p_mat, p_val, p_lut = atlas.load(), sil_img.load(), mat_img.load(), val_img.load(), lut_img.load()
    owner: list[list[str | None]] = [[None] * canvas_w for _ in range(canvas_h)]
    part_ids: list[list[str | None]] = [[None] * canvas_w for _ in range(canvas_h)]
    uv_manifest: dict[str, dict[str, Any]] = {}

    for isl in parsed_islands:
        name = isl["name"]
        w, h = isl["w"], isl["h"]
        if isl["pos"] is not None:
            u, v, is_rot = isl["pos"][0], isl["pos"][1], False
        else:
            pinfo = packed_positions[name]
            u, v = pinfo[0], pinfo[1]
            is_rot = bool(pinfo[2]) if len(pinfo) == 3 else False

        pw, ph = (h, w) if is_rot else (w, h)
        for ry in range(h):
            for rx in range(w):
                if is_rot:
                    # Rotate 90 deg CCW when storing so Blockbench UV rotation=90 (CW) restores original orientation
                    tx, ty = u + ry, v + (w - 1 - rx)
                else:
                    tx, ty = u + rx, v + ry
                if owner[ty][tx] is not None:
                    errors.append(
                        f"Overlap at pixel ({tx}, {ty}) between islands '{owner[ty][tx]}' and '{name}'."
                    )
                else:
                    owner[ty][tx] = name
                    p_fin[tx, ty] = isl["final"][ry][rx]
                    p_sil[tx, ty] = isl["sil"][ry][rx]
                    p_mat[tx, ty] = isl["mat"][ry][rx]
                    p_val[tx, ty] = isl["val"][ry][rx]
                    p_lut[tx, ty] = isl["lut"][ry][rx]
                    part_ids[ty][tx] = isl["pid"][ry][rx]

        if is_rot:
            uv_manifest[name] = {
                "pos": [u, v],
                "size": [pw, ph],
                "orig_size": [w, h],
                "rotated": True,
                "rotation": 90,
                "uv": [u, v, u + pw, v + ph],
                "uv_mirror_x": [u, v + ph, u + pw, v],
                "uv_mirror_y": [u + pw, v, u, v + ph],
            }
        else:
            uv_manifest[name] = {
                "pos": [u, v],
                "size": [w, h],
                "rotation": 0,
                "uv": [u, v, u + w, v + h],
                "uv_mirror_x": [u + w, v, u, v + h],
                "uv_mirror_y": [u, v + h, u + w, v],
            }

    if errors:
        raise ValueError("\n".join(f"ERROR: {e}" for e in errors))

    # Detailed pixel-art luminance sanity warnings
    effective_detailed = (mode == "detailed") or (mode == "auto" and used_detailed_grid)
    if effective_detailed:
        opaque_colors: set[tuple[int, int, int]] = set()
        lums: list[float] = []
        for y in range(canvas_h):
            for x in range(canvas_w):
                r, g, b, a = p_fin[x, y]
                if a > 0:
                    opaque_colors.add((r, g, b))
                    lums.append((0.2126 * r + 0.7152 * g + 0.0722 * b) / 255.0 * 100.0)
        if lums:
            min_l, max_l = min(lums), max(lums)
            span_l = max_l - min_l
            if span_l < 20.0:
                warnings.append(
                    f"Low value contrast: luminance span is {span_l:.1f}% ({min_l:.1f}%..{max_l:.1f}%)."
                )
            if max_l < 30.0:
                warnings.append(f"Very dark texture: max luminance is only {max_l:.1f}%.")
            if len(opaque_colors) > 32 and canvas_w <= 16 and canvas_h <= 16:
                warnings.append(
                    f"Large palette ({len(opaque_colors)} unique opaque colors) on a 16x16 texture."
                )

    meta = {
        "title": title,
        "kind": kind,
        "light_dir": light_dir,
        "materials": materials,
        "used_dual_layer": used_dual_layer,
        "total_overrides": total_overrides,
        "part_ids": part_ids,
        "stages": {
            "silhouette": sil_img,
            "material": mat_img,
            "value": val_img,
            "lut_base": lut_img,
            "final": atlas,
        },
    }
    return atlas, uv_manifest, warnings, meta


def build_audit_image(
    atlas: Image.Image,
    uv_manifest: dict[str, dict[str, Any]],
    tile_island: str | None = None,
    kind: str = "model",
    show_grid: bool = False,
) -> Image.Image:
    w, h = atlas.size
    zoom = max(4, min(16, 256 // max(w, h)))
    zoom_w, zoom_h = w * zoom, h * zoom
    pad = 16
    header_h = 26
    font = load_font(12)

    # Panel 1: 1x native on light & dark backgrounds + 4x squint (+ MC slot for items)
    p1_w = max(180, w * 4 + 36)
    p1_h = zoom_h + header_h
    p1 = Image.new("RGB", (p1_w, p1_h), (245, 246, 248))
    d1 = ImageDraw.Draw(p1)
    d1.text((8, 5), f"1x Native ({w}x{h})", fill=(25, 30, 36), font=font)

    sw_size = max(w + 16, 48)
    light_box = Image.new("RGB", (sw_size, sw_size), (235, 238, 242))
    light_box.paste(atlas, ((sw_size - w) // 2, (sw_size - h) // 2), atlas)
    p1.paste(light_box, (12, header_h + 6))
    d1.rectangle([12, header_h + 6, 12 + sw_size - 1, header_h + 6 + sw_size - 1], outline=(190, 196, 205))

    dark_x = 12 + sw_size + 10
    dark_box = Image.new("RGB", (sw_size, sw_size), (34, 38, 46))
    dark_box.paste(atlas, ((sw_size - w) // 2, (sw_size - h) // 2), atlas)
    p1.paste(dark_box, (dark_x, header_h + 6))
    d1.rectangle([dark_x, header_h + 6, dark_x + sw_size - 1, header_h + 6 + sw_size - 1], outline=(80, 88, 100))

    cur_y = header_h + sw_size + 18
    if kind == "item" and w <= 32 and h <= 32:
        d1.text((12, cur_y), "MC Slot (1x / 3x)", fill=(50, 56, 66), font=font)
        slot1 = render_mc_inventory_slot(atlas, scale=1)
        slot3 = render_mc_inventory_slot(atlas, scale=3)
        p1.paste(slot1, (12, cur_y + 18))
        p1.paste(slot3, (12 + slot1.width + 12, cur_y + 18))
        cur_y += 18 + max(slot1.height, slot3.height) + 12

    sq_scale = max(2, min(4, (p1_w - 24) // max(w, 1)))
    sq_img = atlas.resize((w * sq_scale, h * sq_scale), Image.Resampling.NEAREST)
    if cur_y + 18 + sq_img.height + 8 <= p1_h:
        d1.text((12, cur_y), f"{sq_scale}x Squint", fill=(50, 56, 66), font=font)
        sq_bg = render_checker_bg(sq_img.width, sq_img.height, max(4, sq_scale), (220, 224, 230), (200, 205, 214))
        sq_bg.paste(sq_img, (0, 0), sq_img)
        p1.paste(sq_bg, (12, cur_y + 18))

    # Panel 2: Zoomed Color with pixel grid & island borders
    p2 = Image.new("RGB", (zoom_w, zoom_h + header_h), (245, 246, 248))
    d2 = ImageDraw.Draw(p2)
    d2.text((8, 5), f"{zoom}x Color + UV Islands", fill=(25, 30, 36), font=font)
    color_bg = render_checker_bg(zoom_w, zoom_h, max(4, zoom // 2), (224, 228, 234), (206, 211, 219))
    zoom_color = atlas.resize((zoom_w, zoom_h), Image.Resampling.NEAREST)
    color_bg.paste(zoom_color, (0, 0), zoom_color)
    dg = ImageDraw.Draw(color_bg)
    if show_grid and zoom >= 8:
        for gx in range(1, w):
            dg.line([(gx * zoom, 0), (gx * zoom, zoom_h)], fill=(185, 190, 200), width=1)
        for gy in range(1, h):
            dg.line([(0, gy * zoom), (zoom_w, gy * zoom)], fill=(185, 190, 200), width=1)
    if len(uv_manifest) > 1:
        for info in uv_manifest.values():
            u1, v1, u2, v2 = info["uv"]
            dg.rectangle([u1 * zoom, v1 * zoom, u2 * zoom - 1, v2 * zoom - 1], outline=(230, 75, 60), width=1)
    p2.paste(color_bg, (0, header_h))

    # Panel 3: Zoomed Grayscale Luminance
    p3 = Image.new("RGB", (zoom_w, zoom_h + header_h), (245, 246, 248))
    d3 = ImageDraw.Draw(p3)
    d3.text((8, 5), f"{zoom}x Grayscale Value", fill=(25, 30, 36), font=font)
    gray_bg = render_checker_bg(zoom_w, zoom_h, max(4, zoom // 2), (140, 140, 140), (120, 120, 120))
    gray_atlas = to_luminance_image(atlas).resize((zoom_w, zoom_h), Image.Resampling.NEAREST)
    gray_bg.paste(gray_atlas, (0, 0), gray_atlas)
    p3.paste(gray_bg, (0, header_h))

    panels = [p1, p2, p3]

    eff_tile = tile_island
    if not eff_tile and kind == "block" and len(uv_manifest) == 1:
        eff_tile = next(iter(uv_manifest.keys()))

    if eff_tile:
        if eff_tile not in uv_manifest:
            raise ValueError(f"--tile-island '{eff_tile}' not found in islands: {list(uv_manifest.keys())}")
        u1, v1, u2, v2 = uv_manifest[eff_tile]["uv"]
        crop = atlas.crop((u1, v1, u2, v2))
        cw, ch = crop.size
        tile_raw = Image.new("RGBA", (cw * 3, ch * 3), (0, 0, 0, 0))
        for ty in range(3):
            for tx in range(3):
                tile_raw.paste(crop, (tx * cw, ty * ch))
        t_zoom = max(2, min(zoom, zoom_h // max(tile_raw.height, 1)))
        t_scaled = tile_raw.resize((tile_raw.width * t_zoom, tile_raw.height * t_zoom), Image.Resampling.NEAREST)
        p4_w = max(zoom_w, t_scaled.width)
        p4 = Image.new("RGB", (p4_w, zoom_h + header_h), (245, 246, 248))
        d4 = ImageDraw.Draw(p4)
        d4.text((8, 5), f"3x3 Tile: {eff_tile}", fill=(25, 30, 36), font=font)
        t_bg = render_checker_bg(t_scaled.width, t_scaled.height, max(4, t_zoom), (220, 224, 230), (200, 205, 214))
        t_bg.paste(t_scaled, (0, 0), t_scaled)
        p4.paste(t_bg, ((p4_w - t_scaled.width) // 2, header_h + (zoom_h - t_scaled.height) // 2))
        panels.append(p4)

        if kind == "block":
            iso = render_isometric_block(crop, crop, crop, size=min(220, zoom_h))
            p5 = Image.new("RGB", (max(200, iso.width + 24), zoom_h + header_h), (245, 246, 248))
            d5 = ImageDraw.Draw(p5)
            d5.text((8, 5), "3D Block Preview", fill=(25, 30, 36), font=font)
            p5.paste(iso, ((p5.width - iso.width) // 2, header_h + (zoom_h - iso.height) // 2), iso)
            panels.append(p5)

    total_w = sum(p.width for p in panels) + pad * (len(panels) + 1)
    total_h = max(p.height for p in panels) + pad * 2
    out = Image.new("RGB", (total_w, total_h), (255, 255, 255))
    x = pad
    for p in panels:
        out.paste(p, (x, pad))
        x += p.width + pad
    return out


def build_process_sheet(
    meta: dict[str, Any],
    uv_manifest: dict[str, dict[str, Any]],
    tile_island: str | None = None,
    show_grid: bool = False,
) -> Image.Image:
    """Build studio dark-framed 5-stage process sheet:
    Silhouette -> Material Map & Parts/Ramps -> Value Map -> LUT Base -> Final Polish + In-Game Preview.
    """
    stages = meta["stages"]
    final_img: Image.Image = stages["final"]
    w, h = final_img.size
    kind: str = meta["kind"]
    title: str = meta["title"]
    light_dir: str = meta["light_dir"]
    materials: dict[str, dict[str, Any]] = meta["materials"]
    total_overrides: int = meta["total_overrides"]

    font_title = load_font(14)
    font_hdr = load_font(12)
    font_body = load_font(12)
    font_small = load_font(11)

    zoom = max(4, min(12, 192 // max(w, h)))
    cell_w, cell_h = w * zoom, h * zoom
    card_w = max(216, cell_w + 24)
    card_hdr = 28
    card_h = card_hdr + cell_h + 24
    pad = 14
    gap = 12

    bg_outer = (30, 34, 40)
    bg_hdr = (43, 48, 56)
    bg_card = (250, 251, 253)
    border_col = (72, 80, 94)
    text_light = (238, 242, 248)
    text_dark = (32, 37, 45)

    def make_stage_card(
        header: str,
        img: Image.Image,
        checker: bool = True,
        draw_grid: bool = True,
        sub_bg=(255, 255, 255),
    ) -> Image.Image:
        card = Image.new("RGB", (card_w, card_h), bg_card)
        d = ImageDraw.Draw(card)
        d.rectangle([0, 0, card_w - 1, card_hdr - 1], fill=bg_hdr)
        d.text((10, 6), header, fill=text_light, font=font_hdr)
        if checker:
            bg = render_checker_bg(cell_w, cell_h, max(4, zoom // 2), (226, 230, 236), (210, 215, 223))
        else:
            bg = Image.new("RGB", (cell_w, cell_h), sub_bg)
        scaled = img.resize((cell_w, cell_h), Image.Resampling.NEAREST)
        bg.paste(scaled, (0, 0), scaled)
        if draw_grid and zoom >= 8:
            dg = ImageDraw.Draw(bg)
            for gx in range(1, w):
                dg.line([(gx * zoom, 0), (gx * zoom, cell_h)], fill=(195, 200, 210), width=1)
            for gy in range(1, h):
                dg.line([(0, gy * zoom), (cell_w, gy * zoom)], fill=(195, 200, 210), width=1)
        ox = (card_w - cell_w) // 2
        oy = card_hdr + (card_h - card_hdr - cell_h) // 2
        card.paste(bg, (ox, oy))
        d.rectangle([ox - 1, oy - 1, ox + cell_w, oy + cell_h], outline=(180, 186, 196), width=1)
        d.rectangle([0, 0, card_w - 1, card_h - 1], outline=border_col, width=1)
        return card

    short_light = light_dir if len(light_dir) <= 14 else light_dir[:13] + "…"
    c0 = make_stage_card("Step 0: Silhouette (剪影)", stages["silhouette"], checker=False, draw_grid=False, sub_bg=(255, 255, 255))
    c1 = make_stage_card("Step 1-2: Base Map (部位与固有色)", stages["material"], checker=True, draw_grid=show_grid)
    c2 = make_stage_card(f"Step 3: Value Map ({short_light})", stages["value"], checker=True, draw_grid=show_grid)
    c3 = make_stage_card("Step 3b: LUT Base (查表初稿)", stages["lut_base"], checker=True, draw_grid=show_grid)
    c4 = make_stage_card(f"Step 4: Final Polish ({total_overrides}px修)", stages["final"], checker=True, draw_grid=show_grid)

    stage_cards = [c0, c1, c2, c3, c4]
    row1_w = sum(c.width for c in stage_cards) + gap * (len(stage_cards) - 1)

    # Bottom row: Left = Parts + Physical Materials + Hue-shifted Ramps table; Right = In-Game Preview box
    preview_w = max(280, card_w + 64)
    legend_w = row1_w - preview_w - gap

    row_h_item = 34
    legend_rows = max(2, len(materials))
    row2_h = max(190, card_hdr + 22 + legend_rows * row_h_item + 14)

    # Build Legend Card
    legend = Image.new("RGB", (legend_w, row2_h), bg_card)
    dl = ImageDraw.Draw(legend)
    dl.rectangle([0, 0, legend_w - 1, card_hdr - 1], fill=bg_hdr)
    dl.text((10, 6), "Step 1-2 部位标注 · 物理材质 · Hue-shifted 色阶板 (0 深 → 4 亮)", fill=text_light, font=font_hdr)

    if materials:
        y = card_hdr + 12
        for mk, mdef in materials.items():
            # Base swatch
            bc = mdef["base_rgba"][:3]
            dl.rectangle([14, y + 3, 36, y + 25], fill=bc, outline=(60, 66, 76))
            dl.text((44, y + 5), f"[{mk}] {mdef['part']}", fill=text_dark, font=font_body)
            mat_txt = mdef["material"]
            if len(mat_txt) > 22:
                mat_txt = mat_txt[:21] + "…"
            dl.text((220, y + 5), mat_txt, fill=(74, 84, 98), font=font_body)
            # Ramp swatches + hex codes
            rx = 486
            sw_w = 54
            for ri, rc in enumerate(mdef["ramp_rgba"]):
                dl.rectangle([rx, y + 1, rx + sw_w - 4, y + 17], fill=rc[:3], outline=(70, 76, 86))
                dl.text((rx + 1, y + 18), f"{ri}:{rgba_to_hex(rc)[1:]}", fill=(85, 92, 104), font=font_small)
                rx += sw_w
            y += row_h_item
    else:
        dl.text((16, card_hdr + 20), "（当前未使用双层 materials 定义，展示为直接像素网格模式）", fill=(90, 98, 110), font=font_body)
    dl.rectangle([0, 0, legend_w - 1, row2_h - 1], outline=border_col, width=1)

    # Build Right In-Game Preview Card
    prev = Image.new("RGB", (preview_w, row2_h), bg_card)
    dp = ImageDraw.Draw(prev)
    dp.rectangle([0, 0, preview_w - 1, card_hdr - 1], fill=bg_hdr)
    if kind == "item":
        dp.text((10, 6), "Step 5: In-Game Preview (背包槽 & 1x)", fill=text_light, font=font_hdr)
        slot1 = render_mc_inventory_slot(final_img, scale=1)
        slot4 = render_mc_inventory_slot(final_img, scale=4)
        dp.text((16, card_hdr + 12), "MC Slot 4x", fill=text_dark, font=font_small)
        prev.paste(slot4, (16, card_hdr + 30))

        rx = 16 + slot4.width + 20
        dp.text((rx, card_hdr + 12), "1x Slot / Light / Dark", fill=text_dark, font=font_small)
        prev.paste(slot1, (rx, card_hdr + 32))

        lb = Image.new("RGB", (w + 12, h + 12), (235, 238, 242))
        lb.paste(final_img, (6, 6), final_img)
        prev.paste(lb, (rx + slot1.width + 10, card_hdr + 30))
        dp.rectangle([rx + slot1.width + 10, card_hdr + 30, rx + slot1.width + 10 + lb.width - 1, card_hdr + 30 + lb.height - 1], outline=(180, 186, 196))

        db = Image.new("RGB", (w + 12, h + 12), (34, 38, 46))
        db.paste(final_img, (6, 6), final_img)
        prev.paste(db, (rx + slot1.width + 10 + lb.width + 8, card_hdr + 30))
        dp.rectangle([rx + slot1.width + 10 + lb.width + 8, card_hdr + 30, rx + slot1.width + 10 + lb.width + 8 + db.width - 1, card_hdr + 30 + db.height - 1], outline=(85, 92, 105))

        # Final grayscale check thumbnail
        g3 = to_luminance_image(final_img).resize((w * 3, h * 3), Image.Resampling.NEAREST)
        gbg = render_checker_bg(g3.width, g3.height, 6, (142, 142, 142), (124, 124, 124))
        gbg.paste(g3, (0, 0), g3)
        dp.text((rx, card_hdr + 72), "Final Grayscale 3x", fill=text_dark, font=font_small)
        prev.paste(gbg, (rx, card_hdr + 90))

    elif kind == "block":
        dp.text((10, 6), "Step 5: 3x3 Tile & 3D Block Preview", fill=text_light, font=font_hdr)
        eff_tile = tile_island or next(iter(uv_manifest.keys()))
        u1, v1, u2, v2 = uv_manifest[eff_tile]["uv"]
        crop = final_img.crop((u1, v1, u2, v2))
        cw, ch = crop.size
        tile3 = Image.new("RGBA", (cw * 3, ch * 3), (0, 0, 0, 0))
        for ty in range(3):
            for tx in range(3):
                tile3.paste(crop, (tx * cw, ty * ch))
        t_sc = max(2, min(3, 120 // max(cw * 3, 1)))
        t_img = tile3.resize((cw * 3 * t_sc, ch * 3 * t_sc), Image.Resampling.NEAREST)
        prev.paste(t_img, (14, card_hdr + (row2_h - card_hdr - t_img.height) // 2), t_img)
        iso = render_isometric_block(crop, crop, crop, size=min(132, row2_h - card_hdr - 16))
        prev.paste(iso, (14 + t_img.width + 14, card_hdr + (row2_h - card_hdr - iso.height) // 2), iso)
    else:
        dp.text((10, 6), "Step 5: 1x Native & Grayscale", fill=text_light, font=font_hdr)
        sq = final_img.resize((min(128, w * 4), min(128, h * 4)), Image.Resampling.NEAREST)
        gbg = render_checker_bg(sq.width, sq.height, 6, (220, 224, 230), (200, 205, 214))
        gbg.paste(sq, (0, 0), sq)
        prev.paste(gbg, (16, card_hdr + 18))
        gr = to_luminance_image(final_img).resize(sq.size, Image.Resampling.NEAREST)
        grbg = render_checker_bg(sq.width, sq.height, 6, (140, 140, 140), (120, 120, 120))
        grbg.paste(gr, (0, 0), gr)
        prev.paste(grbg, (16 + sq.width + 14, card_hdr + 18))
    dp.rectangle([0, 0, preview_w - 1, row2_h - 1], outline=border_col, width=1)

    top_banner_h = 34
    total_w = row1_w + pad * 2
    total_h = top_banner_h + pad + card_h + gap + row2_h + pad
    sheet = Image.new("RGB", (total_w, total_h), bg_outer)
    ds = ImageDraw.Draw(sheet)
    ds.rectangle([0, 0, total_w - 1, top_banner_h - 1], fill=(22, 25, 30))
    ds.text(
        (pad, 8),
        f"{title}  |  Kind: {kind}  |  Canvas: {w}x{h} (16x)  |  Light: {light_dir}",
        fill=(242, 246, 252),
        font=font_title,
    )

    x = pad
    y1 = top_banner_h + pad
    for c in stage_cards:
        sheet.paste(c, (x, y1))
        x += c.width + gap

    y2 = y1 + card_h + gap
    sheet.paste(legend, (pad, y2))
    sheet.paste(prev, (pad + legend_w + gap, y2))
    return sheet


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Compile 16x flat/pixel-grid/dual-layer JSON into PNG, UV manifest, audit sheet, and 5-stage process sheet."
    )
    parser.add_argument("spec", help="Path to atlas/texture JSON file")
    parser.add_argument("--out", required=True, help="Output PNG path")
    parser.add_argument("--uv-out", help="Output UV manifest JSON path")
    parser.add_argument("--audit-out", help="Output multi-panel audit PNG path")
    parser.add_argument("--process-out", help="Output 5-stage process breakdown PNG path (recommended for all items)")
    parser.add_argument("--tile-island", help="Optional island name to render 3x3 tiling & 3D block preview")
    parser.add_argument("--show-grid", action="store_true", help="Overlay 1px grid lines between pixels in zoomed audit/process views")
    parser.add_argument("--allow-rotate", action="store_true", help="Allow 90-degree rotation during auto-packing (emits rotation: 90 in UV manifest)")
    parser.add_argument("--allow-nonsquare", action="store_true", help="Allow non-square power-of-two canvas for model atlases")
    args = parser.parse_args()

    spec_path = Path(args.spec)
    if not spec_path.exists():
        print(f"ERROR: Spec file not found: {spec_path}", file=sys.stderr)
        return 1

    try:
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        atlas, uv_manifest, warnings, meta = compile_atlas(
            spec,
            allow_nonsquare_override=args.allow_nonsquare,
            allow_rotate_override=args.allow_rotate,
        )
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        return 1

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    atlas.save(out_path)
    print(f"OK: Texture saved to {out_path} ({atlas.width}x{atlas.height}, {len(uv_manifest)} islands)")

    if args.uv_out:
        uv_path = Path(args.uv_out)
        uv_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"canvas": [atlas.width, atlas.height], "islands": uv_manifest}
        uv_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"OK: UV manifest saved to {uv_path}")

    if args.audit_out:
        try:
            audit_img = build_audit_image(atlas, uv_manifest, args.tile_island, kind=meta["kind"], show_grid=args.show_grid)
        except Exception as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        audit_path = Path(args.audit_out)
        audit_path.parent.mkdir(parents=True, exist_ok=True)
        audit_img.save(audit_path)
        print(f"OK: Audit sheet saved to {audit_path} ({audit_img.width}x{audit_img.height})")

    if args.process_out:
        try:
            proc_img = build_process_sheet(meta, uv_manifest, args.tile_island, show_grid=args.show_grid)
        except Exception as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        proc_path = Path(args.process_out)
        proc_path.parent.mkdir(parents=True, exist_ok=True)
        proc_img.save(proc_path)
        print(f"OK: Process sheet saved to {proc_path} ({proc_img.width}x{proc_img.height})")

    for w in warnings:
        print(f"WARNING: {w}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
