# minecraft-assets

[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](requirements.txt)

面向 AI Coding Agent（Antigravity / Claude Code / Codex / OpenClaw 等兼容 Agent Skills 规范的代理）的 **Minecraft 原版 `16x` 风格美术资产制作 Skill**。覆盖 `java_block` 3D 方块建模、纯 Python 声明式 `16x` 像素纹理绘制与自动红绿门禁校验，并预留了 3D 物品模型、实体与 GeckoLib 动画扩展管线。

> **NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT.**

---

## 效果示例（Step 0 自动渲染 2×2 正交三视图与纯剪影测试）

![Step 0 2×2 正交三视图与剪影测试示例](docs/blueprint-example.png)

---

## 核心特性

* **路由式轻量化架构**：[`SKILL.md`](SKILL.md) 作为总路由中枢，按资产类型按需加载对应管线与参考手册，避免冗长规则挤占上下文。
* **方块 3D 模型管线（[`workflows/block-model.md`](workflows/block-model.md)）**：
  * **Step 0 先图后模**：纯 Python 脚本渲染标准 2×2 正交三视图（侧/正/顶 + 纯剪影测试），确认造型后再动手建 3D 模型；
  * **原版 16x 纪律**：严格整数尺寸零 Mixels、2 面平面 + 硬边二值透明、背面剔除内向透视壳（玻璃/光晕）、多格方块 `[0..32]` 网格对齐、耕地作物 `#` 井字平面与 `Y = -1` 沉降；
  * **双门禁验收**：静态融合面与 UV 密度脚本校验（`validate_model.py`）+ Blockbench 离线多视角渲染终审。
* **纯 Python 像素纹理管线（[`workflows/texture-art.md`](workflows/texture-art.md)）**：
  * **零外部绘图软件依赖**：无需 Photoshop 或 Aseprite，纯声明式 JSON 网格即可编译 PNG 贴图；
  * **6 步规范闭环**：剪影定形 → 部位与物理材质标注 → 固有色与 Hue-shifted 色阶表 → 材质化黑白灰明度图 → 彩色精修 → 自动质检；
  * **全过程可视化交付**：自动输出物品 5 阶段过程分解图（含 MC 背包槽位 `1×`/`4×` 预览）与方块 `3×3` 无缝平铺墙 + 3D 等轴立体预览；
  * **像素病自动门禁（`validate_texture.py`）**：自动检测半透明脏像素、死黑纯黑、直梯色阶（Straight Ramp）、低反差、孤立噪点、外框漏描边/投影错觉、斜向阶梯条纹带（Staircase Banding）与方块平铺接缝跳变。
* **后续扩展骨架**：已预留 [`workflows/item-model.md`](workflows/item-model.md)、[`workflows/entity-model.md`](workflows/entity-model.md) 与 [`workflows/animation.md`](workflows/animation.md)。

---

## 目录结构

```text
minecraft-assets/
├── SKILL.md                                   # Agent Skill 总路由与全局不变量
├── README.md                                  # 项目说明与安装指引
├── LICENSE                                    # Apache License 2.0
├── requirements.txt                           # Python 依赖（仅 Pillow）
├── docs/
│   └── blueprint-example.png                  # Step 0 2×2 正交三视图展示配图
├── workflows/
│   ├── block-model.md                         # 方块 3D 模型管线（java_block）
│   ├── texture-art.md                         # 纯 Python 声明式 16x 像素纹理管线
│   ├── item-model.md                          # 3D 物品与 display 展示位（预留）
│   ├── entity-model.md                        # 实体与 GeckoLib 骨骼建模（预留）
│   └── animation.md                           # GeckoLib / Blockbench 关键帧动画（预留）
├── references/
│   ├── minecraft-style-guide.md               # 原版 16x 建模与像素画风格核对表
│   ├── material-rendering-guide.md            # 六大物理材质明度、笔触与描边指南
│   ├── vanilla-quantitative-benchmarks.md     # java_block 抽象工程量化基准
│   ├── botanical-modeling.md                  # 植物、花卉、农作物与盆栽构型参考
│   └── java-block-mcp.md                      # Blockbench 5.x MCP 实操与坐标系参考
├── scripts/
│   ├── render_blueprint.py                    # Step 0 2×2 正交三视图与剪影渲染器
│   ├── compile_pixel_atlas.py                 # 声明式像素网格/图集编译器与过程图生成器
│   ├── validate_model.py                      # 3D 模型红绿门禁校验器（.bbmodel / .json）
│   └── validate_texture.py                    # 像素纹理红绿门禁校验器（item / block / model）
└── evals/
    └── benchmarks.md                          # 分管线固定回归考题与 5 维盲审打分表
```

---

## 环境要求

| 管线 | 必需依赖 | 说明 |
| :--- | :--- | :--- |
| **像素纹理绘制（`texture-art`）** | `Python 3.10+`、`Pillow` | 纯 Python 运行，零外部绘图软件依赖 |
| **3D 方块建模（`block-model`）** | `Python 3.10+`、`Pillow` + **Blockbench 5.x（含 MCP 插件）** | Step 0 设计图与脚本校验纯 Python 运行；Step 2–5 需连接 Blockbench MCP |

安装 Python 依赖：

```bash
pip install -r requirements.txt
```

---

## 安装为 Agent Skill

将本仓库克隆或复制到你所用 AI 代理的全局/项目 Skills 发现目录中即可生效：

```bash
# 通用 Agent Skills 目录（Antigravity / Codex / 多代理共享）
git clone https://github.com/pumpkin1zz/minecraft-assets.git ~/.agents/skills/minecraft-assets

# 或安装为单个项目的本地 Skill
git clone https://github.com/pumpkin1zz/minecraft-assets.git ./.agents/skills/minecraft-assets
```

安装完成后，直接用自然语言向代理提出需求即可触发对应管线，例如：
* *“帮我做一个原版 16x 风格的橡木铁箍酒桶 Blockbench 方块模型”*
* *“帮我画一组 16×16 原版风格的弯刀、菜刀和银汤勺物品纹理，并附五步过程图”*
* *“帮我画一张 16×16 无缝平铺的青苔石砖方块贴图并检查 3×3 拼接效果”*

---

## 脚本独立用法速览

4 个内置 Python 工具脚本均支持跨平台命令行直接调用：

```bash
# 1. 渲染 2×2 正交三视图设计图
python scripts/render_blueprint.py spec_3view.json --out out_3view.png

# 2. 编译物品/方块/模型纹理并生成审计图与 5 步过程分解图
python scripts/compile_pixel_atlas.py spec_tex.json --out item.png --audit-out audit.png --process-out process.png

# 3. 校验像素纹理合规性（支持 --kind item | block | model）
python scripts/validate_texture.py item.png --kind item --spec spec_tex.json

# 4. 校验 Blockbench 3D 模型合规性
python scripts/validate_model.py model.bbmodel --format java_block --strict-cull
```

---

## 许可协议

本项目采用 **[Apache License 2.0](LICENSE)** 开源协议分发。你可以自由使用、修改、分发本项目的文档与脚本（含商业用途），只需按协议要求保留版权声明与许可文件。

> **商标与独立性声明**：Minecraft 与 Mojang 为 Mojang Synergies AB / Microsoft Corporation 的注册商标。本项目为社区独立工具与工作流规范，不包含任何 Mojang 或第三方模组的受版权保护美术资产。
> **NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT.**
