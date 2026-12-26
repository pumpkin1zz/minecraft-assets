# 实体与 GeckoLib 骨骼建模管线（`entity-model`）

> **当前状态**：🗓️ 骨架预留，待后续进入实体阶段时结合 `modded_entity` / `bedrock` / GeckoLib 实战打磨补全。

## 已预留的基础设施与前置约定
1. **Step 0 三视图中心原点模式**：[`../scripts/render_blueprint.py`](../scripts/render_blueprint.py) 已内置 `--origin center`（`X/Z ∈ [-8..8]`，以实体中心与地面 `Y = 0` 为基准），保持同样的 2×2 正交三视图 + 剪影确认门禁。
2. **骨骼树与关节枢轴（Bones & Pivots）**：
   - 遵循自然解剖父子层级（`root` → `body` → `head` / `leg_fl` / `arm_l` / `tail_1` → `tail_2`）。
   - 每个可动骨骼的 `origin` 必须落在真实旋转关节（肩、髋、颈、尾根），且**完整保留旋转时可能露出的隐藏接触面贴图**。
3. **UV 与明度规范**：参考 [`../references/minecraft-style-guide.md`](../references/minecraft-style-guide.md)，实体优先 Box UV（正面朝北 `-Z`），遵循顶面与正面亮于底面与背面；严守 1:1 `16x` 密度与零 Mixels。
4. **后续待补全**：新增 `references/entity-geckolib-mcp.md`、`validate_model.py --format geckolib` 校验分支以及 `.geo.json` 导出核验规范。
