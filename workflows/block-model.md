# 方块 3D 模型管线（`java_block`）

通过 **设计图确认 → 结构拆解 → 3D 白模定形 → 固有色 1:1 贴图编译 → 精确 UV 映射 → 导出与双门禁终审** 的闭环，制作符合原版 Mojang `16x` 像素密度风格的方块与摆件 `.bbmodel` / `.png`（精细像素上色默认跳过，需精绘时在完成本管线后转入 [`texture-art.md`](texture-art.md)）。

## 必读参考指针（按步骤按需加载）
- **Step 0 / Step 1 前**：[`../references/minecraft-style-guide.md`](../references/minecraft-style-guide.md)、[`../references/vanilla-quantitative-benchmarks.md`](../references/vanilla-quantitative-benchmarks.md)
- **绿植 / 花卉 / 农作物 / 盆栽**：额外读取 [`../references/botanical-modeling.md`](../references/botanical-modeling.md)
- **Step 2 调用 Blockbench MCP 前**：[`../references/java-block-mcp.md`](../references/java-block-mcp.md)

---

### Step 0 — 标准 2×2 正交三视图设计与确认（开工门禁）
开始建模前，先产出一张标准的 **2×2 工程三视图设计图**作为造型、比例与固有色分区的视觉锚点：
1. **输出完整 2×2 三视图**（使用 [`../scripts/render_blueprint.py`](../scripts/render_blueprint.py)）：
   - 单方案必须完整包含 4 个统一比例面板：**左上 `SIDE (East +X, Front -> Right)`、右上 `FRONT (North -Z)`、左下 `TOP (Up +Y, Front -> Up)`、右下 `PURE SILHOUETTE TEST (Side | Front)`**（纯固有色无描边填充 + 1px/4px 网格刻度；顶/侧面异色用 `"face_colors"`，多色 2 面平面直接用 `"cutout"` 字符查 `"palette"`，内向透视壳用 `"only_faces"`）。
   - 多方案对比（`"variants"`）时，每个方案也必须完整保留 **Side + Front + Top + Silhouette** 四栏，不得省略俯视图。
   - 命令（`<skill_dir>` 为本 Skill 所在根目录）：
     ```bash
     python "<skill_dir>/scripts/render_blueprint.py" "<scratch>/<name>_3view.json" --out "<scratch>/<name>_3view.png"
     ```
2. **先自审再呈报**：先用 `read_file` 检查 2×2 三视图的侧/正/顶对齐关系、剪影辨识度与 2 面抠图连通性，再向用户展示设计图并列出：**预计图集尺寸（16x 密度）、核心体块拆解、各部位固有色色板**。
3. **等待拍板**：**停下来等待用户确认三视图**（若用户提出调整意见，先修改三视图再确认）；仅当用户明确要求“跳过确认直接做完”时，才在自检通过后直接进入 Step 1。

*完成标准*：完整 2×2 三视图已通过用户确认，造型方向、比例与各部位固有色达成一致。

---

### Step 1 — 结构拆解与比例锚定
将确认后的设计图翻译为精确的 `java_block` 整数结构清单：
1. 列出每个元素的名称、所属固有色、整数尺寸 `(dx, dy, dz)`、位于 `.0` / `.5` 格网的 `from`/`to` 坐标（单格居中 `[0..16]`；耕地作物沉降 `Y = -1`；2 格模型锚定主格 `[0..16]` 单向延伸至 `[16..32]`，严禁横跨居中 `[-8..24]`）、单轴旋转角（`{-45, -22.5, 0, 22.5, 45}`）与物理关节枢轴 `origin`。
2. 明确标出 **2 面平面**（单轴 `from == to`，禁用 4 个零面积边）、**永久贴合被完全遮挡的静态内部面**（全部 `texture: null` 剔除）以及**可动/可拆部件的分组结构**（保留其隐藏接触面贴图，为后续动画扩展打底）。
3. 将曲线、碎边或细小装饰翻译为极简整数体块，确保元素数量克制。

*完成标准*：完整元素表尺寸全为整数（零 3D Mixels）、朝北 `-Z`、落地规则正确，且准确还原设计图轮廓。

---

### Step 2 — Blockbench 3D 白模定形
先搭纯几何白模验证真实 3D 大形，锁死尺寸后再编译贴图与 UV，避免返工：
1. 新建项目调用 `create_project(name=..., format="java_block")`；修改已有模型时原地选中对应标签页编辑，不留下重名标签页。
2. 按分组规划调用 `add_group` 与批量 `place_cube(..., faces=false)` 搭建无贴图白模（植物/作物同步设置 `shade: false` / `shade_direction_override: "up"`，作物关闭 `Project.ambientocclusion = false`）。
3. 创建或复用离线视口 `create_offscreen_view(id="inspect", width=640, height=640, antialias=false, copy_view="none")`，调用 `set_camera_angle` 拍摄至少 **3 个视角**（前右 3/4、后左 3/4、正面/俯视），逐张检查比例、轮廓、接缝与旋转对齐。发现偏差立即在白模阶段修正并复拍。

