# Skill 编写与维护规范

> Harness 维护者规范：仅在新增、引入、重命名或修改本仓库 skill 时阅读；日常产品任务无需读取。

本规范适用于本仓库 skill 的新增、自建、外部引入、重命名和行为变更。
选择能力请看[任务速查表](../skills.md)；执行细节由各 skill 的 `SKILL.md` 拥有。

## 先确定职责

先查现有 skill 和实际消费者，复用或改进合适的能力。新 skill 应解决一个明确、可复用的任务，
说明预期输入、结果和触发条件。保持产品中立：产品规则和例外归成员仓库，不复制进 harness。
个人 skill 只放在本仓库 `.agents/skills/`，不全局安装或注入成员仓库。
外部引入先评估来源、许可证和维护成本；实际采用时保留来源及许可信息，再完成本地适配。
来源记录按[上游维护](skill-sources.md)固定原文 commit、关注路径、本地映射、许可和实际审查日期。
直接派生、概念参考和待核实历史分别注明，适配记录保留采纳及排除理由。
技能入口、菜单、示例、来源元数据及维护说明使用通用职责和中性内部来源 ID。
内部项目名称、仓库定位及项目专有原始路径通过忽略的本机映射维护。
公开上游地址、作者署名与许可按原始资料记录。

## 字段与知识归属

| 位置 | 职责 | 维护要求 |
| --- | --- | --- |
| `SKILL.md` 的 `name` | 稳定调用标识 | 与目录一致，使用 `gewuyou-` 前缀、小写字母、数字和连字符，最长 64 字符；避免无必要重命名 |
| `SKILL.md` 的 `description` | agent 发现与选用 | 简短说明能力及触发条件；仅在能防止误选时添加排除条件 |
| `SKILL.md` 正文及引用 | agent 执行规则 | 正文保留必要流程与边界，条件性细节按需链接；不复制仓库规则或通用手册 |
| `agents/openai.yaml` | 菜单与调用配置 | 每个 skill 必须提供，展示文案以此为准 |
| [任务速查表](../skills.md) | 人的选择线索 | 每项包含场景、结果、关键区别、中文示例和原始 skill 链接，不复制执行流程 |

现有英文标识、描述和执行规则无需为 UI 汉化而翻译。未来描述使用能准确区分能力的语言，
不维护重复的中英双份规则。菜单文案采用中文，保留必要的技术名词。

## UI 配置与调用策略

`agents/openai.yaml` 的键不加引号，字符串值加双引号，文件采用 UTF-8。

- `display_name`：`Gewuyou · 中文用途`；用途简短明确，完整名称不得重复。
- `short_description`：25–64 个字符（按 Unicode 字符数计算）；用“场景＋作用或关键边界”表达，关键信息前置。
- `default_prompt`：一句有帮助的中文起始提示，包含完整且准确的 `$gewuyou-…` 标识。
  提示会成为调用上下文，不能扩大原始请求或已有操作授权。
- 保留已有 `policy`、`dependencies` 及其他界面配置。未要求仅显式调用时沿用默认的隐式选用，
  不因低频、高级或需操作授权而自动禁用。仅显式调用使用 `policy.allow_implicit_invocation: false`。
- 会话主管按 AGENTS.md 的任务选择规则灵活选用，允许隐式调用并保留显式入口。
  简单任务直接完成，普通并行请求可使用原生 subagent 协作。

Claude Code 只读取生成的 `name`、`description` 及 `disable-model-invocation`，`openai.yaml` 的
菜单文案对其无效。所有可隐式调用的 skill 描述在每个 Claude 会话中常驻上下文，因此描述保持简短、
只写选用所需的区分条件；每次调用还会经由指向文件再读一次规范正文。确需 Claude 专有字段
（如 `argument-hint`、`allowed-tools`）时，在 `scripts/agent_adapters.py` 的渲染器中生成，不写入规范 frontmatter。
需要行为证据时，可用 `claude -p --output-format stream-json --verbose` 记录代表性场景，
交给 `evaluate_workflows.py grade` 按工具和执行者（主会话或子代理）判定。

最小示例（实际采用时替换为本 skill 的标识和用途）：

```yaml
interface:
  display_name: "Gewuyou · 任务证据整理"
  short_description: "整理当前任务的已有执行证据并列出缺口，供后续审查与交接使用"
  default_prompt: "使用 $gewuyou-evidence-summary 整理当前任务的已有证据与缺口。"
```

可自动选用不代表获得提交、推送、清理或委派权限；显式选用也不扩大用户请求。
默认提示与示例必须保留准备、只读、修复及实际操作之间的原有边界。

## 同步与交付

新增、删除、重命名或改变用途时，同步菜单、速查表、相近能力的选择说明及受影响引用。
速查条目使用直接指向 `../.agents/skills/<name>/SKILL.md` 的相对 Markdown 链接，
调用示例使用完整英文标识。重命名时同时检查提示中的旧调用名和其他 skill 的引用。
不要增加第二套技能清单、生成器或导航 skill 作为维护前置条件。唯一例外是
[客户端适配](../agent-adapters.md)的确定性投影：`.claude/skills/` 与 `.claude/agents/` 只含由规范 skill 及简报生成的发现元数据和指向，
不复制正文；新增、删除、重命名或修改 `description`、调用策略后运行
`python3 scripts/agent_adapters.py sync`，`check.py` 会报告漂移。客户端专有字段不写入规范 frontmatter。

提交准备或明确验证时：

1. 审查实际改动和消费者，确认 UI 文案与原始规则一致，外部来源及许可仍保留。
2. 使用 skill-creator 的 `scripts/quick_validate.py <skill-directory>` 验证修改的 skill。
   从当前可用的 skill-creator 位置调用，不把机器路径写入仓库。
3. 在 harness 环境运行 `python3 scripts/check.py`；其中包含动态 skill 配置、索引及链接校验。
   失败信息会给出具体路径和本规范入口，不固定 skill 数量。
4. UI 变化检查中文显示、截断及实际调用标识；触发条件或行为变化再检查代表性的命中、
   不命中与授权边界场景。结构检查不能证明 agent 行为，不能用措辞匹配替代审阅。
5. 报告已观察结果和未验证部分。客户端工具不可观察的菜单项标记待验收，不把文件校验当成 UI 验收。

## 设计依据

- [OpenAI skill 文档](https://learn.chatgpt.com/docs/build-skills)：元数据负责发现，正文与资料按需加载，UI 与调用策略有独立配置。
- [Agent Skills 规范](https://agentskills.io/specification)与 [Claude Code skills](https://code.claude.com/docs/en/skills)：同一 `SKILL.md` 格式可被多家客户端使用，各客户端的发现位置和调用策略字段不同，由适配层映射。
- [Harness Engineering](https://openai.com/index/harness-engineering/)：简短入口指向仓库内的权威知识，并对可机械检查的约束提供反馈。
- [NN/g：识别优于回忆](https://www.nngroup.com/articles/recognition-and-recall/)：把场景和用途放在选择时可见的位置，降低低频使用的记忆负担。
