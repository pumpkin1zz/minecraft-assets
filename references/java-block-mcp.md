# Blockbench `java_block` MCP 实操参考手册

记录 Blockbench 5.x `java_block` 格式的坐标系、UV 朝向、纹理分辨率同步、离线多视角与导出暗坑。调用 Blockbench MCP 工具前查阅本手册。

---

## 1. 坐标系与面尺寸约定

- **标准方块单元格**：`X ∈ [0, 16]`（西→东）、`Y ∈ [0, 16]`（下→上）、`Z ∈ [0, 16]`（北→南）。
- **方块中心**：`[8, 8, 8]`；地面：`Y = 0`；**模型正面**：**北面（North，`-Z`）**。
- **Java 格式硬边界**：所有元素的 `from` / `to` 必须落在 `[-16, 32]` 内（超出会被 `place_cube` 拒收）。
- **网格居中换算（以 `8` 为中心）**：
  - 偶数尺寸 `w`（如 `2, 4, 6, 8`）：`from = 8 - w/2`，`to = 8 + w/2` → 纯整数坐标（如 `5` 到 `11`）。
  - 奇数尺寸 `w`（如 `1, 3, 5, 7`）：`from = 8 - w/2`，`to = 8 + w/2` → 整洁 `.5` 坐标（如 `6.5` 到 `9.5`），差值 `to - from = w` 仍为严格整数。
- **各面几何尺寸**（立方体大小 `(dx, dy, dz) = to - from`）：
  - `north`（`-Z`）/ `south`（`+Z`）：宽 `dx`，高 `dy`
  - `east`（`+X`）/ `west`（`-X`）：宽 `dz`，高 `dy`
  - `up`（`+Y`）/ `down`（`-Y`）：宽 `dx`，高 `dz`

### 1.1 多格方块网格对齐与拆分规范（2 格宽 / 高 / 长）
- **单格方块（1×1×1）**：居中于 `[0..16, 0..16, 0..16]`（水平中心 `[8, 8]`，接地 `Y = 0`）。
- **2 格宽 / 高 / 长模型（双人沙发、床、门、长桌、高柜等）**：
  - **严禁横跨居中成 `[-8..24]`**（在 Minecraft 方块网格中会左突半格、右突半格，导致实际跨占 3 格且无法靠墙严丝合缝摆放）。
  - **主格锚定 + 单向延伸**：主格严格占满 **`[0..16]`**，副格沿单方向延伸至 **`[16..32]`**（例如 2 格宽沙发 `X ∈ [0, 32]`、2 格高门/柜 `Y ∈ [0, 32]`、2 格长床 `Z ∈ [0, 32]`），整体中心自然落在延伸轴的 `16` 处。
  - **正式 Mod 分格导出**：参考原版床（`bed_foot` / `bed_head`）与门（`door_bottom` / `door_top`），进游戏时可沿 `16` 网格线拆分为两份 `[0..16]` 单格模型，并删除两格接缝处互相贴死的内面。

---

## 2. 各面 UV 读向与镜像/旋转

`set_cube_uv` 中 `uv: [u1, v1, u2, v2]`，PNG 像素坐标 `u` 从左到右、`v` 从上到下：
- `north`（从 `-Z` 看向 `+Z`）：左为 `+X`、右为 `-X`，上为 `+Y`（`v1`）、下为 `-Y`（`v2`）。
- `south`（从 `+Z` 看向 `-Z`）：左为 `-X`、右为 `+X`，上为 `+Y`（`v1`）、下为 `-Y`（`v2`）。
- `east`（从 `+X` 看向 `-X`）：左为 `+Z`、右为 `-Z`，上为 `+Y`（`v1`）、下为 `-Y`（`v2`）。
- `west`（从 `-X` 看向 `+X`）：左为 `-Z`、右为 `+Z`，上为 `+Y`（`v1`）、下为 `-Y`（`v2`）。
- `up`（从 `+Y` 俯视）：上（`v1`）为 `-Z`（北）、下（`v2`）为 `+Z`（南），左（`u1`）为 `-X`（西）、右（`u2`）为 `+X`（东）。
- `down`（从 `-Y` 仰视）：上（`v1`）为 `+Z`（南）、下（`v2`）为 `-Z`（北），左（`u1`）为 `-X`（西）、右（`u2`）为 `+X`（东）。
- **单面镜像**：水平翻转交换 `u1`/`u2`（`[u2, v1, u1, v2]`）；垂直翻转交换 `v1`/`v2`（`[u1, v2, u2, v1]`）。
- **单面旋转**：`rotation` 取 `0 | 90 | 180 | 270`（顺时针）。当旋转 `90` 或 `270` 时，UV 矩形的 `(宽, 高)` 与几何面的 `(宽, 高)` 互换。

