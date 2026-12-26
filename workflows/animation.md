# 动画制作管线（GeckoLib / Blockbench）

> **当前状态**：🗓️ 骨架预留，待与 [`entity-model.md`](entity-model.md) 配套进入动画阶段后实战打磨补全。

## 前置约定与能力锚点
1. **模型前置条件**：所有参与动画的部件必须已按骨骼/分组拆分、枢轴 `origin` 精准落在物理关节、旋转露出的隐藏接触面均已保留贴图与 UV。
2. **核心动画集合规划**：
   - 生物基础循环：`idle`（呼吸微动）、`walk` / `run`（步态相位对称）、`attack`（蓄力→打击→回收）、`hurt` / `death`。
   - 方块交互动画：开合盖、齿轮转动、摆件摇晃等（对应 GeckoLib `GeoBlockEntity`）。
3. **缓动与循环纪律**：优先使用 `geckolib_list_easings` 提供的合法缓动曲线；循环动画首尾帧姿态与速度保持无缝衔接，导出 `.animation.json` 后在关键帧时间点抽帧截屏验证无穿模。
