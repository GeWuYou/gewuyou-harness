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

每个新聊天首次获准操作时运行 `python3 scripts/harness.py session start --client <client> --session <native-chat-id>`。
后续追问、同聊天新任务、恢复和压缩复用回执，更新异常报告原因与当前 SHA 后继续使用本地能力，明确要求重试时使用 `--retry`。
更新后重新读取当前 harness 规则和已加载 skill。harness 自维护沿用聊天回执。
新产品任务运行 `python3 scripts/harness.py workspace start`，按显式目标同步产品主检出后读取项目规则。
稳定分支优先取适配器声明，缺省使用 `main`。只读或计划任务通过 `workspace context` 查询并报告待同步项。
任务恢复与上下文压缩核对现有任务身份。工作树技能负责后续任务隔离及回收。
会话主管将聊天回执及产品基线传给工作代理，由代理继承已完成的启动检查。

## 交付

| 当前任务与 skill | 结果与关键区别 | 中文调用示例 |
| --- | --- | --- |
| 整理累计改动，准备或执行提交：[提交准备与提交](../.agents/skills/gewuyou-commit/SKILL.md) | 审查任务范围、消费者和验证证据；仅准备会停在暂存与提交之前，不包含推送 | `使用 $gewuyou-commit 仅准备当前任务的提交，不暂存、不提交。` |
| 把已提交分支发布到远端：[推送任务分支](../.agents/skills/gewuyou-push/SKILL.md) | 核对发布范围、分支与远端版本后推送；成功传输不等于 CI 通过 | `使用 $gewuyou-push 推送当前已提交的任务分支，不强制推送。` |
| 为已推送分支发起审查：[创建或更新 PR](../.agents/skills/gewuyou-pr-create/SKILL.md) | 创建或复用 Gitea/GitHub PR，按[报告规范](reporting.md)写明结论、之前、改动、之后与验证并关联议题；描述中的本地截图默认改为文字说明，适配器声明 `evidence-upload` 后才上传，自主交付通过事件监控继续处理 CI、合并与收尾，保留用户及项目的明确限制 | `使用 $gewuyou-pr-create 为当前已推送分支创建或更新 PR，本次不合并。` |
| 指定分支或提交的 CI 失败：[流水线排查](../.agents/skills/gewuyou-pipeline-diagnosis/SKILL.md) | 统一排查 Gitea 和 GitHub，给出根因与证据并在授权范围内修复，交付任务通过事件续接修复后的 CI，只读请求保留原范围 | `使用 $gewuyou-pipeline-diagnosis 只读排查当前分支 CI 失败。` |

| 将多个任务按序推进 CI、合并与收尾：[交付队列](../.agents/skills/gewuyou-delivery-queue/SKILL.md) | 明确入队才纳管；一个固定协调会话按小时检查，优先恢复原负责会话；仅原会话找不到或无法恢复且已有重绑定与委派授权时，按准入顺序启动专属子代理持续交付；显式合并评审 hold 允许发布但仍阻止合并和释放，旧 hold 默认阻断；规划任务不阻塞已就绪任务；外部已合并任务可凭真实证明恢复收尾，不解除 hold 或跳过资源证明 | `使用 $gewuyou-delivery-queue 将当前任务加入交付队列 A，保留已有操作限制。` |

提交准备、推送和 PR 分别对应本地改动、远端分支和审查对象；不要用一个调用暗示其他操作授权。
交付队列用于跨任务等待和恢复，原负责会话可用时继续由它交付。缺失会话的兜底子代理只执行已授权任务，协调会话保留队列控制，每次只启动当前获准推进任务的子代理，等待 CI 时保存检查点并按小时续接。新任务会话可登记并通知协调会话，协调会话也可指定已有任务入队。
发布工具仅在显式 `--harness` 模式接受本 harness 的已登记工作树，产品成员边界保持不变。
合并评审条件取自当前有效的仓库规则和远端保护，skill 不额外设定最低批准人数或领域 owner 必须签字的门槛。用户明确撤销规则时同步来源和引用，并通过生命周期工具解除该规则产生的 hold。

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

