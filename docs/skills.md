# Harness skill 中文任务速查表

> 面向人类用户的中文速查表（非 agent 运行时规则）。Agent 通过原生 skill 发现机制按需加载 `.agents/skills/*/SKILL.md`，日常任务无需读取本文件。

日常任务直接描述目标即可，允许隐式调用的 skill 由 agent 按需选择；想指定流程时使用
`$gewuyou-…` 或在 `$` 菜单选择中文名称。显示名称统一以 `Gewuyou · ` 开头，英文调用标识保持稳定。
在 Claude Code 中把示例里的 `$gewuyou-…` 换成 `/gewuyou-…`，客户端差异见[客户端适配](agent-adapters.md)。
可被自动选用不代表获得所有操作权限，显式调用也不能扩大“只读”“仅准备”等任务限制。

菜单名称与简介以各 skill 的 UI 配置为准，下面按任务提供选择线索；操作规则以链接的原始 skill 为准。
维护时请遵循[编写与引入规范](maintainers/skill-authoring.md)。

## 问题判断与方案

| 当前任务与 skill | 结果与关键区别 | 中文调用示例 |
| --- | --- | --- |
| 复发或原因不明的问题、功能必要性、重要方案取舍：[根因与方案分析](../.agents/skills/gewuyou-engineering-analysis/SKILL.md) | 默认从第一性原理出发，评估相关成熟实践并结合项目证据，按需深入，推荐最小充分方案并说明未知；可以建议简化、复用或不做，实施请求不固定停在计划 | `使用 $gewuyou-engineering-analysis 检查这个复发问题并修复，先核实失效机制，按现有交付规则完成。` |

默认工程原则适用于日常工作；需要深入判断时再加载分析 skill，简单修改直接处理。
前端探针、接口兼容性及复用候选由下列专项 skill 负责，按需选用。
会话与工作区启动规则以[任务生命周期](task-lifecycle.md)为准。

## 交付

| 当前任务与 skill | 结果与关键区别 | 中文调用示例 |
| --- | --- | --- |
| 整理累计改动，准备或执行提交：[提交准备与提交](../.agents/skills/gewuyou-commit/SKILL.md) | 审查任务范围、消费者和验证证据；仅准备会停在暂存与提交之前，不包含推送 | `使用 $gewuyou-commit 仅准备当前任务的提交，不暂存、不提交。` |
| 把已提交分支发布到远端：[推送任务分支](../.agents/skills/gewuyou-push/SKILL.md) | 核对发布范围、分支与远端版本后推送；成功传输不等于 CI 通过 | `使用 $gewuyou-push 推送当前已提交的任务分支，不强制推送。` |
| 为已推送分支发起审查：[创建或更新 PR](../.agents/skills/gewuyou-pr-create/SKILL.md) | 创建或复用 Gitea/GitHub PR，按[报告规范](reporting.md)写明结论、之前、改动、之后与验证并关联议题；描述中的本地截图默认改为文字说明，适配器声明 `evidence-upload` 后才上传，自主交付通过事件监控继续处理 CI、合并与收尾，保留用户及项目的明确限制 | `使用 $gewuyou-pr-create 为当前已推送分支创建或更新 PR，本次不合并。` |
| 指定分支或提交的 CI 失败：[流水线排查](../.agents/skills/gewuyou-pipeline-diagnosis/SKILL.md) | 统一排查 Gitea 和 GitHub，给出根因与证据并在授权范围内修复，交付任务通过事件续接修复后的 CI，只读请求保留原范围 | `使用 $gewuyou-pipeline-diagnosis 只读排查当前分支 CI 失败。` |