---

## 3. 图集分辨率与纹理装载（16x 密度关键暗坑）

- **`java_block` 全局 UV 分辨率规则（`Format.per_texture_uv_size === false`）**：
  - `java_block` 的 UV 空间由项目级 `Project.texture_width × Project.texture_height` 控制，默认是 `16×16`。
  - 当单张 `16x` 密度图集为 `32×32` 或 `64×64` 时，**必须在调用 `set_cube_uv` 之前通过 `risky_eval` 同步项目 UV 分辨率**：
    ```js
    (() => { Project.texture_width = 32; Project.texture_height = 32; Canvas.updateAllUVs(); return [Project.texture_width, Project.texture_height]; })()
    ```
  - 同步后，Blockbench 识别为 `32 x 32px (16x)`，`set_cube_uv` 可直接使用整数像素坐标 `[0..W, 0..H]`，且导出 Java `.json` 时会自动归一化到 `[0, 16]`。
- **装载新纹理（无弹窗）**：将本地 PNG 转为 base64 后调用 `create_texture(name="<name>", width=W, height=H, data="data:image/png;base64,<BASE64>")`。
- **迭代修改纹理（原地刷新，不破坏已有 UV 引用）**：
  ```js
  (() => {
    const t = Texture.all.find(x => x.name === '<name>.png' || x.name === '<name>');
    t.fromDataURL('data:image/png;base64,<BASE64>');
    return t.name;
  })()
  ```
  > 注意：`risky_eval` 会拦截任何含 `//` 的字符串（即使在 base64 内部），拼接 JS 字符串时把 base64 中的 `//` 替换为 `'/' + '/'`。

---

## 4. 2 面平面、单轴旋转与防 Z-fighting

- **2 面平面（Planes）**：
  1. 令一个轴 `from[axis] == to[axis]`，另外两个轴为 `≥ 1` 整数。
  2. 在 `set_cube_uv` 中仅给正反 2 个有效面绑定贴图和整数 UV，将其余 4 个零面积边面显式设为 `{"texture": null}`。
  3. 对其中一面做水平镜像（无旋转时互换 `u1`/`u2`；`90°/270°` 旋转时互换 `v1`/`v2`），使正反两面像素在 3D 空间严丝合缝对齐。
  4. 抠图贴图保持硬边二值透明（`alpha` 严格为 `0` 或 `255`），并在转角保持 4 连通避免斜视断裂。
- **背面剔除内向透视壳（玻璃杯 / 玻璃罐 / 灯罩 / 发光光晕，原版 1.21.2 红石火把同款思路）**：
  - **原理与适用场景**：在纯 `cutout` 渲染层下规避 `translucent` 半透明深度排序穿帮，同时让镜头从任意角度穿透近侧外壁看到容器内部物体（液体、冰块、果片、灯芯、发光核心），而远侧内壁则形成清晰的像素玻璃/光晕外轮廓。
  - **推荐做法（单向内壁平面组，全版本零坑）**：用 4 片零厚度竖直平面 + 1 片水平底面围合容器，**每片平面仅启用朝向容器内部的 1 个面**，其余 5 个面全部设为 `{"texture": null}`：
    - 南壁（大 Z 侧）：仅开 `north`
    - 北壁（小 Z 侧）：仅开 `south`
    - 西壁（小 X 侧）：仅开 `east`
    - 东壁（大 X 侧）：仅开 `west`
    - 底面（小 Y 侧）：仅开 `up`
  - **层次搭配**：敞口杯顶口可加 1 片水平双面镂空环面勾勒杯沿；**封闭玻璃罩/水晶球/标本盒**则在顶面 `glass_top` 的 `down` 保持纯色内向顶面的同时，启用 `up` 面配一圈 **`1px` 浅色镂空顶框**（中间全透明），从 3/4 俯视既能闭合玻璃立方体体积感又不遮挡内部物件。容器内部放实体内容物，必要时可再套一层更小的内向液体壁；用于自发光光晕（如红石/魔法核心）时，给外壳关闭阴影（`shade: false`，Java 26.3+ 用 `shade_direction_override: "up"`）。
  - **备选做法（反转尺寸立方体 `from > to`）**：单元素可翻出全部内向面、极省元素数，但不同 MC 版本/光影及编辑器对负尺寸方块的阴影和 UV 镜像存在兼容风险；除非明确追求极限元素数，否则优先用单向内壁平面组。
  - **桌面小摆件微偏转**：杯、瓶、罐等小摆件可将整体元件绕同一中心枢轴 `[8, y, 8]` 沿 Y 轴统一偏转 `±22.5°`，在维持经典单轴兼容的前提下增加自然摆放感。
  - **Step 0 蓝图预览支持**：在 `render_blueprint.py` 的 JSON 元素中加 `"only_faces": ["north"]`（对应单向朝内面），三视图会自动模拟 OpenGL 背面剔除，直接透视看到容器内部结构。
