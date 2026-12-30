# 秘语 SDK v0.1 契约

## 从材料到文稿

[模型定义](../../../src/miyu/models.py) 是序列化契约的来源。`miyu schema` 返回 Deck JSON Schema。跨字段校验和最终容量以运行时为准。

```python
from miyu import Deck, Project, Slide, edit, export_pptx, preflight, read_sources

series, evidence = read_sources(["examples/data/births.csv", "examples/data/births.md"])
page = Slide(id="births", layout="chart", title="各年出生人数",
             visual=series.id, refs=[series.id, evidence.id], highlight="2024")
deck = Deck(title="统计课", theme="tide", sources=[series, evidence], slides=[page])
preflight(deck)
project = Project.create("out/statistics.miyu", deck)
changed = edit(project.deck, "births", title="哪一年出现回升？")
preflight(changed)
project.commit(changed)
export_pptx(Project.open("out/statistics.miyu").deck, "out/statistics.pptx")
```

| 接口 | 行为 |
| --- | --- |
| compose(markdown, theme=..., label=...) | 标题和列表决定原生版式，来源指向原稿行号 |
| read_sources(paths) | 按显式文件顺序读取，可用范围见[说明](../../../docs/inputs.md) |
| generate(brief, sources, model=..., theme=...) | 调用本地模型，返回待核对的 Deck |
| prepare(path, brief, sources, model=..., theme=...)、resume(path, model=...) | 先存私有快照，再运行任务。可由调用方调度到工作线程。已完成的任务从本地恢复，状态见 .job.json |
| revise(deck, slide_id, instruction, model=...) | 带现有目录、目标页和材料请求一次单页改写，校验后返回新 Deck |
| edit(deck, slide_id, **fields)、move(deck, slide_id, position)、remove(deck, slide_id)、retheme(deck, theme) | 返回新文稿，移动位置从 1 开始。不得改写页 ID。添加页可在新 Deck 的 slides 中插入带新 ID 的 Slide，再整体校验 |
| Project.create(path, deck)、Project.open(path) | 新建拒绝覆盖，重开加载原始来源、版本栈和位置 |
| project.deck、revision、can_undo、can_redo | 文稿独立快照、单调递增的修订号、可否撤销和重做 |
| project.commit(deck)、undo()、redo() | 原子持久化并返回结果。提交校验内容结构，排版检查由 preflight 或导出执行。更换来源需另建项目。并发过期会抛 ProjectConflictError |
| preflight(deck, font=...) | 重建原生对象并检查文本、图片、引用、边界与主要内容区域，失败抛 LayoutError 或输入校验错误 |
| export_pptx(deck, path, font=...)、preview(pptx, path=None) | 返回 Path。前者写可编辑文件并重开，后者用隔离的 Impress 用户配置渲染 PDF 并核对每页文字。预览失败不撤销 PPTX |

## CLI 和宿主

所有成功命令 stdout 为一份 JSON。业务失败 stderr 给出错误信息并返回 1，参数错误由 argparse 返回 2。生成和重试会把任务路径写到 stderr。调用方应以退出码判断结果。精确改稿使用 `miyu edit 文件.miyu 页ID '{"title":"标题"}' --if-revision 修订号`。查看和修改分开时用预期修订号避免覆盖他人变更。

调用方负责仅向接口传入获准处理的文件，检查材料出处与最终结论。默认无需网络的入口为 compose、结构化 Deck、edit、export_pptx。每次模型调用前检查本地 Ollama 返回的模型类型。以本机服务和用户文件夹权限为信任边界。