| 将多个任务按序推进 CI、合并与收尾：[交付队列](../.agents/skills/gewuyou-delivery-queue/SKILL.md) | 明确入队才纳管；一个固定协调会话按小时检查，优先恢复原负责会话；仅原会话找不到或无法恢复且已有重绑定与委派授权时，按准入顺序启动专属子代理持续交付；显式合并评审 hold 允许发布但仍阻止合并和释放，旧 hold 默认阻断；规划任务不阻塞已就绪任务；外部已合并任务可凭真实证明恢复收尾，不解除 hold 或跳过资源证明 | `使用 $gewuyou-delivery-queue 将当前任务加入交付队列 A，保留已有操作限制。` |

提交准备、推送和 PR 分别对应本地改动、远端分支和审查对象；不要用一个调用暗示其他操作授权。
交付队列仅用于明确入队的跨任务排队与恢复，详见各 skill 正文与[交付队列协议](delivery-queue.md)。

## 前端

| 当前任务与 skill | 结果与关键区别 | 中文调用示例 |
| --- | --- | --- |
| 需要配色、字体、信息层级或交互设计依据：[UI/UX 设计参考](../.agents/skills/gewuyou-ui-ux-pro-max/SKILL.md) | 按页面用途检索设计资料，支持精确色值查询、表单反馈与键盘操作指南，结合目标仓库的主题和技术栈使用 | `使用 $gewuyou-ui-ux-pro-max 检索本次表单信息层级与键盘焦点的适用建议。` |
| 实现或审查页面与较大交互：[页面与交互实现](../.agents/skills/gewuyou-frontend-page-builder/SKILL.md) | 沿用仓库设计系统，按用户任务取舍文案并观察实际交互；保留必要规则与反馈，服务启动不代表页面验收 | `使用 $gewuyou-frontend-page-builder 按现有设计系统实现本次页面交互，去除无任务价值的说明并保留必要规则与反馈。` |
| 窄屏、容器溢出、键盘或缩放问题：[响应式布局检查与调整](../.agents/skills/gewuyou-frontend-responsive/SKILL.md) | 检查或调整受影响布局；沿用仓库断点及验收宽度 | `使用 $gewuyou-frontend-responsive 检查本次布局的窄屏溢出和键盘焦点。` |
| 点击、焦点或生命周期行为原因不明：[前端行为排查](../.agents/skills/gewuyou-frontend-behavior-investigation/SKILL.md) | 从源码与浏览器证据定位原因，必要时使用有界临时探针；不限定 Vue | `使用 $gewuyou-frontend-behavior-investigation 排查这个交互异常，先定位原因。` |

要做出页面选页面实现；已确定是布局问题选响应式；原因尚不明确的交互异常选行为排查。

## 契约与复用

| 当前任务与 skill | 结果与关键区别 | 中文调用示例 |
| --- | --- | --- |
| HTTP 接口变更或消费者与契约不一致：[OpenAPI 契约审查](../.agents/skills/gewuyou-openapi-contract-review/SKILL.md) | 检查线上传输语义、兼容性与生成客户端；以仓库 OpenAPI 源为准，不手修生成产物 | `使用 $gewuyou-openapi-contract-review 仅审查本次接口兼容性与受影响消费者。` |
| 类型推断、断言或输入输出类型有问题：[TypeScript 类型审查](../.agents/skills/gewuyou-typescript-dx-audit/SKILL.md) | 追踪调用方和类型边界；不同于完整 HTTP 契约审计，不默认重设计 API | `使用 $gewuyou-typescript-dx-audit 审查本次类型断言和输入边界，仅返回发现。` |
| 新增或替换共享能力前寻找已有实现：[查找可复用能力](../.agents/skills/gewuyou-shared-asset-reuse/SKILL.md) | 给出可复用候选与取舍，比较语义、归属和生命周期；不要求先建全仓清单 | `使用 $gewuyou-shared-asset-reuse 查找本次共享能力的已有实现。` |
| 决定是否引入外部 skill：[外部 skill 引入评估](../.agents/skills/gewuyou-skill-intake/SKILL.md) | 评估价值、来源、许可证与维护成本；采用时按本地规范适配，内部来源用中性标识追溯 | `使用 $gewuyou-skill-intake 评估这个外部 skill，本次只评估不采用。` |