*完成标准*：白模 3 视角视觉审查通过，所有元素的最终位置与每个面的 `(width, height)` 像素尺寸锁定不变。

---

### Step 3 — 固有色纯色图集编译（保留 1:1 UV 岛）
基于白模锁死的精确面尺寸，生成干净的**固有色纯色贴图**，同时排好完整 1:1 UV 岛：
1. 按 Step 0 确认的固有色色板编写极简图集 JSON（`"mode": "flat"`）：
   - 常规实体面用 `"size": [w, h], "fill": "<color_key>"` 一键填充（同色同尺寸的对称/重复面共用同一 UV 岛）；
   - 2 面透明镂空平面用 `"grid"` 以纯固有色字符 + 透明符号 `'.'` 抠出硬边二值透明轮廓。
2. 运行编译器自动排版、校验零重叠并生成 `.png`、`_uv.json` 与审计图：
   ```bash
   python "<skill_dir>/scripts/compile_pixel_atlas.py" "<scratch>/<name>_atlas.json" --out "<output_dir>/<name>.png" --uv-out "<scratch>/<name>_uv.json" --audit-out "<scratch>/<name>_audit.png"
   ```
3. 用 `read_file` 核对 `<name>_audit.png`，确认各部位固有色区分清晰、图集紧凑无浪费、2 面镂空轮廓整洁无悬浮杂点。

*完成标准*：`compile_pixel_atlas.py` 无报错产出 `.png` 与 `_uv.json`，审计图核对无误。

---

### Step 4 — 装载贴图与精确 UV 映射
1. 若图集非 `16×16`，先按 [`../references/java-block-mcp.md`](../references/java-block-mcp.md) 通过 `risky_eval` 同步 `Project.texture_width = W; Project.texture_height = H;`（保证 1:1 `16x` 密度），再用 `create_texture` 装载 PNG（迭代修改时原地刷新 `t.fromDataURL(...)`，不重复创建）。
2. 严格依据 Step 3 生成的 `_uv.json` 坐标调用 `set_cube_uv` 绑定每个元素：
   - 2 面平面的 4 个零面积边与永久融合的静态内部面显式设为 `{"texture": null}`；
   - 可动/可拆部件的接触面保留并绑定贴图；
   - 2 面平面的反面做水平镜像（无旋转时互换 `u1`/`u2`；`90°/270°` 旋转时互换 `v1`/`v2`），确保正反轮廓像素在 3D 空间完全重合。

*完成标准*：所有可见面完成 1:1 整数像素 UV 绑定，零面积边与静态隐藏面已清理。

---

### Step 5 — 原生导出与双门禁终审
1. **原生导出交付物**：
   - 调用 `export_model(codec_id="project", path="<output_dir>/<name>.bbmodel", overwrite=true, max_content_length=0)` 导出 `.bbmodel`，并立即通过 `risky_eval` 绑定 `Project.save_path` 与 `Project.saved = true`。
   - 保留对应 `<output_dir>/<name>.png` 贴图文件，并核验 `.bbmodel` 内嵌纹理与磁盘 `.png` 字节一致。
   - 仅当用户明确要求进游戏或资源包时，追加导出 `codec_id="java_block"`（`.json`）并按 [`item-model.md`](item-model.md) 检查 `display` 展示位。
2. **代码门禁（红/绿灯）**：
   ```bash
   python "<skill_dir>/scripts/validate_model.py" "<output_dir>/<name>.bbmodel" --format java_block --strict-cull
   ```
   （若模型含可动/可拆件的刻意保留接触面，去掉 `--strict-cull` 后人工逐条复核 `WARNING`；若同时导出了 `.json`，附加 `--json "<output_dir>/<name>.json"`。）任意 `ERROR` 均为红灯，回到 Blockbench 修正根因、重导并复跑至 `0 errors`。
3. **视觉门禁（4 视角成品终检）**：保持 `edit` 模式，在离线视口拍摄并逐张检查至少 **4 个视角**（前右 3/4、后左 3/4、正面或侧面轮廓、俯视 3/4）。核查造型比例、固有色分区、重心接地、2 面抠图有无错位/倒置/漏面以及 Z-fighting。有问题即修→重导→重校→复拍，直到全部视角通过。

*完成标准*：`validate_model.py` 返回 `0 errors`，4 视角成品渲染审查无缺陷，最终 `.bbmodel` 与 `.png` 已保存到目标目录。
