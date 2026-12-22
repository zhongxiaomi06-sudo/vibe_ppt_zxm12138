# 秘语静态设计的两种验收

**先根据交付件选择命令。** 客户要多个能分别使用的视觉主张时用三方向流程。客户已选一稿，需要横竖、社媒或印刷尺寸时用适配。客户同时要求两者，先比较创意，确定主稿，再进行适配。银行、艺术或零售等行业本身不会触发更严格的创意模式。

## 三个独立方向

Python 的 `plan_compositions(..., layout_revision=4, material="flat")` 启用新测量。为保持旧调用的输出，省略 layout_revision 仍使用 3。新 Session、CLI 和组合 MCP 默认 4，可用 `--layout-revision 3` 固定旧求解。旧版的材质随原字族策略，修订 4 支持 flat、fibre、cotton、screen。保持原尺寸、内容、安全、三种方向、最小几何差异与技术门槛。无真实中文正文嵌入时请检查目标机器的替代字形。

```sh
miyu directions plan examples/three-directions.json --size 1000 1250 --material flat -o out/first
miyu directions draw out/first 1 one.svg
miyu directions draw out/first 2 two.svg
miyu directions draw out/first 3 three.svg
miyu directions finish out/first
miyu directions proof out/first -o out/check
```

插画由宿主作者按返回的画框分别提供。plan 输出 plan_key 和近复用提醒。若简报以 --brief 给出，proof 也使用同一文件。计划里的 intent 说明实测对齐、贴边、标题覆盖、可行组合数量和退让原因。候选计数限定在保留的测量代表，不保证全局穷举。自由语言中的要求需由宿主转成结构化意图。创作前先评阅三条构思，发现明显重复时建议先返回创作者，在新目录重新规划。不会自动覆写已锁稿。

两轮独立判断均应只展示必要的需求及对应阶段的原始材料。评阅者应比较主体之间的关系、动作或信息组织，排除客户规定的共同要素。每个阶段由两位独立评阅者分别记录第 1 与 2、1 与 3、2 与 3 稿的判断。D 表示不同，R 表示重复，U 表示证据不足。每对还需具体理由或可追溯的证据编号。不要将他人的判断传给下一位。

`reviews.json` 为四个对象的数组。每个对象含下列字段。

|字段|约定|
|---|---|
|stage|plan 或 render|
|key|plan 使用 plan_key，render 使用首次 proof 返回的 creative_review.keys.render|
|reviewer|该阶段内唯一的匿名编号|
|decisions|按固定顺序的三个 D、R 或 U|
|observations|按固定顺序的三条非空观察或记录引用|

保存首次输出中的 proof_key，用其核对原有报告和图片。复核不重新截图，可避免抗锯齿变化导致证据失配。使用已保存的校验值，避免直接从未经核实的目录复制。文件使用摘要核对一致性，不能认证评阅人身份。身份和评阅独立性由宿主保证。评阅数据留在本地，常规结果中只保存摘要。

```sh
miyu directions review out/check --key "$PROOF_KEY" --reviews reviews.json --lock 1
```

首先查看 technical_pass 和 usable_count，这两个原字段仍允许两张构成有效对。交付三个方向另查 creative_review.verified_three 或 review 结果的 verified_three。要求三张通过、每对几何和成图差异通过、两阶段记录完整、成图每对均被判不同。构思重复只提醒。未收到完整评阅时不会自动判独立。已知技术问题直接进入 revise。成图判断分歧或不足进入 unresolved。遇到与锁定冲突的硬失败返回 locked_conflict。redraw 给出最少需要处理的稿件编号，等价选择优先保留较早的稿。返回编号不会自动生成新插图。原稿、客户反馈和新创作应分目录管理。

## 同一画面多尺寸

```sh
miyu directions adapt out/first --slot 1 --size 1080 1080 --size 1080 1350 --size 1080 1920 -o out/sizes
```

也可调用 `adapt_artwork(folder, slot, sizes, output, brief=...)`。目前输入需为已经封存的三稿工作目录。先复核源稿，再固定该稿文字、配字、插图的 viewBox 与已有校色，按每个尺寸测量、渲染并检查。应为每次运行使用新目录。检查 adaptations.json 中源稿和每个目标尺寸的 passed。technical_pass 要求全部合格，creative_count 至多为 1。技术通过后仍需检查主体连贯性、留白和图内小字。这条路径不主动放宽已批准颜色，也不擅自修改插画。
