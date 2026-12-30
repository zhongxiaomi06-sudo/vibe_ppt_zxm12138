# 运行与验证

在仓库运行 `uv sync --frozen`。先执行 `uv run --frozen pytest -q`。本机安装了所需 Ollama 模型时可显式启用 `MIYU_OLLAMA_SMOKE=qwen2.5:7b`。
安装 wheel 后，从任意目录执行 `miyu studio`。预览需有 LibreOffice 和中文字体。命令 `miyu mcp --verify` 由宿主以子进程形式启动，终端直接运行时会等待协议消息。

[命令和已验证的宿主](../../docs/bridge.md) · [旧稿与工作台](../../docs/global-studio.md)
