#!/usr/bin/env python3
"""
Automated Red/Green quality gate for Minecraft 16x pixel textures (item / block / model).

Checks:
  1. Power-of-two / 16x canvas dimensions
  2. Strict binary alpha hygiene (0 or 255 unless --allow-semi-transparent)
  3. Non-empty opaque pixels & controlled palette size
  4. Value (luminance) contrast span (skipped for flat base-color specs)
  5. Isolated 1px stray noise warnings
  6. Item-specific checks (--kind item): 8-connected floating speck detection & canvas breathing room
  7. Block-specific checks (--kind block): solid opacity & 4-edge seamless tiling seam jump detector
  8. Optional spec checks (--spec <json>): monotonic luminance & Hue-shift (anti-Straight-Ramp) check on materials
"""

from __future__ import annotations

import argparse
import colorsys
import json
import math
import sys
from collections import deque
from pathlib import Path
from typing import Any

from PIL import Image


def is_power_of_two(n: int) -> bool:
    return n >= 16 and (n & (n - 1)) == 0


def luminance(r: int, g: int, b: int) -> float:
    return (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255.0 * 100.0


def rgb_dist(c1: tuple[int, int, int], c2: tuple[int, int, int]) -> float:
    return math.sqrt((c1[0] - c2[0]) ** 2 + (c1[1] - c2[1]) ** 2 + (c1[2] - c2[2]) ** 2)


def parse_hex(val: Any) -> tuple[int, int, int] | None:
    if not isinstance(val, str):
        return None
    s = val.strip()
    if s.startswith("#"):
        h = s[1:]
        if len(h) == 3:
            return (int(h[0] * 2, 16), int(h[1] * 2, 16), int(h[2] * 2, 16))
        if len(h) in (6, 8):
            return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    return None


def circular_hue_span_deg(hues_deg: list[float]) -> float:
    if len(hues_deg) <= 1:
        return 0.0
    sh = sorted(hues_deg)
    gaps = [sh[i + 1] - sh[i] for i in range(len(sh) - 1)]
    gaps.append(360.0 - sh[-1] + sh[0])
    return max(0.0, 360.0 - max(gaps))


def validate_spec_ramps(spec_path: Path, errors: list[str], warnings: list[str]) -> bool:
    """Return True if spec is explicitly flat base-color mode."""
    data = json.loads(spec_path.read_text(encoding="utf-8"))
    is_flat = str(data.get("mode", "auto")).lower() == "flat"
    materials = data.get("materials")
    if not isinstance(materials, dict):
        return is_flat

    for mk, mdef in materials.items():
        if not isinstance(mdef, dict):
            continue
        ramp = mdef.get("ramp")
        if not isinstance(ramp, list) or len(ramp) < 2:
            errors.append(f"[SPEC] Material '{mk}' ramp must contain >= 2 colors.")
            continue
        rgbs = [parse_hex(c) for c in ramp]
        if any(c is None for c in rgbs):
            continue
        lums = [luminance(*c) for c in rgbs if c is not None]
        for i in range(len(lums) - 1):
            if lums[i + 1] <= lums[i] + 1.0:
                warnings.append(
                    f"[SPEC] Material '{mk}' ({mdef.get('part', mk)}) ramp[{i}->{i+1}] luminance not strictly increasing ({lums[i]:.1f}% -> {lums[i+1]:.1f}%)."
                )
        hsvs = [colorsys.rgb_to_hsv(c[0] / 255.0, c[1] / 255.0, c[2] / 255.0) for c in rgbs if c is not None]
        sats = [s for _, s, _ in hsvs]
        max_sat = max(sats)
        sat_span = max_sat - min(sats)
        # Only evaluate hue span on colors with meaningful saturation
        meaningful_hues = [h * 360.0 for h, s, _ in hsvs if s >= 0.08]
        hue_span = circular_hue_span_deg(meaningful_hues)
        if max_sat >= 0.20 and hue_span < 4.0 and sat_span < 0.05:
            warnings.append(
                f"[SPEC] Material '{mk}' ({mdef.get('part', mk)}) looks like a Straight Ramp "
                f"(hue span={hue_span:.1f} deg, sat span={sat_span:.2f}; add Hue-shift or Saturation-shift: richer shadows & lighter/desaturated highlights)."
            )
    return is_flat


def validate_texture(
    png_path: Path,
    kind: str,
    allow_semi: bool,
    allow_cutout: bool,
    spec_path: Path | None,
) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []

    is_flat = False
    if spec_path is not None:
        if not spec_path.exists():
            errors.append(f"Spec file not found: {spec_path}")
        else:
            is_flat = validate_spec_ramps(spec_path, errors, warnings)

    img = Image.open(png_path).convert("RGBA")
    w, h = img.size
    px = img.load()

    # 1. Dimensions
    if not (is_power_of_two(w) and is_power_of_two(h)):
        if kind in ("item", "block") and is_power_of_two(w) and h % w == 0 and h > w:
            warnings.append(f"Canvas {w}x{h} looks like an animated vertical strip ({h // w} frames).")
        else:
            errors.append(f"Texture size {w}x{h} is not a power of two >= 16 (expected 16, 32, 64...).")
    if kind in ("item", "block") and w != h and not (is_power_of_two(w) and h % w == 0):
        warnings.append(f"Standard {kind} texture is normally square (e.g. 16x16), got {w}x{h}.")

    # 2. Alpha hygiene & basic pixel stats
    opaque_coords: list[tuple[int, int]] = []
    opaque_colors: set[tuple[int, int, int]] = set()
    lums: list[float] = []
    semi_pixels: list[tuple[int, int, int]] = []

    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if 0 < a < 255:
                semi_pixels.append((x, y, a))
            if a > 0:
                opaque_coords.append((x, y))
                opaque_colors.add((r, g, b))
                lums.append(luminance(r, g, b))

    if semi_pixels and not allow_semi:
        fx, fy, fa = semi_pixels[0]
        errors.append(
            f"Found {len(semi_pixels)} semi-transparent pixel(s) (first at ({fx},{fy}) alpha={fa}); use strict binary alpha 0/255."
        )

    if not opaque_coords:
        errors.append("Texture is 100% transparent (no visible pixels).")
        return errors, warnings

    # 3. Palette size & luminance span
    if w <= 16 and h <= 16 and len(opaque_colors) > 28:
        warnings.append(f"Large palette ({len(opaque_colors)} unique opaque colors) on a {w}x{h} texture (risk of noisy look).")

    if not is_flat:
        if (0, 0, 0) in opaque_colors:
            warnings.append("Contains pure black (#000000) pixels; prefer tinted dark shades for modern Jappa vanilla style.")
        min_l, max_l = min(lums), max(lums)
        span_l = max_l - min_l
        if span_l < 18.0:
            warnings.append(f"Low value contrast: luminance span is only {span_l:.1f}% ({min_l:.1f}%..{max_l:.1f}%).")
        if max_l < 28.0:
            warnings.append(f"Very dark texture: max luminance is {max_l:.1f}%.")

        # 4. Isolated single-pixel stray noise detector
        stray: list[tuple[int, int]] = []
        for x, y in opaque_coords:
            r, g, b, _ = px[x, y]
            c = (r, g, b)
            # Intentional tiny specular glint (>85% lum) is exempt
            if luminance(r, g, b) > 85.0:
                continue
            nbr_dists: list[float] = []
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    if dx == 0 and dy == 0:
                        continue
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < w and 0 <= ny < h:
                        nr, ng, nb, na = px[nx, ny]
                        if na > 0:
                            nbr_dists.append(rgb_dist(c, (nr, ng, nb)))
            if len(nbr_dists) >= 4 and min(nbr_dists) > 85.0:
                stray.append((x, y))
        if stray:
            warnings.append(
                f"Detected {len(stray)} isolated high-contrast 1px pixel(s) (possible stray noise, verify if intentional): {stray[:6]}."
            )

    # 5. Item-specific checks
    if kind == "item":
        visited: set[tuple[int, int]] = set()
        comps: list[list[tuple[int, int]]] = []
        opaque_set = set(opaque_coords)
        for pt in opaque_coords:
            if pt in visited:
                continue
            comp: list[tuple[int, int]] = []
            q = deque([pt])
            visited.add(pt)
            while q:
                cx, cy = q.popleft()
                comp.append((cx, cy))
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        if dx == 0 and dy == 0:
                            continue
                        np = (cx + dx, cy + dy)
                        if np in opaque_set and np not in visited:
                            visited.add(np)
                            q.append(np)
            comps.append(comp)
        comps.sort(key=len, reverse=True)
        tiny_specks = [c for c in comps[1:] if len(c) <= 2]
        if tiny_specks:
            warnings.append(
                f"[ITEM] Found {len(tiny_specks)} disconnected tiny speck(s) (<=2px): {[c[0] for c in tiny_specks[:5]]}."
            )

        xs = [p[0] for p in opaque_coords]
        ys = [p[1] for p in opaque_coords]
        fill_ratio = len(opaque_coords) / float(w * h)
        if min(xs) == 0 and max(xs) == w - 1 and min(ys) == 0 and max(ys) == h - 1 and fill_ratio > 0.85:
            warnings.append(
                f"[ITEM] Icon touches all 4 edges with {fill_ratio*100:.0f}% fill (may read like a solid block rather than an item icon)."
            )

        if not is_flat:
            # 5b. Outline enclosure & Pancake / inverted-light diagnostics (Style Guide Item Textures)
            tl_b: list[float] = []
            br_b: list[float] = []
            inter: list[float] = []
            for y in range(h):
                for x in range(w):
                    r, g, b, a = px[x, y]
                    if a == 0:
                        continue
                    L = luminance(r, g, b)
                    n_empty = sum(
                        1
                        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1))
                        if not (0 <= x + dx < w and 0 <= y + dy < h and px[x + dx, y + dy][3] > 0)
                    )
                    if n_empty > 0:
                        tl_open = (x == 0 or px[x - 1, y][3] == 0) or (y == 0 or px[x, y - 1][3] == 0)
                        br_open = (x == w - 1 or px[x + 1, y][3] == 0) or (y == h - 1 or px[x, y + 1][3] == 0)
                        if tl_open and not br_open:
                            tl_b.append(L)
                        elif br_open and not tl_open:
                            br_b.append(L)
                    else:
                        inter.append(L)

            if len(tl_b) >= 4 and len(inter) >= 4:
                tl_avg = sum(tl_b) / len(tl_b)
                in_avg = sum(inter) / len(inter)
                br_avg = sum(br_b) / len(br_b) if br_b else 0.0
                if tl_avg > in_avg + 2.0:
                    warnings.append(
                        f"[ITEM] Top-left outline is brighter than interior (TL={tl_avg:.1f}% vs interior={in_avg:.1f}%); "
                        f"possible missing dark outline / Pancake shading (ignore only if intentional glass/organic/inverted-rim)."
                    )
                elif tl_avg > 46.0 and (in_avg - tl_avg) < 25.0:
                    warnings.append(
                        f"[ITEM] Top-left outline looks weak/bright (TL={tl_avg:.1f}% vs interior={in_avg:.1f}%); "
                        f"hard tools/metals normally keep TL outline <=42% to enclose highlights cleanly."
                    )
                if br_b and br_avg > tl_avg + 8.0:
                    warnings.append(
                        f"[ITEM] Bottom-right outline is brighter than top-left (BR={br_avg:.1f}% vs TL={tl_avg:.1f}%); "
                        f"check Top-Left lighting consistency."
                    )
                if br_b and (tl_avg - br_avg) > 25.0 and tl_avg > 48.0:
                    warnings.append(
                        f"[ITEM] Severe Pancake outline gap (TL={tl_avg:.1f}% vs BR={br_avg:.1f}%); "
                        f"risk of drop-shadow illusion instead of self-shaded volume."
                    )

            # 5c. 2px/bare-edge diagonal shaft check (detects drop-shadow handle illusion)
            pancake_shaft_rows = 0
            for y in range(h):
                x = 0
                while x < w:
                    if px[x, y][3] == 0:
                        x += 1
                        continue
                    x0 = x
                    while x < w and px[x, y][3] > 0:
                        x += 1
                    run_len = x - x0
                    if 2 <= run_len <= 3:
                        L0 = luminance(*px[x0, y][:3])
                        Llast = luminance(*px[x - 1, y][:3])
                        Lmid = luminance(*px[x0 + 1, y][:3]) if run_len == 3 else Llast
                        if L0 >= 40.0 and L0 >= Lmid + 3.0 and (L0 - Llast) >= 18.0:
                            pancake_shaft_rows += 1
            if pancake_shaft_rows >= 3:
                warnings.append(
                    f"[ITEM] Detected {pancake_shaft_rows} thin handle/shaft rows with bright bare TL edge & dark BR edge "
                    f"(drop-shadow illusion; enclose 3px handles as [dark TL | bright core | darker BR])."
                )

            # 5d. Diagonal 1px staircase banding check (>=4 parallel 1px diagonal ribbons)
            thin_diags: list[int] = []
            for d in range(1, w + h - 2):
                pts = [(x, d - x) for x in range(w) if 0 <= d - x < h and px[x, d - x][3] > 0]
                if len(pts) < 3:
                    continue
                thin_run = 0
                max_thin = 0
                for i, (x, y) in enumerate(pts):
                    if x == 0 or x == w - 1 or px[x - 1, y][3] == 0 or px[x + 1, y][3] == 0:
                        thin_run = 0
                        continue
                    c = px[x, y][:3]
                    dl = rgb_dist(c, px[x - 1, y][:3])
                    dr = rgb_dist(c, px[x + 1, y][:3])
                    same_diag = False
                    if i > 0 and rgb_dist(c, px[pts[i - 1][0], pts[i - 1][1]][:3]) < 24.0:
                        same_diag = True
                    if i + 1 < len(pts) and rgb_dist(c, px[pts[i + 1][0], pts[i + 1][1]][:3]) < 24.0:
                        same_diag = True
                    if dl > 24.0 and dr > 24.0 and same_diag:
                        thin_run += 1
                        max_thin = max(max_thin, thin_run)
                    else:
                        thin_run = 0
                if max_thin >= 3:
                    thin_diags.append(d)
            if len(thin_diags) >= 4:
                warnings.append(
                    f"[ITEM] Possible diagonal Staircase Banding ({len(thin_diags)} parallel 1px ribbons at x+y={thin_diags}); "
                    f"replace narrow parallel stripes with clean pixel clusters."
                )

    # 6. Block-specific checks (solid opacity + seamless 3x3 edge jump detection)
    if kind == "block":
        if len(opaque_coords) < w * h and not allow_cutout:
            warnings.append(
                f"[BLOCK] Block texture has {w * h - len(opaque_coords)} transparent pixel(s) (pass --allow-cutout if foliage/glass/grate)."
            )
        if len(opaque_coords) == w * h and w >= 8 and h >= 8:
            # Compare horizontal seam (x=0 vs x=w-1) against internal adjacent horizontal diffs
            int_h = [
                rgb_dist(px[x, y][:3], px[x + 1, y][:3])
                for y in range(h)
                for x in range(w - 1)
            ]
            seam_h = [rgb_dist(px[0, y][:3], px[w - 1, y][:3]) for y in range(h)]
            avg_ih = sum(int_h) / max(1, len(int_h))
            avg_sh = sum(seam_h) / max(1, len(seam_h))
            if avg_sh > max(26.0, avg_ih * 1.85):
                warnings.append(
                    f"[BLOCK] Horizontal tiling seam jump detected (left/right edge avg diff={avg_sh:.1f} vs interior={avg_ih:.1f}); inspect 3x3 tile."
                )

            int_v = [
                rgb_dist(px[x, y][:3], px[x, y + 1][:3])
                for y in range(h - 1)
                for x in range(w)
            ]
            seam_v = [rgb_dist(px[x, 0][:3], px[x, h - 1][:3]) for x in range(w)]
            avg_iv = sum(int_v) / max(1, len(int_v))
            avg_sv = sum(seam_v) / max(1, len(seam_v))
            if avg_sv > max(26.0, avg_iv * 1.85):
                warnings.append(
                    f"[BLOCK] Vertical tiling seam jump detected (top/bottom edge avg diff={avg_sv:.1f} vs interior={avg_iv:.1f}); inspect 3x3 tile."
                )

    return errors, warnings


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate Minecraft 16x pixel texture compliance (Red/Green gate).")
    parser.add_argument("png", help="Path to PNG texture file")
    parser.add_argument("--kind", choices=["item", "block", "model"], default="item", help="Texture category")
    parser.add_argument("--spec", help="Optional declarative texture JSON spec for Hue-shift ramp verification")
    parser.add_argument("--allow-semi-transparent", action="store_true", help="Allow 0 < alpha < 255 pixels")
    parser.add_argument("--allow-cutout", action="store_true", help="Allow transparent pixels in --kind block textures")
    args = parser.parse_args()

    png_path = Path(args.png)
    if not png_path.exists():
        print(f"ERROR: PNG file not found: {png_path}", file=sys.stderr)
        return 1

    spec_path = Path(args.spec) if args.spec else None
    errors, warnings = validate_texture(png_path, args.kind, args.allow_semi_transparent, args.allow_cutout, spec_path)

    for msg in errors:
        print(f"ERROR: {msg}")
    for msg in warnings:
        print(f"WARNING: {msg}")

    status = "PASS (GREEN)" if not errors else "FAIL (RED)"
    print(f"\nSUMMARY: ERRORS={len(errors)}, WARNINGS={len(warnings)} -> {status}")
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