工作树管理负责槽位生命周期。本地槽位标记使用 `pool/NN`，状态报告实际基线引用和提交。旧 `main-NN` 标记在安全复用、释放、修复或对齐时逐步迁移。指定清理在此基础上增加历史合入证据分类和批次确认。
所有客户端沿用同一任务生命周期，命令和子代理显式指定任务检出。
harness 自维护通过工作树管理器的 `--harness --repo-dir <已登记的 harness 检出>` 进入同一编号池流程。
其主目录由 Git 公共目录解析，使用 `harness` 租约命名空间，提交交付后以 release 和 end-check 核验回收。
WSL 仓库的 Git、Python 和锁在 WSL 中运行，客户端工作树界面仅用于可选展示。
acquire 同时在 harness `.local/tasks/<lease_id>/` 下创建任务的 `evidence/` 和 `scratch/`；release 删除证据以外的内容。
`harness.py local clean --released` 补做未完成的回收，`harness.py local reset` 是手动的全量清理，只保留配置和进行中的工作，两者都要加 `--apply` 才会删除，详见[本地任务空间](task-lifecycle.md#local-task-space)。

## 会话主管（按任务灵活选用）

多项可独立验收的结果，或共享合同、修改范围与交付依赖使委派具有实际收益时，会话可自动选用主管模式。
简单或紧密关联的修改直接完成，小型前后端联动也可由单代理处理。追加需求后重新判断，切换前先核对已有工作。
显式调用可指定主管模式，单代理、禁止委派、只读和计划限制优先；计划阶段形成分工与验收，实施获授权后再建台账和派发。
进入主管模式后，新增代码、测试、生成文件及集成、冲突和 CI 修复统一交给 worker。
主管亲自判断契约、读取关键代码、审查和验收，负责无冲突的 Git 集成与交付收尾。
等待子代理或 CI 时优先接收完成事件，无其它工作时可保存台账后让出当前轮次，由平台通过原生通知、排队续接或等待机制接续，收到结果继续验收和交付。
切换前的主管修改保留归属并接受独立审查，后续修改交给 worker。
派发使用 skill 中的固定字段（`brief:`、`checkout:` 绝对路径、启动凭据与基线、任务范围和验收），worker 的每条命令都显式指向该检出。
Worker 使用仓库的合成测试数据，禁止连接共享或线上数据。
Claude Code 中 worker 看不到自己的用量，报告 `source: runtime-to-lead`，由主管从完成通知记录；任务隔离只用 harness 工作树池，不用 Claude 原生 worktree。

| 当前任务与 skill | 结果与关键区别 | 中文调用示例 |
| --- | --- | --- |
| 让本会话作为一个方向的“员工”，你只提需求和查看进度：[会话主管](../.agents/skills/gewuyou-team-lead/SKILL.md) | 建立持久台账，由 worker 实现并在阶段、阻塞、完成及交接报告中附上真实用量观测，主管结合报告时效与任务进展自主选择延续或安全交接，通过完成事件续接审查验收及项目规定的 CI、合并与收尾，恢复后先读台账；需求报告按[报告规范](reporting.md)输出，界面改动的前后截图左右对比 | `使用 $gewuyou-team-lead 以主管模式负责“设备管理页体验优化”：修复列表翻页重复，优化筛选栏布局。` |

问进度时直接说“进度？”：主管按台账回答，需要你决定的事项排在最前。Claude Code 执行过
`agent_adapters.py setup` 后，状态栏会显示进行中、待审、阻塞、需你决定和已完成的数量。
每个台账固定一个产品工作区（建台账时指定，如“负责 example-workspace 的……”）；不同产品各开一个主管会话即可并行，互不改动默认工作区。

## 媒体与美术资产

| 当前任务与 skill | 结果与关键区别 | 中文调用示例 |
| --- | --- | --- |
| 按项目风格圣经与清单分批制作并替换 2D 精灵表、建筑、Boss 与 UI 贴图：[2D 美术资产分批替换](../.agents/skills/gewuyou-art-asset-pipeline/SKILL.md) | 串联风格锚定生图、#00FF00 绿幕色键去溢色、4×4/可变帧率序列切片合行（`splice-row`/`row_frames`）、防滑步/防跳头/防闪腿步态量化门禁（`audit-walk`/`preview-walk-scroll`）、双阵营概览与动态 GIF 验收，以及惰性加载回退与来源登记；保留只读、不提交和配额保护边界 | `使用 $gewuyou-art-asset-pipeline 按风格圣经与清单生成并验收下一批 2D 单位与建筑贴图，暂不提交。` |

