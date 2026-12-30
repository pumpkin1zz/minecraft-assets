# minecraft-assets

[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](requirements.txt)

面向 AI Coding Agent（Antigravity / Claude Code / Codex / OpenClaw 等兼容 Agent Skills 规范的代理）的 **Minecraft 原版 `16x` 风格美术资产制作 Skill**。聚焦两类成熟资产——**原版 16x 方块 3D 模型（`java_block`）**与**纯 Python 声明式 16x 像素纹理绘制**，全流程围绕**目标—原则—验收**执行，并内置自动化红绿门禁校验。

> **NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT.**

---

## 效果示例（自动渲染 2×2 正交三视图与纯剪影测试）

![2×2 正交三视图与剪影测试示例](docs/blueprint-example.png)

---

## 核心特性

* **精简的目标—原则—验收架构**：[`SKILL.md`](SKILL.md) 仅按需分流到两条成熟管线与对应参考手册，控制上下文负担并保持验收标准可核查。
* **方块 3D 模型管线（[`workflows/block-model.md`](workflows/block-model.md)）**：
  * **语义结构表 + 2×2 正交三视图门禁**：建模前先列语义结构部位表，并用纯 Python 脚本渲染标准 2×2 正交三视图（侧/正/顶 + 纯剪影测试，支持 2 面 `cutout`、外向玻璃框立方体 `face_cutouts` 与内向透视壳 `only_faces`），待确认后再动工；
  * **原版 16x 纪律**：严格 `16x` 像素密度零 Mixels（主体整数尺寸、单轴薄饰件支持 `0.5`/`0.25` 厚度与 1:1 裁取）、2 面平面 + 硬边二值透明、套壳覆层与透明玻璃/液体容器工艺、多格方块 `[0..32]` 网格对齐、耕地作物 `#` 井字平面与 `Y = -1` 沉降；
  * **双铁证验收**：自动化红绿门禁校验（`validate_model.py`，含静态融合面、内嵌纹理一致性与 UV 密度检查）+ Blockbench 离线 4 视角渲染终审。
* **基础像素纹理管线（[`workflows/texture-art.md`](workflows/texture-art.md)）**：
  * **零外部绘图软件依赖**：无需 Photoshop 或 Aseprite，纯 Python 声明式 JSON 网格即可编译 PNG 贴图（`compile_pixel_atlas.py`，支持 `--allow-rotate` 旋转装箱与原地精绘）；
  * **规范化着色与过程交付**：覆盖物品 `16×16` 图标、方块无缝平铺贴图与模型贴图原地精绘，遵循受控 Hue-shift 色阶、跨材质明度分层与统一光源，自动输出物品 5 阶段过程分解图（含 MC 背包槽位预览）与方块 `3×3` 平铺墙 + 3D 等轴立体预览；
  * **像素病自动门禁（`validate_texture.py`）**：自动检测半透明脏像素、死黑纯黑、直梯色阶（Straight Ramp）、低反差、孤立噪点、外框漏描边/投影错觉、斜向阶梯条纹带（Staircase Banding）与方块平铺接缝跳变。

---

## 目录结构

```text
minecraft-assets/
├── SKILL.md                                   # Agent Skill 总纲（分流、目标、原则与验收）
├── README.md                                  # 项目说明与安装指引
├── LICENSE                                    # Apache License 2.0
├── requirements.txt                           # Python 依赖（仅 Pillow）
├── docs/
│   └── blueprint-example.png                  # 2×2 正交三视图展示配图
├── workflows/
│   ├── block-model.md                         # 方块 3D 模型管线（java_block）
│   └── texture-art.md                         # 基础 16x 像素纹理绘制管线
├── references/
│   ├── minecraft-style-guide.md               # 原版 16x 造型与像素画工艺参考
│   ├── material-rendering-guide.md            # 六大基础材质明暗、色相与轮廓参考
│   └── botanical-modeling.md                  # 植物、花卉与农作物构型参考
└── scripts/
    ├── render_blueprint.py                    # 2×2 正交三视图与剪影渲染器
    ├── compile_pixel_atlas.py                 # 声明式像素网格/图集编译器与过程图生成器
    ├── validate_model.py                      # 3D 模型红绿门禁校验器（.bbmodel / .json）
    └── validate_texture.py                    # 像素纹理红绿门禁校验器（item / block / model）
```

---

## 环境要求

| 管线 | 必需依赖 | 说明 |
| :--- | :--- | :--- |
| **像素纹理绘制（`texture-art`）** | `Python 3.10+`、`Pillow` | 纯 Python 运行，零外部绘图软件依赖 |
| **3D 方块建模（`block-model`）** | `Python 3.10+`、`Pillow` + **Blockbench 5.x（含 MCP 插件）** | 三视图与脚本校验纯 Python 运行；建模、绑定贴图与多视角拍摄需连接 Blockbench MCP |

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