- **单轴旋转与枢轴**：
  - 保持经典原版兼容性：单元素最多沿 1 个轴旋转，角度限于 `{-45, -22.5, 0, 22.5, 45}`；`origin` 置于物理连接关节（如屋脊、手柄根部）。
- **避免 Z-fighting 而不造 Mixels**：
  - 优先用非重叠整数坐标错开，或将平齐纹饰直接画到父面贴图上，避免给坐标加 `0.01` 小数偏移（会破坏像素对齐）。
  - 斜插内件与外壳衔接确需避让时，可在外壳给极小正膨胀（如 `inflate: 0.01`，保持 `≤ 0.25`）。
- **避免重名标签页**：修改已有打开项目时先切换该标签页原地编辑；确需重建同名项目时，先通过 `risky_eval` 关闭旧标签页再调用 `create_project`。

---

## 5. 离线多视角检视（不打扰用户视口）

1. 会话内建一次并复用：`create_offscreen_view(id="inspect", width=640, height=640, antialias=false, copy_view="none")`（关闭抗锯齿以清晰检查像素边缘）。
2. Blockbench 视口世界坐标将方块 `[0..16, 0..16, 0..16]` 映射到世界 `[-8..8, 0..16, -8..8]`，因此方块中心 `[8, h/2, 8]` 对应世界 `[0, h/2, 0]`。以 `target: [0, h/2, 0]`（常见中小型物件取 `[0, 5, 0]`）为锚点调用 `set_camera_angle`（直接返回渲染图）：
   - **前右 3/4（北 `-Z` + 东 `+X`）**：`position: [20, 16, -20]`, `projection: "perspective"`
   - **后左 3/4（南 `+Z` + 西 `-X`）**：`position: [-20, 15, 20]`, `projection: "perspective"`
   - **正面（北 `-Z`）**：`position: [0, 6, -24]`, `projection: "perspective"`（或使用 `locked_angle: "north"`, `projection: "orthographic"`）
   - **侧面轮廓（东 `+X` / 西 `-X`）**：`position: [±24, 6, 0]`, `projection: "perspective"`
   - **俯视 3/4**：`position: [12, 24, -14]`, `projection: "perspective"`

---

## 6. 原生导出与保存路径绑定

1. **导出 `.bbmodel`（默认必做）**：
   - `export_model(codec_id="project", path="<abs_dir>/<name>.bbmodel", overwrite=true, max_content_length=0)`
   - 写入成功后立即绑定标签页保存路径，避免用户在软件内按 `Ctrl+S` 弹出重复另存为：
     ```js
     (() => { Project.save_path = '<abs_dir>\\<name>.bbmodel'; Project.saved = true; return Project.save_path; })()
     ```
2. **按需导出 Java `.json` 与 `display` 展示位（仅在用户明确要求时）**：
   - `export_model(codec_id="java_block", path="<abs_dir>/<name>.json", overwrite=true, max_content_length=0)`
   - 需要配置展示位时，调用 `set_display_transform` 设置 `gui`、`firstperson_righthand`、`firstperson_lefthand`、`thirdperson_righthand`、`thirdperson_lefthand`、`ground`、`fixed`，并用 `enter_display_mode(slot=..., reference="player")` 实拍核验，最后切回 `set_mode(mode_id="edit")`。
