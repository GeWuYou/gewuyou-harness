# Harness skill 中文任务速查表

日常任务直接描述目标即可，允许隐式调用的 skill 由 agent 按需选择；想指定流程时使用
`$gewuyou-…` 或在 `$` 菜单选择中文名称。显示名称统一以 `Gewuyou · ` 开头，英文调用标识保持稳定。
在 Claude Code 中把示例里的 `$gewuyou-…` 换成 `/gewuyou-…`，客户端差异见[客户端适配](agent-adapters.md)。
可被自动选用不代表获得所有操作权限，显式调用也不能扩大“只读”“仅准备”等任务限制。

菜单名称与简介以各 skill 的 UI 配置为准，下面按任务提供选择线索；操作规则以链接的原始 skill 为准。
维护时请遵循[编写与引入规范](skill-authoring.md)。

## 问题判断与方案

| 当前任务与 skill | 结果与关键区别 | 中文调用示例 |
| --- | --- | --- |
| 复发或原因不明的问题、功能必要性、重要方案取舍：[根因与方案分析](../.agents/skills/gewuyou-engineering-analysis/SKILL.md) | 默认从第一性原理出发，评估相关成熟实践并结合项目证据，按需深入，推荐最小充分方案并说明未知；可以建议简化、复用或不做，实施请求不固定停在计划 | `使用 $gewuyou-engineering-analysis 检查这个复发问题并修复，先核实失效机制，按现有交付规则完成。` |

默认工程原则适用于日常工作；需要深入判断时再加载分析 skill，简单修改直接处理。
分析 skill 负责问题判断与方案取舍；前端探针、接口兼容性及复用候选仍由下列专项能力负责，按需选用。
仅需计划时可说：`使用 $gewuyou-engineering-analysis 从第一性原理出发，参考主流最佳实践，结合项目实际评估这个功能是否必要，仅列出计划。`
三项分析要求在该 skill 启用时默认生效，无需在每次请求中重复；明确要求参考最佳实践时会查证并引用相关权威来源。

## 交付

| 当前任务与 skill | 结果与关键区别 | 中文调用示例 |
| --- | --- | --- |
| 整理累计改动，准备或执行提交：[提交准备与提交](../.agents/skills/gewuyou-commit/SKILL.md) | 审查任务范围、消费者和验证证据；仅准备会停在暂存与提交之前，不包含推送 | `使用 $gewuyou-commit 仅准备当前任务的提交，不暂存、不提交。` |
| 把已提交分支发布到远端：[推送任务分支](../.agents/skills/gewuyou-push/SKILL.md) | 核对发布范围、分支与远端版本后推送；成功传输不等于 CI 通过 | `使用 $gewuyou-push 推送当前已提交的任务分支，不强制推送。` |
| 为已推送分支发起审查：[创建或更新 PR](../.agents/skills/gewuyou-pr-create/SKILL.md) | 创建或复用 Gitea/GitHub PR，关联议题及实际验证；先读适配器等待策略，在已有授权内显式设置自动合并并读回一次并按策略返回，不以轮询替代；本技能不隐式提交或推送 | `使用 $gewuyou-pr-create 为当前已推送分支创建或更新 PR，本次不合并。` |
| 指定分支或提交的 CI 失败：[流水线排查](../.agents/skills/gewuyou-pipeline-diagnosis/SKILL.md) | 给出根因与证据，在授权范围内修复；只读请求不改文件，也不触发部署 | `使用 $gewuyou-pipeline-diagnosis 只读排查当前分支 CI 失败。` |

| 将多个任务按序推进 CI、合并与收尾：[交付队列](../.agents/skills/gewuyou-delivery-queue/SKILL.md) | 明确入队才纳管；一个固定协调会话按小时检查，优先恢复原负责会话；仅原会话找不到或无法恢复且已有重绑定与委派授权时，按准入顺序启动专属子代理持续交付；显式合并评审 hold 允许发布但仍阻止合并和释放，旧 hold 默认阻断；规划任务不阻塞已就绪任务；外部已合并任务可凭真实证明恢复收尾，不解除 hold 或跳过资源证明 | `使用 $gewuyou-delivery-queue 将当前任务加入交付队列 A，保留已有操作限制。` |

旧 [Gitea 排查兼容入口](../.agents/skills/gewuyou-gitea-pipeline-diagnosis/SKILL.md)（`$gewuyou-gitea-pipeline-diagnosis`）仅显式转入同一诊断流程，不维护第二套实现。

