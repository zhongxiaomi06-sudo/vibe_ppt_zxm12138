# 从三张候选里验收客户要求的那一组

客户需要两个独立创意时，三张候选中必须存在一对同时满足内容、构图、技术和独立性要求。第三张未入选，不能拿它的文案补前两张。若客户只要一张横版和一张竖版，先选一个主创意，再逐尺寸检查适配。

## 开始前

以下示例要交两个方向。每稿都得有活动名和概念稿标记，两稿合起来要提及年轮和清晨，每稿至少一种自然意象。第 1、3 稿的文字可以一起满足要求。最终还要检查实际画面。

```sh
miyu directions plan examples/three-directions.json --size 1000 1250 \
  --scope examples/delivery-scope.json -o out/forest
```

- Python 使用 `plan_compositions(concepts, size=(1000, 1250), layout_revision=4, scope=...)`，支持传入字典或 `DeliveryScope`。独立服务使用 `miyu composer-mcp --size 1000 1250 --scope examples/delivery-scope.json --root out/another`。
- `ideas` 限 1–3。内部候选池保持三张。可用 `resolve_scope(None, brief)` 识别明确的独立创意数。数量冲突、明确超过上限会报错。模糊要求和尺寸、页数、套系数量不自动当成独立创意。没有范围时保留原接口，不返回新的交付判定。
- `rules` 由调用方按原需求填写。每条有唯一 `id`，`scope: each` 逐张，`scope: set` 仅在入选集合内累计。`minimum` 是需命中的不同词项数，默认全部。`same_block` 只适用于 each。大小写默认不敏感，`case_sensitive` 可以开启，仍会规范空白和全半角。
- `stage: copy` 只看排版正文。规划时如果所有组合都缺内容，允许重交，不写入计划。`stage: visible` 为默认，同时看正文和插图可见文字，按稿提示待查项。未画完的插图只在可行性检查时保留可能性。若本次写入将导致无解，该图不会锁定。出图后另用浏览器实测文字。
- `--require` 保留旧行为，约束每一张候选，强于只约束入选稿的 each。搭配使用时两者都必须满足。外部文字和标题在同一图片里不一定属于同一文字块。转成轮廓的字、分散在多个元素的字不能保证检出。需保留真实文字或由独立审稿人核实，不得把不可见文字当作证据。

## 可选的画前复核

高成本多方向任务可以要求在画图前提供两份独立构思评阅。单次短任务保留默认流程。对“各店各一个创意”这样的分配语句，调用方需填写总量。未填时不据局部数量判定交付。

```sh
miyu directions plan examples/three-directions.json --size 1000 1250 \
  --scope examples/delivery-scope.json --hold-for-review -o out/held
miyu directions review-plan out/held --key "$PLAN_KEY" --reviews plan-votes.json
```

第一步输出每个候选的 plan_key。两份评阅的 stage 都是 plan，使用同一个 key、不同 reviewer 和固定的 12、13、23 顺序。每对都要有观察依据。格式见[评阅示例](intent-review.md)。评阅者无法确定时填 U。状态为 pending 或 unresolved 时，补齐证据或复核后再提交。revise 需要调整构思时保留旧会话、开新目录，redraw 给出应优先处理的稿号。若要求只有一个方向，画前仅核对正文可行性。

启用后，须有同一组候选符合已知正文约束，且所选各对的构思双评都判异，才会写入只读的 plan-approval.json 并开放绘制。仅保留判断及证据摘要，原意见另存。会话重启仍生效，审批不作为作者可调用的 MCP 工具。使用 composer-mcp 时由宿主读取该会话目录并运行上述 review-plan。Python 可用 Session.review_plan 写入许可，或用 miyu.review_plan(plans, reviews) 只读推演。未启用的会话不能在中途补开此开关。

画前的 ready 只说明值得进入绘制，delivery_pass 仍为 false。成图复核时在全部候选中重新选稿，允许最终表达与构思不同。几何测量、图意判断和可读性需复核。划入遮罩、裁切范围内的文字缺少完整可见证据，不能用于完成必填词检查。可重试的文字冲突由工具返回稿件、问题类别或从零计的文字编号及图内边界。只有显式允许的诊断内容发给作者，未写入图中文字。编号按 SVG 的可测文字节点顺序排列。

## 交付时

按[三方向流程](intent-review.md)提交三张图、封存、做 proof。另存首次 proof_key。以当时的构思和最终 PNG 分别给两位互不见评语的评阅者，再用 `directions review` 将意见绑定原始证据。计划封存附带要求和原始需求摘要，原交付目录不能对外公开。摘要用于发现不一致，不能证明评阅人身份。

读 `delivery` 判断客户要求。保留的 `technical_pass` 和 `verified_three` 分别反映原技术门槛和全部三张的创意结果。它们各自不能证明已满足内容约定。

| 字段 | 解释 |
|---|---|
| delivery_pass / selected | 只在找到完整组合时给出入选编号。多稿须有两阶段双评，入选各对都要构图判异、成图双评判异。构思重复保留预警，以实际成图为准。 |
| candidate / issues | 当前最接近可交付的一组及具体缺项。词项下标从 0 起，稿号从 1 起。 |
| state | verified 已通过声明的检查，pending 缺评阅，unresolved 存在分歧或无法判断，revise 需处理硬性问题，locked_conflict 会涉及已锁定稿。 |
| redraw | 能覆盖已知硬性冲突的最少修改稿号。锁定项受保护，不自动重绘。修改后仍须重新验收。 |

条件相同优先保留在前的稿件。单稿无需创意互比。程序无法从字样判定图中人物关系、文案事实、题意传达或审美高低。另收集逐稿内容和视觉反馈，未审不得向客户声称已有人工认可。

## 同一创意的适配

`directions adapt` 保留同源作品和文字，在每个实际尺寸重检。若主约定是多创意，即使全部尺寸通过也只到 requires_set。一个主稿的全部适配最多贡献一个创意。请把这些交付件随各自的入选主稿归档。

`change.kind` 根据同源摘要、可见窗口、文字角色和实测位置给出 scale（含平移或原尺寸）、crop（取景）、reflow（重排）或 unknown（证据不足）。重排和取景同时出现时还会记录 window_changed。适配器当前完整保留原图，外部裁切需单独提供可信窗口。窗口是原图坐标中的归一化 xywh，不能据画布比例推断。缺少同源证明、换文案、只更换色彩或字形都无法证明新增创意。
