---
name: minecraft-assets
description: >-
  制作、重构或审查符合原版 Mojang 16x 风格的 Minecraft 美术资产：方块 3D 模型（java_block）、物品模型（2D 图标与 3D 展示位）、实体与 GeckoLib 骨骼模型、关键帧动画，以及纯 Python 像素网格生成的方块/物品/模型纹理贴图。
---

# Minecraft 资产制作工作流（`minecraft-assets`）

本 Skill 是 Minecraft 16x 原版风格美术资产的总路由中枢。每次任务只按需读取命中的子管线文档与对应参考手册，避免无关规则稀释注意力。

## 任务分流路由（按资产类型按需读取）

| 用户目标 / 资产类型 | 必读子管线 | 当前成熟度 |
| :--- | :--- | :--- |
| **方块 3D 模型**（道具、家具、装饰、植物、作物、容器、`java_block` `.bbmodel`） | [`workflows/block-model.md`](workflows/block-model.md) | ✅ 已打磨定型 |
| **像素纹理绘制**（方块无缝平铺贴图、物品 `16×16` 图标、为已有模型精细上色） | [`workflows/texture-art.md`](workflows/texture-art.md) | ✅ 已建完整 6 步闭环（待实战打磨） |
| **3D 物品模型**（手持武器/工具/饰品建模与 `display` 7 大展示位调试） | [`workflows/item-model.md`](workflows/item-model.md) | 🗓️ 骨架预留 |
| **实体模型**（原版 `modded_entity` 与 GeckoLib 骨骼/枢轴/Box UV 生物模型） | [`workflows/entity-model.md`](workflows/entity-model.md) | 🗓️ 骨架预留 |
| **关键帧动画**（GeckoLib 生物待机/移动/攻击及方块开关交互动画） | [`workflows/animation.md`](workflows/animation.md) | 🗓️ 骨架预留 |

> **跨管线协作原则**：若任务同时涉及“建模 + 精细画贴图”，先跑完对应建模管线的白模与 1:1 固有色 UV 排布，再切入 [`workflows/texture-art.md`](workflows/texture-art.md) 在原 UV 岛内精绘升级，绝不返工拆 UV。

## 全局核心风格不变量

以下原则贯穿所有 5 条资产管线，不得违背：
1. **严格 `16x` 密度，零 Mixels**：1 建模单位 = 1 贴图像素（`16x` 指像素密度而非写死 `16×16` 画布）；3D 立方体尺寸全为 `≥ 1` 整数，不拉伸 UV，不过度膨胀，不在局部混用高密度像素。
2. **体块极简，轮廓先行**：用最少元素表达清晰剪影；球体与圆柱概括为单个方块元素，斜面用单次经典角度旋转表现；细薄/镂空结构优先用 **2 面平面 + 硬边二值透明**，玻璃容器与发光光晕优先用 **背面剔除内向透视壳**。
3. **纯 Python 声明式像素纹理**：纹理绘制与图集打包统一以纯 Python 像素网格脚本（`compile_pixel_atlas.py`）为核心，零外部绘图软件依赖；常规 3D 建模先以 **固有色纯色** 分区定形并锁死 1:1 UV 岛，需要精细材质时再原地精绘。
4. **标准朝向与世界对齐**：正面朝北（North，`-Z`）；单格方块居中 `[0..16]` 落地 `Y = 0`，耕地作物按原版 `crop.json` 沉降至 `Y = -1`；2 格宽/高/长方块锚定主格 `[0..16]` 单向延伸至 `[16..32]`（严禁横跨居中 `[-8..24]`）。
5. **先图后模，双门禁交付**：建模类任务须先出 2×2 正交三视图并等待用户确认；任何交付物均须通过自动化脚本校验与多视角/审计图肉眼终审。

## 共享参考库与工具脚本（按需查阅）

> 以下命令中 `<skill_dir>` 均指本 `SKILL.md` 所在的技能根目录。

- **美学总纲（建模 + 纹理共通）**：[`references/minecraft-style-guide.md`](references/minecraft-style-guide.md)
- **原版 16x 物理材质像素表达指南**：[`references/material-rendering-guide.md`](references/material-rendering-guide.md)
- **`java_block` 量化工程基准**：[`references/vanilla-quantitative-benchmarks.md`](references/vanilla-quantitative-benchmarks.md)
- **植物、花卉、农作物与盆栽构型**：[`references/botanical-modeling.md`](references/botanical-modeling.md)
- **Blockbench `java_block` MCP 实操手册**：[`references/java-block-mcp.md`](references/java-block-mcp.md)
- **Step 0 正交三视图渲染器**：[`scripts/render_blueprint.py`](scripts/render_blueprint.py)（支持 `--origin block` 与 `--origin center`）
- **纯 Python 像素网格与图集编译器**：[`scripts/compile_pixel_atlas.py`](scripts/compile_pixel_atlas.py)（支持固有色/精细网格、双层材质×明度合成、过程分解图、背包格与 `3×3`/3D 方块预览）
- **3D 模型红绿门禁校验器**：[`scripts/validate_model.py`](scripts/validate_model.py)（按 `--format` 分发校验规则）
- **像素纹理红绿门禁校验器**：[`scripts/validate_texture.py`](scripts/validate_texture.py)（按 `--kind item/block/model` 校验尺寸、Alpha、色阶、噪点与无缝平铺）
- **分管线评测考题集**：[`evals/benchmarks.md`](evals/benchmarks.md)
