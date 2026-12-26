# 物品 3D 模型与展示位管线（`item-model`）

> **当前状态**：🗓️ 骨架预留，待后续结合具体 3D 武器/工具/道具实战打磨细化。

## 分流判断
- **2D 扁平原版物品**（`item/generated`、`item/handheld`）：无需 3D 建模，直接转入 [`texture-art.md`](texture-art.md) 绘制 `16×16` 物品图标贴图。
- **3D 物品模型**（立体武器、法杖、提灯、乐器、手提箱等）：复用 [`block-model.md`](block-model.md) 的 Step 0–Step 5 建模与固有色 UV 闭环，并追加以下物品专属约束：

## 物品专属前置约定
1. **玩家体型适配**：参考 [`../references/minecraft-style-guide.md`](../references/minecraft-style-guide.md)，玩家手臂（`4×12×4`）比现实比例粗壮得多，握柄与武器刃身应适当加粗（通常 `2px` 握柄），确保第一/第三人称手持扎实不显牙签感。
2. **7 大 `display` 展示位配置与实拍**：
   - 使用 `set_display_transform` 配置 `gui`、`firstperson_righthand`、`firstperson_lefthand`、`thirdperson_righthand`、`thirdperson_lefthand`、`ground`、`fixed`。
   - 调用 `enter_display_mode(slot=..., reference="player")` 实拍核验握持点不穿手、GUI 居中饱满、地面漂浮比例自然，验收后切回 `set_mode(mode_id="edit")`。
3. **代码门禁**：在 `validate_model.py` 上附加 `--check-display` 核验必备展示位齐全。
