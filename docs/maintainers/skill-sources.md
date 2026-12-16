# Skill 来源与上游维护

> Harness 维护者规范：仅在审计或更新外部上游 skill 来源时阅读；日常产品任务无需读取。

来源清单 [skill-sources.json](../../skill-sources.json) 负责已采用来源的固定版本、关注范围、
本地映射和许可。任务选择仍以 [技能速查表](../skills.md) 为准。
[SOURCE.json](../../SOURCE.json) 保留原始迁移历史，各 skill 的 metadata 保存具体适配和来源缺口。

## 记录与升级

区分直接派生、概念参考、本地综合编写及待核实历史。采用外部内容时记录公开仓库、
固定的 40 位 commit、关注路径、本地对应文件、许可与实际审查日期，并保留适用署名和许可。
概念性书籍指导保留原创概括及页码，许可范围按原始资料记录。

内部来源使用稳定的中性 ID 和固定 revision，忽略的 `.local/skill-source-bindings.json`
保存本机的仓库定位与原始路径映射。
UI/UX 的原始基线、选择性合并版本和本次迁移记录分别保留。TypeScript 已确认
原始本地实现、中间适配版本到 harness 的历史链，最初外部 skill 仍待核实。工程分析的原有设计
与本轮吸收的外部经验分别记录。来源缺口不填写为已核验来源。

直接派生来源用 `metadata` 指向本地适配记录。离线检查核对其中 `selected_upstream`
的版本、比较基线、审查日期，以及每个采纳项与本地文件的来源映射。

升级时比较旧上游、本地适配和冻结的新候选。逐项记录采纳或排除的理由，完成适用验证后
更新实际审查记录和固定快照。获取时间、检查时间与语义审查日期分别保存。
外部规则按当前任务和本地仓库适配，触发范围、验证时机与操作授权由本地规则决定。

## 检查入口

```bash
python3 scripts/check_skill_sources.py --offline
python3 scripts/check_skill_sources.py --online --json
```

离线校验纳入 `scripts/check.py`。联网检查先冻结每个公开 GitHub 来源的候选 commit，
验证固定基线文件树，再比较关注路径的 Git blob。报告包括新增、修改、删除、
受影响本地文件和不可变比较链接。窄范围内的新文件列为待映射项。
许可证与原文入口纳入关注范围，相关参考按已采用内容选择。

每周一 01:00 UTC（北京时间 09:00）和手动触发 GitHub Actions 工作流。JSON 报告写入日志并上传产物。
若报告状态为 `review-needed`，工作流以退出码 3 标记待审查，仍保留 JSON 产物。
报告中的来源变化由后续维护任务审查和选择性吸收。候选研究在需要时进行。

| 退出码 | 含义 |
| --- | --- |
| 0 | 离线基线有效，或联网检查关注范围无变化 |
| 1 | 本地记录、许可或映射无效 |
| 2 | 网络、限流、端点缺失、截断树或来源证据异常，无法核验 |
| 3 | 来源变化，需要审查 |

报告保持基线和语义记录完整。404 表示端点无法核验；成功读取完整树后发现路径消失才报告删除。
联网时可从环境变量 `GITHUB_TOKEN` 获取 API 认证，报告仅包含状态和变化信息。
定时工作流在默认分支生效，交付记录需区分手动运行证据和首次实际调度证据。

## UI/UX 数据维护校验

更新 `gewuyou-ui-ux-pro-max` 数据集或脚本时，必须运行其相关性评估器（`evaluate-relevance.py`）和单元测试（已包含在 `scripts/check.py` 中），包括 7 条 Refactoring UI 回归查询，并保留既有判定与阈值；上游版本与本地适配记录保存在该 skill 的 `metadata.json` 与 `LICENSE.txt` 中。

## 本地原创技能的概念参考