提交准备、推送和 PR 分别对应本地改动、远端分支和审查对象；不要用一个调用暗示其他操作授权。
交付队列用于跨任务等待和恢复，原负责会话可用时继续由它交付。缺失会话的兜底子代理只执行已授权任务，协调会话保留队列控制，每次只启动当前获准推进任务的子代理，等待 CI 时保存检查点并按小时续接。新任务会话可登记并通知协调会话，协调会话也可指定已有任务入队。
发布工具仅在显式 `--harness` 模式接受本 harness 的已登记工作树，产品成员边界保持不变。
合并评审条件取自当前有效的仓库规则和远端保护，skill 不额外设定最低批准人数或领域 owner 必须签字的门槛。用户明确撤销规则时同步来源和引用，并通过生命周期工具解除该规则产生的 hold。

## 前端

| 当前任务与 skill | 结果与关键区别 | 中文调用示例 |
| --- | --- | --- |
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
| 决定是否引入外部 skill：[外部 skill 引入评估](../.agents/skills/gewuyou-skill-intake/SKILL.md) | 评估价值、来源、许可证与维护成本；评估不等于安装，采用时按本地规范适配 | `使用 $gewuyou-skill-intake 评估这个外部 skill，本次只评估不采用。` |

## 工作树

| 当前任务与 skill | 结果与关键区别 | 中文调用示例 |
| --- | --- | --- |
| 查看、获取或收尾编号任务槽：[任务工作树管理](../.agents/skills/gewuyou-worktree-manager/SKILL.md) | 用管理器维护租约和资源生命周期；hold 范围须显式声明并保留直接授权来源；获取保留 Git fetch，但不触发远端审计或其他任务回收；释放须满足现有证明与授权 | `使用 $gewuyou-worktree-manager 只读查看当前工作区任务槽状态。` |
| 检查并清理用户指定的编号槽：[清理指定工作树](../.agents/skills/gewuyou-worktree-interactive-cleanup/SKILL.md) | 收集合入、等价补丁和安全证据，展示具体清理批次；只清理明确确认的合入项 | `使用 $gewuyou-worktree-interactive-cleanup 只读分类我指定的槽位，先不清理。` |

工作树管理拥有生命周期；指定清理在其上增加历史证据分类及批次确认，不依据“分支很旧”判断可删。

## 会话主管（仅显式调用）

| 当前任务与 skill | 结果与关键区别 | 中文调用示例 |
| --- | --- | --- |
| 让本会话作为一个方向的“员工”，你只提需求和查看进度：[会话主管](../.agents/skills/gewuyou-team-lead/SKILL.md) | 建立持久台账，按需求写验收与“之前”证据，直接拆分派发给子代理（不反复确认），审查后按现有交付规则合并并汇报“之前/现在”；只把需要你判断的事项升级；压缩或恢复后先读台账 | `使用 $gewuyou-team-lead 以主管模式负责“设备管理页体验优化”：修复列表翻页重复，优化筛选栏布局。` |

问进度时直接说“进度？”：主管按台账回答，需要你决定的事项排在最前。Claude Code 执行过
`agent_adapters.py setup` 后，状态栏会显示进行中、待审、阻塞、需你决定和已完成的数量。
每个台账固定一个产品工作区（建台账时指定，如“负责 example-workspace 的……”）；不同产品各开一个主管会话即可并行，互不改动默认工作区。

## 高级协议（仅显式调用）

普通“请用 subagent 并行处理”使用原生协作，不需要加载以下协议。
只有明确选择这些高级协议或其既有工作流时才使用；选择协议不扩大任务范围或工作单元的提交权限。

| 当前任务与 skill | 结果与关键区别 | 中文调用示例 |
| --- | --- | --- |
| 明确需要统一验收下的多轮委派：[多轮委派（高级）](../.agents/skills/gewuyou-multi-agent-loop/SKILL.md) | 外层主代理管理轮次、预算、恢复和终止；单个工作单元成功不代表整体完成 | `使用 $gewuyou-multi-agent-loop 按 topic-completion-loop 推进已约定范围与预算的任务。` |
| 明确采用高级并行批次协议：[并行批次（高级）](../.agents/skills/gewuyou-multi-agent-batch/SKILL.md) | 分派互斥写入范围并按依赖集成；需要独立可审查的工作集合，不是普通并行的前置条件 | `使用 $gewuyou-multi-agent-batch 执行已约定写入范围、依赖和验收的并行批次。` |
| 高级控制流程派发一个有界工作单元：[工作单元执行（高级）](../.agents/skills/gewuyou-multi-agent-task/SKILL.md) | 主要供协议内部调用，返回工作证据；不决定整体验收、后继任务或发布 | `使用 $gewuyou-multi-agent-task 执行控制方已派发的本轮范围，并返回证据。` |
