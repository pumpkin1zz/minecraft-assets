# 像素纹理绘制管线（纯 Python 声明式网格）

通过 **剪影定形 → 部位与物理材质标注 → 固有色分区与 Hue-shifted 色阶表 → 材质化黑白灰明度图 → 彩色态精修 → 双门禁与过程交付** 的 6 步闭环，全程使用 **纯 Python 像素网格脚本（[`../scripts/compile_pixel_atlas.py`](../scripts/compile_pixel_atlas.py)）** 与 **自动化质检脚本（[`../scripts/validate_texture.py`](../scripts/validate_texture.py)）** 绘制符合原版 Minecraft 1.14+（Jappa 风格）`16x` 像素贴图，零外部绘图软件依赖。

## 必读参考指针
- **原版贴图美学与着色禁忌**：[`../references/minecraft-style-guide.md`](../references/minecraft-style-guide.md)（第二部分）
- **六大物理材质明度、笔触与 Hue-shift 词典**：[`../references/material-rendering-guide.md`](../references/material-rendering-guide.md)

---

## 6 步纹理绘制流程

### Step 0 — 剪影定形（Silhouette & Canvas Plan）
1. 明确纹理分支与画布规格：
   - **物品图标（`kind: "item"`）**：标准 `16×16` 透明底，留出适度边缘呼吸感（通常主体占 `12×12` 到 `14×14`，细长武器/工具沿对角线排布撑满可读性）。
   - **方块无缝贴图（`kind: "block"`）**：标准 `16×16`（或多面组如 `顶/侧/底`），先定砖缝、板条或石块的 `3×3` 平铺大骨架。
   - **3D 模型贴图精绘（`kind: "model"`）**：严格沿用建模阶段生成的 `_uv.json` 岛位置 `pos` 与尺寸 `size`，**绝不改动 UV 坐标**。
2. 先确立纯粹的外形剪影（或方块结构骨架），确保在 `1×` 原大与 `4×` 眯眼视图下 0.5 秒即可辨认轮廓。

*完成标准*：画布尺寸、比例与剪影轮廓明确无误。

---

### Step 1 — 部位与物理材质标注（Part & Material Spec）
在给区域上色前，先将剪影拆解为清晰的**部位 × 物理材质清单**，并查阅 [`../references/material-rendering-guide.md`](../references/material-rendering-guide.md) 锁定每个部位的质感画法：
- 示例（铁剑）：`B: 剑刃 [锻铁金属 — 高反差斜切亮带 + 暗边反光]`、`G: 护手 [黄铜金属 — 暖高光硬边]`、`H: 握把 [深棕皮革 — 柔和斜缠纹]`、`P: 剑首 [蓝宝石 — 通透暗框 + 背光侧折射亮斑]`。
- 在 JSON 的 `"materials"` 字段中正式写明每个键的 `"part"` 与 `"material"`，使部位与材质成为可追溯、可渲染到过程图的一等数据。

*完成标准*：剪影内每个功能区域均有明确的部位名称、物理材质分类及对应的明暗表达策略。

---

### Step 2 — 固有色分区与 Hue-shifted 色阶表（Material Map + Palette LUT）
1. **绘制固有色分区图（`material_grid`）**：按 Step 1 清单把剪影内每个像素归属到对应材质键（透明用 `'.'`）。（3D 模型贴图精绘可直接继承白模固有色分区！）
2. **构建受控色阶表（`ramps`）**：为每种材质配置 **4–5 级色阶（`0` 深轮廓/深缝 → `1` 暗部 → `2` 中间调 → `3` 亮部 → `4` 高光）**，按 [`../references/material-rendering-guide.md`](../references/material-rendering-guide.md) 联动运用 **Hue-shift + Saturation-shift（暗部浓郁偏深、亮部降饱和变清透）**，并在跨材质之间拉开合理的全局明度阶梯。

*完成标准*：`material_grid` 覆盖完整剪影，各材质 `ramp` 均符合 Hue-shift 规律且跨材质明度层次清晰。

---

### Step 3 — 定光源画材质化明度图（Material-Aware Value Map）
1. **确立光源方向**：
   - **物品图标**：未特别指定时统一默认为 **左上方（`Top-Left`）**；
   - **方块无缝贴图**：仅使用 **微弱顶部柔光 + 局部凹凸阴影（缝隙压暗、左上微提 Bevel）**，避免整块鼓包导致 `3×3` 平铺格子缝；
   - **3D 模型贴图**：遵循 **顶面最亮 → 正面/受光侧中亮 → 背光/底面压暗**。