- **`gewuyou-audio-asset-pipeline`**（审查日期：`2026-12-14`）：本地原创零依赖实现（未直接搬运上游代码），概念参考了 [`owoevan-dev/sfx-skill`](https://github.com/owoevan-dev/sfx-skill)（MIT，分层合成 + CC0 实地录音 + 声学指标测量 + 单文件 HTML 试听页）与 [`winkidney/pixelfx-godot`](https://github.com/winkidney/pixelfx-godot) `port/sfx/`（MIT，分类别 RMS 响度分级与视觉击点对齐校验）。
- **`gewuyou-art-asset-pipeline`**（审查日期：`2026-12-16`）：本地原创实现，新增双通道原生透明与反 AI 味规范、100 分角色动画评分表及图层完整性审计脚本；概念参考了 [`jeffstudio-dev/Jeff-live2d`](https://github.com/jeffstudio-dev/Jeff-live2d)（MIT，原生透明输出与 S1–S5 完整性门禁）、[`jeffstudio-dev/jeff-map-studio`](https://github.com/jeffstudio-dev/jeff-map-studio)（MIT，色相偏移色阶与逻辑像素步长锁）、[`winkidney/h3-character-studio`](https://github.com/winkidney/h3-character-studio)（MIT 代码与文档，100 分 7 维度动作质检）及 [`winkidney/pixel-art-water-vfx-demo`](https://github.com/winkidney/pixel-art-water-vfx-demo)（MIT，细节归约底图与三分离原则）。
- **`gewuyou-live2d-portrait`**（审查日期：`2026-12-16`）：本地原创零依赖网格质检脚本与声明式拆层规范，概念参考了 [`jeffstudio-dev/Jeff-live2d`](https://github.com/jeffstudio-dev/Jeff-live2d)（MIT，原生透明批量拆层、位移补画预算 `underlapPx`、C∞ 丝带/发丝流场约束、18 条实战避坑红线与三轮质检）。未搬运其示例立绘原画、WebGL2 前端实现或浏览器自动化脚本。
- **`gewuyou-game-ui-craft`**（审查日期：`2026-12-16`）：本地原创产品中立 UI 工艺规范与 9-Slice 边框审计脚本，概念参考了 [`jeffstudio-dev/jeff-map-studio`](https://github.com/jeffstudio-dev/jeff-map-studio)（MIT，色相偏移材质色阶）、[`winkidney/godot-lighting-lab`](https://github.com/winkidney/godot-lighting-lab)（MIT，A/B 快照、Debug View 与差异参数导出工作台 UX）及 [`jeffstudio-dev/Jeff-live2d`](https://github.com/jeffstudio-dev/Jeff-live2d)（MIT，三底色切换、原画对比与局部缩放审查 UX）。
- **`gewuyou-vfx-workbench`**（审查日期：`2026-12-14`，更新审查：`2026-12-16`）：本地原创规范与检查清单（未直接搬运上游代码），概念参考了 [`patch-gg/pixelfx`](https://github.com/patch-gg/pixelfx)（MIT，隔离特效工作台与单效果独立预览迭代闭环）、[`winkidney/pixelfx-godot`](https://github.com/winkidney/pixelfx-godot)（MIT，双缓冲代码雕塑 VFX 与 Act 节拍契约）、[`HoangLong256/spritefx`](https://github.com/HoangLong256/spritefx)（MIT，图集清单与定量视觉工艺校验）、[`jeffstudio-dev/Jeff-FX-forge`](https://github.com/jeffstudio-dev/Jeff-FX-forge)（MIT，SDF 3D-to-Pixel 硬像素单位与金标准回归）、[`winkidney/h3-character-studio`](https://github.com/winkidney/h3-character-studio)（MIT 代码与文档，解析几何法线与金属蒙版及灰材质验收）以及 [`winkidney/pixel-art-water-vfx-demo`](https://github.com/winkidney/pixel-art-water-vfx-demo)（MIT，RGBA 语义贴图编码与 `process/fix_alpha_border=false` 导入铁律）。
- **明确排除项（合规边界）**：不引入 `MiniMax-H3` 模型权重（MiniMax H3 Community License）、可选 `tela` 引擎（BUSL-1.1）、FFmpeg 构建（LGPL-2.1）、`inkstudio-gs-godot-lab` 的 `CC BY-NC 4.0` 盆景美术资产，以及无公开许可证仓库（`hd-2d-godot`、`sprite-lamp-godot`、`satline-godot-oss`）的任何源码、着色器或素材。
