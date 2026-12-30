#!/usr/bin/env python3
"""
Step 0 studio-grade 2x2 orthographic 3-view blueprint renderer for Minecraft Blockbench models.

Produces a clean dark-framed 2x2 orthographic sheet matching the Blockbench studio standard:
  Top-Left:     <name> | SIDE (East +X, Front -> Right)
  Top-Right:    FRONT (North -Z)
  Bottom-Left:  TOP (Up +Y, Front -> Up)
  Bottom-Right: PURE SILHOUETTE TEST (Side | Front)

Key properties:
  - Unified pixel scale across SIDE, FRONT, and TOP so heights/widths align identically.
  - Pure flat solid base-color fills (no dark wireframe outlines around cubes).
  - Supports per-face color overrides via "face_colors": {"up": "oak_lid", ...}.
  - Supports per-face pixel cutouts on solid cubes via "face_cutouts": {"sides": [...], "up": [...], "all": [...]}.
  - Supports optional "variants" mode (renders full Side + Front + Top + Silhouette per variant).
  - Supports --origin block (java_block, [0..16]) and --origin center (entity, [-8..8]).
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

EPS = 1e-6
BG_OUTER = (30, 34, 40)
BG_HEADER = (43, 48, 56)
BG_PANEL = (255, 255, 255)
BORDER_PANEL = (205, 211, 220)
GRID_MINOR = (238, 241, 245)
GRID_MAJOR = (212, 218, 227)
SILHOUETTE_COL = (20, 22, 26)
TEXT_HEADER = (236, 240, 245)

DEFAULT_COLORS = [
    "#5C6673",
    "#8A5A36",
    "#4B5563",
    "#A67B5B",
    "#6B8E6E",
    "#B5655D",
    "#C2A86B",
    "#7A6C9D",
]


def load_font(size: int = 13) -> ImageFont.ImageFont:
    for cand in (
        # Windows
        "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/consola.ttf",
        # macOS
        "/System/Library/Fonts/Helvetica.ttc",
        "/System/Library/Fonts/SFNS.ttf",
        # Linux
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ):
        p = Path(cand)
        if p.exists():
            try:
                return ImageFont.truetype(str(p), size)
            except Exception:
                pass
    return ImageFont.load_default()


def parse_color(val: Any, palette: dict[str, str], fallback_idx: int) -> tuple[int, int, int]:
    if isinstance(val, str):
        raw = palette.get(val, val).strip()
        if raw.startswith("#"):
            h = raw[1:]
            if len(h) == 3:
                return tuple(int(c * 2, 16) for c in h)  # type: ignore[return-value]
            if len(h) in (6, 8):
                return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    fb = DEFAULT_COLORS[fallback_idx % len(DEFAULT_COLORS)][1:]
    return (int(fb[0:2], 16), int(fb[2:4], 16), int(fb[4:6], 16))


def shade_rgb(rgb: tuple[int, int, int], factor: float) -> tuple[int, int, int]:
    return tuple(max(0, min(255, int(round(c * factor)))) for c in rgb)  # type: ignore[return-value]


def rotate_point(
    pt: tuple[float, float, float],
    origin: tuple[float, float, float],
    rot_deg: tuple[float, float, float],
) -> tuple[float, float, float]:
    x, y, z = pt[0] - origin[0], pt[1] - origin[1], pt[2] - origin[2]
    rx, ry, rz = (math.radians(a) for a in rot_deg)
    if abs(rx) > EPS:
        c, s = math.cos(rx), math.sin(rx)
        y, z = y * c - z * s, y * s + z * c
    if abs(ry) > EPS:
        c, s = math.cos(ry), math.sin(ry)
        x, z = x * c + z * s, -x * s + z * c
    if abs(rz) > EPS:
        c, s = math.cos(rz), math.sin(rz)
        x, y = x * c - y * s, x * s + y * c
    return (x + origin[0], y + origin[1], z + origin[2])


FACE_NORMALS: dict[str, tuple[float, float, float]] = {
    "north": (0.0, 0.0, -1.0),
    "south": (0.0, 0.0, 1.0),
    "east": (1.0, 0.0, 0.0),
    "west": (-1.0, 0.0, 0.0),
    "up": (0.0, 1.0, 0.0),
    "down": (0.0, -1.0, 0.0),
}
VIEW_CAM_DIRS: dict[str, tuple[float, float, float]] = {
    "side": (1.0, 0.0, 0.0),
    "front": (0.0, 0.0, -1.0),
    "top": (0.0, 1.0, 0.0),
}


def cube_faces_3d(elem: dict[str, Any]) -> list[tuple[str, list[tuple[float, float, float]], bool, bool, tuple[float, float, float] | None, str | None, bool]]:
    f = [float(v) for v in elem["from"]]
    t = [float(v) for v in elem["to"]]
    inf = float(elem.get("inflate", 0.0))
    x0, y0, z0 = min(f[0], t[0]) - inf, min(f[1], t[1]) - inf, min(f[2], t[2]) - inf
    x1, y1, z1 = max(f[0], t[0]) + inf, max(f[1], t[1]) + inf, max(f[2], t[2]) + inf
    dx, dy, dz = x1 - x0, y1 - y0, z1 - z0
    is_plane = bool(elem.get("plane", False)) or (dx < EPS) or (dy < EPS) or (dz < EPS)

    rot = tuple(float(v) for v in elem.get("rotation", [0.0, 0.0, 0.0]))
    is_rotated = any(abs(a) > EPS for a in rot)
    origin = tuple(float(v) for v in elem.get("origin", [(x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2]))
    only_faces = set(elem["only_faces"]) if isinstance(elem.get("only_faces"), list) and elem["only_faces"] else None

    def rot_normal(fn: str) -> tuple[float, float, float]:
        return rotate_point(FACE_NORMALS[fn], (0.0, 0.0, 0.0), rot)

    # Optional pixel cutout rows for 2-face planes (non-'.' / non-space pixels emit 1x1 plane quads)
    cutout = elem.get("cutout")
    if is_plane and isinstance(cutout, list) and cutout:
        h_rows = len(cutout)
        w_cols = len(cutout[0])
        sub_faces: list[tuple[str, list[tuple[float, float, float]], bool, bool, tuple[float, float, float] | None, str | None, bool]] = []
        if dx < EPS:
            du, dv = dz / w_cols, dy / h_rows
            cand_names = [fn for fn in ("east", "west") if (only_faces is None or fn in only_faces)] or ["east"]
            cull_n = rot_normal(cand_names[0]) if only_faces is not None and len(cand_names) == 1 else None
            for ri, row in enumerate(cutout):
                for ci, ch in enumerate(row):
                    if ch in (".", " "):
                        continue
                    za, zb = z0 + ci * du, z0 + (ci + 1) * du
                    yb, ya = y1 - ri * dv, y1 - (ri + 1) * dv
                    pts = [rotate_point((x0, ya, za), origin, rot), rotate_point((x0, ya, zb), origin, rot),
                           rotate_point((x0, yb, zb), origin, rot), rotate_point((x0, yb, za), origin, rot)]
                    sub_faces.append((cand_names[0], pts, True, is_rotated, cull_n, None if ch == "#" else ch, False))
            return sub_faces
        if dz < EPS:
            du, dv = dx / w_cols, dy / h_rows
            cand_names = [fn for fn in ("north", "south") if (only_faces is None or fn in only_faces)] or ["north"]
            cull_n = rot_normal(cand_names[0]) if only_faces is not None and len(cand_names) == 1 else None
            for ri, row in enumerate(cutout):
                for ci, ch in enumerate(row):
                    if ch in (".", " "):
                        continue
                    xa, xb = x0 + ci * du, x0 + (ci + 1) * du
                    yb, ya = y1 - ri * dv, y1 - (ri + 1) * dv
                    pts = [rotate_point((xa, ya, z0), origin, rot), rotate_point((xb, ya, z0), origin, rot),
                           rotate_point((xb, yb, z0), origin, rot), rotate_point((xa, yb, z0), origin, rot)]
                    sub_faces.append((cand_names[0], pts, True, is_rotated, cull_n, None if ch == "#" else ch, False))
            return sub_faces
        if dy < EPS:
            du, dv = dx / w_cols, dz / h_rows
            cand_names = [fn for fn in ("up", "down") if (only_faces is None or fn in only_faces)] or ["up"]
            cull_n = rot_normal(cand_names[0]) if only_faces is not None and len(cand_names) == 1 else None
            for ri, row in enumerate(cutout):
                for ci, ch in enumerate(row):
                    if ch in (".", " "):
                        continue
                    xa, xb = x0 + ci * du, x0 + (ci + 1) * du
                    za, zb = z0 + ri * dv, z0 + (ri + 1) * dv
                    pts = [rotate_point((xa, y0, za), origin, rot), rotate_point((xb, y0, za), origin, rot),
                           rotate_point((xb, y0, zb), origin, rot), rotate_point((xa, y0, zb), origin, rot)]
                    sub_faces.append((cand_names[0], pts, True, is_rotated, cull_n, None if ch == "#" else ch, False))
            return sub_faces

    corners = {
        "000": (x0, y0, z0),
        "100": (x1, y0, z0),
        "010": (x0, y1, z0),
        "110": (x1, y1, z0),
        "001": (x0, y0, z1),
        "101": (x1, y0, z1),
        "011": (x0, y1, z1),
        "111": (x1, y1, z1),
    }
    rc = {k: rotate_point(v, origin, rot) for k, v in corners.items()}

    raw_faces = [
        ("north", [rc["000"], rc["100"], rc["110"], rc["010"]], dx >= EPS and dy >= EPS),
        ("south", [rc["001"], rc["101"], rc["111"], rc["011"]], dx >= EPS and dy >= EPS),
        ("west", [rc["000"], rc["001"], rc["011"], rc["010"]], dz >= EPS and dy >= EPS),
        ("east", [rc["100"], rc["101"], rc["111"], rc["110"]], dz >= EPS and dy >= EPS),
        ("down", [rc["000"], rc["100"], rc["101"], rc["001"]], dx >= EPS and dz >= EPS),
        ("up", [rc["010"], rc["110"], rc["111"], rc["011"]], dx >= EPS and dz >= EPS),
    ]

    face_cutouts = elem.get("face_cutouts") if isinstance(elem.get("face_cutouts"), dict) else {}
    fallback_cube_cutout = cutout if (not is_plane and isinstance(cutout, list) and cutout) else None
    has_cube_cutouts = bool(face_cutouts) or (fallback_cube_cutout is not None)

    def get_face_cutout(fname: str) -> list[str] | None:
        if fname in face_cutouts:
            fc = face_cutouts[fname]
            return fc if isinstance(fc, list) and fc else None
        if fname in ("north", "south", "east", "west") and "sides" in face_cutouts:
            fc = face_cutouts["sides"]
            return fc if isinstance(fc, list) and fc else None
        if "all" in face_cutouts:
            fc = face_cutouts["all"]
            return fc if isinstance(fc, list) and fc else None
        return fallback_cube_cutout

    def emit_face_cutout_quads(
        fname: str, grid: list[str]
    ) -> list[tuple[str, list[tuple[float, float, float]], bool, bool, tuple[float, float, float] | None, str | None, bool]]:
        h_rows = len(grid)
        w_cols = len(grid[0])
        cull_n = rot_normal(fname)
        quads: list[tuple[str, list[tuple[float, float, float]], bool, bool, tuple[float, float, float] | None, str | None, bool]] = []
        for ri, row in enumerate(grid):
            for ci, ch in enumerate(row):
                if ch in (".", " "):
                    continue
                u0_f, u1_f = ci / w_cols, (ci + 1) / w_cols
                v0_f, v1_f = ri / h_rows, (ri + 1) / h_rows
                if fname == "north":
                    # Looking from -Z toward +Z: left is +X, right is -X, top is +Y
                    xa, xb = x1 - u1_f * dx, x1 - u0_f * dx
                    ya, yb = y1 - v1_f * dy, y1 - v0_f * dy
                    pts = [(xa, ya, z0), (xb, ya, z0), (xb, yb, z0), (xa, yb, z0)]
                elif fname == "south":
                    # Looking from +Z toward -Z: left is -X, right is +X, top is +Y
                    xa, xb = x0 + u0_f * dx, x0 + u1_f * dx
                    ya, yb = y1 - v1_f * dy, y1 - v0_f * dy
                    pts = [(xa, ya, z1), (xb, ya, z1), (xb, yb, z1), (xa, yb, z1)]
                elif fname == "east":
                    # Looking from +X toward -X: left is +Z, right is -Z, top is +Y
                    za, zb = z1 - u1_f * dz, z1 - u0_f * dz
                    ya, yb = y1 - v1_f * dy, y1 - v0_f * dy
                    pts = [(x1, ya, za), (x1, ya, zb), (x1, yb, zb), (x1, yb, za)]
                elif fname == "west":
                    # Looking from -X toward +X: left is -Z, right is +Z, top is +Y
                    za, zb = z0 + u0_f * dz, z0 + u1_f * dz
                    ya, yb = y1 - v1_f * dy, y1 - v0_f * dy
                    pts = [(x0, ya, za), (x0, ya, zb), (x0, yb, zb), (x0, yb, za)]
                elif fname == "up":
                    # Looking from +Y down: left is -X, right is +X, top is -Z (Front -> Up)
                    xa, xb = x0 + u0_f * dx, x0 + u1_f * dx
                    za, zb = z0 + v0_f * dz, z0 + v1_f * dz
                    pts = [(xa, y1, za), (xb, y1, za), (xb, y1, zb), (xa, y1, zb)]
                else:  # down
                    xa, xb = x0 + u0_f * dx, x0 + u1_f * dx
                    za, zb = z1 - v1_f * dz, z1 - v0_f * dz
                    pts = [(xa, y0, za), (xb, y0, za), (xb, y0, zb), (xa, y0, zb)]
                rpts = [rotate_point(p, origin, rot) for p in pts]
                quads.append((fname, rpts, False, is_rotated, cull_n, None if ch == "#" else ch, True))
        return quads

    out: list[tuple[str, list[tuple[float, float, float]], bool, bool, tuple[float, float, float] | None, str | None, bool]] = []
    for name, pts, non_zero in raw_faces:
        if not non_zero:
            continue
        if only_faces is not None and name not in only_faces:
            continue
        fc = get_face_cutout(name)
        if fc is not None:
            out.extend(emit_face_cutout_quads(name, fc))
            continue
        cull_n = rot_normal(name) if (only_faces is not None or has_cube_cutouts) else None
        out.append((name, pts, is_plane, is_rotated, cull_n, None, has_cube_cutouts))
    return out


def compute_model_extents(
    elements: list[dict[str, Any]], origin_mode: str
) -> tuple[float, float, float, float, float, float]:
    xs: list[float] = []
    ys: list[float] = []
    zs: list[float] = []
    for elem in elements:
        for _, pts, _, _, _, _, _ in cube_faces_3d(elem):
            for x, y, z in pts:
                xs.append(x)
                ys.append(y)
                zs.append(z)
    if not xs:
        if origin_mode == "center":
            return (-8.0, 8.0, 0.0, 16.0, -8.0, 8.0)
        return (0.0, 16.0, 0.0, 16.0, 0.0, 16.0)
    return (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs))


def project_point(pt: tuple[float, float, float], view: str) -> tuple[float, float, float]:
    """Return (u_right, v_up, depth_toward_camera)."""
    x, y, z = pt
    if view == "side":
        # East +X looking toward -X: Front (-Z) points to the Right (+u)
        return (-z, y, x)
    if view == "front":
        # North -Z looking toward +Z: left is +X, right is -X
        return (-x, y, -z)
    if view == "top":
        # Up +Y looking down: Front (-Z) points Up (+v), West (-X) left, East (+X) right
        return (x, -z, y)
    raise ValueError(f"Unknown view: {view}")


def collect_projected_polys(
    elements: list[dict[str, Any]],
    palette: dict[str, str],
    view: str,
    to_px: Any,
    silhouette: bool,
) -> list[tuple[float, list[tuple[float, float]], tuple[int, int, int], bool]]:
    # Subtle shade difference only on secondary faces of rotated parts so angled slabs read cleanly
    rot_shade = {"up": 1.04, "north": 1.0, "east": 0.98, "west": 0.95, "south": 0.92, "down": 0.86}
    polys: list[tuple[float, list[tuple[float, float]], tuple[int, int, int], bool]] = []

    cam_dir = VIEW_CAM_DIRS[view]
    for idx, elem in enumerate(elements):
        base_rgb = parse_color(elem.get("color"), palette, idx)
        face_colors = elem.get("face_colors") if isinstance(elem.get("face_colors"), dict) else {}

        for fname, pts3d, is_plane, is_rotated, cull_n, ch_key, cull_in_sil in cube_faces_3d(elem):
            proj = [project_point(p, view) for p in pts3d]
            depth = sum(p[2] for p in proj) / len(proj)
            pts2d = [to_px(p[0], p[1]) for p in proj]

            area2 = 0.0
            for i in range(len(pts2d)):
                x1, y1 = pts2d[i]
                x2, y2 = pts2d[(i + 1) % len(pts2d)]
                area2 += x1 * y2 - x2 * y1

            if ch_key is not None and ch_key in palette:
                face_rgb = parse_color(ch_key, palette, idx)
            elif fname in face_colors:
                face_rgb = parse_color(face_colors[fname], palette, idx)
            else:
                face_rgb = base_rgb

            if abs(area2) < 0.75:
                if is_plane:
                    col = SILHOUETTE_COL if silhouette else face_rgb
                    polys.append((depth + 0.02, pts2d, col, True))
                continue

            # Backface culling for single-sided inward planes and cutout solid cubes
            if cull_n is not None and (not silhouette or cull_in_sil):
                dot = cull_n[0] * cam_dir[0] + cull_n[1] * cam_dir[1] + cull_n[2] * cam_dir[2]
                if dot <= EPS:
                    continue

            if silhouette:
                fill_col = SILHOUETTE_COL
            elif is_rotated and fname not in face_colors:
                fill_col = shade_rgb(face_rgb, rot_shade.get(fname, 1.0))
            else:
                fill_col = face_rgb
            polys.append((depth, pts2d, fill_col, False))

    polys.sort(key=lambda item: item[0])
    return polys


def draw_polys(
    draw: ImageDraw.ImageDraw,
    polys: list[tuple[float, list[tuple[float, float]], tuple[int, int, int], bool]],
) -> None:
    for _, pts2d, fill_col, is_edge_line in polys:
        if is_edge_line:
            best_pair = (pts2d[0], pts2d[0])
            best_d2 = -1.0
            for i in range(len(pts2d)):
                for j in range(i + 1, len(pts2d)):
                    dx = pts2d[i][0] - pts2d[j][0]
                    dy = pts2d[i][1] - pts2d[j][1]
                    d2 = dx * dx + dy * dy
                    if d2 > best_d2:
                        best_d2 = d2
                        best_pair = (pts2d[i], pts2d[j])
            draw.line([best_pair[0], best_pair[1]], fill=fill_col, width=2)
        else:
            # Flat crisp fill with zero dark border outlines
            draw.polygon(pts2d, fill=fill_col)


def render_grid_view_panel(
    elements: list[dict[str, Any]],
    palette: dict[str, str],
    extents: tuple[float, float, float, float, float, float],
    view: str,
    header_text: str,
    grid_span_u: float,
    grid_span_v: float,
    scale: float,
    panel_w: int,
    panel_h: int,
    header_h: int,
    font: ImageFont.ImageFont,
) -> Image.Image:
    img = Image.new("RGB", (panel_w, panel_h), BG_PANEL)
    draw = ImageDraw.Draw(img)

    # Dark header bar
    draw.rectangle([0, 0, panel_w - 1, header_h - 1], fill=BG_HEADER)
    draw.text((10, (header_h - 14) // 2), header_text, fill=TEXT_HEADER, font=font)

    min_x, max_x, min_y, max_y, min_z, max_z = extents
    if view == "side":
        u_mid = (-max_z - min_z) / 2.0
        v_mid = (min_y + max_y) / 2.0
    elif view == "front":
        u_mid = (-max_x - min_x) / 2.0
        v_mid = (min_y + max_y) / 2.0
    else:  # top
        u_mid = (min_x + max_x) / 2.0
        v_mid = (-max_z - min_z) / 2.0

    # Snap viewport center to integer grid so 1px and 4px lines stay razor-crisp
    u_mid = round(u_mid)
    v_mid = round(v_mid)

    u_lo = u_mid - grid_span_u / 2.0
    u_hi = u_mid + grid_span_u / 2.0
    v_lo = v_mid - grid_span_v / 2.0
    v_hi = v_mid + grid_span_v / 2.0

    area_cx = panel_w / 2.0
    area_cy = header_h + (panel_h - header_h) / 2.0

    def to_px(u: float, v: float) -> tuple[float, float]:
        return (area_cx + (u - u_mid) * scale, area_cy - (v - v_mid) * scale)

    # Draw crisp 1px minor & 4px major gridlines inside the grid box
    gx0, gy1 = to_px(u_lo, v_lo)
    gx1, gy0 = to_px(u_hi, v_hi)

    for ug in range(int(math.ceil(u_lo)), int(math.floor(u_hi)) + 1):
        px, _ = to_px(ug, v_mid)
        col = GRID_MAJOR if (ug % 4 == 0) else GRID_MINOR
        draw.line([(px, gy0), (px, gy1)], fill=col, width=1)
    for vg in range(int(math.ceil(v_lo)), int(math.floor(v_hi)) + 1):
        _, py = to_px(u_mid, vg)
        col = GRID_MAJOR if (vg % 4 == 0) else GRID_MINOR
        draw.line([(gx0, py), (gx1, py)], fill=col, width=1)

    polys = collect_projected_polys(elements, palette, view, to_px, silhouette=False)
    draw_polys(draw, polys)

    draw.rectangle([0, 0, panel_w - 1, panel_h - 1], outline=BORDER_PANEL, width=1)
    return img


def render_silhouette_panel(
    elements: list[dict[str, Any]],
    palette: dict[str, str],
    extents: tuple[float, float, float, float, float, float],
    header_text: str,
    panel_w: int,
    panel_h: int,
    header_h: int,
    font: ImageFont.ImageFont,
) -> Image.Image:
    img = Image.new("RGB", (panel_w, panel_h), BG_PANEL)
    draw = ImageDraw.Draw(img)

    draw.rectangle([0, 0, panel_w - 1, header_h - 1], fill=BG_HEADER)
    draw.text((10, (header_h - 14) // 2), header_text, fill=TEXT_HEADER, font=font)

    min_x, max_x, min_y, max_y, min_z, max_z = extents
    side_w = max(max_z - min_z, 1.0)
    front_w = max(max_x - min_x, 1.0)
    model_h = max(max_y - min_y, 1.0)

    half_w = panel_w / 2.0
    body_h = panel_h - header_h
    pad = 48.0
    # One shared scale for Side and Front silhouettes with balanced studio breathing room
    max_half_span = max(side_w, front_w, 16.0)
    sil_scale = min((half_w - pad * 2) / max_half_span, (body_h - pad * 2) / max(model_h, 16.0))
    sil_scale = max(sil_scale, 2.0)

    # Center divider line
    mid_x = int(round(half_w))
    draw.line([(mid_x, header_h), (mid_x, panel_h - 1)], fill=BORDER_PANEL, width=1)

    # Left half: Side silhouette
    su_mid = (-max_z - min_z) / 2.0
    sv_mid = (min_y + max_y) / 2.0
    l_cx = half_w / 2.0
    l_cy = header_h + body_h / 2.0

    def to_px_side(u: float, v: float) -> tuple[float, float]:
        return (l_cx + (u - su_mid) * sil_scale, l_cy - (v - sv_mid) * sil_scale)

    draw_polys(draw, collect_projected_polys(elements, palette, "side", to_px_side, silhouette=True))

    # Right half: Front silhouette
    fu_mid = (-max_x - min_x) / 2.0
    fv_mid = (min_y + max_y) / 2.0
    r_cx = half_w + half_w / 2.0
    r_cy = header_h + body_h / 2.0

    def to_px_front(u: float, v: float) -> tuple[float, float]:
        return (r_cx + (u - fu_mid) * sil_scale, r_cy - (v - fv_mid) * sil_scale)

    draw_polys(draw, collect_projected_polys(elements, palette, "front", to_px_front, silhouette=True))

    draw.rectangle([0, 0, panel_w - 1, panel_h - 1], outline=BORDER_PANEL, width=1)
    return img


def build_single_2x2_sheet(
    name: str,
    elements: list[dict[str, Any]],
    palette: dict[str, str],
    origin_mode: str,
    panel_w: int = 500,
    panel_h: int = 440,
) -> Image.Image:
    font = load_font(13)
    header_h = 28
    gap = 12
    pad = 12

    extents = compute_model_extents(elements, origin_mode)
    min_x, max_x, min_y, max_y, min_z, max_z = extents
    dx = max_x - min_x
    dy = max_y - min_y
    dz = max_z - min_z

    # Unified square grid span across SIDE, FRONT, TOP with clean breathing margin (multiple of 4)
    raw_max = max(dx, dy, dz, 12.0)
    margin = max(6.0, raw_max * 0.35)
    grid_span = math.ceil((raw_max + margin * 2.0) / 4.0) * 4.0
    grid_span = max(grid_span, 24.0)

    inner_pad = 18
    usable_w = panel_w - inner_pad * 2
    usable_h = panel_h - header_h - inner_pad * 2
    scale = min(usable_w / grid_span, usable_h / grid_span)

    # Expand horizontal grid ticks slightly to fill rectangular panel neatly (still multiples of 4)
    grid_span_u = max(grid_span, math.floor((usable_w / scale) / 4.0) * 4.0)
    grid_span_v = grid_span

    p_side = render_grid_view_panel(
        elements, palette, extents, "side",
        f"{name} | SIDE (East +X, Front -> Right)",
        grid_span_u, grid_span_v, scale, panel_w, panel_h, header_h, font,
    )
    p_front = render_grid_view_panel(
        elements, palette, extents, "front",
        "FRONT (North -Z)",
        grid_span_u, grid_span_v, scale, panel_w, panel_h, header_h, font,
    )
    p_top = render_grid_view_panel(
        elements, palette, extents, "top",
        "TOP (Up +Y, Front -> Up)",
        grid_span_u, grid_span_v, scale, panel_w, panel_h, header_h, font,
    )
    p_sil = render_silhouette_panel(
        elements, palette, extents,
        "PURE SILHOUETTE TEST (Side | Front)",
        panel_w, panel_h, header_h, font,
    )

    total_w = panel_w * 2 + gap + pad * 2
    total_h = panel_h * 2 + gap + pad * 2
    canvas = Image.new("RGB", (total_w, total_h), BG_OUTER)
    canvas.paste(p_side, (pad, pad))
    canvas.paste(p_front, (pad + panel_w + gap, pad))
    canvas.paste(p_top, (pad, pad + panel_h + gap))
    canvas.paste(p_sil, (pad + panel_w + gap, pad + panel_h + gap))
    return canvas


def build_variants_sheet(
    title: str,
    variants: list[dict[str, Any]],
    palette: dict[str, str],
    origin_mode: str,
    panel_w: int = 340,
    panel_h: int = 310,
) -> Image.Image:
    font = load_font(12)
    header_h = 26
    gap = 10
    pad = 12
    cols = 4  # Every variant ALWAYS includes Side, Front, Top, AND Silhouette!

    total_w = cols * panel_w + (cols - 1) * gap + pad * 2
    total_h = len(variants) * panel_h + (len(variants) - 1) * gap + pad * 2
    canvas = Image.new("RGB", (total_w, total_h), BG_OUTER)

    for vi, var in enumerate(variants):
        label = str(var.get("label", f"{title}_{vi + 1}"))
        elems = var.get("elements", [])
        extents = compute_model_extents(elems, origin_mode)
        dx, dy, dz = extents[1] - extents[0], extents[3] - extents[2], extents[5] - extents[4]
        raw_max = max(dx, dy, dz, 12.0)
        grid_span = max(24.0, math.ceil((raw_max + max(6.0, raw_max * 0.35) * 2.0) / 4.0) * 4.0)
        usable_w = panel_w - 28
        usable_h = panel_h - header_h - 28
        scale = min(usable_w / grid_span, usable_h / grid_span)
        grid_span_u = max(grid_span, math.floor((usable_w / scale) / 4.0) * 4.0)

        row_panels = [
            render_grid_view_panel(
                elems, palette, extents, "side", f"{label} | SIDE (Front -> Right)",
                grid_span_u, grid_span, scale, panel_w, panel_h, header_h, font,
            ),
            render_grid_view_panel(
                elems, palette, extents, "front", "FRONT (North -Z)",
                grid_span_u, grid_span, scale, panel_w, panel_h, header_h, font,
            ),
            render_grid_view_panel(
                elems, palette, extents, "top", "TOP (Up +Y, Front -> Up)",
                grid_span_u, grid_span, scale, panel_w, panel_h, header_h, font,
            ),
            render_silhouette_panel(
                elems, palette, extents, "PURE SILHOUETTE (Side | Front)",
                panel_w, panel_h, header_h, font,
            ),
        ]
        y = pad + vi * (panel_h + gap)
        for ci, p in enumerate(row_panels):
            canvas.paste(p, (pad + ci * (panel_w + gap), y))
    return canvas


def main() -> int:
    parser = argparse.ArgumentParser(description="Render 2x2 studio orthographic 3-view blueprint for Blockbench design review.")
    parser.add_argument("spec", help="Path to blueprint JSON file")
    parser.add_argument("--out", required=True, help="Output PNG path")
    parser.add_argument(
        "--origin",
        choices=["block", "center"],
        default="block",
        help="Coordinate origin mode: 'block' (java_block) or 'center' (entity)",
    )
    parser.add_argument("--panel-width", type=int, default=500, help="Panel width in single 2x2 mode")
    parser.add_argument("--panel-height", type=int, default=440, help="Panel height in single 2x2 mode")
    args = parser.parse_args()

    spec_path = Path(args.spec)
    if not spec_path.exists():
        print(f"ERROR: Spec file not found: {spec_path}", file=sys.stderr)
        return 1

    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    title = str(spec.get("title", spec_path.stem))
    palette = {k: str(v) for k, v in spec.get("palette", {}).items() if isinstance(v, str)}

    if "variants" in spec and isinstance(spec["variants"], list) and spec["variants"]:
        sheet = build_variants_sheet(title, spec["variants"], palette, args.origin)
    else:
        sheet = build_single_2x2_sheet(
            title, spec.get("elements", []), palette, args.origin, args.panel_width, args.panel_height
        )

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path)
    print(f"OK: 3-view blueprint saved to {out_path} ({sheet.width}x{sheet.height})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