2. **按官方四步法绘制离散黑白灰受光图（`value_grid`）**：与 `material_grid` 逐像素对齐，填入 `'0'`–`'4'` 明度档位，**先封四面完整暗描边（左上略浅暗、右下更深暗；细长手柄按 `3px` 三明治包边），再用大块色簇确立主受光区与暗区，最后补局部过渡与点睛高光**；同时严格按 Step 1 标注的物理材质特征来画明暗笔触（金属大色簇硬反差、木头纤维拉丝、石材哑光块簇、宝石背光折射亮斑、植物叶簇走向），杜绝等宽 1px 平行斜条纹（Staircase Banding）。
3. 编译器自动拿 `(material_grid, value_grid)` 查 `"materials"[m]["ramp"][v]` 生成 **黑白灰受光预览图** 与 **Hue-shifted 彩色初稿**。

*完成标准*：黑白灰受光图光源统一、立体感与材质质感分明，自动查表合成的彩色初稿色彩通透不发脏。

---

### Step 4 — 彩色态逐像素精修（Color Polish）
基于 Step 3 查表彩色初稿，用 `polish_grid` 或 `overrides` 在彩色状态下做精准微调：
- **双体系受光外轮廓（绝不用纯黑 `#000000`）**：硬质金属/武器采用收敛的 2–4 色深轮廓收紧锋利感；有机食物/植物/纯二值玻璃采用随材质与受光变化的融入式彩色轮廓（左上明显亮于右下）。
- **跨材质接缝咬合**：在木柄与金属护手、石砖与苔藓、叶根与根鞘的交界处手工协调过渡像素。
- **像素病清零**：逐像素检查并彻底清除 **Banding（条带化）**、**Pillow shading（枕头阴影）**、**Pancake shading（煎饼阴影）**、**Jaggies（锯齿折角）** 与无意义的 1px 孤立杂点。

*完成标准*：所有着色瑕疵清零，外轮廓与材质接缝自然协调。

---

### Step 5 — 双门禁终审与过程交付

#### 1. 声明式编译与过程分解图生成
```bash
python "<skill_dir>/scripts/compile_pixel_atlas.py" "<scratch>/<name>_tex.json" --out "<output_dir>/<name>.png" --audit-out "<scratch>/<name>_audit.png" --process-out "<output_dir_or_scratch>/<name>_process.png"
```
- **物品纹理强制过程交付规则**：凡绘制 **物品纹理（`kind: "item"`）**，除交付最终 `<name>.png` 材质文件外，**必须一并生成并向用户展示完整的 5 阶段过程分解图（`<name>_process.png`）**，包含：**① 纯剪影（Silhouette）→ ② 部位与物理材质标注 + 固有色分区与色阶板 → ③ 黑白灰明暗受光图（Value Map）→ ④ 查表彩色初稿 → ⑤ 最终精修成品与 MC 背包槽位实感预览**！
- **方块纹理**：自动附加 `--tile-island <name>`，在审计图/过程图中同步生成 **`3×3` 无缝平铺墙 + 3D 等轴立体方块预览**。
- **3D 模型贴图精绘**：除审看审计图外，须原地热更新进 Blockbench（`t.fromDataURL(...)`），**重新导出 `.bbmodel` 并拍摄 4 视角 3D 成品图**验收接缝与光影协调。

#### 2. 自动化代码门禁（红/绿灯）
```bash
python "<skill_dir>/scripts/validate_texture.py" "<output_dir>/<name>.png" --kind <item|block|model> --spec "<scratch>/<name>_tex.json"
```
任意 `ERROR` 均为红灯，修正 JSON 重编直至 `0 errors`；所有 `WARNING`（如孤立噪点、直梯色阶、平铺边界跳变、孤立碎渣）须逐条结合视觉图复核确认或修正。

#### 3. 视觉门禁终审
用 `read_file` 逐张核查 `<name>_process.png` 与 `<name>_audit.png`（模型贴图含 4 视角 3D 实拍）：
- `1×` 浅/深底与背包格/3D 方块里是否一眼辨认？
- 黑白灰明度图是否立体、光源是否统一？
- 不同材质（金属/木/石/植/食）是否一眼看出质感差异？
- 硬质器具/武器是否具备**四面完整暗描边**，细长手柄是否采用 `3px` 三明治包边而无“地面投影”错觉？
- 有无 Banding（尤其斜向阶梯条纹带）、Pillow、Pancake、Jaggies 或平铺接缝穿帮？

*完成标准*：`validate_texture.py` 返回 `0 errors`，视觉审计与场景化预览全部通过，最终 `.png` 与过程分解图（物品必交）已完整交付。
