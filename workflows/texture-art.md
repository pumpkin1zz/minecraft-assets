# 基础像素纹理绘制管线（纯 Python 声明式网格）

按需参考：线条与像素病判定见 [`../references/minecraft-style-guide.md`](../references/minecraft-style-guide.md)；六大基础材质明暗、色相与轮廓标准见 [`../references/material-rendering-guide.md`](../references/material-rendering-guide.md)。

## 目标（Goal）

全程使用纯 Python 声明式像素网格（`compile_pixel_atlas.py`）与自动化门禁（`validate_texture.py`），交付部位材质分明、符合 Minecraft 原版 1.14+（Jappa 风格）的 `16x` 像素纹理与对应场景预览：
- **物品图标（`kind: "item"`）**：`16×16` 透明底，留适度呼吸边（细长工具沿对角线排布）；
- **方块无缝贴图（`kind: "block"`）**：`16×16`（或多面组），`3×3` 平铺零接缝、无格子重复感；
- **3D 模型贴图精绘（`kind: "model"`）**：严格沿用既有 `_uv.json` 的岛位 `pos` 与尺寸 `size`，**绝不改动 UV 坐标**。

## 原则（Principles）

1. **剪影与部位材质先行**：先确立 `1×` 原大与 `4×` 眯眼下 0.5 秒可辨的清晰剪影（方块先定 `3×3` 平铺骨架），并在 JSON `"materials"` 中显式声明每个键的 `"part"` 与 `"material"`，按 [`../references/material-rendering-guide.md`](../references/material-rendering-guide.md) 拉开不同物理材质的反差跨度与笔触。
2. **受控 Hue-shift 色阶与全局明度分层**：用 `material_grid` 完成部位分区（透明用 `'.'`；模型精绘直接继承白模分区）；每种材质配 **4–5 级受控色阶（`ramp`：`0` 深轮廓/缝 → `4` 高光）**，联动使用 Hue-shift 与 Saturation-shift，并在跨材质间拉开绝对亮度阶梯。
3. **统一光源与材质化明度图（`value_grid`）**：
   - 物品默认左上方主光；方块仅用微弱顶部柔光 + 局部凹凸微阴影；3D 模型遵循顶亮 → 正中 → 背/底暗。
   - 先封完整外轮廓，再用大色簇确立主受光区与暗区，最后补局部过渡与高光；笔触服从物理材质，杜绝等宽 1px 平行斜条纹。
4. **彩色精修与瑕疵清零（`polish_grid` / `overrides`）**：按硬质收紧 vs 有机融入调整受光外轮廓（不用纯黑 `#000000`），手工咬合跨材质接缝像素，清零 Banding / Pillow / Pancake / Jaggies 与无意义 1px 孤立杂点。

## 验收（Verification）

```bash
# 1. 编译成品 PNG、审计图与过程分解图（方块纹理附加 --tile-island <name>）
python "<skill_dir>/scripts/compile_pixel_atlas.py" "<scratch>/<name>_tex.json" --out "<output_dir>/<name>.png" --audit-out "<scratch>/<name>_audit.png" --process-out "<output_dir_or_scratch>/<name>_process.png"

# 2. 红/绿灯代码门禁
python "<skill_dir>/scripts/validate_texture.py" "<output_dir>/<name>.png" --kind <item|block|model> --spec "<scratch>/<name>_tex.json"
```

**二值验收铁证（任一不通过即返工至全绿）**：
- [ ] **必交产物齐全**：
  - `item`：交付 `<name>.png` + 完整 **5 阶段过程分解图**（`<name>_process.png`：剪影 → 部位材质与色阶板 → 黑白灰明度图 → 查表彩色初稿 → 成品与背包槽预览）；
  - `block`：附加 `--tile-island` 生成 **`3×3` 平铺墙 + 3D 等轴方块预览**；
  - `model`：原地刷新回 Blockbench、重导 `.bbmodel` 并**复拍 4 视角 3D 成品图**。
- [ ] **代码绿灯**：`validate_texture.py` 返回 `0 errors`，且全部 `WARNING`（孤立噪点、直梯色阶、平铺边界跳变、孤立碎渣）逐条对照视觉图核复或修正。
- [ ] **视觉终审**：亲看 `<name>_process.png`、`<name>_audit.png`（及 3D 复拍图），逐项确认：① `1×` 浅/深底与背包槽/方块一眼可辨；② 黑白灰图光源统一且跨材质明度分层；③ 硬质器具四面暗描边完整、细柄符合 `3px` 三明治；④ 零 Banding / Pillow / Pancake / Jaggies 与平铺接缝穿帮。
