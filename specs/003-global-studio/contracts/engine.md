# 接口契约

[工具定义 v1](tools.v1.json) 由 `uv run --frozen python scripts/tool_contract.py` 从当前 MCP 服务导出。宿主选择模型、获得参数并调用本机进程。`tests/test_bridge.py` 对照实际 stdio 工具输入与版本快照，防止接口在未复核时发生变化。参数结构的任何破坏性修改都要同步审查使用方。

- SDK 的 `create_deck(title, pages, instruction)` 返回与 v2 相同的 Deck。宿主页面必须经 Page 校验。有图表时必须给来源名称或 HTTP(S) 地址。事实仍由资料提供方核实。
- `restyle(source, output, instruction)` 只接受新文件名。返回来源和目标摘要、布局决策、改动页、备注、图表、内嵌工作簿、动画与保留部件计数。1 起算页码，禁用含混或越界请求。具体条件见测试。
- stdio 的 `miyu_create`、`miyu_edit`、`miyu_restyle` 未通过校验会返回工具错误。启用 `--verify` 后创建和编辑必须通过实际渲染检查。
- 仅本地工作台通过有随机片段的启动链接建立 HttpOnly 会话。GET /api/decks 列表，POST /api/open 触发本机文件选择，POST /api/create 新建，POST /api/restyle 改稿。原稿和重排产物下载按登记 ID 及 original / result 查找。浏览器不能指定磁盘路径。