## 工作树

| 当前任务与 skill | 结果与关键区别 | 中文调用示例 |
| --- | --- | --- |
| 查看、获取或收尾编号任务槽：[任务工作树管理](../.agents/skills/gewuyou-worktree-manager/SKILL.md) | 用任务类型为新分支命名，用管理器维护租约和资源生命周期，按项目权威规则确定跟进与交接责任，hold 范围须显式声明并保留直接授权来源，释放须满足现有证明与授权 | `使用 $gewuyou-worktree-manager 只读查看当前工作区任务槽状态。` |
| 检查并清理用户指定的编号槽：[清理指定工作树](../.agents/skills/gewuyou-worktree-interactive-cleanup/SKILL.md) | 收集合入、等价补丁和安全证据，展示具体清理批次；只清理明确确认的合入项 | `使用 $gewuyou-worktree-interactive-cleanup 只读分类我指定的槽位，先不清理。` |

工作树管理负责槽位分配、租约、本地任务空间与释放回收；指定清理在此基础上增加历史合入证据分类与批次确认，详细流程见对应 skill 与[本地任务空间](task-lifecycle.md#local-task-space)。

## 会话主管（按任务灵活选用）

多项可独立验收的结果，或共享合同、修改范围与交付依赖使委派具有实际收益时，会话可自动选用主管模式；简单或紧密关联的修改直接由单代理处理。详细职责、派发与收尾规则以 skill 正文为准。

| 当前任务与 skill | 结果与关键区别 | 中文调用示例 |
| --- | --- | --- |
| 让本会话作为一个方向的“员工”，你只提需求和查看进度：[会话主管](../.agents/skills/gewuyou-team-lead/SKILL.md) | 建立持久台账，由 worker 实现并在阶段、阻塞、完成及交接报告中附上真实用量观测，主管结合报告时效与任务进展自主选择延续或安全交接，通过完成事件续接审查验收及项目规定的 CI、合并与收尾，恢复后先读台账；需求报告按[报告规范](reporting.md)输出，界面改动的前后截图左右对比 | `使用 $gewuyou-team-lead 以主管模式负责“设备管理页体验优化”：修复列表翻页重复，优化筛选栏布局。` |

问进度时直接说“进度？”：主管按台账回答，需要你决定的事项排在最前。Claude Code 执行过
`agent_adapters.py setup` 后，状态栏会显示进行中、待审、阻塞、需你决定和已完成的数量。
每个台账固定一个产品工作区（建台账时指定，如“负责 example-workspace 的……”）；不同产品各开一个主管会话即可并行，互不改动默认工作区。
在支持可选团队/蜂群执行后端的客户端（如 Antigravity 的 Swarm 小蜜蜂模式）中，若计划任务具备明显并行收益或需要独立审查闭环，主管会先向用户确认一次再启用；用户拒绝则自动沿用默认原生子代理模式，两种后端下的台账、工作树与交付权威保持不变。

## 媒体与美术资产

| 当前任务与 skill | 结果与关键区别 | 中文调用示例 |
| --- | --- | --- |
| 按项目风格圣经与清单分批制作并替换 2D 精灵表、建筑、Boss 与贴图：[2D 美术资产分批替换](../.agents/skills/gewuyou-art-asset-pipeline/SKILL.md) | 支持原生透明 PNG 与绿/品红幕双通道、反 AI 味 8 条硬红线（细节归约/色相偏移/禁用 AI 9-Slice UI）、依托 `gforge sprite` 的 S1–S5 图层完整性审计、100 分角色动作评测、步态量化门禁与 Studio Sprite Sandbox 审阅；保留只读、不提交和配额保护边界 | `使用 $gewuyou-art-asset-pipeline 按风格圣经与清单生成、去 AI 味审查并验收下一批 2D 美术资产，暂不提交。` |
| 将静态角色原画拆层制作成零 SDK 2D 网格动态立绘/通讯头像：[零 SDK 动态立绘制作](../.agents/skills/gewuyou-live2d-portrait/SKILL.md) | 串联原生透明批量拆层（≤24 层）、位移补画预算（`underlapPx`）、`rigid`/`linear`/`strand_flow`/`spline_flow` 物理节奏分层、手术级眼眶眨眼、18 条实战避坑红线，并委托 `gforge portrait` / Studio `Portrait Rig Lab` 执行 Gates A–G 网格与呼吸隔离质检；不手抠像素、不依赖闭源 SDK | `使用 $gewuyou-live2d-portrait 规划角色立绘拆层、配置物理动效并执行完整性与网格质检，暂不提交。` |
| 用确定性 9-Slice 材质、三角色字体与边框门禁根治游戏 UI 模板化：[确定性游戏 UI 工艺](../.agents/skills/gewuyou-game-ui-craft/SKILL.md) | 禁止 AI 直出 9-Slice 边框与冷蓝边框汤；沉淀依托 `gforge ui`（CLI / MCP / Studio UI Chrome Lab）的 4× 超采样确定性 9-Slice 烘焙、三角色字体栈与单层可变字体规则、`UIB001–UIB005` 边框/滚动安全门禁以及 A/B 快照与多底色审阅工作台 UX | `使用 $gewuyou-game-ui-craft 按确定性 9-Slice 材质与 UIB001–UIB005 门禁设计或审计当前游戏 UI，暂不提交。` |
| 用可编辑分层配方、CC0 录音与程序化 DSP/Modal 合成批量产出游戏音效：[混合音频与程序化音效管线](../.agents/skills/gewuyou-audio-asset-pipeline/SKILL.md) | 统一分层配方设计与来源台账，并委托 `gforge audio` / Studio `Audio Lab` 完成多变体 WAV 合成、分级 RMS/爆音/循环接缝/视觉击点声学门禁、Web Audio 实时试听与 `audio_manifest.json` 导出；不依赖黑盒音频生成模型，保留只读与授权边界 | `使用 $gewuyou-audio-asset-pipeline 为当前项目生成、审计并导出分层音效与试听页，暂不提交。` |
| 迭代程序化 2D 矢量/硬像素单位、双缓冲 VFX、2D 法线与打击感：[2D 矢量与 GPU 特效工作台](../.agents/skills/gewuyou-vfx-workbench/SKILL.md) | 串联隔离 Xvfb 预览与交互式 A/B 审阅、双缓冲（Color + Additive Light）代码雕塑 VFX 与 Act 靶场节拍、SDF 3D-to-Pixel / 低模硬像素单位烘培、2D 解析几何法线与 RGBA 语义数据贴图规范、`GeWuYou.GFramework.Godot.Vfx` 接入，并委托 `gforge vfx` / Studio `Media & VFX QA` 执行 `VFX001–VFX005` 量化工艺审计 | `使用 $gewuyou-vfx-workbench 为当前项目渲染隔离预览、执行量化工艺审计并迭代双缓冲 VFX/SDF 单位，暂不提交。` |
| 为游戏编排实机分镜、离屏录制并合成多平台宣传片与封面：[游戏实机宣传片管线](../.agents/skills/gewuyou-game-trailer-pipeline/SKILL.md) | 串联实机导演分镜、Godot Movie Maker 离屏 Xvfb 1080p60 与纯 SFX 抓取（`override.cfg` 分辨率锁与仅静音 `Music` 总线）、FFmpeg 卡拍多轨混音与响度归一化、横屏/≤20 MB 聊天分享/防裁切竖屏 9:16 包装、封面/片尾卡，并委托 `gforge trailer` / Studio `Media & VFX QA` 执行 `TRL001–TRL005` 量化媒体质检与拼图生成 | `使用 $gewuyou-game-trailer-pipeline 为当前游戏规划实机宣传片分镜、离屏录制、多规格合成并执行视听质检，暂不提交。` |

