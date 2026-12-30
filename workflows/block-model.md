# 方块 3D 模型管线（`java_block`）

按需参考：3D 造型工艺见 [`../references/minecraft-style-guide.md`](../references/minecraft-style-guide.md)；绿植、花卉、农作物与盆栽额外查阅 [`../references/botanical-modeling.md`](../references/botanical-modeling.md)。

## 目标（Goal）

交付**语义结构完整清晰**、体块克制、符合原版 `16x` 密度、通过代码与视觉双铁证的 `java_block` 模型（`.bbmodel` + 固有色 1:1 `.png`；仅在用户明确要求进游戏时追加导出 `.json`）。精细上色默认跳过，需要时在本管线完成后切入 [`texture-art.md`](texture-art.md) 原地精绘。

## 原则（Principles）

1. **语义结构先行，拆全落克制**：
   - 画三视图前，先按真实物体的物理与功能构造列出**语义结构部位表**（写明部件名称、功能与原版 16x 落地方式）。
   - **不漏特征，不堆碎块**：决定轮廓与辨识度的关键结构给独立体块、收口、套壳或 2 面平面，纯表面细纹收进固有色/贴图。
   - **单一命名贯通全程**：部位表直接对应三视图分色、Blockbench 分组命名、图集岛命名与终审核对清单。
2. **先图后模（开工确认门禁）**：
   - 严格对照语义结构部位表，用 `render_blueprint.py` 产出完整 2×2 正交三视图（Side / Front / Top / Pure Silhouette，多方案各保四栏；顶/侧异色用 `"face_colors"`，2 面平面用 `"cutout"`、外向玻璃框立方体用 `"face_cutouts"` 查 `"palette"`，内向透视壳用 `"only_faces"`）。
   - 自审对齐、各部件辨识度与 2 面抠图连通性后，将**语义结构部位表 + 预计图集尺寸 + 固有色色板 + 2×2 三视图**打包呈报并**停下来等待用户确认**（仅用户明确要求跳过时直接推进）。
3. **白模锁形 → 固有色图集 → 精确 1:1 UV**：
   - 按确认结构落位整数元素（坐标 `.0`/`.5`，单轴薄饰件薄轴可 `.25`；经典单轴旋转角且枢轴 `origin` 在物理关节；标清 2 面平面、永久遮挡静态内部面与可动接触面），在 Blockbench 先搭无贴图白模并拍至少 **3 个视角**（前右 3/4、后左 3/4、正/俯视），锁死大形与每面像素尺寸后再进贴图。
   - 编译 `"mode": "flat"` 正方形 2 的幂次固有色图集（同色同尺寸面复用 UV 岛；薄边从同色整数岛按 `0.5`/`0.25` 裁 1:1 UV；2 面镂空用 `"grid"` + 内置透明符 `'.'`；窄长面多时开 `--allow-rotate`）。
   - 同步项目 UV 分辨率与图集尺寸后装载 PNG，严格按 `_uv.json` 绑定每面 1:1 UV（旋转装箱岛同步传 `rotation`）；2 面平面 4 个零面积边、永久融合静态内部面及绑带/套壳等部件物理上不存在的横截面均设为 `texture: null`，2 面反面做对应镜像使正反轮廓像素 3D 重合。
4. **专项工艺遵循**：套壳覆层、受控穿插、透明/玻璃与液体容器选型按 [`../references/minecraft-style-guide.md`](../references/minecraft-style-guide.md) 执行；植物/农作物阴影与耕地沉降按 [`../references/botanical-modeling.md`](../references/botanical-modeling.md) 执行。

## 验收（Verification）

以下命令中 `<skill_dir>` 指本 Skill 根目录：

```bash
# 1. 生成 2×2 正交三视图（连同语义结构部位表呈报确认）
python "<skill_dir>/scripts/render_blueprint.py" "<scratch>/<name>_3view.json" --out "<scratch>/<name>_3view.png"

# 2. 编译 1:1 固有色图集、UV 表与审计图
python "<skill_dir>/scripts/compile_pixel_atlas.py" "<scratch>/<name>_atlas.json" --out "<output_dir>/<name>.png" --uv-out "<scratch>/<name>_uv.json" --audit-out "<scratch>/<name>_audit.png"

# 3. 红/绿灯代码门禁（含可动接触面时去掉 --strict-cull 并逐条复核 WARNING；导出 .json 时附加 --json）
python "<skill_dir>/scripts/validate_model.py" "<output_dir>/<name>.bbmodel" --format java_block --strict-cull
```

**二值验收铁证（任一不通过即返工至全绿）**：
- [ ] **开工确认**：语义结构部位表与 2×2 三视图已获用户确认（或用户明确免确认）。
- [ ] **图集审计**：`compile_pixel_atlas.py` 零报错，亲看 `<name>_audit.png` 确认各部位色区清晰、无悬浮杂点。
- [ ] **代码绿灯**：`validate_model.py` 返回 `0 errors`，且 `.bbmodel` 内嵌纹理与磁盘 `<name>.png` 字节一致。
- [ ] **4 视角结构与画面终审**：离线视口亲看至少 **4 个视角**（前右 3/4、后左 3/4、正/侧轮廓、俯视 3/4，含透明结构时补看低角仰视与透明/套壳交界近景），对照结构部位表**逐件核验无遗漏**，且重心接地、2 面正反重合、无顶面漏空、内部横穿或 Z-fighting。
