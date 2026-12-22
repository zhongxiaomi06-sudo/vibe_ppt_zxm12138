# 在模型宿主中调用秘语

宿主负责理解需求、写讲稿、提供事实与数据。秘语接收结构化页面，在本机排版、保存、局部修改或重排已有 PPTX。MCP 入口仅用标准输入和输出，不启动网页服务，不读取模型密钥，不会再调用 Ollama 或云端模型。切换宿主时工具契约相同，具体文稿内容由各宿主决定。

## 接入

[官方 MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) 是项目依赖。安装本地包后，用 `command -v miyu` 确认命令的绝对路径。开发环境也可直接指向本仓 `.venv/bin/miyu`。MCP 宿主会在需要时自行启动子进程，无须提前在终端启动服务。

下列示例使用 `mcp --verify`，每次新建和编辑都通过本机 LibreOffice Impress 渲染检查。请将 `/absolute/path/miyu` 替换为该可执行文件的实际路径。如已有同名注册，应先检查并保留已有设置，避免覆盖。独立安装且没有 LibreOffice 时，可以去掉 `--verify`，按需传入 `check`。

### Kimi Code

[Kimi Code CLI 的 MCP 配置说明](https://www.kimi.com/code/docs/kimi-code-cli/customization/mcp.html)支持在 `/mcp-config` 中选择本地 stdio，或将下面的 miyu 字段合并到 `~/.kimi-code/mcp.json` 的 mcpServers 对象。若指定了 KIMI_CODE_HOME，使用该目录的 mcp.json。不要替换已有服务列表。

```json
{
  "mcpServers": {
    "miyu": {
      "command": "/absolute/path/miyu",
      "args": ["mcp", "--verify"]
    }
  }
}
```

在 Kimi Code 里用 `/mcp` 检查连接。本机所见 Kimi Code 2.8.1 没有 `kimi mcp add` 命令。此处接入的是支持本地进程的 Kimi Code，普通 Kimi 网页对话没有自动获得本机工具。

### Codex

本机 codex-cli 0.162.1 的 `codex mcp add --help` 提供 stdio 注册方式。注册命令会写入当前用户配置。

```sh
codex mcp add miyu -- /absolute/path/miyu mcp --verify
codex mcp get miyu
```

### Grok Build

[Grok Build 终端文档](https://docs.grok.com/build/features/mcp-servers)给出如下方法。此机未安装 grok 可执行文件，以下语法来自文档。[云端 Remote MCP API](https://docs.grok.com/developers/tools/remote-mcp)只接受 HTTP 或 SSE 的服务器地址，无法直接启动本地 stdio 子进程。秘语不提供公网地址。

```sh
grok mcp add miyu -- /absolute/path/miyu mcp --verify
grok mcp doctor miyu
```

## 在对话中使用

可以告诉宿主「根据这份课堂笔记，调用秘语做两页内文和封面。把演讲稿放在备注里，保留数据出处。」宿主整理材料后调用 miyu_create，参数示例如下。数值仅用于演示结构。

```json
{
  "title": "怎么比较两组样本？",
  "pages": [
    {
      "title": "哪组样本更多？",
      "body": "先读柱形对应的数字。",
      "notes": "请同学说出各组的数量，再请另一位同学指出差异。",
      "source": "课堂练习用例",
      "chart": {"name": "样本（个）", "labels": ["甲组", "乙组"], "values": [9, 15]}
    },
    {"title": "怎样判断差距？", "body": "确认两组的单位和收集条件。"}
  ]
}
```

| 工具 | 输入与结果 |
| --- | --- |
| miyu_create | title 和 1–40 个 pages，自动加封面。内页可填 body、notes 和两至四个 items（label、text），也可单独填 chart。图表要求 source 或 url，链接仅存入备注，系统不访问或验证外站。可用 instruction 指定风格。 |
| miyu_edit | 传入创建结果里的 project_id、最近的 revision 作为 if_revision、目标 slide_id，以及需要改的 title、body 或 notes。未传字段保留，旧修订号会被拒绝。封面为 s1，第一张内页为 s2。 |
| miyu_restyle | filename 只接受工作根目录 inbox 中单个普通 .pptx 的文件名，instruction 指定重排要求。产物是新的 PPTX，原件保留。该路径不导入 .miyu 版本历史。 |
| miyu_recompose | 从 inbox 读取 filename 原稿与 plan_filename 设计计划，返回任务 ID、相对路径和计数。只允许向一个明确开放的关系图传入 links。在本机另存 PPTX，详见[逐页重构](narrative.md)。 |

前两项在 `--verify` 模式下，或普通模式传入 `"check": true` 时，会用本机 LibreOffice Impress 打开成品，生成 PDF 并检查文字与实际渲染。需要本地具备相应软件和字体。普通模式省略 check 只导出 PPTX。返回结果包含路径、页 ID 和 revision。失败后先检查错误，使用最近一次成功响应里的版本号继续操作。没有取回对话历史时，可在本地用 `miyu show` 读取项目文件的当前修订号。

## 文件范围与隐私

- 默认工作根目录为 `~/Documents/Miyu`，可为每个宿主单独设置绝对目录。例如在命令参数 mcp 后加 `--root /absolute/path/workspace`。输出目录按随机 ID 独立创建。每次修改生成新的 PPTX，原项目里的版本历史同步推进。历史最多保留 20 次修改。
- 仅让可信宿主连接到仅本人可写的专用目录。工作根目录、inbox、项目子目录、输入文件、项目文件及锁文件都不能是符号链接。工作根目录被替换后需重新启动。重排只接受单个文件名，仍要通过文件大小与 Office 包安全检查。为兼容同步目录，普通输入文件和项目文件可以有多个硬链接。输入只读，项目提交会检查原有内容摘要并替换目录项，多链接锁文件会被拒绝。
- 工具不提供任意目录浏览功能。宿主可看到结果路径和处理摘要，重排工具不会返回原件正文。工具参数校验或内部处理失败时采用固定提示，避免将传入的字段、文稿内容或异常详情回传给宿主。项目、原始材料快照、备注和导出文件在本机明文保存。目录检查无法防止拥有同一用户权限的其他程序并发置换文件。
- 模型宿主可能本身使用云端模型。不要把私人文档或正文发给未授权的宿主。若仅需本机重排，可手工将可信副本放入 inbox，告诉宿主文件名和操作要求，无需上传原稿。宿主单独使用其他文件工具仍受其自身权限约束。

## 0.4 实际调用

在空白临时目录中，Kimi Code 2.8.1 用一般经济学题目生成两条条件和结果，实际调用了唯一开放的 miyu_recompose 工具。工具读取工作目录之外的本地副本，生成 17 页文件。与同一次试验的固定计划对照，仅目标页的 XML 改动。实测限制及版本差异见[验证记录](../specs/004-narrative-layout/verification.md)。

## 0.3 历史验证范围

`uv run --frozen pytest -q tests/test_bridge.py` 会在临时目录中启动真实 stdio 子进程，使用 MCP Client 完成工具发现、调用、重启、三轮变更、旧版本拒绝、路径边界与原件保护检查。有 soffice 时还验证 PDF 输出。测试样本由测试代码生成。

本机另用临时 HOME 与独立配置做了以下检查。没有使用个人账户、在线模型或私人文稿。

| 环境 | 实测范围 |
| --- | --- |
| Codex CLI 0.162.1 | 使用临时 CODEX_HOME，通过 `codex app-server --stdio` 发送 `mcpServerStatus/list`，发现三个工具。将模型提供方配置为本机回环地址，创建临时会话，未提交模型回合。普通模式和 `--verify` 模式分别通过 `mcpServer/tool/call` 创建、改页和重排合成稿，三个输出文件均存在，修订号从 1 到 2，重排原件字节未变。验证模式下显式传入 `"check": false`，新建和改页仍返回 `checked=true` 及有效 PDF 文件头。 |
| Kimi Code 2.8.1 | `kimi acp` 完成初始化。独立空配置下，`session/new` 要求登录，尚未验证宿主加载或实际调用。 |
| 目录同步 | 在仓库输出目录和默认工作目录下分别新建临时目录，分三次独立进程执行。同步后普通文件有两个硬链接，项目仍能改到修订号 3，inbox 中的合成副本可重排且原件不变。 |

这些检查验证本机调用通道。模型是否会根据一句自然语言主动选择正确工具，还需用目标宿主和模型单独验证。
