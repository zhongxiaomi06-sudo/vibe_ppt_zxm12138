# 离线接入多种模型的平面稿

宿主自行调用模型，只把返回的 JSON 数据交给秘语。以下演示用同一份结构化内容验证不同封装。无需模型密钥，也不会发出请求。

```python
import json
from miyu.quality_input import normalize_design, render_design

design = {
    "width": 1280,
    "height": 720,
    "background": "#FFFFFF",
    "nodes": [
        {"id": "title", "role": "title", "text": "观测记录", "bold": True},
        {"id": "part", "role": "label", "text": "第一项", "group": "a"},
        {"id": "note", "role": "body", "text": "对照上一次记录。", "group": "a"},
    ],
}
payload = json.dumps(design, ensure_ascii=False)
chat = {"choices": [{"message": {"role": "assistant", "content": payload}}]}
responses = {"output": [{"type": "function_call", "name": "submit_design", "arguments": payload}]}
messages = {"content": [{"type": "tool_use", "name": "submit_design", "input": design}]}
assert normalize_design(chat) == normalize_design(responses) == normalize_design(messages)
html = render_design(chat)
```

`normalize_design` 返回新字典，保留节点顺序和原文。`render_design` 生成离线 HTML 供真实浏览器度量。未定位的节点以 `data-auto="1"` 标记，起始位置为画布原点，需要后续调用构图引擎。不能把这个中间 HTML 当成验收后的成品。

## 协议与适用边界

| 输入 | 可解析的结构 |
| --- | --- |
| 原始输出 | 字典、单个 JSON 字符串、仅含一个 JSON 的 Markdown 代码块 |
| Chat Completions 兼容 | 一条助手消息的文本、文本块或一个工具调用。Kimi、DeepSeek、Grok 等使用此协议时可复用同一接口 |
| Chat 流 | 已解码的 delta 帧列表，支持分片文本和单个分片工具参数，需要完整结束标记。宿主负责拆分 SSE 和过滤传输层标记 |
| Responses | 唯一的 message 或 function_call，也可单独提供 output_text |
| Messages | 助手的 text 或 tool_use。忽略独立的思考块 |

工具名称只作封装识别。支持 `submit_design`、`render_design`、`design`，以及参数仅含 `target="surface"` 和 JSON `content` 的 `design_build`。不会执行模型请求的工具。多份候选、混合正文和调用、截断或拒答、重复 JSON 键、无效类型均报 `ValueError`。建议传入未经过二次解析的响应字符串，以检查原始重复键。验证用的是离线合成协议样本，实际供应商服务可用性及视觉水平仍要分别实测。

## 画布与节点

- 每次传入一个画布，整个输入最多 512 KiB。画幅默认 1280 × 720，单边 128 至 4096 CSS 像素，面积不超过 8,500,000。宿主如有固定尺寸要求，应在归一化后比对画幅。背景用顶层 `background` 指定实色，默认白色。
- `nodes` 内需有 1 至 32 个内容节点，加上装饰不超过 64 个。各节点都须提供唯一 `id`、`role`、非空 `text`。可用角色为 `title subtitle body label metric visual step meta source brand decor`。标识符和可选的 `group` 以英文字母开头，后接字母、数字、下划线或短横线，总长不超过 64。
- 可选 `box` 为左、上、宽、高四个数值，宽高至少为 1。可选 `font` 为 6 至 1024 像素，默认 24。其余样式是布尔 `bold`、`align`（left、center、right）、`color`、`fill`。颜色统一为 `#RRGGBB`。
- 文本最长 4096 字符。每个节点仅承载纯文字与可选实色填充。`visual` 也只表示角色，不接收 SVG、外链、CSS 或脚本字段。正文中的标记按字面转义。复杂视觉应走宿主的独立素材流程。
- 评分参数、可信来源、证据、锁区和复核开关由宿主控制。模型给出的 `source` 文案不代表已经核查来源。
