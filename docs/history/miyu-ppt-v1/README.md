---
name: miyu-ppt
description: "用秘语 PPT 的 Python SDK 或 miyu 命令从讲稿、带出处的文稿和本地材料生成可编辑的 PPTX，按页修改 .miyu 工程，检查 PDF。用于指定秘语或希望交付可复用生成代码的任务。"
---

# 秘语 PPT

以本仓根目录为工作目录，执行 `uv run --frozen miyu --help`。在其他工程已安装 wheel 时直接执行 `miyu`。通过 CLI 把结果交给外部 Agent，stdout 为 JSON，非零退出时读取 stderr。先选未使用的输出名，导出会替换同名 PPTX 和 PDF。

- 已写好的讲稿用 `miyu build talk.md --save talk.miyu -o talk.pptx --pdf`。首行用 `# 标题`，后面每页以 `## 标题` 开始。用 `- 标签：内容` 表示并列项，用 `1. 标签：内容` 表示步骤。每组二至四项。只排版，不补事实。
- 宿主自己读材料、做取舍时，用 `miyu schema` 获取 Deck 契约，提交 JSON 给同一个 build 命令。图表和照片优先通过 Python 的 `read_sources` 读取用户指定的本地文件，图表页或照片页设 `visual=源.id` 并把该 ID 加入 refs。正文结论核对原文与单位。图表、照片和引用的写法见 [数据案例](../../../examples/data/build.py) 和 [观测案例](../../../examples/saturn/build.py)。
- 明确要求本地模型时使用 `miyu generate talk.miyu --brief "讲述目标和受众" --source notes.md --model 本地模型名`。未配模型时如实报告。失败后更正配置，再用 `miyu retry talk.job.json talk.miyu --model 本地模型名`。不转用远端。项目和任务含材料快照，默认仅留本地。
- 先 `miyu show talk.miyu` 读取稳定 id 与 revision。精确改稿用 `miyu edit talk.miyu p2 '{"title":"新标题"}' --if-revision 1`，本地模型改写用 `miyu revise talk.miyu s2 "改写要求" --model 本地模型名`。实际操作替换为目标 id，核对没有修改其他页面。必要时用 undo 或 redo。
- 用 `miyu export talk.miyu -o revised.pptx --pdf` 渲染。PDF 需要 LibreOffice。检查每页内容和实际画面，失败时说明已交付的文件和未验证项。缺少资料时保留问题，禁止补造引文或成果。
